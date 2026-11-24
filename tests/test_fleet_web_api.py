import os
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from src.storage.session_db import SessionDatabase
from src.web.app import create_app


class TestFleetWebAPI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db = SessionDatabase(db_path=os.path.join(self.temp_dir, "api_fleet.db"))
        self.cfg = {
            "device": {"wda_url": "http://localhost:8100", "bundle_id": "com.zhiliaoapp.musically"},
            "niche": {"target_keywords": ["escooter"], "seed_terms": ["kukirin"]},
            "safety": {"max_daily_videos": 150, "max_daily_likes": 35, "screenshot_dir": "logs/captchas"},
            "scheduler": {"enabled": False},
        }
        self.app = create_app(
            config=self.cfg,
            device_manager=MagicMock(),
            db=self.db,
        )
        self.client = TestClient(self.app)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_device_account_config_and_scoped_analytics_flow(self):
        # 1. Register two devices
        r1 = self.client.post("/api/devices", json={
            "device_id": "UDID-1",
            "name": "iPhone 1",
            "local_port": 8100,
            "wda_url": "http://127.0.0.1:8100",
        })
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post("/api/devices", json={
            "device_id": "UDID-2",
            "name": "iPhone 2",
            "local_port": 8101,
            "wda_url": "http://127.0.0.1:8101",
        })
        self.assertEqual(r2.status_code, 200)

        # 2. List devices
        res_list = self.client.get("/api/devices")
        self.assertEqual(res_list.status_code, 200)
        dev_ids = [d["device_id"] for d in res_list.json()["devices"]]
        self.assertIn("UDID-1", dev_ids)
        self.assertIn("UDID-2", dev_ids)

        # 3. Create two accounts on UDID-1
        a1 = self.client.post("/api/devices/UDID-1/accounts", json={"handle": "@niche_a"}).json()["account"]
        a2 = self.client.post("/api/devices/UDID-1/accounts", json={"handle": "@niche_b"}).json()["account"]

        # 4. Customize per-account config
        cfg_res = self.client.post(f"/api/accounts/{a1['account_id']}/config", json={
            "niche": {"target_keywords": ["vesc", "hyperscooter"]},
        })
        self.assertEqual(cfg_res.status_code, 200)
        self.assertEqual(cfg_res.json()["config"]["niche"]["target_keywords"], ["vesc", "hyperscooter"])

        # a2 should still inherit base config keywords
        cfg_a2 = self.client.get(f"/api/accounts/{a2['account_id']}/config").json()
        self.assertEqual(cfg_a2["config"]["niche"]["target_keywords"], ["escooter"])

        # 5. Seed sessions and verify scoped analytics
        self.db.create_session("sa1", device_id="UDID-1", account_id=a1["account_id"])
        self.db.finalize_session("sa1", 100, 8, 2, 0, 0, 0, 0, 0, 6, state="COMPLETED")
        self.db.create_session("sa2", device_id="UDID-1", account_id=a2["account_id"])
        self.db.finalize_session("sa2", 100, 3, 1, 0, 0, 0, 0, 0, 1, state="COMPLETED")

        sum_a1 = self.client.get(f"/api/analytics/summary?account_id={a1['account_id']}").json()
        sum_d1 = self.client.get("/api/analytics/summary?device_id=UDID-1").json()
        self.assertEqual(sum_a1["lifetime"]["total_videos_watched"], 8)
        self.assertEqual(sum_d1["lifetime"]["total_videos_watched"], 11)

        # 6. Fleet start-all / stop-all
        fm = self.app.state.fleet_manager
        for did in ("default", "UDID-1", "UDID-2"):
            w = fm.get_worker(did)
            w.switcher.switch_to_account = MagicMock(return_value=(True, "ok"))
            w.runner.start = MagicMock(return_value=True)
            w.runner.stop = MagicMock()

        start_all = self.client.post("/api/fleet/start-all?duration_minutes=10")
        self.assertEqual(start_all.status_code, 200)
        self.assertTrue(start_all.json()["results"]["UDID-1"]["started"])
        self.assertTrue(start_all.json()["results"]["UDID-2"]["started"])

        stop_all = self.client.post("/api/fleet/stop-all")
        self.assertEqual(stop_all.status_code, 200)

        # 7. Delete account & device
        del_a2 = self.client.delete(f"/api/accounts/{a2['account_id']}")
        self.assertEqual(del_a2.status_code, 200)
        del_d2 = self.client.delete("/api/devices/UDID-2")
        self.assertEqual(del_d2.status_code, 200)


if __name__ == "__main__":
    unittest.main()
