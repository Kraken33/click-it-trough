import os
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from src.engine.session_runner import SessionRunner
from src.platforms.instagram.detector import InstagramScreenDetector
from src.platforms.instagram.visual_signatures import (
    DEFAULT_IG_TEMPLATES_DIR,
    build_instagram_visual_verifier,
)
from src.safety.failure_reporter import FailureReporter
from src.storage.session_db import SessionDatabase
from src.vision.visual_verifier import (
    ActionVerifier,
    ColorRatioProbe,
    FrameView,
    LayoutProbe,
    TemplateProbe,
)
from src.web.app import create_app


class _FakeOCR:
    def __init__(self, text: str = "", header_text: str = "", observations=None):
        self.text = text
        self.header_text = header_text
        self.observations = list(observations or [])
        self.calls = 0

    def extract_text(self, image, crop_box=None):
        self.calls += 1
        return self.text

    def extract_header_text(self, image):
        return self.header_text

    def extract_observations(self, image):
        self.calls += 1
        return list(self.observations)


class TestVisualVerifierProbes(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_color_ratio_probe_and_coords(self):
        img = Image.new("RGB", (393, 852), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([24, 280, 175, 325], fill=(0, 149, 246))
        probe = ColorRatioProbe(
            name="blue_follow",
            region=(0.04, 0.28, 0.58, 0.43),
            rgb_min=(0, 70, 190),
            rgb_max=(115, 190, 255),
            min_ratio=0.08,
        )
        res = probe.evaluate(FrameView(img))
        self.assertTrue(res.passed)
        self.assertEqual(res.score, 1.0)
        self.assertIsNotNone(res.best_coord)
        self.assertAlmostEqual(res.best_coord[0], 0.25, delta=0.08)

    def test_template_probe_handles_vertical_shift_and_missing_template(self):
        # Build a clean heart-like diamond template
        base = Image.new("RGB", (393, 852), (20, 20, 20))
        d = ImageDraw.Draw(base)
        d.polygon([(360, 412), (370, 424), (360, 436), (350, 424)], outline=(245, 245, 245), width=3)
        tmpl_crop = base.convert("L").crop((345, 408, 375, 440)).resize((28, 28), Image.Resampling.BILINEAR)
        tmpl_path = os.path.join(self.temp_dir, "heart.png")
        tmpl_crop.save(tmpl_path)

        # Shift shape down by ~5% of height (42 px) and lighten background slightly
        shifted = Image.new("RGB", (393, 852), (48, 48, 48))
        d2 = ImageDraw.Draw(shifted)
        d2.polygon([(360, 454), (370, 466), (360, 478), (350, 466)], outline=(240, 240, 240), width=3)

        probe = TemplateProbe(
            name="heart",
            template_path=tmpl_path,
            search_region=(0.86, 0.45, 0.98, 0.60),
            expected_norm_size=(30 / 393.0, 32 / 852.0),
            min_score=0.50,
        )
        res = probe.evaluate(FrameView(shifted))
        self.assertTrue(res.passed, f"Expected template match despite shift, got {res.details}")
        self.assertIsNotNone(res.best_coord)
        self.assertAlmostEqual(res.best_coord[1], 466 / 852.0, delta=0.025)

        missing_probe = TemplateProbe(
            name="missing",
            template_path=os.path.join(self.temp_dir, "does_not_exist.png"),
            search_region=(0.0, 0.0, 0.2, 0.2),
        )
        mres = missing_probe.evaluate(FrameView(shifted))
        self.assertFalse(mres.passed)
        self.assertEqual(mres.weight, 0.0)

    def test_layout_probes_bottom_nav_comment_pill_grid_and_sheet(self):
        # 1. bottom_nav_5 with 4th icon (index 3) highlighted
        nav_img = Image.new("RGB", (393, 852), (12, 12, 12))
        nd = ImageDraw.Draw(nav_img)
        for idx, cx in enumerate([0.10, 0.30, 0.50, 0.70, 0.90]):
            x0, y0, x1, y1 = int(cx * 393) - 10, 788, int(cx * 393) + 10, 808
            if idx == 3:
                nd.rectangle([x0, y0, x1, y1], fill=(245, 245, 245))
            else:
                nd.rectangle([x0, y0, x1, y1], outline=(230, 230, 230), width=2)
        nav_probe = LayoutProbe("nav3", "bottom_nav_5", (0.0, 0.905, 1.0, 0.968), params={"expected_active_tab": 3})
        nres = nav_probe.evaluate(FrameView(nav_img))
        self.assertTrue(nres.passed, nres.details)
        self.assertEqual(nres.details["active_tab"], 3)

        # 2. grid_3col seams at x=1/3 and x=2/3
        grid_img = Image.new("RGB", (393, 852), (10, 10, 10))
        gd = ImageDraw.Draw(grid_img)
        col_bounds = [(0, 129), (133, 260), (264, 392)]
        for row in range(3):
            y0, y1 = 190 + row * 160, 344 + row * 160
            for c_idx, (x0, x1) in enumerate(col_bounds):
                gd.rectangle([x0, y0, x1, y1], fill=(70 + c_idx * 40, 110 + row * 30, 180))
                gd.line([(x0 + 8, y0 + 10), (x1 - 8, y1 - 10)], fill=(235, 235, 235), width=4)
        grid_probe = LayoutProbe("grid", "grid_3col", (0.0, 0.20, 1.0, 0.84))
        gres = grid_probe.evaluate(FrameView(grid_img))
        self.assertTrue(gres.passed, gres.details)

        # 3. comment_pill_bar
        pill_img = Image.new("RGB", (393, 852), (10, 10, 10))
        pd = ImageDraw.Draw(pill_img)
        pd.rounded_rectangle([18, 782, 320, 818], radius=14, fill=(36, 36, 40))
        pd.rectangle([346, 788, 366, 812], outline=(240, 240, 240), width=2)
        pill_probe = LayoutProbe("pill", "comment_pill_bar", (0.04, 0.915, 0.96, 0.968))
        pres = pill_probe.evaluate(FrameView(pill_img))
        self.assertTrue(pres.passed, pres.details)

        # 4. upper_dimmed_sheet
        sheet_img = Image.new("RGB", (393, 852), (15, 15, 15))
        sd = ImageDraw.Draw(sheet_img)
        sd.rectangle([0, 420, 393, 852], fill=(38, 38, 42))
        sheet_probe = LayoutProbe("sheet", "upper_dimmed_sheet", (0.0, 0.06, 1.0, 0.88))
        sres = sheet_probe.evaluate(FrameView(sheet_img))
        self.assertTrue(sres.passed, sres.details)


class TestActionVerifier(unittest.TestCase):
    def test_verify_like_and_follow(self):
        before_like = Image.new("RGB", (393, 852), (25, 25, 25))
        after_like = Image.new("RGB", (393, 852), (25, 25, 25))
        ImageDraw.Draw(after_like).ellipse([350, 400, 376, 426], fill=(255, 48, 64))
        like_res = ActionVerifier.verify_like(before_like, after_like)
        self.assertTrue(like_res.passed, like_res.details)

        before_follow = Image.new("RGB", (393, 852), (255, 255, 255))
        ImageDraw.Draw(before_follow).rectangle([24, 280, 175, 325], fill=(0, 149, 246))
        after_follow = Image.new("RGB", (393, 852), (255, 255, 255))
        ImageDraw.Draw(after_follow).rectangle([24, 280, 175, 325], fill=(230, 230, 235))
        follow_res = ActionVerifier.verify_follow(before_follow, after_follow)
        self.assertTrue(follow_res.passed, follow_res.details)

    def test_verify_swipe_next_and_fullscreen_on_real_frames(self):
        explore_path = "logs/captchas/captcha_alert_20261127_121339.png"
        reels_path = "logs/captchas/captcha_alert_20261127_131730.png"
        if not (os.path.isfile(explore_path) and os.path.isfile(reels_path)):
            self.skipTest("Real screenshot fixtures not present")
        verifier = build_instagram_visual_verifier(DEFAULT_IG_TEMPLATES_DIR)
        with Image.open(explore_path) as im1, Image.open(reels_path) as im2:
            sw_ok = ActionVerifier.verify_swipe_next(im1, im2, verifier=verifier)
            self.assertTrue(sw_ok.passed, sw_ok.details)
            sw_same = ActionVerifier.verify_swipe_next(im1, im1, verifier=verifier)
            self.assertFalse(sw_same.passed)
            fs_ok = ActionVerifier.verify_fullscreen_video(im1, verifier=verifier)
            self.assertTrue(fs_ok.passed, fs_ok.details)


class TestInstagramGoldenScreenshots(unittest.TestCase):
    def test_real_instagram_screenshots_fast_visual_classification(self):
        verifier = build_instagram_visual_verifier(DEFAULT_IG_TEMPLATES_DIR)
        # Warm template cache once
        verifier.classify(Image.new("RGB", (393, 852), (20, 20, 20)))

        expected = [
            ("logs/unrecognized_screens/unrecognized_20261127_120505.png", "feed_wrong_tab", 0.70),
            ("logs/captchas/captcha_alert_20261127_121339.png", "search_video", 0.75),
            ("logs/captchas/captcha_alert_20261127_131730.png", "feed", 0.75),
        ]
        for path, exp_state, min_conf in expected:
            if not os.path.isfile(path):
                self.skipTest(f"Missing golden screenshot: {path}")
            with Image.open(path) as im:
                im.load()
                res = verifier.classify(im)
            self.assertEqual(res.state, exp_state, f"{path}: {res.to_dict()}")
            self.assertGreaterEqual(res.confidence, min_conf, f"{path}: {res.to_dict()}")
            self.assertLess(res.latency_ms, 25.0, f"{path}: latency={res.latency_ms}ms")


class TestShadowAndHybridIntegration(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_shadow_mode_preserves_ocr_and_logs_mismatch_snapshot(self):
        explore_path = "logs/captchas/captcha_alert_20261127_121339.png"
        if not os.path.isfile(explore_path):
            self.skipTest("Missing screenshot fixture")

        mismatch_dir = os.path.join(self.temp_dir, "shadow_logs")
        ocr = _FakeOCR(text="Instagram Your story", header_text="Instagram")
        det = InstagramScreenDetector(ocr)
        det.configure_visual_verification({
            "enabled": True,
            "mode": "shadow",
            "confidence_threshold": 0.75,
            "log_mismatches_dir": mismatch_dir,
            "max_mismatch_snapshots": 10,
        })

        with Image.open(explore_path) as im:
            im.load()
            state, _markers = det.detect_screen_state(im)

        # Shadow mode MUST preserve OCR decision even when visual disagrees
        self.assertEqual(state, "feed_wrong_tab")
        stats = det.get_visual_verification_stats()
        self.assertEqual(stats["mode"], "shadow")
        self.assertEqual(stats["total_checks"], 1)
        self.assertEqual(stats["disagreed"], 1)
        self.assertEqual(stats["agreed"], 0)
        self.assertTrue(os.path.isdir(mismatch_dir))
        files = os.listdir(mismatch_dir)
        self.assertTrue(any(f.endswith(".json") for f in files))
        self.assertTrue(any(f.endswith(".png") for f in files))

    def test_hybrid_mode_skips_ocr_on_high_confidence_and_escalates_on_modal(self):
        explore_path = "logs/captchas/captcha_alert_20261127_121339.png"
        if not os.path.isfile(explore_path):
            self.skipTest("Missing screenshot fixture")

        ocr = _FakeOCR(text="Instagram Your story", header_text="Instagram")
        det = InstagramScreenDetector(ocr)
        det.configure_visual_verification({
            "enabled": True,
            "mode": "hybrid",
            "confidence_threshold": 0.75,
            "log_mismatches_dir": "",
        })

        with Image.open(explore_path) as im:
            im.load()
            state, markers = det.detect_screen_state(im)

        self.assertEqual(state, "search_video")
        self.assertEqual(ocr.calls, 0)
        self.assertTrue(any(m.startswith("visual:") for m in markers))
        self.assertEqual(det.get_visual_verification_stats()["hybrid_fast_hits"], 1)

        # Synthetic centered white popup dialog over dark dimmed background -> escalates to OCR
        modal_img = Image.new("RGB", (393, 852), (18, 18, 18))
        ImageDraw.Draw(modal_img).rounded_rectangle([48, 280, 345, 580], radius=16, fill=(245, 245, 245))
        det.detect_screen_state(modal_img)
        self.assertGreater(ocr.calls, 0)

    def test_session_runner_scopes_visual_verification_to_instagram_only(self):
        dm = MagicMock()
        cfg_ig = {
            "device": {"platform": "instagram", "screen_width": 393, "screen_height": 852},
            "visual_verification": {
                "enabled": True,
                "platform_scope": ["instagram"],
                "mode": "shadow",
                "confidence_threshold": 0.75,
                "log_mismatches_dir": os.path.join(self.temp_dir, "ig_shadow"),
            },
        }
        runner_ig = SessionRunner(config=cfg_ig, device_manager=dm, db=False, platform="instagram")
        self.assertEqual(runner_ig.detector._visual_mode, "shadow")
        self.assertIsNotNone(runner_ig.detector.visual_verifier)

        runner_tt = SessionRunner(config=cfg_ig, device_manager=dm, db=False, platform="tiktok")
        self.assertEqual(getattr(runner_tt.detector, "_visual_mode", "ocr_only"), "ocr_only")

    def test_web_api_visual_stats_and_failure_reporter_roi_overlay(self):
        db = SessionDatabase(db_path=os.path.join(self.temp_dir, "web_vv.db"))
        cfg = {
            "device": {"wda_url": "http://localhost:8100", "bundle_id": "com.burbn.instagram", "platform": "instagram"},
            "safety": {"screenshot_dir": self.temp_dir},
            "scheduler": {"enabled": False},
            "visual_verification": {
                "enabled": True,
                "platform_scope": ["instagram"],
                "mode": "shadow",
                "confidence_threshold": 0.75,
                "log_mismatches_dir": "",
            },
        }
        db.upsert_device("default", "Test iPhone", bundle_id="com.burbn.instagram")
        acct = db.create_account("default", handle="ig_shadow", platform="instagram")
        db.set_device_active_account("default", acct["account_id"])

        app = create_app(config=cfg, device_manager=MagicMock(), db=db)
        client = TestClient(app)
        res = client.get("/api/visual-stats")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["enabled"])
        self.assertEqual(body["mode"], "shadow")
        self.assertEqual(body["platform"], "instagram")

        res_dev = client.get("/api/devices/default/visual-stats")
        self.assertEqual(res_dev.status_code, 200)
        self.assertEqual(res_dev.json()["mode"], "shadow")

        # FailureReporter attaches visual probe snapshot and draws annotated PNG
        det = InstagramScreenDetector(_FakeOCR())
        det.configure_visual_verification({"enabled": True, "mode": "shadow", "log_mismatches_dir": ""})
        reporter = FailureReporter(reports_dir=os.path.join(self.temp_dir, "failures"), enabled=True, db=db)
        test_img = Image.new("RGB", (393, 852), (30, 30, 30))
        rep = reporter.capture_failure(
            category="test_visual_failure",
            summary="Synthetic visual diagnostic check",
            screen_image=test_img,
            detector=det,
            platform="instagram",
        )
        self.assertIsNotNone(rep)
        self.assertIn("visual_verification", rep["context"])
        self.assertIn("visual_probes", rep["context"])
        self.assertTrue(os.path.isfile(rep["annotated_screenshot_path"]))

    def test_white_webview_probe_classifies_rendered_ad_page_with_escalation(self):
        verifier = build_instagram_visual_verifier()

        # Rendered white-background ad webpage (white header + white body text blocks, no bottom dark nav)
        ad_img = Image.new("RGB", (393, 852), (255, 255, 255))
        draw = ImageDraw.Draw(ad_img)
        draw.rectangle([0, 96, 393, 98], fill=(220, 220, 225))
        draw.rectangle([24, 150, 369, 320], fill=(24, 90, 210))
        draw.rectangle([24, 360, 320, 385], fill=(40, 40, 40))
        draw.rectangle([24, 410, 280, 430], fill=(120, 120, 120))
        draw.rounded_rectangle([32, 740, 361, 800], radius=12, fill=(0, 110, 255))

        res = verifier.classify(ad_img)
        self.assertEqual(res.state, "ad_page")
        self.assertTrue(res.escalate_to_ocr)
        self.assertGreaterEqual(res.confidence, 0.65)

        # Saved real Reels screenshots must still classify as search_video / feed
        for path, expected in [
            ("logs/captchas/captcha_alert_20261127_121339.png", "search_video"),
            ("logs/captchas/captcha_alert_20261127_131730.png", "feed"),
        ]:
            if os.path.isfile(path):
                with Image.open(path) as real_im:
                    real_im.load()
                    real_res = verifier.classify(real_im)
                self.assertEqual(real_res.state, expected)

    def test_tiktok_visual_verifier_classifies_search_grid_feed_search_video_and_ad_page(self):
        from src.platforms.tiktok.visual_signatures import build_tiktok_visual_verifier
        from src.vision.detector import ScreenDetector

        verifier = build_tiktok_visual_verifier()

        # 1. 2-column white TikTok Search Results list ('Ask | Top | Videos | ...') -> 'search'
        search_grid = Image.new("RGB", (393, 852), (255, 255, 255))
        d_s = ImageDraw.Draw(search_grid)
        # Left & right textured dark video cards separated by a crisp white center gutter around x=196
        for row_y in (170, 470):
            d_s.rectangle([8, row_y, 190, row_y + 230], fill=(35, 40, 55))
            d_s.rectangle([28, row_y + 40, 170, row_y + 160], fill=(160, 70, 210))
            d_s.rectangle([203, row_y, 385, row_y + 230], fill=(45, 50, 60))
            d_s.rectangle([225, row_y + 30, 365, row_y + 150], fill=(210, 175, 65))
        res_search = verifier.classify(search_grid)
        self.assertEqual(res_search.state, "search")
        self.assertGreaterEqual(res_search.confidence, 0.65)

        # 2. Full-screen TikTok FYP video (dark 5-tab bottom bar + right action sidebar) -> 'feed'
        fyp_img = Image.new("RGB", (393, 852), (25, 30, 42))
        d_f = ImageDraw.Draw(fyp_img)
        d_f.rectangle([0, 770, 393, 852], fill=(12, 12, 12))
        for cx in (39, 118, 196, 275, 354):
            d_f.rectangle([cx - 10, 785, cx + 10, 810], fill=(235, 235, 235))
        for sy in (410, 480, 550, 620, 690):
            d_f.ellipse([352, sy, 378, sy + 26], fill=(245, 245, 245))
        res_feed = verifier.classify(fyp_img)
        self.assertEqual(res_feed.state, "feed")

        # 3. Full-screen TikTok Search Video (dark bottom comment pill + right icon + right sidebar) -> 'search_video'
        sv_img = Image.new("RGB", (393, 852), (25, 30, 42))
        d_sv = ImageDraw.Draw(sv_img)
        d_sv.rectangle([0, 770, 393, 852], fill=(10, 10, 10))
        d_sv.rounded_rectangle([18, 784, 330, 822], radius=16, fill=(36, 36, 40))
        d_sv.rectangle([32, 796, 150, 810], fill=(170, 170, 175))
        d_sv.ellipse([345, 790, 371, 816], fill=(230, 230, 235))
        for sy in (410, 480, 550, 620, 690):
            d_sv.ellipse([352, sy, 378, sy + 26], fill=(245, 245, 245))
        res_sv = verifier.classify(sv_img)
        self.assertEqual(res_sv.state, "search_video")

        # 4. White ad webpage -> 'ad_page' with escalate_to_ocr=True
        ad_img = Image.new("RGB", (393, 852), (255, 255, 255))
        d_a = ImageDraw.Draw(ad_img)
        d_a.rectangle([24, 150, 369, 320], fill=(24, 90, 210))
        d_a.rectangle([24, 360, 320, 395], fill=(40, 40, 40))
        res_ad = verifier.classify(ad_img)
        self.assertEqual(res_ad.state, "ad_page")
        self.assertTrue(res_ad.escalate_to_ocr)

        # 5. ScreenDetector shadow mode records TikTok stats while preserving OCR state
        det = ScreenDetector(_FakeOCR(text="Ask Top Videos Users Sounds", header_text="Ask Top Videos"))
        det.configure_visual_verification({"enabled": True, "mode": "shadow", "log_mismatches_dir": ""})
        st, _ = det.detect_screen_state(search_grid)
        self.assertEqual(st, "search")
        stats = det.get_visual_verification_stats()
        self.assertEqual(stats["platform"], "tiktok")
        self.assertEqual(stats["mode"], "shadow")
        self.assertEqual(stats["total_checks"], 1)
        self.assertEqual(stats["agreed"], 1)


if __name__ == "__main__":
    unittest.main()
