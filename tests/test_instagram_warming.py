import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient

from src.engine.account_switcher import AccountSwitcher
from src.engine.fleet_manager import FleetManager
from src.engine.niche_trainer import NicheTrainer
from src.engine.scheduler import DeviceScheduler
from src.engine.session_runner import SessionRunner, SessionState
from src.physics.gesture import BiometricGestureEngine
from src.platforms.base import normalize_platform
from src.platforms.instagram import INSTAGRAM_DEFAULT_OVERRIDES, InstagramScreenDetector
from src.platforms.registry import get_default_bundle_id, get_driver, list_platforms
from src.storage.analytics import AnalyticsEngine
from src.storage.session_db import SessionDatabase
from src.vision.detector import ScreenDetector, create_screen_detector
from src.vision.niche_expander import NicheExpander
from src.web.app import create_app


class FakeOCR:
    def __init__(self, text: str = "", header_text=None, observations=None):
        self.text = text
        self.header_text = text if header_text is None else header_text
        self.observations = list(observations or [])

    def extract_text(self, image, crop_box=None):
        return self.text

    def extract_header_text(self, image):
        return self.header_text

    def extract_observations(self, image):
        return list(self.observations)


class TestPlatformRegistryAndConfig(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db = SessionDatabase(db_path=os.path.join(self.temp_dir, "plat.db"))
        self.base_cfg = {
            "device": {"wda_url": "http://localhost:8100", "bundle_id": "com.zhiliaoapp.musically"},
            "niche": {"seed_terms": ["vesc"], "target_keywords": ["vesc"]},
            "safety": {"max_daily_videos": 150, "max_daily_likes": 35, "max_daily_favorites": 15, "max_daily_follows": 15},
            "probabilities": {"like_base_min": 0.05, "like_base_max": 0.15},
            "follow": {"follows_per_session_min": 1, "follows_per_session_max": 3},
            "scheduler": {"enabled": True, "windows": {"morning": ["09:00", "12:00"]}},
        }

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_normalize_and_metadata(self):
        self.assertEqual(normalize_platform("instagram"), "instagram")
        self.assertEqual(normalize_platform("IG"), "instagram")
        self.assertEqual(normalize_platform("tiktok"), "tiktok")
        self.assertEqual(normalize_platform(None), "tiktok")
        self.assertEqual(get_default_bundle_id("instagram"), "com.burbn.instagram")
        self.assertEqual(get_default_bundle_id("tiktok"), "com.zhiliaoapp.musically")

        metas = list_platforms()
        self.assertEqual([m["id"] for m in metas], ["tiktok", "instagram", "youtube", "threads"])
        ig_meta = metas[1]
        self.assertEqual(ig_meta["feed_label"], "Reels")
        self.assertEqual(ig_meta["default_limits"]["max_daily_videos"], 120)

    def test_effective_config_preserves_instagram_bundle_and_defaults(self):
        self.db.upsert_device("dev1", "iPhone 1", bundle_id="com.zhiliaoapp.musically")
        tt = self.db.create_account("dev1", handle="tt_user", platform="tiktok")
        ig = self.db.create_account(
            "dev1",
            handle="ig_user",
            platform="instagram",
            config_overrides={"safety": {"max_daily_likes": 18}},
        )

        fm = FleetManager(self.base_cfg, "config/default_config.yaml", self.db)
        eff_tt = fm.get_effective_config(tt["account_id"], device_id="dev1")
        eff_ig = fm.get_effective_config(ig["account_id"], device_id="dev1")

        self.assertEqual(eff_tt["device"]["platform"], "tiktok")
        self.assertEqual(eff_tt["device"]["bundle_id"], "com.zhiliaoapp.musically")
        self.assertEqual(eff_tt["safety"]["max_daily_likes"], 35)

        self.assertEqual(eff_ig["device"]["platform"], "instagram")
        self.assertEqual(eff_ig["device"]["bundle_id"], "com.burbn.instagram")
        self.assertEqual(eff_ig["safety"]["max_daily_videos"], INSTAGRAM_DEFAULT_OVERRIDES["safety"]["max_daily_videos"])
        # Explicit account override wins over platform preset
        self.assertEqual(eff_ig["safety"]["max_daily_likes"], 18)


class TestInstagramScreenDetector(unittest.TestCase):
    def setUp(self):
        self.img = Image.new("RGB", (393, 852), (24, 24, 24))

    def test_factory_creates_instagram_detector(self):
        det_ig = create_screen_detector("instagram", FakeOCR())
        det_tt = create_screen_detector("tiktok", FakeOCR())
        self.assertIsInstance(det_ig, InstagramScreenDetector)
        self.assertIsInstance(det_tt, ScreenDetector)
        self.assertNotIsInstance(det_tt, InstagramScreenDetector)

    def test_reels_feed_and_sidebar_metrics(self):
        obs = [
            ("Reels", 0.35, 0.077, 0.14, 0.03),
            ("Friends", 0.58, 0.077, 0.14, 0.03),
            ("12.4K", 0.922, 0.528, 0.08, 0.02),
            ("340", 0.922, 0.604, 0.06, 0.02),
            ("89", 0.922, 0.771, 0.06, 0.02),
            ("scooter_rider", 0.27, 0.829, 0.22, 0.025),
            ("Original audio", 0.28, 0.86, 0.25, 0.02),
        ]
        det = InstagramScreenDetector(FakeOCR(text="Reels Friends 12.4K 340 89 scooter_rider Original audio", header_text="Reels Friends", observations=obs))
        metrics = det.extract_sidebar_metrics(self.img)
        self.assertEqual(metrics["likes"], "12.4K")
        self.assertEqual(metrics["comments"], "340")
        self.assertEqual(metrics["shares"], "89")
        st, _ = det.detect_screen_state(self.img)
        self.assertEqual(st, "feed")

    def test_wrong_tab_home_feed_and_dm(self):
        det_home = InstagramScreenDetector(FakeOCR(text="Instagram Your story Suggested for you", header_text="Instagram"))
        st_home, _ = det_home.detect_screen_state(self.img)
        self.assertEqual(st_home, "feed_wrong_tab")

        det_dm = InstagramScreenDetector(FakeOCR(text="Messages Primary General Requests", header_text="Messages"))
        st_dm, _ = det_dm.detect_screen_state(self.img)
        self.assertEqual(st_dm, "feed_wrong_tab")

    def test_more_sheet_comments_and_share(self):
        more_obs = [
            ("Save", 0.18, 0.48, 0.12, 0.03),
            ("Remix", 0.50, 0.48, 0.14, 0.03),
            ("Interested", 0.30, 0.62, 0.20, 0.03),
            ("Not interested", 0.30, 0.68, 0.25, 0.03),
        ]
        det_more = InstagramScreenDetector(FakeOCR(text="Save Remix Interested Not interested", observations=more_obs))
        self.assertEqual(det_more.detect_screen_state(self.img)[0], "more_sheet")

        comm_obs = [
            ("Comments", 0.50, 0.34, 0.22, 0.03),
            ("View all 12 replies", 0.35, 0.58, 0.30, 0.025),
        ]
        det_comm = InstagramScreenDetector(FakeOCR(text="Comments View all 12 replies", observations=comm_obs))
        self.assertEqual(det_comm.detect_screen_state(self.img)[0], "comments")

        det_share = InstagramScreenDetector(FakeOCR(text="Send to Copy link Add to story WhatsApp"))
        self.assertEqual(det_share.detect_screen_state(self.img)[0], "share")

    def test_instagram_security_action_block_and_popups(self):
        for msg in [
            "We limit how often you can do certain things on Instagram. Try again later.",
            "We suspect automated behavior on your account",
            "Confirm it's you to continue",
        ]:
            det = InstagramScreenDetector(FakeOCR(text=msg))
            st, markers = det.detect_screen_state(self.img)
            self.assertEqual(st, "popup")
            self.assertEqual(markers, ["captcha_or_verification"])
            self.assertTrue(det.check_for_captcha(self.img))

        det_save_login = InstagramScreenDetector(FakeOCR(text="Save your login info? Save info Not now"))
        st_modal, markers_modal = det_save_login.detect_screen_state(self.img)
        self.assertEqual(st_modal, "popup")
        self.assertEqual(markers_modal, ["save_login"])

    def test_blue_follow_button_and_profile_detection(self):
        prof_img = Image.new("RGB", (393, 852), "white")
        draw = ImageDraw.Draw(prof_img)
        # Instagram blue Follow button (#0095F6)
        draw.rectangle([24, 280, 175, 325], fill=(0, 149, 246))

        obs = [
            ("scooter_creator", 0.22, 0.075, 0.25, 0.03),
            ("42 posts 12K followers 300 following", 0.60, 0.20, 0.65, 0.03),
            ("Follow", 0.26, 0.36, 0.22, 0.04),
            ("Message", 0.66, 0.36, 0.22, 0.04),
        ]
        det = InstagramScreenDetector(FakeOCR(
            text="scooter_creator 42 posts 12K followers 300 following Follow Message",
            header_text="scooter_creator",
            observations=obs,
        ))
        has_blue, coords = det.has_blue_follow_button(prof_img)
        self.assertTrue(has_blue)
        self.assertIsNotNone(coords)
        self.assertEqual(det.detect_screen_state(prof_img)[0], "profile")
        self.assertFalse(det.is_already_following_author(prof_img))

        # Followed state (no blue button, 'Following' text)
        white_img = Image.new("RGB", (393, 852), "white")
        obs_followed = [
            ("scooter_creator", 0.22, 0.075, 0.25, 0.03),
            ("42 posts 12K followers 300 following", 0.60, 0.20, 0.65, 0.03),
            ("Following", 0.26, 0.36, 0.22, 0.04),
            ("Message", 0.66, 0.36, 0.22, 0.04),
        ]
        det_followed = InstagramScreenDetector(FakeOCR(
            text="scooter_creator 42 posts 12K followers 300 following Following Message",
            observations=obs_followed,
        ))
        self.assertTrue(det_followed.is_already_following_author(white_img))

    def test_search_explore_results_and_search_reel(self):
        det_explore = InstagramScreenDetector(FakeOCR(text="Ask Meta AI or Search Recent See all", header_text="Ask Meta AI or Search"))
        self.assertEqual(det_explore.detect_screen_state(self.img)[0], "search")

        res_obs = [
            ("vesc", 0.45, 0.08, 0.30, 0.03),
            ("For you Accounts Reels Audio Tags Places", 0.50, 0.14, 0.90, 0.03),
        ]
        det_res = InstagramScreenDetector(FakeOCR(
            text="vesc For you Accounts Reels Audio Tags Places",
            header_text="vesc",
            observations=res_obs,
        ))
        self.assertTrue(det_res.is_search_results_open(self.img)[0])
        self.assertEqual(det_res.detect_screen_state(self.img)[0], "search")

        sv_obs = [
            ("Explore", 0.20, 0.07, 0.16, 0.03),
            ("9.2K", 0.922, 0.528, 0.08, 0.02),
            ("Original audio", 0.28, 0.85, 0.25, 0.02),
            ("Add a comment...", 0.25, 0.93, 0.35, 0.03),
        ]
        det_sv = InstagramScreenDetector(FakeOCR(
            text="Explore 9.2K Original audio Add a comment...",
            header_text="Explore",
            observations=sv_obs,
        ))
        self.assertTrue(det_sv.is_search_video_open(self.img)[0])

    def test_analyze_search_results_layout_accounts_above_posts(self):
        # 1. Accounts section only (header + Follow buttons + follower subtitle) -> must scroll
        det_accounts_only = InstagramScreenDetector(FakeOCR(
            text="Accounts See all vibe_coder_ai 12.4K followers Follow build_with_ai Follow",
            observations=[
                ("For you Accounts Reels Audio Tags", 0.50, 0.14, 0.90, 0.03),
                ("Accounts", 0.15, 0.22, 0.18, 0.03),
                ("See all", 0.88, 0.22, 0.14, 0.03),
                ("vibe_coder_ai", 0.30, 0.30, 0.28, 0.03),
                ("12.4K followers", 0.30, 0.34, 0.24, 0.02),
                ("Follow", 0.84, 0.31, 0.14, 0.03),
                ("build_with_ai", 0.30, 0.44, 0.28, 0.03),
                ("Follow", 0.84, 0.45, 0.14, 0.03),
            ],
        ))
        res1 = det_accounts_only.analyze_search_results_layout(self.img)
        self.assertTrue(res1["has_accounts_section"])
        self.assertTrue(res1["needs_scroll"])
        self.assertFalse(res1["ready_to_tap"])

        # 2. Both Accounts (top) and Posts (y=0.56) visible -> ready to tap strictly below Posts header
        det_mixed = InstagramScreenDetector(FakeOCR(
            text="Accounts vibe_coder_ai Follow Posts",
            observations=[
                ("Accounts", 0.15, 0.22, 0.18, 0.03),
                ("Follow", 0.84, 0.31, 0.14, 0.03),
                ("Posts", 0.12, 0.56, 0.14, 0.03),
            ],
        ))
        res2 = det_mixed.analyze_search_results_layout(self.img)
        self.assertTrue(res2["has_accounts_section"])
        self.assertTrue(res2["ready_to_tap"])
        self.assertFalse(res2["needs_scroll"])
        self.assertGreater(res2["tap_y_range"][0], 0.56)
        self.assertLessEqual(res2["tap_y_range"][1], 0.84)

        # 3. Posts header too close to bottom nav (y=0.80) -> must scroll further
        det_posts_low = InstagramScreenDetector(FakeOCR(
            text="Accounts Follow Posts",
            observations=[
                ("Accounts", 0.15, 0.22, 0.18, 0.03),
                ("Follow", 0.84, 0.31, 0.14, 0.03),
                ("Posts", 0.12, 0.80, 0.14, 0.03),
            ],
        ))
        res3 = det_posts_low.analyze_search_results_layout(self.img)
        self.assertTrue(res3["needs_scroll"])
        self.assertFalse(res3["ready_to_tap"])

        # 4. Only tab bar has 'Accounts' (y=0.14) and no body account cues -> direct media grid
        det_direct = InstagramScreenDetector(FakeOCR(
            text="For you Accounts Reels Audio Tags",
            observations=[
                ("For you", 0.12, 0.14, 0.14, 0.03),
                ("Accounts", 0.32, 0.14, 0.16, 0.03),
                ("Reels", 0.52, 0.14, 0.12, 0.03),
            ],
        ))
        res4 = det_direct.analyze_search_results_layout(self.img)
        self.assertFalse(res4["has_accounts_section"])
        self.assertTrue(res4["ready_to_tap"])
        self.assertEqual(res4["reason"], "direct_media_grid")

        # 5. '42 posts' count on an account row must not be mistaken for a Posts section header
        det_count_posts = InstagramScreenDetector(FakeOCR(
            text="Accounts 42 posts Follow",
            observations=[
                ("Accounts", 0.15, 0.22, 0.18, 0.03),
                ("42 posts", 0.30, 0.34, 0.20, 0.02),
                ("Follow", 0.84, 0.31, 0.14, 0.03),
            ],
        ))
        res5 = det_count_posts.analyze_search_results_layout(self.img)
        self.assertIsNone(res5["posts_header_y"])
        self.assertTrue(res5["needs_scroll"])

    def test_is_search_video_open_recognizes_posts_feed_and_rejects_profile(self):
        post_obs = [
            ("Posts", 0.50, 0.07, 0.16, 0.03),
            ("vibe_coder_ai", 0.22, 0.15, 0.24, 0.03),
            ("1,240 likes", 0.18, 0.72, 0.20, 0.02),
            ("Add a comment...", 0.26, 0.84, 0.30, 0.03),
        ]
        det_post = InstagramScreenDetector(FakeOCR(
            text="Posts vibe_coder_ai 1,240 likes Add a comment...",
            header_text="Posts",
            observations=post_obs,
        ))
        self.assertTrue(det_post.is_search_video_open(self.img)[0])

        prof_obs = [
            ("vibe_coder_ai", 0.22, 0.075, 0.25, 0.03),
            ("42 posts 12K followers 300 following", 0.60, 0.20, 0.65, 0.03),
            ("Follow", 0.26, 0.36, 0.22, 0.04),
            ("Message", 0.66, 0.36, 0.22, 0.04),
        ]
        det_prof = InstagramScreenDetector(FakeOCR(
            text="vibe_coder_ai 42 posts 12K followers 300 following Follow Message",
            header_text="vibe_coder_ai",
            observations=prof_obs,
        ))
        self.assertFalse(det_prof.is_search_video_open(self.img)[0])

    def test_live_ig_regressions_accounts_y0174_explore_grid_and_comment_cta(self):
        # 1. 'Accounts' header at cy=0.174 (observed on iPhone 11 Pro Max) must be detected
        det_top_accounts = InstagramScreenDetector(FakeOCR(
            text="For you Profiles Not personalised Audio Accounts supabasecom Follow",
            observations=[
                ("For you", 0.098, 0.123, 0.12, 0.03),
                ("Profiles", 0.292, 0.122, 0.12, 0.03),
                ("Accounts", 0.127, 0.174, 0.16, 0.03),
                ("supabasecom", 0.295, 0.221, 0.22, 0.03),
                ("Follow", 0.852, 0.230, 0.14, 0.03),
            ],
        ))
        layout = det_top_accounts.analyze_search_results_layout(self.img)
        self.assertEqual(layout["accounts_header_y"], 0.174)
        self.assertTrue(layout["has_accounts_section"])
        self.assertTrue(layout["needs_scroll"])

        # 2. Explore Grid with 'Q Search For you' header + thumbnail numbers near right edge must stay 'search', not 'search_video'
        explore_obs = [
            ("Q Search", 0.30, 0.077, 0.40, 0.03),
            ("For you", 0.24, 0.12, 0.14, 0.03),
            ("2M", 0.92, 0.77, 0.06, 0.02),
            ("1000", 0.92, 0.53, 0.08, 0.02),
        ]
        det_explore = InstagramScreenDetector(FakeOCR(
            text="11:46 Q Search For you Whipped Coffee 1000 2M",
            header_text="11:46 Q Search For you",
            observations=explore_obs,
        ))
        self.assertTrue(det_explore.is_search_page_open(self.img)[0])
        self.assertFalse(det_explore.is_search_video_open(self.img)[0])
        self.assertEqual(det_explore.detect_screen_state(self.img)[0], "search")

        # 3. Search Reel caption 'Comment "App" for the full guide...' must NOT trigger 'comments' drawer
        reel_cta_obs = [
            ("7.460", 0.922, 0.528, 0.08, 0.02),
            ("4.346", 0.922, 0.604, 0.08, 0.02),
            ("nels_ysng", 0.24, 0.83, 0.22, 0.03),
            ('Comment "App" for the full guide on how to build...', 0.45, 0.875, 0.80, 0.03),
            ("Add comment...", 0.24, 0.945, 0.28, 0.03),
        ]
        det_cta = InstagramScreenDetector(FakeOCR(
            text='7.460 4.346 nels_ysng Follow Comment "App" for the full guide Add comment...',
            header_text="",
            observations=reel_cta_obs,
        ))
        self.assertFalse(det_cta.is_comment_section_open(self.img)[0])
        self.assertEqual(det_cta.detect_screen_state(self.img)[0], "search_video")

        # 4. Cheat-sheet post containing 'Return' at cy=0.36 must NOT trigger 'comment_input' keyboard state
        figma_post_obs = [
            ("FIGMA USEFUL HACKS", 0.40, 0.16, 0.50, 0.04),
            ("macOS Return", 0.80, 0.36, 0.18, 0.03),
            ("uiux.ankur", 0.24, 0.79, 0.20, 0.03),
            ("Follow", 0.48, 0.79, 0.12, 0.03),
            ("Add comment...", 0.24, 0.945, 0.28, 0.03),
        ]
        det_figma = InstagramScreenDetector(FakeOCR(
            text="FIGMA USEFUL HACKS macOS Return uiux.ankur Follow Add comment...",
            header_text="FIGMA SHORTCUTS",
            observations=figma_post_obs,
        ))
        self.assertFalse(det_figma.is_comment_input_open(self.img)[0])
        self.assertTrue(det_figma.is_search_video_open(self.img)[0])
        self.assertEqual(det_figma.detect_screen_state(self.img)[0], "search_video")

    def test_home_feed_variants_and_inline_interested_pills(self):
        # 1. Home feed 'For you' header without 'Reels' or 'Search' -> feed_wrong_tab
        det_home_fy = InstagramScreenDetector(FakeOCR(
            text="For you vibecodingiseasy Claude",
            header_text="12:12 For you",
            observations=[("For you", 0.52, 0.08, 0.16, 0.03)],
        ))
        self.assertEqual(det_home_fy.detect_screen_state(self.img)[0], "feed_wrong_tab")

        # 2. Scrolled Home feed post showing 'Original audio' + horizontal action counts at y=0.88 -> feed_wrong_tab (NOT 'feed')
        det_home_post = InstagramScreenDetector(FakeOCR(
            text="vibecodingiseasy Original audio 193 2 4 46",
            header_text="12:12 vibecodingiseasy Original audio",
            observations=[
                ("vibecodingiseasy", 0.27, 0.13, 0.28, 0.03),
                ("Original audio", 0.37, 0.15, 0.24, 0.02),
                ("193", 0.13, 0.88, 0.06, 0.02),
                ("46", 0.52, 0.88, 0.05, 0.02),
            ],
        ))
        self.assertEqual(det_home_post.detect_screen_state(self.img)[0], "feed_wrong_tab")

        # 3. Inline 'Not interested | Interested' pills on a Reel with 'Add comment...' must NOT trigger more_sheet
        det_inline = InstagramScreenDetector(FakeOCR(
            text="speedy_devv Follow Not interested Interested Add comment...",
            header_text="",
            observations=[
                ("speedy_devv", 0.25, 0.78, 0.22, 0.03),
                ("Not interested", 0.25, 0.87, 0.22, 0.03),
                ("Interested", 0.73, 0.87, 0.18, 0.03),
                ("Add comment...", 0.24, 0.945, 0.28, 0.03),
            ],
        ))
        self.assertFalse(det_inline.is_more_sheet_open(self.img)[0])
        self.assertEqual(det_inline.detect_screen_state(self.img)[0], "search_video")

    def test_reels_inline_interested_pills_without_add_comment_not_more_sheet(self):
        det_reels = InstagramScreenDetector(FakeOCR(
            text="Reels v Friends iramsfoodstory Follow X Not interested v Interested",
            header_text="Reels v Friends",
            observations=[
                ("Reels v Friends", 0.495, 0.078, 0.42, 0.03),
                ("3 M", 0.921, 0.475, 0.06, 0.02),
                ("4.697", 0.920, 0.552, 0.08, 0.02),
                ("68,7K", 0.925, 0.638, 0.08, 0.02),
                ("1 M", 0.921, 0.717, 0.06, 0.02),
                ("iramsfoodstory", 0.307, 0.776, 0.24, 0.03),
                ("X Not interested", 0.253, 0.870, 0.22, 0.03),
                ("v Interested", 0.726, 0.870, 0.18, 0.03),
            ],
        ))
        self.assertFalse(det_reels.is_more_sheet_open(self.img)[0])
        self.assertEqual(det_reels.detect_screen_state(self.img)[0], "feed")

    def test_scrolled_home_ad_post_is_instagram_open_and_wrong_tab(self):
        det_ad = InstagramScreenDetector(FakeOCR(
            text="containerhomeslove 21 hours ago sebastiankauffmann Ad Follow Watch more 12 4",
            header_text="12:05 containerhomeslove 21 hours ago sebastiankauffmann",
            observations=[
                ("sebastiankauffmann", 0.291, 0.157, 0.30, 0.03),
                ("Ad", 0.143, 0.177, 0.06, 0.02),
                ("Follow", 0.807, 0.166, 0.12, 0.03),
                ("Watch more", 0.137, 0.798, 0.18, 0.03),
                ("12", 0.115, 0.850, 0.04, 0.02),
                ("4", 0.440, 0.849, 0.03, 0.02),
            ],
        ))
        self.assertTrue(det_ad.is_instagram_open(self.img)[0])
        self.assertEqual(det_ad.detect_screen_state(self.img)[0], "feed_wrong_tab")

    def test_ambiguous_homepage_text_never_classifies_as_feed(self):
        det_ambig = InstagramScreenDetector(FakeOCR(
            text="For you Original audio Following",
            header_text="",
            observations=[
                ("For you", 0.18, 0.14, 0.15, 0.03),
                ("Original audio", 0.30, 0.30, 0.25, 0.02),
            ],
        ))
        self.assertTrue(det_ambig.is_instagram_open(self.img)[0])
        self.assertEqual(det_ambig.detect_screen_state(self.img)[0], "feed_wrong_tab")

    def test_non_fullscreen_explore_photo_post_rejected_by_is_search_video_open(self):
        det_photo = InstagramScreenDetector(FakeOCR(
            text="Explore creator_name Follow 1,240 likes View all 12 comments",
            header_text="Explore",
            observations=[
                ("Explore", 0.50, 0.07, 0.18, 0.03),
                ("creator_name", 0.22, 0.15, 0.24, 0.03),
                ("Follow", 0.80, 0.15, 0.14, 0.03),
                ("1,240 likes", 0.18, 0.74, 0.20, 0.02),
                ("View all 12 comments", 0.28, 0.79, 0.32, 0.02),
            ],
        ))
        self.assertFalse(det_photo.is_search_video_open(self.img)[0])
        self.assertNotEqual(det_photo.detect_screen_state(self.img)[0], "search_video")


class TestInstagramGesturesAndRunner(unittest.TestCase):
    def setUp(self):
        self.dummy_img = Image.new("RGB", (393, 852), (30, 30, 30))

    def test_gesture_coordinates_and_overrides(self):
        client = MagicMock()
        client.tap.return_value = True
        gesture = BiometricGestureEngine(
            client=client,
            screen_width=393,
            screen_height=852,
            platform="instagram",
            platform_coords={"reels_tab_x": 0.50, "explore_tab_x": 0.25},
        )
        gesture.tap_reels_tab()
        rx, ry = client.tap.call_args.args[0], client.tap.call_args.args[1]
        self.assertAlmostEqual(rx, 393 * 0.50, delta=8.0)
        self.assertAlmostEqual(ry, 852 * 0.935, delta=8.0)

        gesture.tap_explore_tab()
        ex, _ey = client.tap.call_args.args[0], client.tap.call_args.args[1]
        self.assertAlmostEqual(ex, 393 * 0.25, delta=8.0)

        gesture.tap_more_icon()
        mx, my = client.tap.call_args.args[0], client.tap.call_args.args[1]
        self.assertGreater(mx, 393 * 0.88)
        self.assertAlmostEqual(my, 852 * 0.808, delta=12.0)

    @patch("time.sleep", return_value=None)
    def test_instagram_save_via_more_sheet(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        cfg = {"device": {"platform": "instagram", "bundle_id": "com.burbn.instagram", "screen_width": 393, "screen_height": 852}}
        runner = SessionRunner(config=cfg, device_manager=dm, platform="instagram")
        runner.wda = MagicMock()
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.detector = MagicMock()
        runner.detector.find_button_coordinate.side_effect = [None, (0.18, 0.48)]  # not Saved -> Save found
        runner.detector.is_more_sheet_open.return_value = (False, [])

        saved = runner._perform_save_action()
        self.assertTrue(saved)
        runner.gesture.tap_more_icon.assert_called_once()
        runner.wda.tap.assert_called_once_with(393 * 0.18, 852 * 0.48)

    @patch("time.sleep", return_value=None)
    def test_instagram_save_skips_if_already_saved(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        cfg = {"device": {"platform": "instagram", "screen_width": 393, "screen_height": 852}}
        runner = SessionRunner(config=cfg, device_manager=dm, platform="instagram")
        runner.wda = MagicMock()
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.detector = MagicMock()
        runner.detector.find_button_coordinate.return_value = (0.18, 0.48)  # Saved!
        runner.detector.is_more_sheet_open.return_value = (True, ["saved"])

        saved = runner._perform_save_action()
        self.assertFalse(saved)
        runner.wda.tap.assert_called_once_with(393 * 0.50, 852 * 0.25)

    @patch("time.sleep", return_value=None)
    def test_instagram_profile_visit_taps_handle_without_left_swipe(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        cfg = {"device": {"platform": "instagram", "screen_width": 393, "screen_height": 852}, "follow": {"watch_profile_videos": False}}
        runner = SessionRunner(config=cfg, device_manager=dm, platform="instagram")
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.detector = MagicMock()
        runner.detector.detect_screen_state.side_effect = [
            ("feed", ["reels"]),
            ("profile", ["author_profile"]),
            ("profile", ["author_profile"]),
            ("feed", ["reels"]),
        ]
        runner.detector.find_author_handle_coords.return_value = (95.0, 670.0)
        runner.detector.is_already_following_author.side_effect = [False, True]
        runner.detector.is_private_account.return_value = False
        runner.detector.find_follow_button_coords.return_value = (110.0, 315.0)
        runner.detector.has_unfollowed_button.return_value = (False, None)

        ok = runner._perform_profile_follow_sequence(["vesc", "escooter"])
        self.assertTrue(ok)
        runner.gesture.swipe_to_profile.assert_not_called()
        runner.gesture.tap_author_handle.assert_called_once()
        self.assertEqual(runner.stats.follows_count, 1)

    @patch("time.sleep", return_value=None)
    def test_instagram_recover_wrong_tab_opens_explore_video_player(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        cfg = {"device": {"platform": "instagram", "screen_width": 393, "screen_height": 852}}
        runner = SessionRunner(config=cfg, device_manager=dm, platform="instagram")
        runner.wda = MagicMock()
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.detector = MagicMock()
        runner.detector.find_button_coordinate.return_value = None
        runner.detector.detect_screen_state.side_effect = [
            ("feed_wrong_tab", ["ig_home_feed"]),
            ("feed", ["reels"]),
        ]
        runner.detector.is_feed_navigation_visible.return_value = False

        ok, from_state = runner.recover_to_feed(max_attempts=4)
        self.assertTrue(ok)
        self.assertEqual(from_state, "feed_wrong_tab")
        runner.gesture.tap_reels_tab.assert_called_once()

    @patch("time.sleep", return_value=None)
    def test_instagram_session_opens_search_then_fullscreen_video_before_swiping(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        dm.client.is_alive.return_value = True
        dm.client.get_window_size.return_value = (393, 852)

        cfg = {
            "device": {
                "platform": "instagram",
                "bundle_id": "com.burbn.instagram",
                "screen_width": 393,
                "screen_height": 852,
                "close_app_on_finish": False,
            },
            "warming": {"mode": "search_first", "fyp_ocr_enabled": False},
            "niche": {"seed_search_enabled": False, "seed_terms": [], "target_keywords": []},
            "dwell_time": {"min_seconds": 0.01, "max_seconds": 0.01},
            "probabilities": {
                "like_base_min": 0.0, "like_base_max": 0.0,
                "favorite_base_min": 0.0, "favorite_base_max": 0.0,
                "comment_drawer_base_min": 0.0, "comment_drawer_base_max": 0.0,
                "rewatch_swipe_back_min": 0.0, "rewatch_swipe_back_max": 0.0,
                "micro_flick_min": 0.0, "micro_flick_max": 0.0,
                "post_swipe_pause_min_sec": 0.0, "post_swipe_pause_max_sec": 0.0,
            },
            "safety": {"max_daily_videos": 2, "max_daily_likes": 10},
        }
        runner = SessionRunner(config=cfg, device_manager=dm, db=False, platform="instagram")
        events = []

        runner.ensure_app_open = MagicMock(side_effect=lambda *a, **k: events.append("ensure_app_open") or True)
        runner.close_app = MagicMock(return_value=True)
        runner.wda = MagicMock()
        runner.wda.is_alive.return_value = True
        runner.wda.get_window_size.return_value = (393, 852)
        runner.gesture.tap_reels_tab = MagicMock(side_effect=lambda: events.append("tap_reels_tab") or True)
        runner.gesture.swipe_next_video = MagicMock(side_effect=lambda *a, **k: events.append("swipe_next_video") or True)
        runner.detector = MagicMock()
        runner.detector.find_button_coordinate.return_value = None
        runner.detector.check_for_captcha.return_value = False
        runner.detector.detect_screen_state.side_effect = [
            ("feed_wrong_tab", ["ig_home_for_you_header"]),  # Initial check on Instagram Home
            ("feed", ["reels"]),                             # After tapping 2nd bottom icon (Reels)
        ]

        runner.stats.session_id = "sess_ig_startup_order"
        runner.stats.state = SessionState.RUNNING
        runner._run_loop(duration_minutes=None)

        self.assertEqual(runner.stats.videos_watched, 2)
        self.assertEqual(runner.gesture.swipe_next_video.call_count, 2)
        self.assertEqual(events, ["ensure_app_open", "tap_reels_tab", "swipe_next_video", "swipe_next_video"])

    @patch("time.sleep", return_value=None)
    def test_instagram_session_aborts_without_swiping_if_fullscreen_video_unconfirmed(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        dm.client.is_alive.return_value = True
        dm.client.get_window_size.return_value = (393, 852)

        cfg = {
            "device": {
                "platform": "instagram",
                "bundle_id": "com.burbn.instagram",
                "screen_width": 393,
                "screen_height": 852,
                "close_app_on_finish": False,
            },
            "warming": {"mode": "search_first", "fyp_ocr_enabled": False},
            "niche": {"seed_search_enabled": False, "seed_terms": [], "target_keywords": []},
            "safety": {"max_daily_videos": 5},
        }
        runner = SessionRunner(config=cfg, device_manager=dm, db=False, platform="instagram")
        runner.ensure_app_open = MagicMock(return_value=True)
        runner.close_app = MagicMock(return_value=True)
        runner.wda = MagicMock()
        runner.wda.is_alive.return_value = True
        runner.wda.get_window_size.return_value = (393, 852)
        runner.gesture.tap_reels_tab = MagicMock(return_value=True)
        runner.gesture.swipe_next_video = MagicMock(return_value=True)
        runner.recover_to_feed = MagicMock(return_value=(False, "unrecoverable"))
        runner.detector = MagicMock()
        runner.detector.find_button_coordinate.return_value = None
        runner.detector.check_for_captcha.return_value = False
        runner.detector.detect_screen_state.return_value = ("feed_wrong_tab", ["ig_home_for_you_header"])

        runner.stats.session_id = "sess_ig_abort"
        runner.stats.state = SessionState.RUNNING
        runner._run_loop(duration_minutes=None)

        runner.gesture.swipe_next_video.assert_not_called()
        self.assertEqual(runner.stats.videos_watched, 0)

    @patch("time.sleep", return_value=None)
    def test_instagram_prepare_session_feed_retries_tile_when_photo_post_opened(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        cfg = {"device": {"platform": "instagram", "screen_width": 393, "screen_height": 852}}
        runner = SessionRunner(config=cfg, device_manager=dm, db=False, platform="instagram")
        runner.wda = MagicMock()
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.detector = MagicMock()
        runner.detector.find_button_coordinate.return_value = None
        runner.detector.check_for_captcha.return_value = False
        # Sequence:
        # 1. initial: search_video (bottom bar hidden) -> tap_profile_back()
        # 2. poll 1: feed_wrong_tab -> breaks inner poll
        # 3. attempt 2: refreshed screen feed_wrong_tab -> tap_reels_tab()
        # 4. attempt 2 poll 1: feed -> confirmed!
        runner.detector.detect_screen_state.side_effect = [
            ("search_video", ["search_reel_active"]),
            ("feed_wrong_tab", ["ig_home_feed"]),
            ("feed_wrong_tab", ["ig_home_feed"]),
            ("feed", ["reels"]),
        ]

        ok = runner.driver.prepare_session_feed(runner)
        self.assertTrue(ok)
        runner.gesture.tap_profile_back.assert_called_once()
        runner.gesture.tap_reels_tab.assert_called_once()

    @patch("time.sleep", return_value=None)
    def test_recover_to_feed_post_restart_accepts_instagram_search_video(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        cfg = {"device": {"platform": "instagram", "screen_width": 393, "screen_height": 852}}
        runner = SessionRunner(config=cfg, device_manager=dm, db=False, platform="instagram")
        runner.wda = MagicMock()
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.safety.trigger_alert = MagicMock()
        runner.restart_app = MagicMock(return_value=True)
        runner.driver.post_restart_to_feed = MagicMock()
        runner.detector = MagicMock()
        runner.detector.is_instagram_open.return_value = (True, ["reels"])
        runner.detector.is_feed_navigation_visible.return_value = False
        runner.detector.detect_screen_state.side_effect = [
            ("homescreen", ["app library"]),
            ("homescreen", ["app library"]),
            ("search_video", ["search_reel_active"]),
        ]

        ok, state = runner.recover_to_feed(max_attempts=1)
        self.assertTrue(ok)
        self.assertEqual(state, "feed")
        runner.restart_app.assert_called_once()
        runner.driver.post_restart_to_feed.assert_called_once_with(runner)

    @patch("time.sleep", return_value=None)
    def test_swipe_next_video_verified_recovers_from_instagram_explore_grid(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.dummy_img
        cfg = {"device": {"platform": "instagram", "screen_width": 393, "screen_height": 852}}
        runner = SessionRunner(config=cfg, device_manager=dm, db=False, platform="instagram")
        runner.gesture = MagicMock()
        runner.detector = MagicMock()
        runner.detector.is_transition_frame.return_value = False
        runner.detector.extract_sidebar_metrics.return_value = {}
        runner.detector.extract_content_signature.return_value = ""
        runner.detector.detect_screen_state.return_value = ("search", ["ig_explore_grid"])
        runner.detector.did_video_change.return_value = (True, "Visual changed (diff=0.45)")
        runner.recover_to_feed = MagicMock(return_value=(True, "search"))

        changed, _reason = runner.swipe_next_video_verified(max_retries=1)
        self.assertTrue(changed)
        runner.recover_to_feed.assert_called_once()
        runner.gesture.swipe_next_video.assert_called_once()


class TestInstagramSearchAndAccountSwitcher(unittest.TestCase):
    def setUp(self):
        self.img = Image.new("RGB", (393, 852), (40, 40, 40))

    @patch("time.sleep", return_value=None)
    def test_instagram_search_seeding_explore_to_reels_tab(self, _mock_sleep):
        trainer = NicheTrainer(target_keywords=["vesc"], seed_terms=["vesc"], platform="instagram")
        client = MagicMock()
        gesture = MagicMock()
        gesture.screen_width = 393
        gesture.screen_height = 852
        dm = MagicMock()
        dm.get_screen.return_value = self.img

        detector = MagicMock()
        detector.ocr = MagicMock()
        detector.ocr.extract_header_text.return_value = "vesc"
        detector.ocr.extract_text.return_value = "vesc"
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_instagram_open.return_value = (True, ["reels"])
        detector.detect_screen_state.side_effect = [
            ("feed", ["reels"]),
            ("search", ["ig_explore_grid"]),
            ("feed", ["reels"]),
        ]
        detector.is_search_page_open.return_value = (True, ["ig_explore_grid"])
        detector.is_search_results_open.return_value = (True, ["reels", "accounts"])
        detector.is_search_video_open.return_value = (True, ["search_reel_active"])
        detector.is_wrong_feed_tab.return_value = (False, [])
        detector.find_button_coordinate.side_effect = [
            (0.45, 0.08),  # search bar
            (0.48, 0.14),  # Reels results tab
        ]

        watched = []
        ok = trainer.perform_search_seeding(
            client=client,
            gesture=gesture,
            term="vesc",
            videos_to_watch=2,
            device_manager=dm,
            detector=detector,
            video_handler=lambda idx, total, t: (watched.append((idx, t)) or {}),
            post_swipe_pause_range=(0.0, 0.0),
        )
        self.assertTrue(ok)
        self.assertEqual(watched, [(0, "vesc"), (1, "vesc")])
        gesture.tap_explore_tab.assert_called_once()
        client.send_keys.assert_any_call("vesc")
        client.send_keys.assert_any_call("\n")
        gesture.swipe_next_video.assert_called_once()

    @patch("time.sleep", return_value=None)
    def test_search_seeding_scrolls_past_accounts_to_posts_and_watches_videos(self, _mock_sleep):
        trainer = NicheTrainer(target_keywords=["vibe coding"], seed_terms=["vibe coding"], platform="instagram")
        client = MagicMock()
        gesture = MagicMock()
        gesture.screen_width = 393
        gesture.screen_height = 852
        dm = MagicMock()
        dm.get_screen.return_value = self.img

        detector = MagicMock()
        detector.ocr = MagicMock()
        detector.ocr.extract_header_text.return_value = "vibe coding"
        detector.ocr.extract_text.return_value = "vibe coding"
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_instagram_open.return_value = (True, ["reels"])
        detector.detect_screen_state.side_effect = [
            ("feed", ["reels"]),
            ("search", ["ig_explore_grid"]),
            ("feed", ["reels"]),
        ]
        detector.is_search_page_open.return_value = (True, ["ig_explore_grid"])
        detector.is_search_results_open.return_value = (True, ["for you", "not personalised"])
        detector.is_search_video_open.return_value = (True, ["search_reel_active"])
        detector.is_wrong_feed_tab.return_value = (False, [])
        detector.compute_visual_difference.return_value = (0.35, True)
        detector.find_button_coordinate.side_effect = [
            (0.45, 0.08),  # search bar
            None,          # no Reels tab on For you / Not personalised view
        ]
        detector.analyze_search_results_layout.side_effect = [
            {
                "has_accounts_section": True,
                "accounts_header_y": 0.174,
                "posts_header_y": None,
                "account_row_count": 5,
                "body_obs_count": 12,
                "ready_to_tap": False,
                "needs_scroll": True,
                "tap_y_range": (0.28, 0.36),
                "reason": "accounts_section_above_posts",
            },
            {
                "has_accounts_section": True,
                "accounts_header_y": 0.174,
                "posts_header_y": None,
                "account_row_count": 5,
                "body_obs_count": 12,
                "ready_to_tap": False,
                "needs_scroll": True,
                "tap_y_range": (0.28, 0.36),
                "reason": "accounts_section_above_posts",
            },
            {
                "has_accounts_section": False,
                "accounts_header_y": None,
                "posts_header_y": 0.30,
                "account_row_count": 0,
                "body_obs_count": 10,
                "ready_to_tap": True,
                "needs_scroll": False,
                "tap_y_range": (0.38, 0.47),
                "reason": "posts_section_visible_y=0.30",
            },
            {
                "has_accounts_section": False,
                "accounts_header_y": None,
                "posts_header_y": 0.30,
                "account_row_count": 0,
                "body_obs_count": 10,
                "ready_to_tap": True,
                "needs_scroll": False,
                "tap_y_range": (0.38, 0.47),
                "reason": "posts_section_visible_y=0.30",
            },
        ]

        watched = []
        ok = trainer.perform_search_seeding(
            client=client,
            gesture=gesture,
            term="vibe coding",
            videos_to_watch=3,
            device_manager=dm,
            detector=detector,
            video_handler=lambda idx, total, t: (watched.append((idx, t)) or {}),
            post_swipe_pause_range=(0.0, 0.0),
        )
        self.assertTrue(ok)
        self.assertEqual(watched, [(0, "vibe coding"), (1, "vibe coding"), (2, "vibe coding")])
        client.drag_from_to.assert_called_once()
        # Verify the tile tap landed inside Posts grid (y >= 0.38 * 852) rather than top Accounts row
        tapped_y = client.tap.call_args.args[1]
        self.assertGreaterEqual(tapped_y, 852 * 0.38)
        self.assertLessEqual(tapped_y, 852 * 0.47)
        self.assertEqual(gesture.swipe_next_video.call_count, 2)

    @patch("time.sleep", return_value=None)
    def test_search_seeding_recovers_if_tap_accidentally_opens_profile(self, _mock_sleep):
        trainer = NicheTrainer(target_keywords=["vibe coding"], seed_terms=["vibe coding"], platform="instagram")
        client = MagicMock()
        gesture = MagicMock()
        gesture.screen_width = 393
        gesture.screen_height = 852
        dm = MagicMock()
        dm.get_screen.return_value = self.img

        detector = MagicMock()
        detector.ocr = MagicMock()
        detector.ocr.extract_header_text.return_value = "vibe coding"
        detector.ocr.extract_text.return_value = "vibe coding"
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_instagram_open.return_value = (True, ["reels"])
        detector.detect_screen_state.side_effect = [
            ("feed", ["reels"]),
            ("search", ["ig_explore_grid"]),
            ("feed", ["reels"]),
        ]
        detector.is_search_page_open.side_effect = [
            (True, ["ig_explore_grid"]),  # Step 1
            (False, []),                  # Step 4 attempt 1 guard
        ]
        detector.is_search_results_open.return_value = (True, ["for you", "accounts"])
        detector.is_search_video_open.side_effect = [
            (False, []),                  # Attempt 1 landed on profile!
            (True, ["search_reel_active"]),  # Attempt 2 opened real video
        ]
        detector.is_profile_page_open.side_effect = [
            (True, ["author_profile"]),   # Attempt 1 profile guard triggers
        ]
        detector.is_wrong_feed_tab.return_value = (False, [])
        detector.compute_visual_difference.return_value = (0.40, True)  # Even with motion diff, profile guard must win
        detector.find_button_coordinate.side_effect = [(0.45, 0.08), None]
        detector.analyze_search_results_layout.side_effect = [
            {"ready_to_tap": True, "needs_scroll": False, "tap_y_range": (0.28, 0.36), "posts_header_y": None, "body_obs_count": 10},
            {"ready_to_tap": True, "needs_scroll": False, "tap_y_range": (0.28, 0.36), "posts_header_y": None, "body_obs_count": 10},
            {"ready_to_tap": True, "needs_scroll": False, "tap_y_range": (0.28, 0.36), "posts_header_y": None, "body_obs_count": 10},
            {"ready_to_tap": True, "needs_scroll": False, "tap_y_range": (0.40, 0.49), "posts_header_y": 0.32, "body_obs_count": 10},
        ]

        watched = []
        ok = trainer.perform_search_seeding(
            client=client,
            gesture=gesture,
            term="vibe coding",
            videos_to_watch=2,
            device_manager=dm,
            detector=detector,
            video_handler=lambda idx, total, t: (watched.append((idx, t)) or {}),
            post_swipe_pause_range=(0.0, 0.0),
        )
        self.assertTrue(ok)
        self.assertEqual(watched, [(0, "vibe coding"), (1, "vibe coding")])
        gesture.tap_profile_back.assert_called_once()
        client.drag_from_to.assert_called_once()

    @patch("time.sleep", return_value=None)
    def test_search_seeding_aborts_if_only_accounts_and_no_posts(self, _mock_sleep):
        trainer = NicheTrainer(target_keywords=["vibe coding"], seed_terms=["vibe coding"], platform="instagram")
        client = MagicMock()
        gesture = MagicMock()
        gesture.screen_width = 393
        gesture.screen_height = 852
        dm = MagicMock()
        dm.get_screen.return_value = self.img

        detector = MagicMock()
        detector.ocr = MagicMock()
        detector.ocr.extract_header_text.return_value = "vibe coding"
        detector.ocr.extract_text.return_value = "vibe coding"
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_instagram_open.return_value = (True, ["reels"])
        detector.detect_screen_state.side_effect = [
            ("feed", ["reels"]),
            ("search", ["ig_explore_grid"]),
        ]
        detector.is_search_page_open.return_value = (True, ["ig_explore_grid"])
        detector.is_search_results_open.return_value = (True, ["for you", "accounts"])
        detector.is_wrong_feed_tab.return_value = (False, [])
        detector.find_button_coordinate.side_effect = [(0.45, 0.08), None]
        detector.compute_visual_difference.return_value = (0.0, False)  # hit scroll end immediately
        detector.analyze_search_results_layout.return_value = {
            "has_accounts_section": True,
            "accounts_header_y": 0.22,
            "posts_header_y": None,
            "account_row_count": 3,
            "ready_to_tap": False,
            "needs_scroll": True,
            "tap_y_range": (0.28, 0.36),
            "reason": "accounts_section_above_posts",
        }

        recover_fn = MagicMock(return_value=(True, "feed"))
        ok = trainer.perform_search_seeding(
            client=client,
            gesture=gesture,
            term="vibe coding",
            videos_to_watch=2,
            device_manager=dm,
            detector=detector,
            recover_to_feed_fn=recover_fn,
        )
        self.assertFalse(ok)
        recover_fn.assert_called_once()
        client.drag_from_to.assert_called_once()

    @patch("time.sleep", return_value=None)
    def test_search_seeding_from_explore_video_backs_to_search_and_returns_to_explore_video(self, _mock_sleep):
        trainer = NicheTrainer(target_keywords=["supabase"], seed_terms=["Supabase"], platform="instagram")
        client = MagicMock()
        gesture = MagicMock()
        gesture.screen_width = 393
        gesture.screen_height = 852
        dm = MagicMock()
        dm.get_screen.return_value = self.img

        detector = MagicMock()
        detector.ocr = MagicMock()
        detector.ocr.extract_header_text.return_value = "Supabase"
        detector.ocr.extract_text.return_value = "Supabase"
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_instagram_open.return_value = (True, ["search_reel_active"])
        detector.detect_screen_state.side_effect = [
            ("search_video", ["search_reel_active"]),   # Step 0: currently in Explore video player
            ("search", ["ig_explore_grid"]),            # Step 1: after tap_profile_back()
            ("search_video", ["search_reel_active"]),   # Step 6.1: still in seed video -> tap_profile_back()
            ("search", ["for you", "search_results"]),  # Step 6.2: seed search results -> tap_profile_back()
            ("search", ["ig_explore_grid"]),            # Step 6.3: Explore grid -> tap_reels_tab()
            ("feed", ["reels"]),                        # Step 6.4: back on Reels tab!
        ]
        detector.is_search_page_open.return_value = (True, ["ig_explore_grid"])
        detector.is_search_results_open.return_value = (True, ["for you", "accounts"])
        detector.is_search_video_open.return_value = (True, ["search_reel_active"])
        detector.is_wrong_feed_tab.return_value = (False, [])
        detector.find_button_coordinate.side_effect = [(0.45, 0.08), None]
        detector.analyze_search_results_layout.return_value = {
            "ready_to_tap": True,
            "needs_scroll": False,
            "tap_y_range": (0.28, 0.36),
            "posts_header_y": None,
            "body_obs_count": 10,
        }

        watched = []
        ok = trainer.perform_search_seeding(
            client=client,
            gesture=gesture,
            term="Supabase",
            videos_to_watch=2,
            device_manager=dm,
            detector=detector,
            video_handler=lambda idx, total, t: (watched.append((idx, t)) or {}),
            post_swipe_pause_range=(0.0, 0.0),
        )
        self.assertTrue(ok)
        self.assertEqual(watched, [(0, "Supabase"), (1, "Supabase")])
        # Step 1 backed out via tap_profile_back instead of tapping explore_tab
        gesture.tap_explore_tab.assert_not_called()
        gesture.tap_reels_tab.assert_called_once()
        self.assertEqual(gesture.tap_profile_back.call_count, 3)

    @patch("time.sleep", return_value=None)
    def test_instagram_account_switcher_top_left_handle(self, _mock_sleep):
        dm = MagicMock()
        dm.get_screen.return_value = self.img
        dm.client.get_window_size.return_value = (393, 852)
        gesture = MagicMock()
        gesture.screen_width = 393
        gesture.screen_height = 852

        ocr = MagicMock()
        ocr.extract_observations.side_effect = [
            [("Reels", 0.16, 0.07, 0.14, 0.03)],  # on feed
            [("first_ig_acct", 0.24, 0.075, 0.24, 0.03), ("42 posts", 0.40, 0.20, 0.20, 0.03)],  # profile
            [("first_ig_acct", 0.30, 0.60, 0.30, 0.04), ("second_ig_acct", 0.30, 0.72, 0.30, 0.04)],  # sheet
        ]

        recover_fn = MagicMock(return_value=(True, "feed"))
        switcher = AccountSwitcher(
            device_manager=dm,
            gesture=gesture,
            ocr=ocr,
            recover_to_feed_fn=recover_fn,
            platform="instagram",
        )
        ok, msg = switcher.switch_to_account("second_ig_acct")
        self.assertTrue(ok)
        self.assertIn("second_ig_acct", msg)
        recover_fn.assert_called_once()

        # Starting on Instagram Home page ('For you' / 'Your story') must tap Profile tab first
        gesture.tap_at.reset_mock()
        ocr.extract_observations.side_effect = [
            [("For you", 0.18, 0.075, 0.18, 0.03), ("Your story", 0.14, 0.18, 0.18, 0.02)],  # Home page
            [("first_ig_acct", 0.24, 0.075, 0.24, 0.03), ("Edit profile", 0.28, 0.34, 0.22, 0.03)],  # Profile
            [("first_ig_acct", 0.30, 0.60, 0.30, 0.04), ("second_ig_acct", 0.30, 0.72, 0.30, 0.04)],  # Sheet
        ]
        ok_home, _ = switcher.switch_to_account("second_ig_acct")
        self.assertTrue(ok_home)
        # First tap must be the bottom-right Profile tab (~0.90*w, ~0.935*h), NOT top-left 'For you'
        first_tap_x, first_tap_y = gesture.tap_at.call_args_list[0].args
        self.assertAlmostEqual(first_tap_x / 393.0, 0.90, delta=0.03)
        self.assertAlmostEqual(first_tap_y / 852.0, 0.935, delta=0.03)


class TestMultiPlatformDBSchedulerAndWebAPI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "multi_plat.db")
        self.cfg = {
            "device": {"wda_url": "http://localhost:8100", "bundle_id": "com.zhiliaoapp.musically"},
            "warming": {"mode": "search_first", "stage_override": "auto", "fyp_ocr_enabled": False},
            "niche": {"seed_terms": ["vesc"], "target_keywords": ["vesc"]},
            "safety": {"max_daily_videos": 150, "max_daily_likes": 35, "screenshot_dir": self.temp_dir},
            "scheduler": {"enabled": True, "session_duration_min": 12, "session_duration_max": 12, "start_jitter_minutes": 0, "windows": {"morning": ["09:00", "13:00"]}},
        }
        self.app = None

    def tearDown(self):
        if self.app is not None:
            self.app.state.fleet_manager.stop_schedulers()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_legacy_db_migration_and_platform_filtering(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE accounts (
                account_id TEXT PRIMARY KEY, device_id TEXT NOT NULL, handle TEXT NOT NULL,
                display_name TEXT DEFAULT '', config_overrides TEXT DEFAULT '{}', enabled INTEGER DEFAULT 1,
                sort_order INTEGER DEFAULT 0, last_warmed_at TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
        """)
        conn.execute("""
            CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY, device_id TEXT DEFAULT 'default', account_id TEXT DEFAULT 'default',
                start_time TEXT NOT NULL, end_time TEXT, duration_seconds INTEGER DEFAULT 0, state TEXT NOT NULL,
                videos_watched INTEGER DEFAULT 0, likes_count INTEGER DEFAULT 0, favorites_count INTEGER DEFAULT 0,
                comments_viewed INTEGER DEFAULT 0, follows_count INTEGER DEFAULT 0, session_follow_target INTEGER DEFAULT 0,
                ads_skipped INTEGER DEFAULT 0, lives_skipped INTEGER DEFAULT 0, niche_matched_count INTEGER DEFAULT 0,
                niche_match_rate REAL DEFAULT 0.0, target_keywords TEXT DEFAULT '[]', exit_reason TEXT DEFAULT ''
            );
        """)
        conn.commit()
        conn.close()

        db = SessionDatabase(db_path=self.db_path)
        db.upsert_device("dev1", "iPhone")
        tt = db.create_account("dev1", handle="tt_one", platform="tiktok")
        ig = db.create_account("dev1", handle="ig_one", platform="instagram")
        self.assertEqual(tt["platform"], "tiktok")
        self.assertEqual(ig["platform"], "instagram")

        db.create_session("s_tt", device_id="dev1", account_id=tt["account_id"], platform="tiktok")
        db.finalize_session("s_tt", 60, 10, 2, 0, 0, 0, 0, 0, 4, state="STOPPED")
        db.create_session("s_ig", device_id="dev1", account_id=ig["account_id"], platform="instagram")
        db.finalize_session("s_ig", 90, 8, 1, 1, 0, 0, 0, 0, 5, state="STOPPED")

        self.assertEqual(len(db.get_sessions(platform="instagram")), 1)
        self.assertEqual(db.get_sessions(platform="instagram")[0]["session_id"], "s_ig")
        self.assertEqual(len(db.get_sessions(platform="tiktok")), 1)

        analytics = AnalyticsEngine(db)
        ig_sum = analytics.get_summary_metrics(platform="instagram")
        self.assertEqual(ig_sum["lifetime"]["total_sessions"], 1)
        self.assertEqual(ig_sum["lifetime"]["total_videos_watched"], 8)

    def test_mixed_platform_web_api_and_scheduler(self):
        db = SessionDatabase(db_path=self.db_path)
        mock_dm = MagicMock()
        mock_dm.get_screen.return_value = Image.new("RGB", (393, 852), (30, 30, 30))
        self.app = create_app(config=self.cfg, device_manager=mock_dm, db=db)
        client = TestClient(self.app)

        plats = client.get("/api/platforms").json()["platforms"]
        self.assertEqual([p["id"] for p in plats], ["tiktok", "instagram", "youtube", "threads"])

        res_create = client.post(
            "/api/devices/default/accounts",
            json={"handle": "my_ig_brand", "platform": "instagram"},
        )
        self.assertEqual(res_create.status_code, 200)
        ig_acct = res_create.json()["account"]
        self.assertEqual(ig_acct["platform"], "instagram")

        # Scheduler spaces mixed TikTok + Instagram accounts on the same phone
        devs = client.get("/api/devices").json()["devices"]
        upcoming = devs[0]["scheduler"]["upcoming"]
        self.assertEqual(len(upcoming), 2)
        self.assertEqual({s["platform"] for s in upcoming}, {"tiktok", "instagram"})

        # Syncing worker to Instagram account updates runner & detector
        client.post(f"/api/devices/default/actions/test-tags?account_id={ig_acct['account_id']}")
        worker = self.app.state.fleet_manager.get_worker("default")
        self.assertEqual(worker.runner.platform, "instagram")
        self.assertIsInstance(worker.runner.detector, InstagramScreenDetector)

        # Niche expander prompt adapts to Instagram
        prompt_res = client.get(f"/api/niche/curated-ocr-prompt?account_id={ig_acct['account_id']}").json()
        self.assertIn("Instagram Reels", prompt_res["prompt"])

        # CSV export includes Platform column
        db.create_session("s_ig_api", device_id="default", account_id=ig_acct["account_id"], platform="instagram")
        db.finalize_session("s_ig_api", 45, 5, 1, 1, 0, 0, 0, 0, 3, state="STOPPED")
        sess_res = client.get("/api/sessions?platform=instagram").json()
        self.assertEqual(len(sess_res["sessions"]), 1)
        csv_res = client.get("/api/sessions/export/download?format=csv&platform=instagram")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("Platform", csv_res.text)
        self.assertIn("instagram", csv_res.text)

    def test_live_calibration_regressions(self):
        # 1. Post-Save "Add to collection" modal must classify as more_sheet for auto-dismissal
        det_col = InstagramScreenDetector(
            ocr=FakeOCR(
                text="Add to collection New collection Saved Private View all",
                observations=[
                    ("Add to collection", 0.25, 0.62, 0.30, 0.03),
                    ("New collection", 0.80, 0.62, 0.22, 0.03),
                    ("Saved", 0.25, 0.70, 0.14, 0.03),
                ],
            )
        )
        col_open, col_markers = det_col.is_more_sheet_open(Image.new("RGB", (414, 896), (20, 20, 20)))
        self.assertTrue(col_open)
        self.assertIn(r"\badd to collection\b", col_markers)

        # 2. Search Reel displays "Add comment..." (without "a") in 2026 IG UI
        det_sv = InstagramScreenDetector(
            ocr=FakeOCR(
                text="scooterflash.de Follow Add comment...",
                header_text="",
                observations=[
                    ("scooterflash.de", 0.24, 0.82, 0.25, 0.03),
                    ("Follow", 0.50, 0.82, 0.12, 0.03),
                    ("Add comment...", 0.22, 0.945, 0.28, 0.03),
                ],
            )
        )
        sv_open, sv_markers = det_sv.is_search_video_open(Image.new("RGB", (414, 896), (20, 20, 20)))
        self.assertTrue(sv_open)
        self.assertEqual(sv_markers, ["search_reel_active"])

    def test_single_account_per_platform_skips_in_app_switch(self):
        db = SessionDatabase(db_path=self.db_path)
        db.upsert_device("dev_single", "iPhone XS")
        tt = db.create_account("dev_single", handle="tt_main", platform="tiktok")
        db.set_device_active_account("dev_single", tt["account_id"])
        ig = db.create_account("dev_single", handle="ig_main", platform="instagram")

        fm = FleetManager(
            base_config=self.cfg,
            config_path=os.path.join(self.temp_dir, "cfg.yaml"),
            db=db,
        )
        worker = fm.ensure_worker("dev_single")
        worker.switcher.switch_to_account = MagicMock(return_value=(True, "switched"))
        worker.runner.start = MagicMock(return_value=True)
        worker.runner.wda.terminate_app = MagicMock(return_value=True)

        ok, _msg = fm.start_account_session("dev_single", account_id=ig["account_id"], duration_minutes=1)
        self.assertTrue(ok)
        worker.switcher.switch_to_account.assert_not_called()
        worker.runner.start.assert_called_once()

    def test_find_comment_icon_coords_real_screenshots_and_ocr_fallback(self):
        det = InstagramScreenDetector(FakeOCR(text="", observations=[]))
        root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

        std_path = os.path.join(root_dir, "logs", "captchas", "captcha_alert_20261127_121339.png")
        if os.path.isfile(std_path):
            with Image.open(std_path) as im:
                coords = det.find_comment_icon_coords(im)
                self.assertIsNotNone(coords)
                nx, ny = coords[0] / im.size[0], coords[1] / im.size[1]
                self.assertGreaterEqual(nx, 0.89)
                self.assertLessEqual(nx, 0.96)
                self.assertGreaterEqual(ny, 0.555)
                self.assertLessEqual(ny, 0.590)

        shifted_path = os.path.join(root_dir, "logs", "captchas", "captcha_alert_20261127_131730.png")
        if os.path.isfile(shifted_path):
            with Image.open(shifted_path) as im:
                coords_shifted = det.find_comment_icon_coords(im)
                self.assertIsNotNone(coords_shifted)
                nx_s, ny_s = coords_shifted[0] / im.size[0], coords_shifted[1] / im.size[1]
                self.assertGreaterEqual(nx_s, 0.89)
                self.assertLessEqual(nx_s, 0.96)
                self.assertGreaterEqual(ny_s, 0.500)
                self.assertLessEqual(ny_s, 0.538)

        # OCR right-edge numeric counter fallback on blank canvas (shifted Reels metrics)
        blank = Image.new("RGB", (393, 852), (25, 25, 25))
        det_ocr = InstagramScreenDetector(
            FakeOCR(
                text="12.4K 342",
                observations=[
                    ("12.4K", 0.92, 0.48, 0.05, 0.02),
                    ("342", 0.92, 0.552, 0.04, 0.02),
                ],
            )
        )
        fb = det_ocr.find_comment_icon_coords(blank)
        self.assertIsNotNone(fb)
        self.assertAlmostEqual(fb[0] / 393.0, 0.922, delta=0.01)
        self.assertAlmostEqual(fb[1] / 852.0, 0.519, delta=0.01)

    def test_tall_and_german_comment_sheet_detection_and_cta_rejection(self):
        img = Image.new("RGB", (393, 852), (25, 25, 25))

        # 1. Tall Instagram comment sheet header at cy=0.14
        det_tall = InstagramScreenDetector(
            FakeOCR(
                text="Comments Add a comment for creator_name",
                observations=[
                    ("Comments", 0.50, 0.14, 0.22, 0.03),
                    ("Add a comment for creator_name", 0.45, 0.90, 0.65, 0.03),
                ],
            )
        )
        is_open_tall, hits_tall = det_tall.is_comment_section_open(img)
        self.assertTrue(is_open_tall)
        self.assertIn("comments_header", hits_tall)

        # 2. German locale Instagram comment sheet
        det_de = InstagramScreenDetector(
            FakeOCR(
                text="Kommentare Antworten Add a comment for user_de",
                observations=[
                    ("Kommentare", 0.50, 0.18, 0.28, 0.03),
                    ("Antworten", 0.30, 0.45, 0.18, 0.02),
                    ("Add a comment for user_de", 0.45, 0.90, 0.62, 0.03),
                ],
            )
        )
        is_open_de, hits_de = det_de.is_comment_section_open(img)
        self.assertTrue(is_open_de)
        self.assertIn("comments_header", hits_de)
        self.assertIn(r"\bantworten\b", hits_de)

        # 3. Playing Reel caption CTA + bottom 'Add a comment...' must still be rejected
        det_cta = InstagramScreenDetector(
            FakeOCR(
                text='Comment "App" for the full guide Add a comment...',
                observations=[
                    ('Comment "App" for the full guide', 0.45, 0.85, 0.72, 0.03),
                    ("Add a comment...", 0.28, 0.945, 0.32, 0.03),
                ],
            )
        )
        self.assertFalse(det_cta.is_comment_section_open(img)[0])

    def test_instagram_open_and_close_comments_verified_and_test_comment_prepares_feed(self):
        import copy

        cfg = copy.deepcopy(self.cfg)
        runner = SessionRunner(config=cfg, platform="instagram")
        runner.wda = MagicMock()
        runner.wda.dismiss_keyboard.return_value = True
        runner.wda.tap.return_value = True
        runner.wda.swipe.return_value = True
        runner.wda.press_and_drag_with_velocity.return_value = True

        blank = Image.new("RGB", (393, 852), (25, 25, 25))
        runner.device_manager = MagicMock()
        runner.device_manager.get_screen.return_value = blank

        runner.driver = MagicMock()
        runner.driver.is_feed_state.return_value = False
        runner.driver.prepare_session_feed.return_value = True

        runner.detector = MagicMock()
        runner.detector.detect_screen_state.return_value = ("feed_wrong_tab", ["home"])
        runner.detector.find_comment_icon_coords.return_value = (362.0, 488.0)
        runner.detector.is_comment_input_open.return_value = (False, [])
        runner.detector.is_comment_section_open.side_effect = [
            (False, []),
            (True, ["comments_header"]),
        ]
        runner.detector.is_share_sheet_open.return_value = (False, [])
        runner.detector.is_more_sheet_open.return_value = (False, [])

        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.gesture.tap_comments_icon.return_value = True

        with patch("src.engine.session_runner.time.sleep", return_value=None):
            ok_open = runner.open_comments_verified(max_retries=3)

        self.assertTrue(ok_open)
        runner.driver.prepare_session_feed.assert_called_once_with(runner)
        self.assertEqual(runner.gesture.tap_comments_icon.call_count, 2)
        first_call = runner.gesture.tap_comments_icon.call_args_list[0]
        second_call = runner.gesture.tap_comments_icon.call_args_list[1]
        self.assertEqual(first_call.kwargs, {"x": 362.0, "y": 488.0})
        self.assertAlmostEqual(second_call.kwargs["y"] / 852.0, 0.519, delta=0.005)

        # Verify close_comments_verified attempt 3 on Instagram drags down from handle (not TikTok X)
        runner.detector.is_comment_section_open.side_effect = [
            (True, ["comments_header"]),
            (True, ["comments_header"]),
            (False, []),
        ]
        runner.wda.tap.reset_mock()
        runner.wda.press_and_drag_with_velocity.reset_mock()
        with patch("src.engine.session_runner.time.sleep", return_value=None):
            ok_close = runner.close_comments_verified(max_retries=3)

        self.assertTrue(ok_close)
        runner.wda.press_and_drag_with_velocity.assert_called_once()
        drag_args = runner.wda.press_and_drag_with_velocity.call_args.args
        self.assertAlmostEqual(drag_args[1] / 852.0, 0.16, delta=0.01)
        self.assertAlmostEqual(drag_args[3] / 852.0, 0.86, delta=0.01)
        # Should NOT tap TikTok's (0.941*w, 0.347*h) X button
        tap_coords = [(c.args[0] / 393.0, c.args[1] / 852.0) for c in runner.wda.tap.call_args_list]
        self.assertFalse(any(abs(tx - 0.941) < 0.02 and abs(ty - 0.347) < 0.02 for tx, ty in tap_coords))

    def test_web_action_test_comment_prepares_session_feed(self):
        from fastapi.testclient import TestClient

        db = SessionDatabase(db_path=self.db_path)
        mock_dm = MagicMock()
        mock_dm.get_screen.return_value = Image.new("RGB", (393, 852), (25, 25, 25))
        app = create_app(config=self.cfg, device_manager=mock_dm, db=db)
        client = TestClient(app)
        db.upsert_device("default", "iPhone Test")
        ig = db.create_account("default", handle="ig_comment_test", platform="instagram")
        worker = app.state.fleet_manager.ensure_worker("default")
        worker.runner.ensure_app_open = MagicMock(return_value=True)
        worker.runner.open_comments_verified = MagicMock(return_value=True)
        worker.runner.close_comments_verified = MagicMock(return_value=True)
        worker.runner.device_manager.connect_wda = MagicMock(return_value=True)
        worker.runner.device_manager.get_screen_dimensions = MagicMock(return_value=(393, 852))
        worker.runner.wda.session_id = "test-session"

        with patch("src.web.app.time.sleep", return_value=None), patch(
            "src.platforms.instagram.driver.InstagramDriver.prepare_session_feed",
            return_value=True,
        ) as mock_prep:
            res = client.post(f"/api/devices/default/actions/test-comment?account_id={ig['account_id']}")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["opened"])
        self.assertTrue(body["closed"])
        mock_prep.assert_called_once_with(worker.runner)
        worker.runner.open_comments_verified.assert_called_once()
        worker.runner.close_comments_verified.assert_called_once()

    def test_ad_page_detection_across_instagram_and_tiktok_with_false_positive_guards(self):
        from PIL import ImageDraw
        from src.vision.detector import ScreenDetector

        # 1. White-background ad webpage with domain URL in top chrome -> 'ad_page' on both IG and TikTok
        white_ad = Image.new("RGB", (393, 852), (255, 255, 255))
        draw = ImageDraw.Draw(white_ad)
        draw.rectangle([20, 140, 370, 340], fill=(30, 100, 220))
        draw.rectangle([30, 400, 330, 440], fill=(40, 40, 40))

        ocr_url = FakeOCR(
            text="Done AA shop.example.com Claim Offer Today",
            observations=[
                ("Done", 0.10, 0.075, 0.10, 0.02),
                ("AA", 0.34, 0.075, 0.06, 0.02),
                ("shop.example.com", 0.56, 0.075, 0.35, 0.02),
                ("Claim Offer Today", 0.50, 0.45, 0.50, 0.04),
            ],
        )
        self.assertEqual(InstagramScreenDetector(ocr_url).detect_screen_state(white_ad)[0], "ad_page")
        self.assertEqual(ScreenDetector(ocr_url).detect_screen_state(white_ad)[0], "ad_page")

        # 2. White-background cookie/checkout landing page even without top URL bar -> 'ad_page'
        ocr_cookie = FakeOCR(
            text="Alle akzeptieren Datenschutz Impressum 29,99 € In den Warenkorb",
            observations=[
                ("Alle akzeptieren", 0.50, 0.58, 0.45, 0.04),
                ("Datenschutz", 0.30, 0.85, 0.25, 0.02),
                ("29,99 €", 0.50, 0.42, 0.20, 0.03),
            ],
        )
        self.assertEqual(InstagramScreenDetector(ocr_cookie).detect_screen_state(white_ad)[0], "ad_page")

        # 3. Rendered white ad webpage with generic promo copy (no explicit keyword) -> 'ad_page' via white_webview
        ocr_generic = FakeOCR(
            text="Summer Collection 50% Off Everything",
            observations=[
                ("Summer Collection", 0.50, 0.45, 0.60, 0.04),
                ("50% Off Everything", 0.50, 0.55, 0.55, 0.03),
            ],
        )
        self.assertEqual(InstagramScreenDetector(ocr_generic).detect_screen_state(white_ad)[0], "ad_page")

        # 4. iOS App Store install sheet -> 'ad_page'
        ocr_store = FakeOCR(
            text="App Store In-App Purchases GET Ratings Developer",
            observations=[
                ("App Store", 0.50, 0.35, 0.30, 0.03),
                ("In-App Purchases", 0.45, 0.52, 0.35, 0.02),
                ("GET", 0.82, 0.45, 0.14, 0.03),
            ],
        )
        self.assertEqual(InstagramScreenDetector(ocr_store).detect_screen_state(white_ad)[0], "ad_page")

        # 5. Bright white Reel WITH right sidebar metrics and dark bottom bar must NOT trigger 'ad_page'
        bright_reel = Image.new("RGB", (393, 852), (250, 250, 250))
        draw_r = ImageDraw.Draw(bright_reel)
        draw_r.rectangle([0, 770, 393, 852], fill=(15, 15, 15))
        ocr_reel = FakeOCR(
            text="creator_white Follow Add comment...",
            observations=[
                ("12.4K", 0.922, 0.528, 0.08, 0.02),
                ("342", 0.922, 0.604, 0.06, 0.02),
                ("creator_white", 0.22, 0.82, 0.24, 0.03),
                ("Add comment...", 0.25, 0.945, 0.30, 0.03),
            ],
        )
        self.assertNotEqual(InstagramScreenDetector(ocr_reel).detect_screen_state(bright_reel)[0], "ad_page")

        # 6. Pure blank white test canvas without web/ad cues -> 'transition', NOT 'ad_page'
        blank_white = Image.new("RGB", (393, 852), "white")
        ocr_blank = FakeOCR(text="", observations=[])
        self.assertEqual(InstagramScreenDetector(ocr_blank).detect_screen_state(blank_white)[0], "transition")

    def test_ad_page_recovery_periodic_guard_and_pre_swipe_guard(self):
        import copy

        cfg = copy.deepcopy(self.cfg)
        runner = SessionRunner(config=cfg, platform="instagram")
        runner.wda = MagicMock()
        runner.wda.tap.return_value = True
        runner.wda.swipe.return_value = True
        runner.wda.press_and_drag_with_velocity.return_value = True
        runner.wda.launch_app.return_value = True
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 393
        runner.gesture.screen_height = 852
        runner.detector = MagicMock()
        runner.detector.find_button_coordinate.side_effect = [(0.10, 0.075), None, None]

        blank = Image.new("RGB", (393, 852), (255, 255, 255))

        # Step 1: taps OCR-detected 'Done' / 'Fertig'
        desc1 = runner.driver.recover_step_action(runner, "ad_page", ["in_app_browser_url"], blank, step=1)
        self.assertIn("Tapping OCR close button", desc1)
        runner.wda.tap.assert_called_with(0.10 * 393, 0.075 * 852)

        # Step 2: drags down top browser sheet + taps close
        desc2 = runner.driver.recover_step_action(runner, "ad_page", ["in_app_browser_url"], blank, step=2)
        self.assertIn("Dragging in-app browser sheet", desc2)
        runner.wda.press_and_drag_with_velocity.assert_called_once()

        # Step 3: when app left foreground (external Safari/App Store), relaunches Instagram
        runner.wda.is_app_foreground.return_value = False
        desc3 = runner.driver.recover_step_action(runner, "ad_page", ["app_store_sheet"], blank, step=3)
        self.assertIn("Relaunching Instagram", desc3)
        runner.wda.launch_app.assert_called_with(runner.profile.bundle_id)

        # Periodic guard recovers even in 'search' context on 'ad_page'
        runner.device_manager = MagicMock()
        runner.device_manager.get_screen.return_value = blank
        runner.detector.detect_screen_state.return_value = ("ad_page", ["white_ad_webview"])
        runner.detector.check_for_captcha.return_value = False
        runner.recover_to_feed = MagicMock(return_value=(True, "feed"))
        with patch("src.engine.session_runner.time.sleep", return_value=None):
            res_guard = runner._run_periodic_guard(context="search")
        self.assertEqual(res_guard, "recovered")
        runner.recover_to_feed.assert_called_once()

        # swipe_next_video_verified detects 'ad_page' prior to swiping and recovers first
        runner.recover_to_feed.reset_mock()
        runner.detector.is_transition_frame.return_value = False
        runner.detector.extract_sidebar_metrics.return_value = {}
        runner.detector.extract_content_signature.return_value = ""
        runner.detector.did_video_change.return_value = (True, "Visual changed")
        with patch("src.engine.session_runner.time.sleep", return_value=None):
            changed, _ = runner.swipe_next_video_verified(max_retries=1)
        self.assertTrue(changed)
        runner.recover_to_feed.assert_called_once()

    def test_step_1_open_search_recovers_from_ad_page_and_reels_ad_not_search_video(self):
        """
        Regression for fail_20261128_123658_540ec1:
        1. A Reels-tab Ad (no 'Reels | Friends' header, visible 5-tab Reels bottom nav) must NOT
           be classified as 'search_video' (which would make Step 1 tap top-left and click the ad).
        2. If Step 1 still lands on 'ad_page' (e.g. paypal.com in-app browser), attempt 2 closes
           the browser and taps Explore instead of blindly tapping Explore on the webpage.
        3. Visual verifier must not classify a white webpage with text gutters as 'keyboard'.
        """
        from src.platforms.instagram.driver import InstagramDriver
        from src.platforms.instagram.visual_signatures import build_instagram_visual_verifier

        # 1) Reels-tab Ad with visible 5-tab Reels bottom bar -> NOT search_video
        img = Image.new("RGB", (414, 896), (20, 20, 20))
        ad_obs = [
            ("Learn more >", 0.18, 0.74, 0.24, 0.02),
            ("paypalde Follow", 0.30, 0.80, 0.35, 0.02),
            ("3.129", 0.92, 0.70, 0.08, 0.02),
            ("45", 0.92, 0.78, 0.05, 0.02),
            ("Ad", 0.92, 0.87, 0.05, 0.02),
        ]

        class _LocalOCR:
            def extract_text(self, _im):
                return "Learn more paypalde Follow 3.129 45 Ad"

            def extract_header_text(self, _im):
                return ""

            def extract_observations(self, _im):
                return ad_obs

        det = InstagramScreenDetector(_LocalOCR())
        with patch.object(det, "_has_reels_bottom_nav", return_value=True):
            is_sv, _ = det.is_search_video_open(img)
            self.assertFalse(is_sv)
            st, _ = det.detect_screen_state(img)
            self.assertEqual(st, "feed")

        # 2) Step 1 closes ad_page on attempt 2 and opens Explore cleanly
        driver = InstagramDriver()
        client = MagicMock()
        gesture = MagicMock()
        gesture.screen_width = 414
        gesture.screen_height = 896
        dm = MagicMock()
        dm.get_screen.return_value = img

        stage = {"s": "feed"}
        taps = []

        def _client_tap(x, y, **kwargs):
            taps.append((x, y))
            if stage["s"] == "ad_page" and x < 80 and y < 120:
                stage["s"] = "feed"
            return True

        def _tap_explore():
            if stage["s"] == "feed":
                if not any(t[0] < 80 and t[1] < 120 for t in taps):
                    # First Explore tap simulates ad opening
                    stage["s"] = "ad_page"
                else:
                    stage["s"] = "search"
            return True

        client.tap.side_effect = _client_tap
        gesture.tap_explore_tab.side_effect = _tap_explore

        det_mock = MagicMock()
        det_mock.is_homescreen_open.return_value = (False, [])
        det_mock.is_instagram_open.return_value = (True, ["ig_open"])
        det_mock.is_search_results_open.return_value = (False, [])
        det_mock.find_button_coordinate.return_value = None
        det_mock.detect_screen_state.side_effect = lambda _im: (stage["s"], [stage["s"]])
        det_mock.is_search_page_open.side_effect = lambda _im: (stage["s"] == "search", ["explore"] if stage["s"] == "search" else [])

        # Stop immediately after Step 1 succeeds (at start of Step 2)
        step1_done = {"ok": False}

        def _stop_after_step1():
            if stage["s"] == "search" and step1_done["ok"]:
                return True
            return False

        def _on_progress(msg):
            if "verified open" in msg:
                step1_done["ok"] = True

        with patch("src.platforms.instagram.driver.time.sleep", return_value=None):
            driver.perform_search_seeding(
                trainer=None,
                client=client,
                gesture=gesture,
                term="AI agents",
                videos_to_watch=1,
                on_progress=_on_progress,
                stop_checker=_stop_after_step1,
                device_manager=dm,
                detector=det_mock,
            )

        self.assertTrue(step1_done["ok"], "Step 1 should close ad_page and confirm Explore/Search")
        self.assertTrue(any(x < 80 and y < 120 for x, y in taps), f"Expected top-left ad_page close tap, got {taps}")

        # 3) Visual verifier: white webpage with dark text rows must NOT classify as 'keyboard'
        from PIL import ImageDraw

        white_page = Image.new("RGB", (414, 896), (255, 255, 255))
        draw = ImageDraw.Draw(white_page)
        for row_y in range(600, 850, 26):
            draw.rectangle([30, row_y, 350, row_y + 10], fill=(20, 20, 20))
        vis = build_instagram_visual_verifier()
        vres = vis.classify(white_page)
        self.assertNotEqual(vres.state, "keyboard")

    def test_step_1_open_search_localized_search_video_and_comment_overlay_recovery(self):
        """
        Regression for fail_20261129_122654_42737f:
        1. A Russian-locale Explore/Search Reel ('Подписаться' + 'Добавьте комментарий...' + sidebar metrics)
           must classify as 'search_video' (not 'feed' and not 'comments'), while an actual Russian comments
           sheet ('Оставьте комментарий...', 'Ответить') still classifies as 'comments'.
        2. If Step 1 lands on 'comments' or 'comment_input' after attempt 1, attempt 2 must dismiss the
           keyboard/sheet overlay and back out to Explore instead of repeatedly tapping explore_tab.
        """
        from src.platforms.instagram.driver import InstagramDriver

        img = Image.new("RGB", (393, 852), (20, 20, 20))

        # 1a) Russian search_video with bottom 'Добавьте комментарий...' pill -> 'search_video'
        ru_reel_obs = [
            ("243", 0.92, 0.50, 0.08, 0.02),
            ("41", 0.92, 0.58, 0.05, 0.02),
            ("235", 0.92, 0.72, 0.08, 0.02),
            ("77", 0.92, 0.81, 0.05, 0.02),
            ("nova_firewrk...", 0.30, 0.82, 0.30, 0.02),
            ("Подписаться", 0.67, 0.82, 0.25, 0.02),
            ("Добавьте комментарий...", 0.38, 0.94, 0.55, 0.02),
        ]

        class _RuReelOCR:
            def extract_text(self, _im):
                return "243 41 235 77 nova_firewrk... Подписаться Добавьте комментарий..."

            def extract_header_text(self, _im):
                return ""

            def extract_observations(self, _im):
                return ru_reel_obs

        det_reel = InstagramScreenDetector(_RuReelOCR())
        with patch.object(det_reel, "_has_reels_bottom_nav", return_value=False):
            is_comm, _ = det_reel.is_comment_section_open(img)
            self.assertFalse(is_comm)
            is_sv, _ = det_reel.is_search_video_open(img)
            self.assertTrue(is_sv)
            st, _ = det_reel.detect_screen_state(img)
            self.assertEqual(st, "search_video")

        # 1b) Actual Russian comments sheet -> 'comments'
        ru_comm_obs = [
            ("Для вас", 0.14, 0.36, 0.20, 0.02),
            ("Ответить", 0.22, 0.45, 0.18, 0.02),
            ("Оставьте комментарий...", 0.46, 0.93, 0.50, 0.02),
        ]

        class _RuCommentsOCR:
            def extract_text(self, _im):
                return "Для вас Ответить Показать перевод Оставьте комментарий..."

            def extract_header_text(self, _im):
                return ""

            def extract_observations(self, _im):
                return ru_comm_obs

        det_comm = InstagramScreenDetector(_RuCommentsOCR())
        st_comm, _ = det_comm.detect_screen_state(img)
        self.assertEqual(st_comm, "comments")

        # 2) Step 1 recovers from accidental 'comments' / 'comment_input' overlay on attempt 2
        driver = InstagramDriver()
        client = MagicMock()
        gesture = MagicMock()
        gesture.screen_width = 393
        gesture.screen_height = 852
        dm = MagicMock()
        dm.get_screen.return_value = img

        stage = {"s": "feed"}
        taps = []

        def _client_tap(x, y, **kwargs):
            taps.append((x, y))
            # Upper backdrop dismiss tap
            if stage["s"] in ("comments", "comment_input") and y < 220:
                stage["s"] = "search_video"
            return True

        def _tap_explore():
            if stage["s"] == "feed":
                # Simulates tapping bottom comment pill on misclassified search_video
                stage["s"] = "comments"
            return True

        def _tap_back():
            if stage["s"] == "search_video":
                stage["s"] = "search"
            return True

        client.tap.side_effect = _client_tap
        gesture.tap_explore_tab.side_effect = _tap_explore
        gesture.tap_profile_back.side_effect = _tap_back

        det_mock = MagicMock()
        det_mock.is_homescreen_open.return_value = (False, [])
        det_mock.is_instagram_open.return_value = (True, ["ig_open"])
        det_mock.is_search_results_open.return_value = (False, [])
        det_mock._has_reels_bottom_nav.return_value = False
        det_mock.detect_screen_state.side_effect = lambda _im: (stage["s"], [stage["s"]])
        det_mock.is_search_page_open.side_effect = lambda _im: (
            stage["s"] == "search",
            ["explore"] if stage["s"] == "search" else [],
        )

        step1_done = {"ok": False}

        def _stop_after_step1():
            return stage["s"] == "search" and step1_done["ok"]

        def _on_progress(msg):
            if "verified open" in msg:
                step1_done["ok"] = True

        with patch("src.platforms.instagram.driver.time.sleep", return_value=None):
            driver.perform_search_seeding(
                trainer=None,
                client=client,
                gesture=gesture,
                term="frontend development",
                videos_to_watch=1,
                on_progress=_on_progress,
                stop_checker=_stop_after_step1,
                device_manager=dm,
                detector=det_mock,
            )

        self.assertTrue(step1_done["ok"], "Step 1 should dismiss comments overlay and back out to Explore/Search")
        client.dismiss_keyboard.assert_called()
        gesture.tap_profile_back.assert_called_once()
        self.assertTrue(any(y < 220 for _x, y in taps), f"Expected upper backdrop dismiss tap, got {taps}")


if __name__ == "__main__":
    unittest.main()
