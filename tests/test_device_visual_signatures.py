import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import numpy as np
from PIL import Image, ImageDraw

from src.vision.device_profiles import (
    load_calibrated_overrides,
    resolve_device_profile,
    save_calibrated_overrides,
)
from src.vision.signature_scanner import scan_frame_features
from src.platforms.tiktok.visual_signatures import build_tiktok_visual_verifier
from src.platforms.instagram.visual_signatures import build_instagram_visual_verifier


def _make_letterboxed_comments_sheet(width: int, height: int, light: bool = True) -> Image.Image:
    """Synthesizes a TikTok/Instagram comments sheet: black pillarboxes around centered video + uniform lower sheet."""
    img = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Centered bright video preview in top 32%
    draw.rectangle(
        [int(width * 0.26), int(height * 0.05), int(width * 0.74), int(height * 0.32)],
        fill=(140, 125, 110),
    )
    # Uniform lower sheet (light for TikTok, dark for Instagram)
    sheet_rgb = (242, 242, 242) if light else (32, 34, 38)
    draw.rectangle([0, int(height * 0.33), width, height], fill=sheet_rgb)
    # Add realistic comment text blocks (varying heights)
    ink = (40, 40, 40) if light else (210, 210, 210)
    for row in (40, 44, 52, 56, 60, 71, 75, 83):
        y = int(height * row / 100.0)
        draw.rectangle([int(width * 0.14), y, int(width * 0.78), y + 5], fill=ink)
        draw.rectangle([int(width * 0.90), y, int(width * 0.94), y + 8], fill=ink)
    return img


def _make_ios_keyboard_sheet(width: int, height: int, light: bool = True) -> Image.Image:
    """Synthesizes a comments sheet with an iOS virtual keyboard in the bottom ~34%."""
    img = _make_letterboxed_comments_sheet(width, height, light=light)
    draw = ImageDraw.Draw(img)
    kb_top = int(height * 0.64)
    backdrop = (209, 212, 217) if light else (44, 44, 46)
    key_fill = (255, 255, 255) if light else (99, 99, 102)
    glyph_fill = (20, 20, 20) if light else (245, 245, 245)
    draw.rectangle([0, kb_top, width, int(height * 0.96)], fill=backdrop)
    # 4 rows of keys with horizontal gutters and centered key glyphs
    row_h = int(height * 0.052)
    gutter = int(height * 0.018)
    for r in range(4):
        y0 = kb_top + int(height * 0.016) + r * (row_h + gutter)
        y1 = y0 + row_h
        for c in range(10):
            x0 = int(width * (0.02 + c * 0.096))
            x1 = x0 + int(width * 0.080)
            draw.rectangle([x0, y0, x1, y1], fill=key_fill)
            # Centered letter glyph inside key
            gx0, gy0 = x0 + int((x1 - x0) * 0.35), y0 + int((y1 - y0) * 0.30)
            gx1, gy1 = x0 + int((x1 - x0) * 0.65), y0 + int((y1 - y0) * 0.70)
            draw.rectangle([gx0, gy0, gx1, gy1], fill=glyph_fill)
    return img


