import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from PIL import Image
from fastapi.testclient import TestClient

from src.engine.niche_trainer import NicheTrainer
from src.engine.session_runner import SessionRunner, SessionState
from src.engine.warming_strategy import WarmingStrategyResolver
from src.storage.analytics import AnalyticsEngine
from src.storage.session_db import SessionDatabase
from src.web.app import create_app


class TestWarmingStrategyResolver(unittest.TestCase):
    def test_auto_stage_progression_thresholds(self):
        cfg = {"warming": {"mode": "search_first", "stage_override": "auto"}}

        s0 = WarmingStrategyResolver.resolve(cfg, 0)
        self.assertEqual(s0.stage_id, "stage_1_seed")
        self.assertAlmostEqual(s0.search_time_ratio, 0.80)
        self.assertEqual(s0.next_stage_id, "stage_2_blend")
        self.assertEqual(s0.sessions_until_next_stage, 6)

        s5 = WarmingStrategyResolver.resolve(cfg, 5)
        self.assertEqual(s5.stage_id, "stage_1_seed")
        self.assertEqual(s5.sessions_until_next_stage, 1)

        s6 = WarmingStrategyResolver.resolve(cfg, 6)
        self.assertEqual(s6.stage_id, "stage_2_blend")
        self.assertAlmostEqual(s6.search_time_ratio, 0.35)
        self.assertEqual(s6.follow["follows_per_session_min"], 0)
        self.assertEqual(s6.follow["follows_per_session_max"], 1)
        self.assertEqual(s6.next_stage_id, "stage_3_maintain")
        self.assertEqual(s6.sessions_until_next_stage, 10)

        s15 = WarmingStrategyResolver.resolve(cfg, 15)
        self.assertEqual(s15.stage_id, "stage_2_blend")
        self.assertEqual(s15.sessions_until_next_stage, 1)

        s16 = WarmingStrategyResolver.resolve(cfg, 16)
        self.assertEqual(s16.stage_id, "stage_3_maintain")
        self.assertAlmostEqual(s16.search_time_ratio, 0.15)
        self.assertEqual(s16.search_blocks_min, 0)
        self.assertEqual(s16.search_blocks_max, 1)
        self.assertEqual(s16.follow["follows_per_session_min"], 0)
        self.assertEqual(s16.follow["follows_per_session_max"], 1)
        self.assertAlmostEqual(s16.follow["follow_probability_min"], 0.05)
        self.assertAlmostEqual(s16.follow["follow_probability_max"], 0.15)
        self.assertIsNone(s16.next_stage_id)
        self.assertEqual(s16.sessions_until_next_stage, 0)

    def test_manual_stage_override_and_session_plan(self):
        cfg = {"warming": {"mode": "search_first", "stage_override": "stage_3_maintain"}}
        stage = WarmingStrategyResolver.resolve(cfg, 0)
        self.assertEqual(stage.stage_id, "stage_3_maintain")
        self.assertTrue(stage.is_override)
        self.assertEqual(stage.to_dict()["search_ratio_percent"], 15)
        self.assertEqual(stage.to_dict()["fyp_ratio_percent"], 85)
        self.assertEqual(len(stage.to_dict()["all_stages"]), 3)

        plan = WarmingStrategyResolver.compute_session_plan(stage, 20, cfg)
        self.assertEqual(plan["target_search_seconds"], 180)  # 20m * 60s * 0.15
        self.assertGreaterEqual(plan["target_search_blocks"], 0)
        self.assertLessEqual(plan["target_search_blocks"], 1)

    def test_stage_overrides_for_follow_probabilities_dwell_and_zero_search(self):
        cfg = {
            "follow": {"enabled": True, "follows_per_session_min": 1, "follows_per_session_max": 3},
            "probabilities": {"like_niche_min": 0.40, "like_niche_max": 0.50, "like_base_min": 0.05},
            "dwell_time": {"min_seconds": 3.0, "max_seconds": 9.0},
            "warming": {
                "mode": "search_first",
                "stage_override": "stage_2_blend",
                "stages": {
                    "stage_2_blend": {
                        "search_time_ratio": 0.0,
                        "search_blocks_min": 0,
                        "search_blocks_max": 0,
                        "follow": {
                            "enabled": False,
                            "follows_per_session_min": 0,
                            "follows_per_session_max": 0,
                            "follow_probability_min": 0.0,
                            "follow_probability_max": 0.0,
                        },
                        "probabilities": {"like_niche_min": 0.20, "like_niche_max": 0.25},
                        "dwell_time": {"min_seconds": 6.0, "max_seconds": 14.0},
                    }
                },
            },
        }
        stage = WarmingStrategyResolver.resolve(cfg, 0)
        sections = WarmingStrategyResolver.get_effective_runtime_sections(cfg, stage)
        self.assertFalse(sections["follow"]["enabled"])
        self.assertEqual(sections["follow"]["follows_per_session_max"], 0)
        self.assertAlmostEqual(sections["probabilities"]["like_niche_min"], 0.20)
        self.assertAlmostEqual(sections["probabilities"]["like_base_min"], 0.05)  # inherited
        self.assertAlmostEqual(sections["dwell_time"]["min_seconds"], 6.0)
        self.assertAlmostEqual(sections["dwell_time"]["max_seconds"], 14.0)

        plan = WarmingStrategyResolver.compute_session_plan(stage, 15, cfg)
        self.assertEqual(plan["target_search_seconds"], 0)
        self.assertEqual(plan["target_search_blocks"], 0)
        self.assertFalse(plan["follow_enabled"])

    def test_session_runner_applies_stage_follow_target_and_dwell_overrides(self):
        cfg = {
            "device": {"bundle_id": "com.zhiliaoapp.musically", "screen_width": 393, "screen_height": 852},
            "follow": {"enabled": True, "follows_per_session_min": 1, "follows_per_session_max": 1},
            "dwell_time": {"min_seconds": 2.0, "max_seconds": 3.0},
            "warming": {
                "mode": "search_first",
                "stage_override": "stage_1_seed",
                "stages": {
                    "stage_1_seed": {
                        "follow": {
                            "enabled": True,
                            "follows_per_session_min": 4,
                            "follows_per_session_max": 4,
                            "follow_probability_min": 0.8,
                            "follow_probability_max": 0.9,
                        },
                        "dwell_time": {"min_seconds": 11.0, "max_seconds": 12.0},
                    },
                    "stage_3_maintain": {
                        "follow": {
                            "enabled": False,
                            "follows_per_session_min": 0,
                            "follows_per_session_max": 1,
                        },
                    },
                },
            },
        }
        runner = SessionRunner(config=cfg, device_manager=MagicMock(), db=False)
        with patch("threading.Thread"):
            runner.start()
            self.assertEqual(runner.stats.warming_stage, "stage_1_seed")
            self.assertEqual(runner.stats.session_follow_target, 4)
            sampled = runner._sample_dwell_time(is_niche_match=False, is_ad=False)
            self.assertGreaterEqual(sampled, 11.0)
            self.assertLessEqual(sampled, 12.0)
            runner.stop()

        # Switch override to Stage 3 with follow disabled -> follow_target must be 0
        cfg["warming"]["stage_override"] = "stage_3_maintain"
        runner2 = SessionRunner(config=cfg, device_manager=MagicMock(), db=False)
        with patch("threading.Thread"):
            runner2.start()
            self.assertEqual(runner2.stats.warming_stage, "stage_3_maintain")
            self.assertEqual(runner2.stats.session_follow_target, 0)
            runner2.stop()


