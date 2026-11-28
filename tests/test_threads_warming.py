import os
import tempfile
import unittest
from unittest.mock import MagicMock
from PIL import Image, ImageDraw

from src.engine.account_switcher import AccountSwitcher
from src.engine.fleet_manager import FleetManager
from src.engine.session_runner import SessionRunner
from src.physics.gesture import BiometricGestureEngine
from src.platforms.base import PLATFORM_THREADS, normalize_platform
from src.platforms.registry import get_default_bundle_id, get_driver, list_platforms
from src.platforms.threads.detector import ThreadsScreenDetector
from src.platforms.threads.driver import ThreadsDriver
from src.platforms.threads.visual_signatures import build_threads_visual_verifier
from src.storage.session_db import SessionDatabase
from src.vision.detector import create_screen_detector


class _StubOCR:
    def __init__(self, text="", header_text="", observations=None):
        self._text = text
        self._header_text = header_text
        self._observations = observations or []

    def extract_text(self, image):
        return self._text

    def extract_header_text(self, image):
        return self._header_text

    def extract_observations(self, image):
        return list(self._observations)


def _blank_img(color=(18, 18, 18), size=(414, 896)):
    return Image.new("RGB", size, color=color)


def _make_runner_with_mocks(ocr_stub, config_override=None):
    cfg = {
        "device": {
            "platform": "threads",
            "wda_url": "http://localhost:8100",
            "screen_width": 414,
            "screen_height": 896,
        },
        "safety": {
            "max_daily_videos": 120,
            "max_daily_likes": 25,
            "max_daily_favorites": 0,
            "max_daily_follows": 10,
        },
        "follow": {"enabled": True, "min_matched_tags": 1},
    }
    if config_override:
        cfg.update(config_override)

    wda = MagicMock()
    wda.get_window_size.return_value = (414, 896)
    wda.is_app_foreground.return_value = True
    wda.press_and_drag_with_velocity.return_value = True
    wda.drag_from_to.return_value = True

    dm = MagicMock()
    dm.client = wda
    dm.get_screen.return_value = _blank_img()

    runner = SessionRunner(config=cfg, device_manager=dm, db=False, platform="threads")
    runner.detector = ThreadsScreenDetector(ocr_stub)
    runner.ocr = ocr_stub
    return runner, wda, dm