class TestDeviceVisualSignatures(unittest.TestCase):
    def test_device_profile_resolution_splits_iphone16_and_xs_max(self):
        p16_logical = resolve_device_profile(screen_width=393, screen_height=852)
        p16_phys = resolve_device_profile(screen_width=1179, screen_height=2556)
        p16_model = resolve_device_profile(device_model="iPhone17,3")
        self.assertEqual(p16_logical.profile_id, "iphone_393x852")
        self.assertEqual(p16_phys.profile_id, "iphone_393x852")
        self.assertEqual(p16_model.profile_id, "iphone_393x852")
        self.assertTrue(p16_logical.has_dynamic_island)

        pxs_logical = resolve_device_profile(screen_width=414, screen_height=896)
        pxs_phys = resolve_device_profile(screen_width=1242, screen_height=2688)
        pxs_model = resolve_device_profile(device_model="iPhone11,6")
        self.assertEqual(pxs_logical.profile_id, "iphone_414x896")
        self.assertEqual(pxs_phys.profile_id, "iphone_414x896")
        self.assertEqual(pxs_model.profile_id, "iphone_414x896")
        self.assertFalse(pxs_logical.has_dynamic_island)

        # Dynamic Island top header offset must differ from Notch
        self.assertGreater(p16_logical.top_search_pill[1], pxs_logical.top_search_pill[1])

    def test_calibrated_overrides_roundtrip_and_device_id_precedence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            save_calibrated_overrides(
                platform="tiktok",
                profile_id="iphone_393x852",
                payload={"regions": {"bottom_nav_band": [0.0, 0.90, 1.0, 0.97]}},
                base_dir=tmpdir,
            )
            save_calibrated_overrides(
                platform="tiktok",
                profile_id="iphone_393x852",
                device_id="DEV-16-CUSTOM",
                payload={"regions": {"bottom_nav_band": [0.0, 0.91, 1.0, 0.96]}},
                base_dir=tmpdir,
            )
            loaded_prof = load_calibrated_overrides("tiktok", "iphone_393x852", base_dir=tmpdir)
            loaded_dev = load_calibrated_overrides(
                "tiktok", "iphone_393x852", device_id="DEV-16-CUSTOM", base_dir=tmpdir
            )
            self.assertEqual(loaded_prof["regions"]["bottom_nav_band"], [0.0, 0.90, 1.0, 0.97])
            self.assertEqual(loaded_dev["regions"]["bottom_nav_band"], [0.0, 0.91, 1.0, 0.96])

    def test_tiktok_comments_and_keyboard_never_classify_as_feed_on_both_devices(self):
        for w, h, expected_prof in [(393, 852, "iphone_393x852"), (414, 896, "iphone_414x896")]:
            vv = build_tiktok_visual_verifier(screen_width=w, screen_height=h)
            self.assertEqual(vv.device_profile_id, expected_prof)

            comm_img = _make_letterboxed_comments_sheet(w, h, light=True)
            res_comm = vv.classify(comm_img)
            self.assertEqual(res_comm.state, "sheet", f"{expected_prof}: got {res_comm.state} ({res_comm.all_scores})")

            kb_img = _make_ios_keyboard_sheet(w, h, light=True)
            res_kb = vv.classify(kb_img)
            self.assertIn(
                res_kb.state,
                ("keyboard", "comment_input"),
                f"{expected_prof}: got {res_kb.state} ({res_kb.all_scores})",
            )

            feats = scan_frame_features(kb_img, resolve_device_profile(w, h))
            self.assertEqual(feats["profile_id"], expected_prof)
            self.assertLess(feats["sheet_left_margin"]["mean"], 25.0)
            self.assertLess(feats["sheet_right_margin"]["mean"], 25.0)

    def test_instagram_dark_comments_and_keyboard_never_classify_as_feed(self):
        vv = build_instagram_visual_verifier(screen_width=393, screen_height=852)
        self.assertEqual(vv.device_profile_id, "iphone_393x852")

        comm_img = _make_letterboxed_comments_sheet(393, 852, light=False)
        res_comm = vv.classify(comm_img)
        self.assertIn(res_comm.state, ("sheet", "comment_input", "keyboard"), f"got {res_comm.state} ({res_comm.all_scores})")
        self.assertLess(res_comm.all_scores.get("feed", 0.0), 0.15)
        self.assertLess(res_comm.all_scores.get("search_video", 0.0), 0.15)

        kb_img = _make_ios_keyboard_sheet(393, 852, light=False)
        res_kb = vv.classify(kb_img)
        self.assertIn(
            res_kb.state,
            ("keyboard", "comment_input", "sheet"),
            f"got {res_kb.state} ({res_kb.all_scores})",
        )

    def test_session_runner_pre_watch_visual_guard_dismisses_comment_overlay_zero_ocr(self):
        from src.engine.session_runner import SessionRunner

        cfg = {
            "platform": "tiktok",
            "device": {"screen_width": 393, "screen_height": 852, "model": "iPhone17,3"},
            "visual_verification": {
                "enabled": True,
                "mode": "hybrid",
                "confidence_threshold": 0.75,
                "verify_every_video": True,
                "verify_every_action": True,
            },
            "probabilities": {
                "like_base_min": 0.0,
                "like_base_max": 0.0,
                "like_niche_min": 0.0,
                "like_niche_max": 0.0,
                "favorite_base_min": 0.0,
                "favorite_base_max": 0.0,
                "favorite_niche_min": 0.0,
                "favorite_niche_max": 0.0,
                "comment_drawer_base_min": 0.0,
                "comment_drawer_base_max": 0.0,
                "comment_drawer_niche_min": 0.0,
                "comment_drawer_niche_max": 0.0,
            },
            "follow": {"enabled": False},
            "safety": {"max_daily_videos": 100},
        }
        wda = MagicMock()
        dm = MagicMock()
        dm.client = wda
        dm.wda = wda
        kb_img = _make_ios_keyboard_sheet(393, 852, light=True)
        dm.get_screen.return_value = kb_img

        with patch("src.engine.session_runner.VisionOCR", return_value=MagicMock()):
            runner = SessionRunner(
                config=cfg,
                device_manager=dm,
                db=MagicMock(),
                device_id="DEV-IP16",
                platform="tiktok",
            )
        self.assertEqual(runner.detector.visual_verifier.device_profile_id, "iphone_393x852")

        # Spy on OCR to prove pre-watch check uses ZERO OCR
        runner.ocr.extract_text.reset_mock()
        runner.recover_to_feed = MagicMock(return_value=(True, "feed"))

        with patch("src.engine.session_runner.time.sleep", return_value=None):
            runner._watch_and_engage_video(
                source="search",
                seed_term="frontend",
                dwell_override=(0.01, 0.01),
                allow_follow=False,
                allow_rewatch=False,
            )

        # Must have detected keyboard/comment_input and dismissed it via keyboard dismiss + upper backdrop tap
        wda.dismiss_keyboard.assert_called()
        wda.tap.assert_called()
        runner.ocr.extract_text.assert_not_called()

    def test_bw_photo_search_video_never_false_triggers_keyboard(self):
        """A monochrome/B&W video with white subtitle & right sidebar must NEVER classify as keyboard/comment_input."""
        vv = build_tiktok_visual_verifier(screen_width=414, screen_height=896)
        bw_img = Image.new("RGB", (414, 896), (95, 95, 95))
        draw = ImageDraw.Draw(bw_img)
        # Dark lower caption/comment bar + bright subtitle text + right sidebar icons
        draw.rectangle([0, 740, 414, 896], fill=(22, 22, 22))
        for row_y in (690, 725, 760, 795, 830):
            draw.rectangle([20, row_y, 310, row_y + 10], fill=(230, 230, 230))
        for sy in (390, 460, 530, 600, 670):
            draw.ellipse([368, sy, 396, sy + 28], fill=(245, 245, 245))
        res = vv.classify(bw_img)
        self.assertNotIn(res.state, ("keyboard", "comment_input"), f"False keyboard on B&W video: {res.to_dict()}")


if __name__ == "__main__":
    unittest.main()