class TestSearchFirstDatabaseAndAnalytics(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "search_first.db")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_idempotent_legacy_migration_and_seed_stats(self):
        # Create a legacy schema lacking search_videos_watched / source / seed_term
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY,
                start_time TEXT NOT NULL,
                end_time TEXT,
                duration_seconds INTEGER DEFAULT 0,
                state TEXT NOT NULL,
                videos_watched INTEGER DEFAULT 0,
                likes_count INTEGER DEFAULT 0,
                favorites_count INTEGER DEFAULT 0,
                comments_viewed INTEGER DEFAULT 0,
                follows_count INTEGER DEFAULT 0,
                session_follow_target INTEGER DEFAULT 0,
                ads_skipped INTEGER DEFAULT 0,
                lives_skipped INTEGER DEFAULT 0,
                niche_matched_count INTEGER DEFAULT 0,
                niche_match_rate REAL DEFAULT 0.0,
                target_keywords TEXT DEFAULT '[]',
                exit_reason TEXT DEFAULT ''
            );
        """)
        conn.execute("""
            CREATE TABLE video_interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                caption TEXT DEFAULT '',
                matched_keywords TEXT DEFAULT '[]',
                is_niche INTEGER DEFAULT 0,
                is_ad INTEGER DEFAULT 0,
                is_live INTEGER DEFAULT 0,
                dwell_time_seconds REAL DEFAULT 0.0,
                action_liked INTEGER DEFAULT 0,
                action_favorited INTEGER DEFAULT 0,
                action_comment_viewed INTEGER DEFAULT 0,
                action_followed INTEGER DEFAULT 0,
                action_skipped_early INTEGER DEFAULT 0
            );
        """)
        conn.commit()
        conn.close()

        db = SessionDatabase(db_path=self.db_path)
        db.create_session("s1", device_id="dev1", account_id="acc1", warming_stage="stage_1_seed")
        db.log_video_interaction(
            "s1",
            caption="[Search: vesc]",
            matched_keywords=["vesc"],
            is_niche=True,
            dwell_time_seconds=16.0,
            action_liked=True,
            source="search",
            seed_term="vesc",
        )
        db.log_video_interaction(
            "s1",
            caption="",
            matched_keywords=[],
            is_niche=False,
            dwell_time_seconds=6.0,
            action_liked=False,
            source="fyp",
            seed_term="",
        )
        db.finalize_session(
            "s1",
            duration_seconds=120,
            videos_watched=8,
            likes_count=1,
            favorites_count=0,
            comments_viewed=1,
            follows_count=0,
            ads_skipped=0,
            lives_skipped=0,
            niche_matched_count=6,
            state="STOPPED",
            search_videos_watched=6,
            fyp_videos_watched=2,
            search_blocks_completed=1,
            warming_stage="stage_1_seed",
        )

        self.assertEqual(db.get_completed_session_count(account_id="acc1"), 1)
        loaded = db.get_session_by_id("s1")
        self.assertEqual(loaded["search_videos_watched"], 6)
        self.assertEqual(loaded["fyp_videos_watched"], 2)
        self.assertEqual(loaded["warming_stage"], "stage_1_seed")
        self.assertEqual(loaded["videos"][0]["source"], "search")
        self.assertEqual(loaded["videos"][0]["seed_term"], "vesc")

        seed_stats = db.get_seed_term_stats(account_id="acc1")
        self.assertEqual(len(seed_stats), 1)
        self.assertEqual(seed_stats[0]["seed_term"], "vesc")
        self.assertEqual(seed_stats[0]["videos_watched"], 1)

        analytics = AnalyticsEngine(db)
        summary = analytics.get_summary_metrics(account_id="acc1")
        self.assertEqual(summary["lifetime"]["total_search_videos"], 6)
        self.assertEqual(summary["lifetime"]["search_ratio_percent"], 75.0)
        self.assertEqual(summary["warming_health_score"]["mode"], "search_first")
        self.assertEqual(summary["warming_health_score"]["factors"]["niche_alignment"]["mode"], "search_first")
        self.assertIn("Search-seeded", summary["warming_health_score"]["factors"]["niche_alignment"]["details"])


class TestSearchFirstRunnerAndZeroOCRFYP(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db = SessionDatabase(db_path=os.path.join(self.temp_dir, "runner.db"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @patch("time.sleep", return_value=None)
    def test_zero_ocr_fyp_skips_per_video_ocr_and_runs_periodic_guard(self, _mock_sleep):
        cfg = {
            "device": {"bundle_id": "com.zhiliaoapp.musically", "screen_width": 393, "screen_height": 852, "close_app_on_finish": False},
            "vision": {"enabled": True, "recognition_level": "accurate"},
            "warming": {
                "mode": "search_first",
                "fyp_ocr_enabled": False,
                "fyp_guard_every_min_videos": 3,
                "fyp_guard_every_max_videos": 3,
            },
            "niche": {"seed_search_enabled": False, "seed_terms": [], "target_keywords": ["vesc"]},
            "dwell_time": {"min_seconds": 0.01, "max_seconds": 0.01},
            "probabilities": {
                "like_base_min": 0.0, "like_base_max": 0.0,
                "favorite_base_min": 0.0, "favorite_base_max": 0.0,
                "comment_drawer_base_min": 0.0, "comment_drawer_base_max": 0.0,
                "rewatch_swipe_back_min": 0.0, "rewatch_swipe_back_max": 0.0,
                "micro_flick_min": 0.0, "micro_flick_max": 0.0,
                "post_swipe_pause_min_sec": 0.0, "post_swipe_pause_max_sec": 0.0,
            },
            "safety": {"max_daily_videos": 6, "max_daily_likes": 10},
        }
        dm = MagicMock()
        dm.get_screen.return_value = Image.new("RGB", (393, 852), color=(10, 20, 30))
        dm.client.is_alive.return_value = True
        dm.client.get_window_size.return_value = (393, 852)

        runner = SessionRunner(config=cfg, device_manager=dm, db=self.db, device_id="dev1", account_id="acc1")
        runner.ensure_app_open = MagicMock(return_value=True)
        runner.close_app = MagicMock(return_value=True)
        runner.ocr.extract_full_content = MagicMock(return_value=("caption", "full"))
        runner.swipe_next_video_verified = MagicMock(return_value=(True, "ok"))
        runner.gesture.swipe_next_video = MagicMock()
        runner.detector.detect_screen_state = MagicMock(return_value=("feed", ["for you"]))
        runner.detector.check_for_captcha = MagicMock(return_value=False)

        self.db.create_session("sess_zero_ocr", device_id="dev1", account_id="acc1")
        runner.stats.session_id = "sess_zero_ocr"
        runner.stats.state = SessionState.RUNNING

        runner._run_loop(duration_minutes=None)

        # Must watch all 6 videos up to max_daily_videos without per-video OCR or swipe verification
        self.assertEqual(runner.stats.videos_watched, 6)
        self.assertEqual(runner.stats.fyp_videos_watched, 6)
        self.assertEqual(runner.ocr.extract_full_content.call_count, 0)
        self.assertEqual(runner.swipe_next_video_verified.call_count, 0)
        self.assertEqual(runner.gesture.swipe_next_video.call_count, 6)
        # Guard ran once at video 3 (interval = 3)
        self.assertEqual(runner.detector.detect_screen_state.call_count, 1)

    @patch("time.sleep", return_value=None)
    def test_periodic_guard_halts_on_captcha(self, _mock_sleep):
        cfg = {
            "device": {"bundle_id": "com.zhiliaoapp.musically", "screen_width": 393, "screen_height": 852},
            "warming": {"mode": "search_first", "fyp_ocr_enabled": False},
            "safety": {"screenshot_dir": self.temp_dir, "play_sound_on_alert": False, "macos_notification": False},
        }
        dm = MagicMock()
        dm.get_screen.return_value = Image.new("RGB", (393, 852), color=(255, 255, 255))
        runner = SessionRunner(config=cfg, device_manager=dm, db=self.db)
        runner.safety.trigger_alert = MagicMock()
        runner.detector.detect_screen_state = MagicMock(return_value=("popup", ["captcha_or_verification"]))
        runner.detector.check_for_captcha = MagicMock(return_value=True)

        res = runner._run_periodic_guard(context="fyp")
        self.assertEqual(res, "captcha_halted")
        self.assertEqual(runner.stats.state, SessionState.CAPTCHA_HALTED)
        self.assertTrue(runner._stop_event.is_set())
        runner.safety.trigger_alert.assert_called_once()

    @patch("time.sleep", return_value=None)
    def test_search_block_uses_full_engagement_and_logs_search_source(self, _mock_sleep):
        cfg = {
            "device": {"bundle_id": "com.zhiliaoapp.musically", "screen_width": 393, "screen_height": 852},
            "warming": {"mode": "search_first", "fyp_ocr_enabled": False},
            "niche": {"seed_terms": ["vesc"], "target_keywords": ["vesc"], "seed_search_enabled": True},
            "dwell_time": {"min_seconds": 0.01, "max_seconds": 0.01},
            "probabilities": {
                "like_niche_min": 1.0, "like_niche_max": 1.0,
                "double_tap_ratio_min": 1.0, "double_tap_ratio_max": 1.0,
                "favorite_niche_min": 1.0, "favorite_niche_max": 1.0,
                "comment_drawer_niche_min": 0.0, "comment_drawer_niche_max": 0.0,
                "rewatch_swipe_back_min": 0.0, "rewatch_swipe_back_max": 0.0,
                "micro_flick_min": 0.0, "micro_flick_max": 0.0,
                "post_action_pause_min_sec": 0.0, "post_action_pause_max_sec": 0.0,
            },
            "follow": {"enabled": True, "follow_probability_min": 1.0, "follow_probability_max": 1.0, "follows_per_session_min": 1, "follows_per_session_max": 1},
            "safety": {"max_daily_videos": 50, "max_daily_likes": 5, "max_daily_favorites": 5, "max_daily_follows": 1},
        }
        dm = MagicMock()
        dm.get_screen.return_value = None  # Pure gesture path inside NicheTrainer when dm/detector omitted
        runner = SessionRunner(config=cfg, device_manager=dm, db=self.db, device_id="dev1", account_id="acc1")
        self.db.create_session("sess_search_full", device_id="dev1", account_id="acc1", session_follow_target=1)
        runner.stats.session_id = "sess_search_full"
        runner.stats.session_follow_target = 1
        runner.stats.state = SessionState.RUNNING
        runner.gesture.double_tap_like = MagicMock()
        runner.gesture.tap_bookmark_icon = MagicMock()
        runner.gesture.swipe_next_video = MagicMock()
        runner.recover_to_feed = MagicMock(return_value=(True, "feed"))
        runner._perform_profile_follow_sequence = MagicMock(side_effect=lambda kws, return_to_fyp=True: True)

        trainer = NicheTrainer(target_keywords=["vesc"], seed_terms=["vesc"])
        ok = trainer.perform_search_seeding(
            client=runner.wda,
            gesture=runner.gesture,
            term="vesc",
            videos_to_watch=3,
            video_handler=lambda idx, total, term: runner._watch_and_engage_video(
                source="search",
                seed_term=term,
                is_niche=True,
                is_ad=False,
                matched_kws=[term],
                dwell_override=(0.01, 0.01),
                prior_usage={"videos_watched": 0, "likes_count": 0, "favorites_count": 0, "follows_count": 0},
                allow_follow=True,
                allow_rewatch=(idx > 0),
            ),
            post_swipe_pause_range=(0.0, 0.0),
        )

        self.assertTrue(ok)
        self.assertEqual(runner.stats.search_videos_watched, 3)
        self.assertEqual(runner.stats.likes_count, 3)
        self.assertEqual(runner.stats.favorites_count, 3)
        # Blind swipes used inside search stream (2 swipes for 3 videos)
        self.assertEqual(runner.gesture.swipe_next_video.call_count, 2)

        saved = self.db.get_session_by_id("sess_search_full")
        self.assertEqual(len(saved["videos"]), 3)
        for v in saved["videos"]:
            self.assertEqual(v["source"], "search")
            self.assertEqual(v["seed_term"], "vesc")
            self.assertTrue(v["action_liked"])
            self.assertTrue(v["action_favorited"])


class TestSearchFirstWebAPI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db = SessionDatabase(db_path=os.path.join(self.temp_dir, "web_sf.db"))
        self.cfg = {
            "device": {"wda_url": "http://localhost:8100", "bundle_id": "com.zhiliaoapp.musically"},
            "warming": {"mode": "search_first", "stage_override": "auto", "fyp_ocr_enabled": False},
            "niche": {"seed_terms": ["vesc"], "target_keywords": ["vesc"]},
            "safety": {"max_daily_videos": 150, "max_daily_likes": 35, "screenshot_dir": "logs/captchas"},
            "scheduler": {"enabled": False},
        }
        self.cfg_path = os.path.join(self.temp_dir, "test_config.yaml")
        self.app = create_app(config_path=self.cfg_path, config=self.cfg, device_manager=MagicMock(), db=self.db)
        self.client = TestClient(self.app)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_devices_and_analytics_expose_warming_stage(self):
        dev_res = self.client.get("/api/devices").json()
        self.assertTrue(len(dev_res["devices"]) >= 1)
        accts = dev_res["devices"][0]["accounts"]
        self.assertIn("warming_stage", accts[0])
        self.assertEqual(accts[0]["warming_stage"]["stage_id"], "stage_1_seed")
        self.assertEqual(accts[0]["warming_stage"]["search_ratio_percent"], 80)

        ana_res = self.client.get("/api/analytics/summary").json()
        self.assertIn("warming_stage", ana_res)
        self.assertEqual(ana_res["warming_stage"]["stage_id"], "stage_1_seed")
        self.assertIn("top_seed_terms", ana_res)

    def test_per_account_stage_update_clear_overrides_and_workspace_defaults(self):
        # 1. Save custom Stage 1 follow + probabilities override on default account
        r1 = self.client.post(
            "/api/accounts/default/config",
            json={
                "warming": {
                    "stages": {
                        "stage_1_seed": {
                            "search_time_ratio": 0.70,
                            "follow": {
                                "enabled": True,
                                "follows_per_session_min": 3,
                                "follows_per_session_max": 5,
                                "follow_probability_min": 0.65,
                                "follow_probability_max": 0.85,
                            },
                            "probabilities": {"like_niche_min": 0.50, "like_niche_max": 0.65},
                            "dwell_time": {"min_seconds": 5.0, "max_seconds": 12.0},
                        }
                    }
                }
            },
        )
        self.assertEqual(r1.status_code, 200)
        body1 = r1.json()
        self.assertEqual(body1["warming_stage"]["search_ratio_percent"], 70)
        self.assertEqual(body1["warming_stage"]["follow"]["follows_per_session_min"], 3)
        self.assertAlmostEqual(body1["warming_stage"]["probabilities_overrides"]["like_niche_min"], 0.50)

        # 2. Clear probabilities & dwell_time back to {} — stale keys must NOT survive deep_merge
        r2 = self.client.post(
            "/api/accounts/default/config",
            json={
                "warming": {
                    "stages": {
                        "stage_1_seed": {
                            "search_time_ratio": 0.70,
                            "probabilities": {},
                            "dwell_time": {},
                        }
                    }
                }
            },
        )
        self.assertEqual(r2.status_code, 200)
        body2 = r2.json()
        self.assertEqual(body2["warming_stage"]["probabilities_overrides"], {})
        self.assertEqual(body2["warming_stage"]["dwell_time_overrides"], {})

        # 3. Save workspace defaults with apply_to_all_accounts=True -> persists YAML & resets account overrides
        r3 = self.client.post(
            "/api/config/warming-stages",
            json={
                "stages": {
                    "stage_1_seed": {"search_time_ratio": 0.85, "follow": {"follows_per_session_min": 3, "follows_per_session_max": 6}},
                    "stage_2_blend": {"search_time_ratio": 0.25, "follow": {"follows_per_session_min": 0, "follows_per_session_max": 1}},
                    "stage_3_maintain": {"search_time_ratio": 0.10, "search_blocks_min": 0, "search_blocks_max": 1, "follow": {"enabled": False}},
                },
                "apply_to_all_accounts": True,
            },
        )
        self.assertEqual(r3.status_code, 200)
        self.assertTrue(os.path.exists(self.cfg_path))
        self.assertEqual(r3.json()["accounts_updated"], 1)

        # Default account should now inherit the workspace 85% Stage 1 ratio
        cfg_res = self.client.get("/api/accounts/default/config").json()
        self.assertEqual(cfg_res["warming_stage"]["search_ratio_percent"], 85)
        self.assertEqual(cfg_res["warming_stage"]["follow"]["follows_per_session_max"], 6)

        # 4. Customize account again, then call reset endpoint -> back to workspace 85%
        self.client.post(
            "/api/accounts/default/config",
            json={"warming": {"stages": {"stage_1_seed": {"search_time_ratio": 0.60}}}},
        )
        self.assertEqual(self.client.get("/api/accounts/default/config").json()["warming_stage"]["search_ratio_percent"], 60)

        r4 = self.client.post("/api/accounts/default/warming-stages/reset")
        self.assertEqual(r4.status_code, 200)
        self.assertEqual(r4.json()["warming_stage"]["search_ratio_percent"], 85)


class _RegressionFakeOCR:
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


class TestSearchBugFixesRegression(unittest.TestCase):
    def setUp(self):
        self.non_black_img = Image.new("RGB", (414, 896), (30, 30, 30))

    def test_comment_detection_ignores_search_video_bar_and_reply_stickers(self):
        from src.vision.detector import ScreenDetector

        video_text = (
            "Search\n@vesc_rider\n"
            "Ответьте на комментарий пользователя\n"
            "Replying to @user\n"
            "Add comment..."
        )
        video_obs = [
            ("Search", 0.50, 0.075, 0.25, 0.03),
            ("Ответьте на комментарий пользователя", 0.48, 0.24, 0.55, 0.04),
            ("Replying to @user", 0.42, 0.28, 0.35, 0.03),
            ("Add comment...", 0.25, 0.949, 0.35, 0.03),
        ]
        det_closed = ScreenDetector(_RegressionFakeOCR(text=video_text, observations=video_obs))
        is_open_closed, hits_closed = det_closed.is_comment_section_open(self.non_black_img)
        self.assertFalse(is_open_closed)
        self.assertEqual(hits_closed, [])

        # Outside comment sheet band (cy=0.22 instead of 0.33..0.91) should also be ignored
        det_outside = ScreenDetector(
            _RegressionFakeOCR(
                text="Reply\nAdd comment...",
                observations=[("Reply", 0.40, 0.22, 0.12, 0.025), ("Add comment...", 0.25, 0.949, 0.35, 0.03)],
            )
        )
        self.assertFalse(det_outside.is_comment_section_open(self.non_black_img)[0])

        # Actual open comment drawer in sheet Y-band (0.33..0.91) must be detected
        drawer_text = "2,865 comments\nReply\nView 40 replies"
        drawer_obs = [
            ("2,865 comments", 0.50, 0.387, 0.30, 0.03),
            ("Reply", 0.22, 0.54, 0.12, 0.025),
            ("View 40 replies", 0.30, 0.58, 0.25, 0.025),
        ]
        det_open = ScreenDetector(_RegressionFakeOCR(text=drawer_text, observations=drawer_obs))
        is_open_drawer, hits_drawer = det_open.is_comment_section_open(self.non_black_img)
        self.assertTrue(is_open_drawer)
        self.assertGreater(len(hits_drawer), 0)

    def test_detect_screen_state_search_video_not_comments_or_search(self):
        from src.vision.detector import ScreenDetector

        text = "Search\n12.4K\n421\n@vesc_builder\nAdd comment..."
        obs = [
            ("Search", 0.50, 0.075, 0.25, 0.03),
            ("12.4K", 0.92, 0.531, 0.08, 0.02),
            ("421", 0.92, 0.605, 0.06, 0.02),
            ("Add comment...", 0.25, 0.949, 0.35, 0.03),
        ]
        detector = ScreenDetector(_RegressionFakeOCR(text=text, header_text="Search", observations=obs))
        state, markers = detector.detect_screen_state(self.non_black_img)
        self.assertEqual(state, "search_video")
        self.assertIn("search_video_active", markers)

    def test_close_comments_verified_escalates_to_swipe_down_on_retry(self):
        dm = MagicMock()
        dm.get_screen.return_value = self.non_black_img
        cfg = {"device": {"wda_url": "http://localhost:8100", "screen_width": 414, "screen_height": 896}}
        runner = SessionRunner(config=cfg, device_manager=dm)
        runner.wda = MagicMock()
        runner.gesture = MagicMock()
        runner.gesture.screen_width = 414
        runner.gesture.screen_height = 896
        runner.detector = MagicMock()
        runner.detector.is_comment_section_open.side_effect = [(True, ["comments"]), (False, [])]
        runner.detector.is_comment_input_open.return_value = (False, [])

        with patch("time.sleep", return_value=None):
            ok = runner.close_comments_verified(max_retries=3)

        self.assertTrue(ok)
        runner.gesture.close_comments_drawer.assert_called_once()
        runner.gesture.swipe_down_dismiss_sheet.assert_called_once()
        self.assertTrue(
            any(c.kwargs.get("force_fresh") is True for c in dm.get_screen.call_args_list),
            f"Expected force_fresh=True in get_screen calls, got {dm.get_screen.call_args_list}",
        )

    def test_exit_author_profile_alternates_back_and_edge_swipe_without_recover(self):
        dm = MagicMock()
        dm.get_screen.return_value = self.non_black_img
        cfg = {"device": {"wda_url": "http://localhost:8100", "screen_width": 414, "screen_height": 896}}
        runner = SessionRunner(config=cfg, device_manager=dm)
        runner.gesture = MagicMock()
        runner.detector = MagicMock()
        runner.detector.detect_screen_state.side_effect = [
            ("profile", ["author_profile"]),
            ("search_video", ["search_video_active"]),
        ]
        runner.recover_to_feed = MagicMock()

        with patch("time.sleep", return_value=None):
            exited = runner._exit_author_profile(return_to_fyp=False, max_attempts=4)

        self.assertTrue(exited)
        runner.gesture.tap_profile_back.assert_called_once()
        runner.gesture.swipe_back_edge.assert_called_once()
        runner.recover_to_feed.assert_not_called()

    def test_search_step6_never_taps_bottom_left_on_profile_or_search_video(self):
        trainer = NicheTrainer(target_keywords=["vesc"], seed_terms=["vesc"])
        mock_client = MagicMock()
        mock_gesture = MagicMock()
        mock_gesture.screen_width = 414
        mock_gesture.screen_height = 896
        mock_dm = MagicMock()
        mock_dm.get_screen.return_value = self.non_black_img

        in_step6 = {"active": False}
        tap_count_before_step6 = {"n": 0}
        step6_states = ["profile", "search_video", "search_results", "search", "feed"]
        step6_idx = {"i": 0}

        detector = MagicMock()
        detector.ocr = MagicMock()
        detector.ocr.extract_text.return_value = "vesc"
        detector.is_homescreen_open.return_value = (False, [])
        detector.is_tiktok_open.return_value = (True, ["for you"])
        detector.is_search_page_open.side_effect = lambda *_a, **_k: (
            (step6_states[min(step6_idx["i"], len(step6_states) - 1)] == "search", ["search"])
            if in_step6["active"]
            else (True, ["recent_searches"])
        )
        detector.is_search_results_open.side_effect = lambda *_a, **_k: (
            (step6_states[min(step6_idx["i"], len(step6_states) - 1)] == "search_results", ["top"])
            if in_step6["active"]
            else (True, ["top"])
        )
        detector.is_search_video_open.side_effect = lambda *_a, **_k: (
            (step6_states[min(step6_idx["i"], len(step6_states) - 1)] == "search_video", ["search_video_active"])
            if in_step6["active"]
            else (True, ["search_video_active"])
        )

        def _detect_state(_screen):
            if not in_step6["active"]:
                return ("feed", ["foryou"])
            cur = step6_states[min(step6_idx["i"], len(step6_states) - 1)]
            step6_idx["i"] += 1
            return (cur, [cur])

        detector.detect_screen_state.side_effect = _detect_state
        detector.is_feed_navigation_visible.side_effect = lambda *_a, **_k: (
            step6_states[min(max(step6_idx["i"] - 1, 0), len(step6_states) - 1)] == "feed"
            if in_step6["active"]
            else True
        )
        detector.find_button_coordinate.side_effect = lambda *_a, **_k: (
            None if in_step6["active"] else (0.90, 0.07)
        )

        def _video_handler(_idx, _total, _term):
            in_step6["active"] = True
            tap_count_before_step6["n"] = len(mock_client.tap.call_args_list)
            return {"halt_captcha": False, "watched": 1}

        with patch("time.sleep", return_value=None):
            ok = trainer.perform_search_seeding(
                client=mock_client,
                gesture=mock_gesture,
                term="vesc",
                videos_to_watch=1,
                device_manager=mock_dm,
                detector=detector,
                video_handler=_video_handler,
            )

        self.assertTrue(ok)
        step6_taps = mock_client.tap.call_args_list[tap_count_before_step6["n"]:]
        self.assertGreater(len(step6_taps), 0)
        for tap_call in step6_taps:
            tx, ty = tap_call.args[0], tap_call.args[1]
            self.assertLess(ty, 896 * 0.88, f"Step 6 illegally tapped bottom region at ({tx}, {ty})")

    def test_device_manager_get_screen_eagerly_loads_image_under_lock(self):
        from src.bridge.device_manager import DeviceManager

        dm = DeviceManager(wda_url="http://127.0.0.1:8100")
        dm.client = MagicMock()
        mock_img = MagicMock(spec=Image.Image)
        dm.client.screenshot.return_value = mock_img

        res = dm.get_screen(force_fresh=True)

        self.assertIs(res, mock_img)
        mock_img.load.assert_called_once()

    def test_search_video_with_relative_timestamp_not_misclassified_as_story(self):
        from src.vision.detector import ScreenDetector

        text = "Search\n@creator · 3h ago\n12.4K\n421\nAdd comment..."
        obs = [
            ("Search", 0.50, 0.075, 0.25, 0.03),
            ("@creator · 3h ago", 0.25, 0.78, 0.35, 0.03),
            ("12.4K", 0.92, 0.531, 0.08, 0.02),
            ("421", 0.92, 0.605, 0.06, 0.02),
            ("Add comment...", 0.25, 0.949, 0.35, 0.03),
        ]
        detector = ScreenDetector(_RegressionFakeOCR(text=text, header_text="Search", observations=obs))
        state, markers = detector.detect_screen_state(self.non_black_img)
        self.assertEqual(state, "search_video")
        self.assertIn("search_video_active", markers)

    def test_red_wallpaper_homescreen_not_misclassified_as_profile(self):
        from src.vision.detector import ScreenDetector

        red_springboard = Image.new("RGB", (414, 896), (254, 44, 85))
        text = "Threads Grok WhatsApp Reddit Notion WebDriverAgen... TikTok"
        detector = ScreenDetector(_RegressionFakeOCR(text=text, header_text="Threads"))
        state, _ = detector.detect_screen_state(red_springboard)
        self.assertEqual(state, "homescreen")
        self.assertFalse(detector.is_tiktok_open(red_springboard)[0])

    def test_apple_home_icloud_dialog_not_misclassified_as_tiktok_feed(self):
        from src.vision.detector import ScreenDetector

        text = (
            'iCloud Required\niCloud for Home must be enabled when signed in to an iCloud account.\n'
            '"Home" Would Like to Send You Notifications\nDon\'t Allow Allow'
        )
        detector = ScreenDetector(_RegressionFakeOCR(text=text, header_text="14:06"))
        self.assertFalse(detector.is_tiktok_open(self.non_black_img)[0])
        state, _ = detector.detect_screen_state(self.non_black_img)
        self.assertNotEqual(state, "feed")

        # Floating iOS system notification / critical alerts prompts over TikTok classify as popup (not feed)
        for alert_label in ("Notifications", "Critical Alerts"):
            overlay_text = f'For You\nFollowing\n"Home" Would Like to Send You {alert_label}\nDon\'t Allow\nAllow'
            det_overlay = ScreenDetector(_RegressionFakeOCR(text=overlay_text, header_text="For You"))
            ov_state, _ = det_overlay.detect_screen_state(self.non_black_img)
            self.assertEqual(ov_state, "popup")

    def test_ensure_app_open_launches_tiktok_when_wrong_bundle_active(self):
        dm = MagicMock()
        dm.get_screen.return_value = self.non_black_img
        cfg = {
            "device": {
                "wda_url": "http://localhost:8100",
                "bundle_id": "com.zhiliaoapp.musically",
                "screen_width": 414,
                "screen_height": 896,
            }
        }
        runner = SessionRunner(config=cfg, device_manager=dm)
        runner.wda = MagicMock()
        runner.wda.is_app_foreground.side_effect = [False, True]
        runner.detector = MagicMock()
        runner.detector.is_tiktok_open.return_value = (True, ["\\bfor you\\b"])

        with patch("time.sleep", return_value=None):
            ok = runner.ensure_app_open(max_retries=2)

        self.assertTrue(ok)
        runner.wda.launch_app.assert_called_once_with("com.zhiliaoapp.musically")



