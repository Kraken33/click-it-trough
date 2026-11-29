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

    def test_extract_wda_server_url_from_large_log(self):
        from src.bridge.device_discovery import extract_wda_server_url_from_log

        log_path = os.path.join(self.temp_dir, "wda_large.log")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("2026-11-28 19:43:05 WebDriverAgentRunner ServerURLHere->http://192.168.2.229:8100<-ServerURLHere\n")
            # Write > 64KB of trailing noise after ServerURLHere
            f.write(("connection cancelled noise line\n") * 3000)

        self.assertEqual(extract_wda_server_url_from_log(log_path), "http://192.168.2.229:8100")

    def test_start_account_session_recovers_wifi_lan_url_from_dead_tunnel(self):
        self.db.upsert_device(
            "UDID-WIFI-RECOVER",
            "Wi-Fi iPhone",
            wda_url="http://[fd79:9099:9c7d::1]:8100",
            tunnel_ip="fd79:9099:9c7d::1",
            local_port=8100,
        )
        acct = self.db.create_account("UDID-WIFI-RECOVER", handle="main", platform="youtube")
        fm = FleetManager(self.base_config, "config/default_config.yaml", self.db)
        worker = fm.get_worker("UDID-WIFI-RECOVER")
        worker.device_manager.client.is_alive = MagicMock(return_value=False)
        worker.device_manager.discover_tunnel_url = MagicMock(return_value="http://192.168.2.229:8100")
        worker.runner.start = MagicMock(return_value=True)

        ok, msg = fm.start_account_session("UDID-WIFI-RECOVER", acct["account_id"], duration_minutes=10)
        self.assertTrue(ok, msg)
        self.assertEqual(worker.device_manager.wda_url, "http://192.168.2.229:8100")
        self.assertEqual(worker.runner.wda.base_url, "http://192.168.2.229:8100")
        self.assertEqual(self.db.get_device("UDID-WIFI-RECOVER")["wda_url"], "http://192.168.2.229:8100")

    def test_scheduler_does_not_retroactively_trigger_past_slots_on_startup(self):
        from datetime import datetime, timedelta

        self.db.upsert_device("UDID-SCHED", "Sched Phone", wda_url="http://127.0.0.1:8100", local_port=8100)
        self.db.create_account("UDID-SCHED", handle="sched_acct")

        now = datetime.now()
        # A window that started 10 minutes ago (within the old 45m catch-up window)
        past_start = (now - timedelta(minutes=10)).strftime("%H:%M")
        past_end = (now + timedelta(minutes=50)).strftime("%H:%M")
        # A window clearly in the future
        future_start = (now + timedelta(hours=2)).strftime("%H:%M")
        future_end = (now + timedelta(hours=3)).strftime("%H:%M")

        cfg = deep_merge(
            self.base_config,
            {
                "scheduler": {
                    "enabled": True,
                    "session_duration_min": 15,
                    "session_duration_max": 15,
                    "start_jitter_minutes": 0,
                    "windows": {
                        "recent_past": [past_start, past_end],
                        "upcoming_future": [future_start, future_end],
                    },
                }
            },
        )
        fm = FleetManager(cfg, "config/default_config.yaml", self.db)
        fm.start_account_session = MagicMock(return_value=(True, "started"))

        sched = DeviceScheduler("UDID-SCHED", fm, self.db)
        slots = {s["window"]: s for s in sched.get_upcoming_sessions()}

        # Past slot must be marked executed immediately so startup doesn't fire it
        if "recent_past" in slots:
            self.assertTrue(slots["recent_past"]["executed"])
        if "upcoming_future" in slots:
            # Handle midnight wrap: only assert future if same calendar day
            if (now + timedelta(hours=2)).date() == now.date():
                self.assertFalse(slots["upcoming_future"]["executed"])

        # Running the scheduler loop briefly must not auto-start any session
        sched.start()
        time.sleep(0.15)
        sched.stop()
        fm.start_account_session.assert_not_called()


if __name__ == "__main__":
    unittest.main()
