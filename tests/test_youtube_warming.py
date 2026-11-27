import os
import tempfile
import unittest
from unittest.mock import MagicMock
from PIL import Image

from src.engine.account_switcher import AccountSwitcher
from src.engine.fleet_manager import FleetManager
from src.engine.session_runner import SessionRunner
from src.platforms.base import PLATFORM_YOUTUBE, normalize_platform
from src.platforms.registry import get_default_bundle_id, get_driver, list_platforms
from src.platforms.youtube.detector import YouTubeScreenDetector
from src.platforms.youtube.driver import YouTubeDriver
from src.platforms.youtube.visual_signatures import build_youtube_visual_verifier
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
            "platform": "youtube",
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

    dm = MagicMock()
    dm.client = wda
    dm.get_screen.return_value = _blank_img()

    runner = SessionRunner(config=cfg, device_manager=dm, db=False, platform="youtube")
    runner.detector = YouTubeScreenDetector(ocr_stub)
    runner.ocr = ocr_stub
    return runner, wda, dm


class TestYouTubeShortsWarming(unittest.TestCase):
    def test_youtube_platform_registry_and_normalization(self):
        for alias in ("youtube", "YT", "shorts", "youtube_shorts", "youtube-shorts"):
            self.assertEqual(normalize_platform(alias), PLATFORM_YOUTUBE)

        self.assertEqual(get_default_bundle_id("youtube"), "com.google.ios.youtube")
        driver = get_driver("youtube")
        self.assertIsInstance(driver, YouTubeDriver)
        self.assertEqual(driver.profile.display_name, "YouTube")
        self.assertEqual(driver.profile.feed_label, "Shorts")
        self.assertEqual(driver.profile.default_config_overrides["safety"]["max_daily_favorites"], 0)

        platforms = {p["id"]: p for p in list_platforms()}
        self.assertIn("youtube", platforms)
        self.assertEqual(platforms["youtube"]["bundle_id"], "com.google.ios.youtube")
        self.assertEqual(platforms["youtube"]["default_limits"]["max_daily_favorites"], 0)

        det = create_screen_detector("youtube", _StubOCR())
        self.assertIsInstance(det, YouTubeScreenDetector)

    def test_fleet_manager_effective_config_for_youtube(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db = SessionDatabase(db_path=os.path.join(tmpdir, "fleet.db"))
            db.upsert_device("dev-1", name="iPhone", bundle_id="com.zhiliaoapp.musically")
            acct = db.create_account(
                device_id="dev-1",
                handle="@edmosio",
                display_name="Edmosio YT",
                platform="youtube",
            )
            fm = FleetManager(
                base_config={
                    "device": {"bundle_id": "com.zhiliaoapp.musically"},
                    "platforms": {"youtube": {"bundle_id": "com.google.ios.youtube"}},
                },
                config_path=os.path.join(tmpdir, "config.yaml"),
                db=db,
            )
            eff = fm.get_effective_config(acct["account_id"], device_id="dev-1")
            self.assertEqual(eff["device"]["platform"], "youtube")
            self.assertEqual(eff["device"]["bundle_id"], "com.google.ios.youtube")
            self.assertEqual(eff["safety"]["max_daily_favorites"], 0)
            self.assertEqual(eff["probabilities"]["favorite_niche"], 0.0)

    def test_detector_shorts_feed_vs_search_video_vs_home(self):
        obs_feed = [
            ("38k", 0.920, 0.552, 0.06, 0.013),
            ("516", 0.918, 0.619, 0.05, 0.012),
            ("Save", 0.920, 0.687, 0.07, 0.013),
            ("Share", 0.918, 0.754, 0.08, 0.013),
            ("Remix", 0.920, 0.820, 0.09, 0.014),
            ("@ProjectNows", 0.252, 0.847, 0.23, 0.016),
            ("Subscribe", 0.492, 0.845, 0.14, 0.015),
            ("Home", 0.104, 0.951, 0.06, 0.009),
            ("Shorts", 0.300, 0.951, 0.07, 0.009),
            ("Subscriptions", 0.697, 0.951, 0.14, 0.010),
            ("You", 0.893, 0.950, 0.04, 0.010),
        ]
        det_feed = YouTubeScreenDetector(
            _StubOCR(
                text="38k 516 Save Share Remix @ProjectNows Subscribe Home Shorts Subscriptions You",
                observations=obs_feed,
            )
        )
        st, _ = det_feed.detect_screen_state(_blank_img())
        self.assertEqual(st, "feed")
        sub_coords = det_feed.find_inline_subscribe_coords(_blank_img())
        self.assertIsNotNone(sub_coords)
        self.assertAlmostEqual(sub_coords[0], 0.492 * 414, delta=1.0)
        self.assertFalse(det_feed.is_already_subscribed_inline(_blank_img()))

        obs_search_vid = [("learn scratch coding basics", 0.387, 0.078, 0.45, 0.019)] + obs_feed
        det_sv = YouTubeScreenDetector(
            _StubOCR(
                text="learn scratch coding basics 38k 516 Save Share Remix @goharsguide Subscribe Home Shorts Subscriptions You",
                header_text="learn scratch coding basics",
                observations=obs_search_vid,
            )
        )
        st_sv, _ = det_sv.detect_screen_state(_blank_img())
        self.assertEqual(st_sv, "search_video")

        obs_home = [
            ("Premium", 0.198, 0.075, 0.17, 0.022),
            ("The Worst New YouTube Sponsor", 0.343, 0.434, 0.60, 0.019),
            ("Home", 0.104, 0.951, 0.06, 0.009),
            ("Shorts", 0.300, 0.951, 0.07, 0.009),
            ("Subscriptions", 0.697, 0.951, 0.14, 0.010),
            ("You", 0.893, 0.951, 0.04, 0.010),
        ]
        det_home = YouTubeScreenDetector(
            _StubOCR(
                text="Premium The Worst New YouTube Sponsor Home Shorts Subscriptions You",
                header_text="Premium",
                observations=obs_home,
            )
        )
        st_home, _ = det_home.detect_screen_state(_blank_img())
        self.assertEqual(st_home, "feed_wrong_tab")

    def test_detector_comments_search_results_long_video_and_profile(self):
        obs_comm = [
            ("Comments 4.2k", 0.208, 0.383, 0.34, 0.020),
            ("12 replies v", 0.269, 0.677, 0.19, 0.016),
            ("Comment...", 0.146, 0.934, 0.18, 0.015),
        ]
        det_comm = YouTubeScreenDetector(_StubOCR(text="Comments 4.2k 12 replies Comment...", observations=obs_comm))
        self.assertEqual(det_comm.detect_screen_state(_blank_img())[0], "comments")

        # Search results with 'return 0;' inside a coding thumbnail must still classify as 'search', not 'comment_input'
        obs_res = [
            ("coding", 0.205, 0.076, 0.12, 0.016),
            ("All", 0.080, 0.126, 0.04, 0.015),
            ("Shorts", 0.228, 0.126, 0.11, 0.015),
            ("Unwatched", 0.450, 0.126, 0.18, 0.015),
            ("Videos", 0.671, 0.126, 0.11, 0.015),
            ("About these results", 0.206, 0.190, 0.28, 0.013),
            ("return 0;", 0.149, 0.743, 0.09, 0.010),
        ]
        det_res = YouTubeScreenDetector(
            _StubOCR(
                text="coding All Shorts Unwatched Videos About these results return 0;",
                observations=obs_res,
            )
        )
        st_res, markers_res = det_res.detect_screen_state(_blank_img())
        self.assertEqual(st_res, "search")
        self.assertIn("search_results", markers_res)
        layout = det_res.analyze_search_results_layout(_blank_img())
        self.assertEqual(layout["shorts_chip_coord"], (0.228, 0.126))

        # Search input with keyboard ('123' / 'search') must classify as 'search', not 'comment_input'
        det_inp = YouTubeScreenDetector(
            _StubOCR(text="Search YouTube recent 123 search", header_text="Search YouTube")
        )
        self.assertEqual(det_inp.detect_screen_state(_blank_img())[0], "search")

        # Long-form 16:9 watch page
        det_long = YouTubeScreenDetector(
            _StubOCR(text="Building an AI SaaS 120K views Subscribe Share Download Clip Up next")
        )
        self.assertEqual(det_long.detect_screen_state(_blank_img())[0], "long_video")

        # You tab (own profile)
        obs_you = [
            ("Accounts v", 0.159, 0.074, 0.17, 0.012),
            ("@edmosio Premium member", 0.451, 0.175, 0.41, 0.013),
            ("View channel", 0.264, 0.230, 0.19, 0.013),
            ("History >", 0.138, 0.296, 0.20, 0.025),
            ("Watch later", 0.558, 0.616, 0.21, 0.016),
        ]
        det_you = YouTubeScreenDetector(
            _StubOCR(text="Accounts @edmosio View channel History Watch later Liked videos", observations=obs_you)
        )
        st_you, m_you = det_you.detect_screen_state(_blank_img())
        self.assertEqual(st_you, "profile")
        self.assertIn("profile_tab", m_you)

        # YouTube Premium upsell popup
        det_pop = YouTubeScreenDetector(_StubOCR(text="Try YouTube Premium 1-month free trial Skip trial No thanks"))
        st_pop, m_pop = det_pop.detect_screen_state(_blank_img())
        self.assertEqual(st_pop, "popup")
        self.assertIn("youtube_premium", m_pop)

    def test_youtube_save_disabled_and_inline_subscribe(self):
        pre_obs = [
            ("@ProjectNows", 0.252, 0.847, 0.23, 0.016),
            ("Subscribe", 0.492, 0.845, 0.14, 0.015),
            ("Subscriptions", 0.697, 0.951, 0.14, 0.010),
        ]
        post_obs = [
            ("@ProjectNows", 0.252, 0.847, 0.23, 0.016),
            ("Subscribed", 0.492, 0.845, 0.16, 0.015),
            ("Subscriptions", 0.697, 0.951, 0.14, 0.010),
        ]
        call_idx = {"n": 0}

        class _DynamicOCR:
            def extract_text(self, image):
                return "Subscribe" if call_idx["n"] < 2 else "Subscribed"

            def extract_header_text(self, image):
                return ""

            def extract_observations(self, image):
                call_idx["n"] += 1
                return pre_obs if call_idx["n"] <= 2 else post_obs

        runner, wda, _dm = _make_runner_with_mocks(_DynamicOCR())
        runner.stats.session_follow_target = 2

        self.assertFalse(runner._perform_save_action())

        ok = runner._perform_profile_follow_sequence(["coding"], return_to_fyp=True)
        self.assertTrue(ok)
        self.assertEqual(runner.stats.follows_count, 1)
        self.assertTrue(wda.tap.called)
        tx, ty = wda.tap.call_args[0][0], wda.tap.call_args[0][1]
        self.assertLess(abs(tx - 0.492 * 414), 10)
        self.assertLess(abs(ty - 0.845 * 896), 10)

    def test_youtube_recover_step_action_handles_long_video_and_home(self):
        runner, wda, _dm = _make_runner_with_mocks(_StubOCR())
        driver = get_driver("youtube")
        msg_long = driver.recover_step_action(runner, "long_video", ["yt_long_video"], _blank_img(), step=1)
        self.assertIsNotNone(msg_long)
        self.assertTrue(wda.swipe.called)

        msg_wrong = driver.recover_step_action(runner, "feed_wrong_tab", ["yt_home_header"], _blank_img(), step=1)
        self.assertIsNotNone(msg_wrong)
        self.assertTrue(wda.tap.called)

    def test_youtube_account_switcher_you_tab_and_accounts_sheet(self):
        you_obs = [
            ("Accounts v", 0.159, 0.074, 0.17, 0.012),
            ("@edmosio Premium member", 0.451, 0.175, 0.41, 0.013),
            ("Home", 0.104, 0.951, 0.06, 0.009),
            ("Shorts", 0.300, 0.951, 0.07, 0.009),
            ("You", 0.893, 0.951, 0.04, 0.010),
        ]
        sheet_obs = [
            ("X Accounts", 0.176, 0.075, 0.29, 0.023),
            ("@edmos3d", 0.263, 0.243, 0.16, 0.015),
            ("@edmosio", 0.256, 0.319, 0.15, 0.013),
        ]

        dm = MagicMock()
        dm.client.get_window_size.return_value = (414, 896)
        dm.get_screen.return_value = _blank_img()
        gesture = MagicMock()
        gesture.screen_width = 414
        gesture.screen_height = 896

        switcher = AccountSwitcher(
            device_manager=dm,
            gesture=gesture,
            ocr=_StubOCR(observations=you_obs),
            platform="youtube",
        )
        self.assertEqual(switcher.detect_current_handle_from_observations(you_obs), "edmosio")
        self.assertEqual(switcher.find_profile_tab(you_obs), (0.893, 0.951))
        self.assertEqual(switcher._find_profile_dropdown_coords(you_obs), (0.159, 0.074))
        self.assertEqual(switcher.find_account_in_sheet(sheet_obs, "@edmos3d"), (0.263, 0.243))

    def test_youtube_visual_verifier_builds_and_classifies(self):
        verifier = build_youtube_visual_verifier()
        res = verifier.classify(_blank_img())
        self.assertIsNotNone(res)
        self.assertIsInstance(res.state, str)
        self.assertGreaterEqual(res.latency_ms, 0.0)


if __name__ == "__main__":
    unittest.main()
