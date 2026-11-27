import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from src.bridge.device_discovery import parse_remote_browse_devices
from src.engine.fleet_manager import FleetManager, deep_merge
from src.engine.scheduler import DeviceScheduler
from src.storage.session_db import SessionDatabase


class TestFleetAndScheduler(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db = SessionDatabase(db_path=os.path.join(self.temp_dir, "fleet.db"))
        self.base_config = {
            "device": {"wda_url": "http://localhost:8100", "bundle_id": "com.zhiliaoapp.musically"},
            "niche": {"target_keywords": ["base_kw"], "seed_terms": ["base_seed"]},
            "safety": {"max_daily_videos": 100, "max_daily_likes": 25},
            "scheduler": {
                "enabled": True,
                "session_duration_min": 15,
                "session_duration_max": 15,
                "start_jitter_minutes": 0,
                "windows": {
                    "morning": ["09:00", "12:00"],
                },
            },
        }

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_parse_remote_browse_handles_bool_connection_value(self):
        raw = [
            {
                "udid": "UDID-BOOL",
                "name": "Test Phone",
                "model": "iPhone17,5",
                "connectionState": {"rawCase": "connected", "value": True},
                "tunnelDeviceAddress": "fd00::1",
            },
            {
                "udid": "UDID-DICT",
                "name": "USB Phone",
                "model": "iPhone11,6",
                "connectionState": {"rawCase": "connected", "value": {"attachedPhysically": True}},
                "tunnelDeviceAddress": "fd00::2",
            },
        ]
        parsed = parse_remote_browse_devices(raw)
        self.assertEqual(len(parsed), 2)
        by_udid = {d["udid"]: d for d in parsed}
        self.assertTrue(by_udid["UDID-BOOL"]["attached_physically"])
        self.assertEqual(by_udid["UDID-DICT"]["wda_url"], "http://[fd00::2]:8100")

    def test_deep_merge_preserves_base_and_merges_overrides(self):
        merged = deep_merge(
            self.base_config,
            {"niche": {"target_keywords": ["custom_kw"]}, "safety": {"max_daily_videos": 50}},
        )
        self.assertEqual(merged["niche"]["target_keywords"], ["custom_kw"])
        self.assertEqual(merged["niche"]["seed_terms"], ["base_seed"])
        self.assertEqual(merged["safety"]["max_daily_videos"], 50)
        self.assertEqual(merged["safety"]["max_daily_likes"], 25)
        self.assertEqual(self.base_config["niche"]["target_keywords"], ["base_kw"])

    def test_non_overlapping_multi_account_scheduler(self):
        self.db.upsert_device("UDID-1", "Phone 1", wda_url="http://127.0.0.1:8100", local_port=8100)
        self.db.create_account("UDID-1", handle="acct_one")
        self.db.create_account("UDID-1", handle="acct_two")
        self.db.create_account("UDID-1", handle="acct_three")

        fm = FleetManager(self.base_config, "config/default_config.yaml", self.db)
        sched = DeviceScheduler("UDID-1", fm, self.db)
        slots = sched.get_upcoming_sessions()
        self.assertEqual(len(slots), 3)

        # Convert HH:MM to minutes and verify no two sessions overlap and >= 10m gap
        def to_mins(hhmm: str) -> int:
            h, m = map(int, hhmm.split(":"))
            return h * 60 + m

        for i in range(1, len(slots)):
            prev_end = to_mins(slots[i - 1]["start_time"]) + slots[i - 1]["duration_minutes"]
            cur_start = to_mins(slots[i]["start_time"])
            self.assertGreaterEqual(cur_start - prev_end, 10)

    def test_parallel_start_all_devices_and_per_device_lock(self):
        self.db.upsert_device("UDID-A", "Phone A", wda_url="http://127.0.0.1:8100", local_port=8100)
        self.db.upsert_device("UDID-B", "Phone B", wda_url="http://127.0.0.1:8101", local_port=8101)
        a_acct = self.db.create_account("UDID-A", handle="alpha")
        self.db.create_account("UDID-A", handle="alpha2")
        self.db.create_account("UDID-B", handle="beta")

        fm = FleetManager(self.base_config, "config/default_config.yaml", self.db)
        w_a = fm.get_worker("UDID-A")
        w_b = fm.get_worker("UDID-B")

        # Mock switchers and runner.start so no real device/network is touched
        w_a.switcher.switch_to_account = MagicMock(return_value=(True, "Switched"))
        w_b.switcher.switch_to_account = MagicMock(return_value=(True, "Switched"))

        active_threads = []
        stop_evt = threading.Event()

        def fake_start_a(**_kw):
            t = threading.Thread(target=lambda: stop_evt.wait(0.3), daemon=True)
            t.start()
            w_a.runner._thread = t
            active_threads.append("A")
            return True

        def fake_start_b(**_kw):
            t = threading.Thread(target=lambda: stop_evt.wait(0.3), daemon=True)
            t.start()
            w_b.runner._thread = t
            active_threads.append("B")
            return True

        w_a.runner.start = MagicMock(side_effect=fake_start_a)
        w_b.runner.start = MagicMock(side_effect=fake_start_b)

        res = fm.start_all_devices(duration_minutes=10)
        self.assertTrue(res["UDID-A"]["started"])
        self.assertTrue(res["UDID-B"]["started"])
        self.assertCountEqual(active_threads, ["A", "B"])

        # Attempting to start a second account on Phone A while running is rejected
        ok2, msg2 = fm.start_account_session("UDID-A", a_acct["account_id"], duration_minutes=10)
        self.assertFalse(ok2)
        self.assertIn("already active", msg2)

        stop_evt.set()
        time.sleep(0.05)

    def test_shadowed_default_hidden_when_real_devices_exist(self):
        fm = FleetManager(self.base_config, "config/default_config.yaml", self.db)
        # When only placeholder 'default' exists, it remains visible
        only_default_ids = [d["device_id"] for d in fm.get_devices_enriched()]
        self.assertEqual(only_default_ids, ["default"])

        # Once a real physical device is registered, idle 'default' is hidden from enriched list and start_all
        self.db.upsert_device("UDID-REAL", "Real iPhone", wda_url="http://127.0.0.1:8100", local_port=8100)
        self.db.create_account("UDID-REAL", handle="main")
        w_real = fm.ensure_worker("UDID-REAL")
        w_real.device_manager.client.is_alive = MagicMock(return_value=False)

        enriched_ids = [d["device_id"] for d in fm.get_devices_enriched()]
        self.assertEqual(enriched_ids, ["UDID-REAL"])

        w_default = fm.get_worker("default")
        w_default.runner.start = MagicMock(return_value=True)
        w_real.runner.start = MagicMock(return_value=True)
        w_real.switcher.switch_to_account = MagicMock(return_value=(True, "ok"))

        results = fm.start_all_devices(duration_minutes=10)
        self.assertIn("UDID-REAL", results)
        self.assertNotIn("default", results)
        w_default.runner.start.assert_not_called()

    def test_switch_account_single_instagram_account_skips_in_app_ocr_switcher(self):
        self.db.upsert_device("UDID-IG", "IG Phone", wda_url="http://127.0.0.1:8100", local_port=8100)
        self.db.create_account("UDID-IG", handle="main", platform="tiktok")
        ig_acct = self.db.create_account("UDID-IG", handle="ig_main", platform="instagram")

        fm = FleetManager(self.base_config, "config/default_config.yaml", self.db)
        worker = fm.get_worker("UDID-IG")
        worker.switcher.switch_to_account = MagicMock(return_value=(False, "should not run"))
        worker.runner.wda.terminate_app = MagicMock(return_value=True)

        ok, msg = fm.switch_account("UDID-IG", ig_acct["account_id"])
        self.assertTrue(ok, msg)
        worker.switcher.switch_to_account.assert_not_called()
        self.assertEqual(self.db.get_device("UDID-IG")["active_account_id"], ig_acct["account_id"])
        self.assertEqual(worker.runner.platform, "instagram")


if __name__ == "__main__":
    unittest.main()
