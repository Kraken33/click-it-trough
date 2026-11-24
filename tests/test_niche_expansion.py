import os
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

from src.storage.session_db import SessionDatabase
from src.vision.niche_expander import NicheExpander
from src.web.app import create_app


class TestNicheExpansion(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.test_dir, "test_sessions.db")
        self.db = SessionDatabase(self.db_path)

        # Seed test sessions and interactions
        self.db.create_session("sess_1", target_keywords=["kukirin"])
        self.db.log_video_interaction(
            session_id="sess_1",
            caption="High speed kukirin g2 pro electric scooter test ride #escooter",
            matched_keywords=["kukirin"],
            is_niche=True,
            is_ad=False,
            is_live=False,
            dwell_time_seconds=12.5,
            action_liked=True,
        )
        self.db.log_video_interaction(
            session_id="sess_1",
            caption="Check out this TEMU discount ad right now!",
            is_ad=True,
            dwell_time_seconds=0.5,
        )
        self.db.log_video_interaction(
            session_id="sess_1",
            caption="Join my TikTok live stream now!",
            is_live=True,
            dwell_time_seconds=1.0,
        )

        self.db.create_session("sess_2", target_keywords=["kukirin", "vesc"])
        self.db.log_video_interaction(
            session_id="sess_2",
            caption="Custom VESC 100V build with bafang hub motor #pevracing",
            matched_keywords=["vesc"],
            is_niche=True,
            is_ad=False,
            is_live=False,
            dwell_time_seconds=18.0,
            action_favorited=True,
            action_followed=True,
        )
        self.db.log_video_interaction(
            session_id="sess_2",
            caption="Random funny cat video",
            is_niche=False,
            is_ad=False,
            is_live=False,
            dwell_time_seconds=1.2,
        )

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_get_curated_ocr_interactions(self):
        interactions = self.db.get_curated_ocr_interactions(session_limit=5, min_dwell=2.0)
        # Should exclude ad, live stream, and low-dwell non-niche video
        self.assertEqual(len(interactions), 2)
        captions = [i["caption"] for i in interactions]
        self.assertTrue(any("Custom VESC" in c for c in captions))
        self.assertTrue(any("High speed kukirin" in c for c in captions))

    def test_niche_expander_build_prompt(self):
        expander = NicheExpander()
        interactions = self.db.get_curated_ocr_interactions(session_limit=5)
        prompt = expander.build_llm_prompt(
            interactions=interactions,
            current_seeds=["kukirin", "ausom"],
            current_keywords=["kukirin"],
        )
        self.assertIn("kukirin", prompt)
        self.assertIn("Custom VESC", prompt)
        self.assertIn("search_seeds", prompt)
        self.assertIn("target_keywords", prompt)

    def test_niche_expander_deduplication(self):
        expander = NicheExpander()
        raw_suggestions = {
            "search_seeds": [
                {"term": "kukirin", "reason": "Already exists"},
                {"term": "  #KUKIRIN  ", "reason": "Normalized duplicate"},
                {"term": "vescproject", "reason": "New seed"},
            ],
            "target_keywords": [
                {"keyword": "kukirin", "reason": "Already exists"},
                {"keyword": "bafang", "reason": "Brand new keyword"},
            ],
        }
        deduped = expander.deduplicate_suggestions(
            suggestions=raw_suggestions,
            current_seeds=["kukirin"],
            current_keywords=["kukirin"],
        )
        self.assertEqual(len(deduped["search_seeds"]), 1)
        self.assertEqual(deduped["search_seeds"][0]["term"], "vescproject")
        self.assertEqual(len(deduped["target_keywords"]), 1)
        self.assertEqual(deduped["target_keywords"][0]["keyword"], "bafang")

    def test_api_curated_ocr_prompt_endpoint(self):
        mock_runner = MagicMock()
        mock_runner.get_stats.return_value = {"state": "IDLE"}
        mock_device = MagicMock()
        config = {
            "device": {"wda_url": "http://localhost:8100"},
            "niche": {
                "target_keywords": ["kukirin"],
                "seed_terms": ["kukirin"],
            },
        }
        config_path = os.path.join(self.test_dir, "test_config.yaml")
        app = create_app(
            config_path=config_path,
            device_manager=mock_device,
            runner=mock_runner,
            config=config,
            db=self.db,
        )
        client = TestClient(app)

        res = client.get("/api/niche/curated-ocr-prompt?scope=last_5")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["total_curated"], 2)
        self.assertIn("prompt", data)
        self.assertEqual(data["active_keywords"], ["kukirin"])

    def test_api_apply_tags_endpoint(self):
        mock_runner = MagicMock()
        mock_runner.get_stats.return_value = {"state": "IDLE"}
        mock_device = MagicMock()
        config = {
            "device": {"wda_url": "http://localhost:8100"},
            "niche": {
                "target_keywords": ["kukirin"],
                "seed_terms": ["kukirin"],
            },
        }
        config_path = os.path.join(self.test_dir, "test_config.yaml")
        app = create_app(
            config_path=config_path,
            device_manager=mock_device,
            runner=mock_runner,
            config=config,
            db=self.db,
        )
        client = TestClient(app)

        payload = {
            "search_seeds": ["vescproject", "kukirin"],  # kukirin should not be duplicated
            "target_keywords": ["bafang", "#kukirin"],    # kukirin should not be duplicated
        }
        res = client.post("/api/niche/apply-tags", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["added_seeds"], ["vescproject"])
        self.assertEqual(data["added_keywords"], ["bafang"])
        self.assertIn("vescproject", data["config"]["seed_terms"])
        self.assertIn("bafang", data["config"]["target_keywords"])
        mock_runner.update_config.assert_called()


if __name__ == "__main__":
    unittest.main()