class TestThreadsWarming(unittest.TestCase):
    def test_threads_platform_registry_and_normalization(self):
        for alias in ("threads", "TH", "barcelona", "meta_threads", "meta-threads"):
            self.assertEqual(normalize_platform(alias), PLATFORM_THREADS)

        self.assertEqual(get_default_bundle_id("threads"), "com.burbn.barcelona")
        driver = get_driver("threads")
        self.assertIsInstance(driver, ThreadsDriver)
        self.assertEqual(driver.profile.display_name, "Threads")
        self.assertEqual(driver.profile.feed_label, "For You")
        self.assertEqual(driver.profile.default_config_overrides["safety"]["max_daily_favorites"], 0)

        platforms = {p["id"]: p for p in list_platforms()}
        self.assertIn("threads", platforms)
        self.assertEqual(platforms["threads"]["bundle_id"], "com.burbn.barcelona")
        self.assertEqual(platforms["threads"]["default_limits"]["max_daily_favorites"], 0)

        det = create_screen_detector("threads", _StubOCR())
        self.assertIsInstance(det, ThreadsScreenDetector)

    def test_fleet_manager_effective_config_for_threads(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = SessionDatabase(db_path=os.path.join(tmpdir, "fleet.db"))
            db.upsert_device("dev-1", name="iPhone", bundle_id="com.zhiliaoapp.musically")
            acct = db.create_account(
                device_id="dev-1",
                handle="@edmos.io",
                display_name="Edmos Threads",
                platform="threads",
            )
            fm = FleetManager(
                base_config={
                    "device": {"bundle_id": "com.zhiliaoapp.musically"},
                    "platforms": {"threads": {"bundle_id": "com.burbn.barcelona"}},
                },
                config_path=os.path.join(tmpdir, "config.yaml"),
                db=db,
            )
            eff = fm.get_effective_config(acct["account_id"], device_id="dev-1")
            self.assertEqual(eff["device"]["platform"], "threads")
            self.assertEqual(eff["device"]["bundle_id"], "com.burbn.barcelona")
            self.assertEqual(eff["safety"]["max_daily_favorites"], 0)
            self.assertEqual(eff["probabilities"]["favorite_niche"], 0.0)

    def test_detector_thread_detail_from_real_failure_ocr_classified_as_comments(self):
        # Exact OCR observations captured from logs/failures/fail_20261127_220111_a17ad3/report.md
        obs_thread_detail = [
            ("< Back", 0.1164, 0.0749, 0.1386, 0.0164),
            ("Thread", 0.5000, 0.0676, 0.1390, 0.0172),
            ("55,2K views", 0.5000, 0.0879, 0.1700, 0.0164),
            ("arlozgraves 1d", 0.2846, 0.1429, 0.2492, 0.0189),
            ("Top v", 0.0800, 0.3209, 0.1044, 0.0156),
            ("View activity ›", 0.8475, 0.3206, 0.2421, 0.0161),
            ("mysunkencity 1d", 0.2673, 0.3706, 0.2893, 0.0174),
            ("igor.o.voloshin 23h", 0.3585, 0.4695, 0.3270, 0.0174),
            ("Show replies", 0.3097, 0.5721, 0.2170, 0.0163),
            ("Add your reply.", 0.2610, 0.8954, 0.2516, 0.0180),
        ]
        det = ThreadsScreenDetector(
            _StubOCR(
                text="< Back Thread 55,2K views arlozgraves 1d Top v View activity mysunkencity 1d Show replies Add your reply.",
                observations=obs_thread_detail,
            )
        )
        st, markers = det.detect_screen_state(_blank_img())
        self.assertEqual(st, "comments")
        self.assertTrue(any(m in markers for m in ("thread_header_back", "add_your_reply_footer", "view_activity")))

    def test_detector_feed_search_profile_other_tab_and_more_sheet(self):
        obs_feed = [
            ("@threads", 0.5000, 0.0734, 0.2966, 0.0301),
            ("gergelyorosz_ 10h", 0.3200, 0.2180, 0.30, 0.0174),
            ("74", 0.2050, 0.4530, 0.05, 0.0130),
            ("xeefalau 1d", 0.2600, 0.4920, 0.21, 0.0160),
            ("596", 0.2248, 0.5632, 0.0849, 0.0131),
        ]
        det_feed = ThreadsScreenDetector(_StubOCR(text="@threads gergelyorosz_ 10h 74 xeefalau 1d 596", observations=obs_feed))
        self.assertEqual(det_feed.detect_screen_state(_blank_img())[0], "feed")

        # Scrolled feed with no top header still classifies as feed via post cards
        obs_scrolled = [
            ("thecorporateduuude 2d", 0.3459, 0.8090, 0.4088, 0.0162),
            ("realrileybrown • 20h", 0.3208, 0.9675, 0.3585, 0.0163),
        ]
        det_scrolled = ThreadsScreenDetector(_StubOCR(text="thecorporateduuude 2d realrileybrown 20h", observations=obs_scrolled))
        self.assertEqual(det_scrolled.detect_screen_state(_blank_img())[0], "feed")
        self.assertFalse(det_scrolled.is_bottom_bar_visible(_blank_img()))

        # Search landing
        obs_search = [
            ("< Search", 0.1918, 0.0741, 0.3150, 0.0304),
            ("Search", 0.1541, 0.1315, 0.1699, 0.0161),
            ("Follow suggestions", 0.2044, 0.1846, 0.3333, 0.0174),
        ]
        det_search = ThreadsScreenDetector(_StubOCR(text="< Search Follow suggestions", observations=obs_search))
        self.assertEqual(det_search.detect_screen_state(_blank_img())[0], "search")

        # Search results stream
        obs_res = [
            ("AI coding", 0.2534, 0.0776, 0.1677, 0.0167),
            ("Top posts v", 0.1415, 0.1381, 0.2078, 0.0181),
            ("Related profiles ›", 0.8113, 0.1365, 0.2893, 0.0176),
            ("pramodgeorgehq 13/09/24", 0.3679, 0.1904, 0.4465, 0.0175),
        ]
        det_res = ThreadsScreenDetector(_StubOCR(text="AI coding Top posts Related profiles pramodgeorgehq 13/09/24", observations=obs_res))
        self.assertEqual(det_res.detect_screen_state(_blank_img())[0], "search_video")

        # Search results stream (scrolled: Top posts scrolled off screen, OCR misses '<', visual back_chevron present)
        obs_res_scrolled = [
            ("Claude Code", 0.28, 0.075, 0.22, 0.018),
            ("raprasyid 3d", 0.26, 0.27, 0.22, 0.018),
            ("pentest_75 07/12/25", 0.30, 0.91, 0.32, 0.018),
        ]
        det_res_scrolled = ThreadsScreenDetector(
            _StubOCR(text="Claude Code raprasyid 3d pentest_75 07/12/25", observations=obs_res_scrolled)
        )
        det_res_scrolled._has_top_back_chevron = lambda _im: True
        self.assertEqual(det_res_scrolled.detect_screen_state(_blank_img())[0], "search_video")

        # Search results skeleton loading screen (from fail_20261127_230427_905604) -> 'search', never 'unknown'
        obs_loading = [
            ("23:04 •", 0.1384, 0.0254, 0.1576, 0.0169),
            ("AI app ideas", 0.2783, 0.0785, 0.2172, 0.0181),
        ]
        det_loading = ThreadsScreenDetector(_StubOCR(text="23:04 • AI app ideas", observations=obs_loading))
        det_loading._has_top_back_chevron = lambda _im: True
        st_load, m_load = det_loading.detect_screen_state(_blank_img())
        self.assertEqual(st_load, "search")
        self.assertIn("search_results_loading", m_load)

        # Profile
        det_prof = ThreadsScreenDetector(_StubOCR(text="edmos.io 0 followers Edit profile View Insights Threads Replies Media Reposts"))
        self.assertEqual(det_prof.detect_screen_state(_blank_img())[0], "profile")

        # Messages / New thread -> other_tab
        det_msg = ThreadsScreenDetector(_StubOCR(text="Messages Inbox Live chats Requests Never miss a message"))
        self.assertEqual(det_msg.detect_screen_state(_blank_img())[0], "other_tab")

        # Avatar '+' popover -> more_sheet
        obs_pop = [("Follow", 0.1431, 0.4397, 0.1226, 0.0160), ("Visit profile", 0.1871, 0.4891, 0.2116, 0.0211)]
        det_pop = ThreadsScreenDetector(_StubOCR(text="Follow Visit profile", observations=obs_pop))
        self.assertEqual(det_pop.detect_screen_state(_blank_img())[0], "more_sheet")

        # Feeds left-side drawer ('feed_switcher') recovery taps 'For you' (not bottom Home tab)
        obs_feeds = [
            ("Feeds", 0.1289, 0.0690, 0.1769, 0.0232),
            ("For you", 0.1587, 0.3109, 0.1369, 0.0179),
            ("Following", 0.1776, 0.3852, 0.1864, 0.0226),
            ("Ghost posts", 0.1997, 0.4605, 0.2303, 0.0235),
        ]
        runner, wda, _dm = _make_runner_with_mocks(
            _StubOCR(text="Feeds For you Following Ghost posts", observations=obs_feeds)
        )
        msg = runner.driver.recover_step_action(runner, "other_tab", ["feed_switcher"], _blank_img(), step=1)
        self.assertIn("For you", msg or "")
        tx, ty = wda.tap.call_args[0][0], wda.tap.call_args[0][1]
        self.assertAlmostEqual(tx / 414.0, 0.1587, delta=0.02)
        self.assertAlmostEqual(ty / 896.0, 0.3109, delta=0.02)

    def test_inline_plus_gutter_filter_ignores_quote_post_badges(self):
        img = _blank_img(size=(414, 896))
        draw = ImageDraw.Draw(img)
        # White badge inside quoted post at x=0.23 (MUST be ignored)
        draw.ellipse((int(0.21 * 414), int(0.32 * 896), int(0.25 * 414), int(0.35 * 896)), fill=(255, 255, 255))
        det_none = ThreadsScreenDetector(_StubOCR())
        self.assertIsNone(det_none.find_inline_avatar_plus_coords(img))

        # White badge in main left gutter at x=0.105, y=0.50 (MUST be detected)
        draw.ellipse((int(0.095 * 414), int(0.49 * 896), int(0.122 * 414), int(0.515 * 896)), fill=(255, 255, 255))
        coords = det_none.find_inline_avatar_plus_coords(img)
        self.assertIsNotNone(coords)
        self.assertAlmostEqual(coords[0] / 414.0, 0.108, delta=0.025)
        self.assertAlmostEqual(coords[1] / 896.0, 0.502, delta=0.025)

    def test_threads_inline_like_comments_save_disabled_and_inline_follow(self):
        img = _blank_img(size=(414, 896))
        draw = ImageDraw.Draw(img)
        draw.ellipse((int(0.095 * 414), int(0.48 * 896), int(0.122 * 414), int(0.505 * 896)), fill=(255, 255, 255))

        obs_feed = [
            ("@threads", 0.50, 0.074, 0.29, 0.03),
            ("gergelyorosz_ 10h", 0.30, 0.22, 0.30, 0.017),
            ("74", 0.21, 0.45, 0.05, 0.013),
        ]
        obs_popover = [
            ("Follow", 0.1431, 0.4397, 0.1226, 0.0160),
            ("Visit profile", 0.1871, 0.4891, 0.2116, 0.0211),
        ]
        obs_thread = [
            ("< Back", 0.116, 0.075, 0.13, 0.016),
            ("Thread", 0.50, 0.067, 0.14, 0.017),
            ("Add your reply.", 0.26, 0.895, 0.25, 0.018),
        ]

        mode = {"step": "feed"}

        class _FlowOCR:
            def extract_text(self, _im):
                if mode["step"] == "popover":
                    return "Follow Visit profile"
                if mode["step"] == "thread":
                    return "< Back Thread Add your reply."
                return "@threads gergelyorosz_ 10h 74"

            def extract_header_text(self, _im):
                return ""

            def extract_observations(self, _im):
                if mode["step"] == "popover":
                    return obs_popover
                if mode["step"] == "thread":
                    return obs_thread
                return obs_feed

        runner, wda, dm = _make_runner_with_mocks(_FlowOCR())
        runner.stats.session_follow_target = 2
        dm.get_screen.return_value = img

        # Save is disabled
        self.assertFalse(runner._perform_save_action())
        self.assertEqual(runner.stats.favorites_count, 0)

        # Like single-taps inline heart (never double_tap)
        self.assertTrue(runner.driver.perform_like(runner))
        self.assertEqual(runner.stats.likes_count, 1)
        self.assertFalse(wda.double_tap.called)
        self.assertTrue(wda.tap.called)

        # Follow taps '+' -> detects 'Follow' popover -> taps 'Follow'
        wda.tap.reset_mock()
        tap_calls = {"n": 0}

        def _tap_side_effect(*args, **kwargs):
            tap_calls["n"] += 1
            if tap_calls["n"] == 1:
                mode["step"] = "popover"
            else:
                mode["step"] = "feed"
            return True

        wda.tap.side_effect = _tap_side_effect
        self.assertTrue(runner._perform_profile_follow_sequence(["ai"], return_to_fyp=True))
        self.assertEqual(runner.stats.follows_count, 1)
        self.assertEqual(wda.tap.call_count, 2)

        # Comments open/close via Thread detail
        wda.tap.side_effect = lambda *a, **kw: mode.update({"step": "thread"}) or True
        self.assertTrue(runner.open_comments_verified())
        wda.tap.side_effect = lambda *a, **kw: mode.update({"step": "feed"}) or True
        self.assertTrue(runner.close_comments_verified())

    def test_threads_search_seeding_reveals_bar_and_scrolls_stream(self):
        stage = {"s": "feed_scrolled"}
        scrolled_img = _blank_img()

        class _SearchOCR:
            def extract_text(self, _im):
                s = stage["s"]
                if s == "feed_scrolled":
                    return "thecorporateduuude 2d realrileybrown 20h"
                if s == "feed_revealed":
                    return "@threads codingmermaid.ai 23h"
                if s == "search":
                    return "< Search Follow suggestions"
                if s == "search_typed":
                    return "< Search AI coding"
                if s == "search_results":
                    return "AI coding Top posts Related profiles pramodgeorgehq 13/09/24"
                return "@threads"

            def extract_header_text(self, _im):
                return "AI coding" if stage["s"] in ("search_typed", "search_results") else ""

            def extract_observations(self, _im):
                s = stage["s"]
                if s == "feed_scrolled":
                    return [("some long post line", 0.45, 0.93, 0.50, 0.02), ("user1 2d", 0.30, 0.70, 0.20, 0.02)]
                if s == "feed_revealed":
                    return [("@threads", 0.50, 0.074, 0.29, 0.03), ("user1 23h", 0.30, 0.22, 0.20, 0.02)]
                if s == "search":
                    return [("< Search", 0.19, 0.074, 0.30, 0.03), ("Search", 0.15, 0.132, 0.17, 0.016), ("Follow suggestions", 0.20, 0.18, 0.33, 0.017)]
                if s == "search_typed":
                    return [("<", 0.06, 0.074, 0.04, 0.02), ("AI coding", 0.25, 0.066, 0.17, 0.016)]
                if s == "search_results":
                    return [
                        ("AI coding", 0.25, 0.078, 0.17, 0.016),
                        ("Top posts v", 0.14, 0.138, 0.21, 0.018),
                        ("pramodgeorgehq 13/09/24", 0.37, 0.19, 0.45, 0.018),
                    ]
                return [("@threads", 0.50, 0.074, 0.29, 0.03), ("user1 23h", 0.30, 0.22, 0.20, 0.02)]

        runner, wda, dm = _make_runner_with_mocks(_SearchOCR())
        dm.get_screen.return_value = scrolled_img

        def _drag_side_effect(*args, **kwargs):
            if stage["s"] == "feed_scrolled":
                stage["s"] = "feed_revealed"
            return True

        def _tap_side_effect(x, y, **kwargs):
            if stage["s"] in ("feed_revealed", "feed_scrolled") and x > 350 and y < 120:
                stage["s"] = "search"
            elif stage["s"] == "search_results" and x < 100 and y < 120:
                stage["s"] = "feed_revealed"
            return True

        def _send_keys_side_effect(keys):
            if "\n" in keys:
                stage["s"] = "search_results"
            else:
                stage["s"] = "search_typed"
            return True

        wda.press_and_drag_with_velocity.side_effect = _drag_side_effect
        wda.drag_from_to.side_effect = _drag_side_effect
        wda.tap.side_effect = _tap_side_effect
        wda.send_keys.side_effect = _send_keys_side_effect

        seen_posts = []
        ok = runner.trigger_search_seeding(
            term="AI coding",
            videos_to_watch=2,
            video_handler=lambda idx, total, t: seen_posts.append((idx, total, t)) or {},
        )
        self.assertTrue(ok)
        self.assertEqual(len(seen_posts), 2)
        self.assertTrue(wda.press_and_drag_with_velocity.called)

    def test_gesture_controlled_scroll_and_reveal_bottom_bar_for_threads(self):
        wda = MagicMock()
        wda.drag_from_to.return_value = True
        wda.press_and_drag_with_velocity.return_value = True

        g = BiometricGestureEngine(client=wda, screen_width=414, screen_height=896, platform="threads")
        self.assertTrue(g.swipe_next_video())
        self.assertTrue(wda.press_and_drag_with_velocity.called)
        vel = wda.press_and_drag_with_velocity.call_args.kwargs.get("velocity")
        self.assertIsNotNone(vel)
        self.assertLessEqual(vel, 1600.0)

        wda.press_and_drag_with_velocity.reset_mock()
        self.assertTrue(g.reveal_bottom_bar())
        self.assertTrue(wda.press_and_drag_with_velocity.called)

    def test_threads_visual_verifier_and_account_switcher_handle(self):
        verifier = build_threads_visual_verifier()
        res = verifier.classify(_blank_img())
        self.assertIsNotNone(res)
        self.assertIsInstance(res.state, str)
        self.assertGreaterEqual(res.latency_ms, 0.0)

        profile_obs = [
            ("edmos.io v", 0.2013, 0.1460, 0.3270, 0.0250),
            ("edmos.io", 0.1132, 0.1744, 0.1577, 0.0156),
            ("Edit profile", 0.2343, 0.3231, 0.1925, 0.0174),
        ]
        dm = MagicMock()
        dm.client.get_window_size.return_value = (414, 896)
        gesture = MagicMock()
        gesture.screen_width = 414
        gesture.screen_height = 896
        switcher = AccountSwitcher(
            device_manager=dm,
            gesture=gesture,
            ocr=_StubOCR(observations=profile_obs),
            platform="threads",
        )
        self.assertEqual(switcher.detect_current_handle_from_observations(profile_obs), "edmos.io")
        self.assertEqual(switcher.find_profile_tab(profile_obs), (0.862, 0.938))

    def test_threads_search_compact_top_pill_and_profile_drift_recovery(self):
        """
        Regression for fail_20261128_121934_823e02:
        In Threads' compact Search layout, '<' and 'Q Search' sit on the same top bar (y≈0.074),
        while y≈0.132 is the first suggested user profile ('dandapanillc').
        """
        driver = ThreadsDriver()
        # 1) Compact header with OCR 'Search' at y=0.074: must tap y≈0.074 (not 0.132)
        compact_obs = [
            ("Q Search", 0.22, 0.074, 0.18, 0.022),
            ("dandapanillc", 0.27, 0.136, 0.24, 0.018),
            ("Dandapani", 0.25, 0.161, 0.19, 0.017),
            ("Follow", 0.83, 0.146, 0.14, 0.020),
        ]
        det_compact = ThreadsScreenDetector(_StubOCR(text="Q Search dandapanillc Dandapani Follow", observations=compact_obs))
        px, py = driver._find_search_pill_coord(_blank_img(), det_compact)
        self.assertAlmostEqual(py, 0.074, places=3)
        self.assertGreaterEqual(px, 0.25)

        # 2) Expanded two-row header: must still pick the lower pill at y=0.132, not '< Search' title at y=0.074
        expanded_obs = [
            ("< Search", 0.19, 0.074, 0.30, 0.03),
            ("Search", 0.15, 0.132, 0.17, 0.016),
            ("Follow suggestions", 0.20, 0.18, 0.33, 0.017),
        ]
        det_expanded = ThreadsScreenDetector(_StubOCR(text="< Search Follow suggestions", observations=expanded_obs))
        ex, ey = driver._find_search_pill_coord(_blank_img(), det_expanded)
        self.assertAlmostEqual(ey, 0.132, places=3)
        self.assertGreaterEqual(ex, 0.25)

        # 3) Visual dark-pill fallback when OCR misses 'Search' text on compact header
        from PIL import ImageDraw

        compact_img = _blank_img()
        draw = ImageDraw.Draw(compact_img)
        draw.rectangle([int(414 * 0.12), int(896 * 0.052), int(414 * 0.95), int(896 * 0.098)], fill=(38, 38, 38))
        det_no_text = ThreadsScreenDetector(_StubOCR(text="dandapanillc Follow", observations=[]))
        vx, vy = driver._find_search_pill_coord(compact_img, det_no_text)
        self.assertAlmostEqual(vy, 0.074, places=3)
        self.assertAlmostEqual(vx, 0.45, places=2)

        # 4) Drift recovery during Step 2: if attempt 1 accidentally opens a profile,
        #    attempt 2 must tap '< Back' to return to Search and confirm the query.
        stage = {"s": "feed"}
        taps = []

        class _DriftOCR:
            def extract_text(self, _im):
                s = stage["s"]
                if s == "feed":
                    return "@threads user1 2h"
                if s == "search_compact":
                    return "Q Search dandapanillc Dandapani 49,5K followers Follow"
                if s == "profile":
                    return "< Back Dandapani dandapanillc 49,5K followers Follow Message Threads Replies Media Reposts"
                if s == "search_typed":
                    return "JavaScript projects"
                if s == "search_results":
                    return "JavaScript projects Top posts Related profiles devuser 2d"
                return "@threads"

            def extract_header_text(self, _im):
                return "JavaScript projects" if stage["s"] in ("search_typed", "search_results") else ""

            def extract_observations(self, _im):
                s = stage["s"]
                if s == "feed":
                    return [("@threads", 0.50, 0.074, 0.29, 0.03), ("user1 2h", 0.30, 0.22, 0.20, 0.02)]
                if s == "search_compact":
                    return compact_obs
                if s == "profile":
                    return [
                        ("< Back", 0.11, 0.074, 0.14, 0.016),
                        ("Dandapani", 0.19, 0.141, 0.29, 0.027),
                        ("49,5K followers", 0.32, 0.236, 0.58, 0.019),
                        ("Threads", 0.14, 0.648, 0.14, 0.015),
                        ("Replies", 0.38, 0.649, 0.12, 0.016),
                        ("Media", 0.61, 0.648, 0.11, 0.016),
                        ("Reposts", 0.85, 0.649, 0.14, 0.018),
                    ]
                if s == "search_typed":
                    return [("<", 0.06, 0.074, 0.04, 0.02), ("JavaScript projects", 0.35, 0.074, 0.32, 0.016)]
                if s == "search_results":
                    return [
                        ("JavaScript projects", 0.35, 0.078, 0.32, 0.016),
                        ("Top posts v", 0.14, 0.138, 0.21, 0.018),
                        ("devuser 2d", 0.30, 0.20, 0.22, 0.018),
                    ]
                return [("@threads", 0.50, 0.074, 0.29, 0.03), ("user1 2h", 0.30, 0.22, 0.20, 0.02)]

        runner, wda, dm = _make_runner_with_mocks(_DriftOCR())
        dm.get_screen.return_value = _blank_img()
        first_search_tap = {"done": False}

        def _tap_side_effect(x, y, **kwargs):
            taps.append((x, y))
            if stage["s"] == "feed" and x > 350 and y < 120:
                stage["s"] = "search_compact"
            elif stage["s"] == "search_compact" and y < 100 and not first_search_tap["done"]:
                # Simulate unexpected drift onto a profile on attempt 1
                first_search_tap["done"] = True
                stage["s"] = "profile"
            elif stage["s"] == "profile" and x < 100 and y < 120:
                # '< Back' tapped by Step 2 recovery -> back to search landing
                stage["s"] = "search_compact"
            elif stage["s"] == "search_results" and x < 100 and y < 120:
                stage["s"] = "feed"
            return True

        def _send_keys_side_effect(keys):
            if "\n" in keys and stage["s"] == "search_typed":
                stage["s"] = "search_results"
            elif stage["s"] == "search_compact":
                stage["s"] = "search_typed"
            return True

        wda.tap.side_effect = _tap_side_effect
        wda.send_keys.side_effect = _send_keys_side_effect

        ok = runner.trigger_search_seeding(
            term="JavaScript projects",
            videos_to_watch=1,
            video_handler=lambda idx, total, t: {},
        )
        self.assertTrue(ok)
        # Ensure we tapped back from profile and never tapped the y≈0.132 profile row on compact search
        search_y_taps = [y for x, y in taps if 100 <= x <= 350 and 50 <= y <= 140]
        self.assertTrue(all(y < 90 for y in search_y_taps), f"Unexpected lower tap on compact search: {search_y_taps}")


if __name__ == "__main__":
    unittest.main()
