import unittest
from unittest.mock import MagicMock, patch, call
from PIL import Image

from src.bridge.device_manager import DeviceManager
from src.bridge.wda_client import WDAClient
from src.engine.niche_trainer import (
    NicheTrainer,
    _is_search_bar_polluted,
    _matches_query_in_text,
)
from src.engine.session_runner import SessionRunner, SessionState
from src.vision.detector import ScreenDetector
from src.vision.ocr import VisionOCR


class TestSearchSeedingOCR(unittest.TestCase):
    """
    Unit tests for the closed-loop OCR-verified Search Seeding state machine.
    """

    def setUp(self):
        self.trainer = NicheTrainer(
            target_keywords=["escooter", "technology"],
            seed_terms=["ausomgallop"],
        )
        self.mock_client = MagicMock()
        self.mock_gesture = MagicMock()
        self.mock_gesture.screen_width = 393
        self.mock_gesture.screen_height = 852

        self.mock_dm = MagicMock()
        self.mock_detector = MagicMock(spec=ScreenDetector)
        self.mock_detector.ocr = MagicMock()
        self.dummy_img = Image.new("RGB", (393, 852), color=(255, 255, 255))
        self.mock_dm.get_screen.return_value = self.dummy_img

    def test_search_seeding_aborts_if_device_on_homescreen_and_app_cannot_open(self):
        """
        If device is on the iOS home screen and app recovery fails,
        search seeding must abort immediately without executing search keystrokes.
        """
        self.mock_detector.is_homescreen_open.return_value = (True, ["springboard_icons"])
        self.mock_detector.is_tiktok_open.return_value = (False, [])

        mock_recover = MagicMock(return_value=(False, "homescreen"))

        progress_msgs = []
        success = self.trainer.perform_search_seeding(
            client=self.mock_client,
            gesture=self.mock_gesture,
            term="ausomgallop",
            device_manager=self.mock_dm,
            detector=self.mock_detector,
            recover_to_feed_fn=mock_recover,
            on_progress=lambda m: progress_msgs.append(m),
        )

        self.assertFalse(success)
        mock_recover.assert_called_once()
        # Verify no keys were sent
        self.mock_client.send_keys.assert_not_called()
        self.assertTrue(any("homescreen" in m.lower() for m in progress_msgs))

    def test_search_seeding_full_success_flow(self):
        """
        Happy path: App is on FYP, search opens, query confirmed, results loaded,
        video opened & verified playing, seed watched & liked, returned to FYP.
        """
        # Step 0: Initially on FYP feed
        self.mock_detector.is_homescreen_open.return_value = (False, [])
        self.mock_detector.is_tiktok_open.return_value = (True, ["for you"])
        self.mock_detector.detect_screen_state.return_value = ("feed", ["fyp"])
        self.mock_detector.is_feed_navigation_visible.return_value = True

        # Step 1: Open search
        self.mock_detector.find_button_coordinate.side_effect = [
            (0.92, 0.08),  # search icon on FYP
            (0.50, 0.08),  # search input field
            (0.91, 0.08),  # search submit button
            (0.06, 0.08),  # cancel button during back nav
        ]
        self.mock_detector.is_search_page_open.side_effect = [
            (True, ["recent_searches"]),  # Step 1 verify
            (True, ["recent_searches"]),  # Step 6 verify
        ]

        # Step 2: Query verification in OCR text
        self.mock_detector.ocr = MagicMock()
        self.mock_detector.ocr.extract_text.return_value = "ausomgallop search query entered"

        # Step 3: Search results verification
        self.mock_detector.is_search_results_open.side_effect = [
            (True, ["top", "videos"]),     # Step 3 verify
            (False, []),                   # Step 4 video open
            (False, []),                   # Step 6 back nav
        ]

        # Step 4: Video player verification
        self.mock_detector.is_search_video_open.side_effect = [
            (True, ["search_video_active"]),  # Step 4 verify
            (True, ["search_video_active"]),  # Step 6 nav step 1
            (False, []),                      # Step 6 nav step 2
        ]
        self.mock_detector.did_video_change.return_value = (12.5, True)

        # Step 5: Popup detection during dwell
        self.mock_detector.detect_popup.return_value = None

        progress_msgs = []
        success = self.trainer.perform_search_seeding(
            client=self.mock_client,
            gesture=self.mock_gesture,
            term="ausomgallop",
            videos_to_watch=1,
            dwell_min_sec=0.1,
            dwell_max_sec=0.2,
            device_manager=self.mock_dm,
            detector=self.mock_detector,
            on_progress=lambda m: progress_msgs.append(m),
        )

        self.assertTrue(success)
        # Keystrokes were sent
        self.mock_client.send_keys.assert_called_with("ausomgallop")
        # Like was called
        self.mock_gesture.double_tap_like.assert_called_once()
        # Verified OCR messages logged
        self.assertTrue(any("confirmed in search bar via ocr" in m.lower() for m in progress_msgs))
        self.assertTrue(any("search results page verified" in m.lower() for m in progress_msgs))
        self.assertTrue(any("confirmed open & playing" in m.lower() for m in progress_msgs))

    def test_search_seeding_retries_and_recovers_if_search_page_fails_to_open(self):
        """
        If tapping search icon fails to open search page after 3 retries,
        it must invoke recover_to_feed_fn and safely abort.
        """
        self.mock_detector.is_homescreen_open.return_value = (False, [])
        self.mock_detector.is_tiktok_open.return_value = (True, ["for you"])
        self.mock_detector.detect_screen_state.return_value = ("feed", ["fyp"])
        self.mock_detector.is_feed_navigation_visible.return_value = True

        # Search icon coordinate found, but cancel coordinate is not found
        def mock_find_btn(img, pat, **kwargs):
            if "search" in pat:
                return (0.92, 0.08)
            return None

        self.mock_detector.find_button_coordinate.side_effect = mock_find_btn
        self.mock_detector.is_search_page_open.return_value = (False, [])
        self.mock_detector.detect_screen_state.return_value = ("feed", ["fyp"])

        mock_recover = MagicMock(return_value=(True, "feed"))

        progress_msgs = []
        success = self.trainer.perform_search_seeding(
            client=self.mock_client,
            gesture=self.mock_gesture,
            term="ausomgallop",
            device_manager=self.mock_dm,
            detector=self.mock_detector,
            recover_to_feed_fn=mock_recover,
            on_progress=lambda m: progress_msgs.append(m),
        )

        self.assertFalse(success)
        mock_recover.assert_called_once()
        self.mock_client.send_keys.assert_not_called()
        self.assertTrue(any("failed to open search screen after 3 attempts" in m.lower() for m in progress_msgs))

    def test_search_seeding_retries_and_clears_if_query_not_detected_in_bar(self):
        """
        If typed query is not detected by OCR in the search bar, it clears input
        and retries up to 3 times before recovering to feed.
        """
        self.mock_detector.is_homescreen_open.return_value = (False, [])
        self.mock_detector.is_tiktok_open.return_value = (True, ["for you"])
        self.mock_detector.detect_screen_state.return_value = ("feed", ["fyp"])
        self.mock_detector.is_feed_navigation_visible.return_value = True

        self.mock_detector.find_button_coordinate.return_value = (0.92, 0.08)
        self.mock_detector.is_search_page_open.return_value = (True, ["recent_searches"])

        # Query text is never detected in OCR
        self.mock_detector.ocr = MagicMock()
        self.mock_detector.ocr.extract_text.return_value = "completely different text"

        mock_recover = MagicMock(return_value=(True, "feed"))

        progress_msgs = []
        success = self.trainer.perform_search_seeding(
            client=self.mock_client,
            gesture=self.mock_gesture,
            term="ausomgallop",
            device_manager=self.mock_dm,
            detector=self.mock_detector,
            recover_to_feed_fn=mock_recover,
            on_progress=lambda m: progress_msgs.append(m),
        )

        self.assertFalse(success)
        mock_recover.assert_called_once()
        # Backspaces were sent to clear input
        has_backspaces = any(
            any("\x08" in str(arg) or "\b" in str(arg) for arg in c.args)
            for c in self.mock_client.send_keys.call_args_list
        )
        self.assertTrue(has_backspaces)
        self.assertTrue(any("failed after 3 attempts" in m.lower() for m in progress_msgs))

    def test_session_runner_trigger_search_seeding_calls_ensure_app_open(self):
        """
        SessionRunner.trigger_search_seeding must call ensure_app_open()
        and pass device_manager and detector into perform_search_seeding.
        """
        config = {
            "device": {"bundle_id": "com.zhiliaoapp.musically", "screen_width": 393, "screen_height": 852},
            "niche": {"seed_terms": ["ausomgallop"], "seed_videos_min": 1, "seed_videos_max": 1},
        }
        runner = SessionRunner(config=config)
        runner.wda = MagicMock()
        runner.device_manager = MagicMock()
        runner.detector = MagicMock()
        runner.trainer = MagicMock()

        runner.ensure_app_open = MagicMock(return_value=True)
        runner.recover_to_feed = MagicMock(return_value=(True, "feed"))

        runner.detector.detect_screen_state.return_value = ("feed", ["fyp"])
        runner.detector.is_feed_navigation_visible.return_value = True

        runner.trigger_search_seeding(term="ausomgallop", videos_to_watch=1)

        runner.ensure_app_open.assert_called_once()
        runner.trainer.perform_search_seeding.assert_called_once()
        kwargs = runner.trainer.perform_search_seeding.call_args.kwargs
        self.assertEqual(kwargs["term"], "ausomgallop")
        self.assertEqual(kwargs["device_manager"], runner.device_manager)
        self.assertEqual(kwargs["detector"], runner.detector)
        self.assertEqual(kwargs["recover_to_feed_fn"], runner.recover_to_feed)

    def test_cyrillic_query_matching_and_autocorrect_tolerance(self):
        self.assertTrue(_matches_query_in_text("как содать ии видео", "как содать ии видео"))
        self.assertTrue(_matches_query_in_text("как содать", "как создать"))
        self.assertFalse(_matches_query_in_text("как содать ии видео", "Search Trending For You"))

    def test_cyrillic_evaluate_relevance(self):
        trainer = NicheTrainer(
            target_keywords=["ии видео", "нейросеть"],
            seed_terms=["как содать ии видео"],
        )
        score, matched = trainer.evaluate_relevance("Учимся делать #ИИВидео в нейросети!")
        self.assertGreater(score, 0.0)
        self.assertIn("ии видео", matched)

    def test_vision_ocr_reads_cyrillic_by_default(self):
        from PIL import ImageDraw, ImageFont
        ocr = VisionOCR()
        if not ocr._has_vision:
            self.skipTest("Apple Vision not available")
        img = Image.new("RGB", (400, 100), "white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 28)
        except Exception:
            font = ImageFont.load_default()
        draw.text((20, 30), "как содать ии видео", fill="black", font=font)
        extracted = ocr.extract_text(img).lower()
        self.assertTrue(_matches_query_in_text("как содать ии видео", extracted), f"Got OCR: {extracted!r}")

    def test_device_manager_get_screen_force_fresh_bypasses_cache(self):
        dm = DeviceManager(wda_url="http://127.0.0.1:8100")
        cached_img = Image.new("RGB", (50, 50), "black")
        fresh_img = Image.new("RGB", (50, 50), "white")
        dm._last_screenshot = cached_img
        import time
        dm._last_screenshot_ts = time.time()
        dm.client = MagicMock()
        dm.client.screenshot.return_value = fresh_img

        self.assertIs(dm.get_screen(), cached_img)
        self.assertIs(dm.get_screen(force_fresh=True), fresh_img)

    def test_vision_ocr_caches_observations_across_calls_on_same_image(self):
        from PIL import ImageDraw, ImageFont
        ocr = VisionOCR()
        if not ocr._has_vision:
            self.skipTest("Apple Vision not available")
        img = Image.new("RGB", (800, 1600), "white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 36)
        except Exception:
            font = ImageFont.load_default()
        draw.text((100, 50), "For You Following", fill="black", font=font)

        with patch.object(ocr, "_prepare_cgimage", wraps=ocr._prepare_cgimage) as prep_spy:
            obs = ocr.extract_observations(img)
            txt = ocr.extract_text(img)
            hdr = ocr.extract_header_text(img)
            self.assertEqual(prep_spy.call_count, 1)
            self.assertGreater(len(obs), 0)
            self.assertIn("for you", txt.lower())
            self.assertIn("for you", hdr.lower())

    def test_wda_client_sets_screenshot_quality_and_fast_is_alive(self):
        client = WDAClient("http://127.0.0.1:8100")
        client.session_id = "sess_123"
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        client.http = MagicMock()
        client.http.post.return_value = mock_resp

        client._apply_session_settings()
        client.http.post.assert_called_once()
        sent_settings = client.http.post.call_args.kwargs["json"]["settings"]
        self.assertEqual(sent_settings["screenshotQuality"], 2)
        self.assertTrue(client._settings_applied)

        with patch("src.bridge.wda_client.requests.get", side_effect=OSError("refused")) as req_get:
            self.assertFalse(client.is_alive())
            req_get.assert_called_once()

    def test_step4_motion_fallback_with_real_screen_detector(self):
        from PIL import ImageDraw
        real_ocr = MagicMock()
        real_ocr.extract_observations.return_value = []
        real_ocr.extract_header_text.return_value = "ausomgallop"

        # Non-uniform frames so is_transition_frame is False and compute_visual_difference > 0.05
        frame_a = Image.new("RGB", (393, 852), (30, 40, 50))
        ImageDraw.Draw(frame_a).rectangle([50, 200, 300, 600], fill=(10, 20, 30))
        frame_b = Image.new("RGB", (393, 852), (210, 220, 230))
        ImageDraw.Draw(frame_b).rectangle([50, 200, 300, 600], fill=(240, 250, 255))

        step_texts = [
            "for you following home profile",  # Step 0
            "you may like",                    # Step 1 poll
            "ausomgallop",                     # Step 2 header+text
            "top videos users",                # Step 3 poll
            "neutral screen text",             # Step 4 post_screen (not search_video_open -> uses motion fallback)
            "for you following home profile",  # Step 6 nav
        ]
        idx = {"step": 0}

        def fake_get_screen(*_args, **_kwargs):
            # Sequence of calls across steps: Step0, Step1, Step2, Step3, Step4_post, Step4_motion, Step5_dwell, Step6
            seq = [frame_a, frame_a, frame_a, frame_a, frame_a, frame_b, frame_a, frame_a]
            cur = min(idx["step"], len(seq) - 1)
            img = seq[cur]
            idx["step"] += 1
            return img

        def fake_extract_text(_img, **_kwargs):
            # Map dm call count to stage text
            s = idx["step"]
            if s <= 1:
                return step_texts[0]
            if s == 2:
                return step_texts[1]
            if s == 3:
                return step_texts[2]
            if s == 4:
                return step_texts[3]
            if s <= 6:
                return step_texts[4]
            return step_texts[5]

        real_ocr.extract_text.side_effect = fake_extract_text
        real_detector = ScreenDetector(real_ocr)
        dm = MagicMock()
        dm.get_screen.side_effect = fake_get_screen

        with patch("time.sleep", return_value=None):
            ok = self.trainer.perform_search_seeding(
                client=self.mock_client,
                gesture=self.mock_gesture,
                term="ausomgallop",
                videos_to_watch=1,
                dwell_min_sec=0.0,
                dwell_max_sec=0.0,
                device_manager=dm,
                detector=real_detector,
            )
        self.assertTrue(ok)

    def test_vision_ocr_uses_cpu_only_and_is_thread_safe(self):
        import threading
        from PIL import ImageDraw, ImageFont

        ocr = VisionOCR()
        if not ocr._has_vision:
            self.skipTest("Apple Vision not available")

        req = ocr._build_request()
        if hasattr(req, "usesCPUOnly"):
            self.assertTrue(bool(req.usesCPUOnly()))

        img = Image.new("RGB", (600, 300), "white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 32)
        except Exception:
            font = ImageFont.load_default()
        draw.text((40, 80), "For You Following Reels", fill="black", font=font)

        results = []
        errors = []

        def _worker():
            try:
                obs = ocr.extract_observations(img.copy())
                results.append(" ".join(t for t, *_ in obs).lower())
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, daemon=True) for _ in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=8.0)
            self.assertFalse(th.is_alive(), "VisionOCR worker thread hung")

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 4)
        for text in results:
            self.assertIn("reels", text)

    def test_step4_rejects_motion_fallback_when_still_on_tiktok_search_results_list(self):
        """Auto-playing tiles in TikTok 2-col search results must NOT trigger Step 4 motion fallback."""
        detector = MagicMock()
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_tiktok_open.return_value = (True, ["for you"])
        detector.detect_screen_state.return_value = ("feed", ["for you"])
        detector.is_feed_navigation_visible.return_value = True
        detector.is_search_page_open.return_value = (True, ["you may like"])
        detector.ocr.extract_header_text.return_value = "figma ai"
        detector.ocr.extract_text.return_value = "figma ai"
        detector.is_search_results_open.side_effect = [
            (True, [r"\btop\b", r"\bvideos\b"]),   # Step 3 confirmed
            (True, [r"\btop\b", r"\bvideos\b"]),   # Step 4 attempt 1 post_screen still on results list!
            (False, []),                            # Step 4 attempt 2 opened video
        ]
        detector.is_profile_page_open.return_value = (False, [])
        detector.is_search_video_open.side_effect = [
            (False, []),                            # Attempt 1 did not open video
            (True, ["search_video_active"]),        # Attempt 2 opened video
        ]
        detector.compute_visual_difference.return_value = (0.25, True)
        detector.detect_screen_state_fast.return_value = None
        detector._visual_mode = "ocr_only"
        detector.detect_popup.return_value = None

        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img

        with patch("time.sleep", return_value=None):
            ok = self.trainer.perform_search_seeding(
                client=self.mock_client,
                gesture=self.mock_gesture,
                term="figma ai",
                videos_to_watch=1,
                dwell_min_sec=0.0,
                dwell_max_sec=0.0,
                device_manager=dm,
                detector=detector,
            )

        self.assertTrue(ok)
        # Motion diff must NOT have been called on attempt 1 while still on search results list
        detector.compute_visual_difference.assert_not_called()
        self.assertEqual(detector.is_search_video_open.call_count, 2)

    def test_step5_detects_drop_back_to_tiktok_search_grid_and_reopens_video(self):
        """If TikTok drops back to 2-col search grid mid-stream, Step 5 detects via visual+OCR and taps a tile."""
        detector = MagicMock()
        detector._visual_mode = "shadow"
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_tiktok_open.return_value = (True, ["for you"])
        detector.is_feed_navigation_visible.return_value = True
        detector.is_search_page_open.return_value = (True, ["you may like"])
        detector.ocr.extract_header_text.return_value = "figma ai"
        detector.ocr.extract_text.return_value = "figma ai"
        detector.is_search_results_open.return_value = (True, [r"\btop\b", r"\bvideos\b"])
        detector.is_profile_page_open.return_value = (False, [])
        detector.is_search_video_open.side_effect = [
            (True, ["search_video_active"]),   # Step 4 initial open
            (True, ["search_video_active"]),   # Step 5 re-open after drop-back
        ]
        detector.detect_screen_state.side_effect = [
            ("feed", ["for you"]),             # Step 0 pre-seeding check
            ("search", ["search_results"]),    # Step 5 OCR confirmation after fast visual spotted 'search'
            ("feed", ["for you"]),             # Step 6 return to feed
        ]

        fast_search = MagicMock()
        fast_search.state = "search"
        fast_video = MagicMock()
        fast_video.state = "search_video"
        detector.detect_screen_state_fast.side_effect = [fast_video, fast_search]

        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        handler = MagicMock(return_value={})

        with patch("time.sleep", return_value=None):
            ok = self.trainer.perform_search_seeding(
                client=self.mock_client,
                gesture=self.mock_gesture,
                term="figma ai",
                videos_to_watch=2,
                dwell_min_sec=0.0,
                dwell_max_sec=0.0,
                device_manager=dm,
                detector=detector,
                video_handler=handler,
            )

        self.assertTrue(ok)
        self.assertEqual(handler.call_count, 2)
        self.assertEqual(detector.is_search_video_open.call_count, 2)

    def test_is_search_bar_polluted_detects_prefilled_foreign_prefix(self):
        """Pre-filled TikTok suggestion prepended before seed term must be flagged as polluted."""
        self.assertTrue(_is_search_bar_polluted("внж европы 2026", "Antropic Rekord-IPO внж европы 2026"))
        self.assertTrue(_is_search_bar_polluted("внж европы 2026", "Antropic Rekord-IPOвнж европы 2026"))
        self.assertTrue(_is_search_bar_polluted("AI tools", "Anthropic AI tools"))

        # Clean queries, minor OCR typos, and single-char chrome icons must pass
        self.assertFalse(_is_search_bar_polluted("внж европы 2026", "внж европы 2026"))
        self.assertFalse(_is_search_bar_polluted("внж европы 2026", "Q внж европы 2026 x"))
        self.assertFalse(_is_search_bar_polluted("AI workflow automation", "AI workflow automatlon"))

    def test_step2_rejects_polluted_search_bar_clears_and_retries(self):
        """
        If TikTok's search bar contains pre-filled foreign text concatenated with the seed term
        (e.g. 'Antropic Rekord-IPO внж европы 2026'), Step 2 must reject it, clear aggressively,
        and only proceed to submit once the search bar cleanly contains the intended seed term.
        """
        detector = MagicMock()
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_tiktok_open.return_value = (True, ["for you"])
        detector.is_feed_navigation_visible.return_value = True
        detector.detect_screen_state.side_effect = [
            ("feed", ["for you"]),  # Step 0
            ("feed", ["for you"]),  # Step 6
        ]
        detector.find_button_coordinate.side_effect = [
            (0.92, 0.08),  # Step 1 search icon
            None,          # Step 2 attempt 1 input box fallback
            None,          # Step 2 attempt 2 input box fallback
            (0.90, 0.08),  # Step 3 submit button
        ]
        detector.is_search_page_open.return_value = (True, ["recent_searches"])
        detector.is_search_results_open.side_effect = [
            (True, ["top", "videos"]),  # Step 3
            (False, []),                # Step 4
        ]
        detector.is_search_video_open.return_value = (True, ["search_video_active"])
        detector.is_profile_page_open.return_value = (False, [])
        detector.detect_popup.return_value = None
        detector.did_video_change.return_value = (10.0, True)

        # Observations sequence:
        # 1. Pre-type check on attempt 1: pre-filled trending text
        # 2. Post-type check on attempt 1: polluted combined query
        # 3. Pre-type check on attempt 2: cleared
        # 4. Post-type check on attempt 2: clean seed term only
        detector.ocr.extract_observations.side_effect = [
            [("Antropic Rekord-IPO", 0.42, 0.078, 0.40, 0.03), ("Suchen", 0.89, 0.078, 0.12, 0.03)],
            [("Antropic Rekord-IPO внж европы 2026", 0.44, 0.078, 0.55, 0.03), ("Suchen", 0.89, 0.078, 0.12, 0.03)],
            [("Suchen", 0.89, 0.078, 0.12, 0.03)],
            [("внж европы 2026", 0.38, 0.078, 0.35, 0.03), ("Suchen", 0.89, 0.078, 0.12, 0.03)],
        ]

        self.mock_client.clear_active_input.return_value = True
        progress_msgs = []
        with patch("time.sleep", return_value=None):
            ok = self.trainer.perform_search_seeding(
                client=self.mock_client,
                gesture=self.mock_gesture,
                term="внж европы 2026",
                videos_to_watch=1,
                dwell_min_sec=0.0,
                dwell_max_sec=0.0,
                device_manager=self.mock_dm,
                detector=detector,
                on_progress=lambda m: progress_msgs.append(m),
            )

        self.assertTrue(ok)
        self.assertTrue(any("polluted" in m.lower() for m in progress_msgs))
        # Must have cleared before typing and aggressively cleared after pollution
        self.assertGreaterEqual(self.mock_client.clear_active_input.call_count, 2)
        sent_queries = [c.args[0] for c in self.mock_client.send_keys.call_args_list]
        self.assertEqual(sent_queries.count("внж европы 2026"), 2)
        self.assertTrue(any("\b" in s for s in sent_queries))

    def test_step2_ignores_out_of_bounds_search_submit_button_when_focusing_input(self):
        """
        If find_button_coordinate returns a coordinate near the right-hand Search submit button
        (x > 0.68), Step 2 must ignore it and tap inside the search pill (0.40 * w) instead.
        """
        detector = MagicMock()
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_tiktok_open.return_value = (True, ["for you"])
        detector.is_feed_navigation_visible.return_value = True
        detector.detect_screen_state.return_value = ("feed", ["for you"])
        detector.find_button_coordinate.side_effect = [
            (0.92, 0.08),  # Step 1 search icon
            (0.85, 0.08),  # Step 2 bogus right-hand submit button coord -> must be ignored!
            (0.90, 0.08),  # Step 3 submit button
        ]
        detector.is_search_page_open.return_value = (True, ["recent_searches"])
        detector.is_search_results_open.side_effect = [(True, ["top", "videos"]), (False, [])]
        detector.is_search_video_open.return_value = (True, ["search_video_active"])
        detector.is_profile_page_open.return_value = (False, [])
        detector.detect_popup.return_value = None
        detector.did_video_change.return_value = (10.0, True)
        detector.ocr.extract_observations.side_effect = [
            [],
            [("внж европы 2026", 0.38, 0.078, 0.35, 0.03)],
        ]
        self.mock_client.clear_active_input.return_value = True

        with patch("time.sleep", return_value=None):
            ok = self.trainer.perform_search_seeding(
                client=self.mock_client,
                gesture=self.mock_gesture,
                term="внж европы 2026",
                videos_to_watch=1,
                dwell_min_sec=0.0,
                dwell_max_sec=0.0,
                device_manager=self.mock_dm,
                detector=detector,
            )

        self.assertTrue(ok)
        # First tap is Step 1 search icon (0.92 * 393), second tap MUST be fallback 0.40 * 393 (not 0.85 * 393)
        tap_xs = [c.args[0] for c in self.mock_client.tap.call_args_list]
        self.assertAlmostEqual(tap_xs[1], 393 * 0.40, places=1)

    def test_wda_client_clear_active_input(self):
        """WDAClient.clear_active_input calls GET /element/active then POST /element/{id}/clear."""
        client = WDAClient(base_url="http://localhost:8100")
        client.session_id = "sess-1"
        client.http = MagicMock()

        active_resp = MagicMock(status_code=200, text='{"value": {"ELEMENT": "elem-123"}}')
        active_resp.json.return_value = {"value": {"ELEMENT": "elem-123"}}
        clear_resp = MagicMock(status_code=200, text='{"value": null}')
        client.http.get.return_value = active_resp
        client.http.post.return_value = clear_resp

        self.assertTrue(client.clear_active_input())
        get_urls = [c.args[0] for c in client.http.get.call_args_list]
        self.assertTrue(any("/session/sess-1/element/active" in u for u in get_urls))
        client.http.post.assert_called_once()
        self.assertIn("/session/sess-1/element/elem-123/clear", client.http.post.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
