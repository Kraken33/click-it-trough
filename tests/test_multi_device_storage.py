import os
import shutil
import sqlite3
import tempfile
import unittest

from src.storage.analytics import AnalyticsEngine
from src.storage.session_db import SessionDatabase


class TestMultiDeviceAndAccountStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "fleet_test.db")
        self.db = SessionDatabase(db_path=self.db_path)
        self.analytics = AnalyticsEngine(self.db)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_legacy_sessions_table_migration(self):
        legacy_path = os.path.join(self.temp_dir, "legacy.db")
        conn = sqlite3.connect(legacy_path)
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
        conn.execute(
            "INSERT INTO sessions (session_id, start_time, state, videos_watched) VALUES (?, ?, ?, ?)",
            ("legacy_001", "2026-10-01T10:00:00", "COMPLETED", 12),
        )
        conn.commit()
        conn.close()

        migrated = SessionDatabase(db_path=legacy_path)
        rows = migrated.get_sessions()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["device_id"], "default")
        self.assertEqual(rows[0]["account_id"], "default")

    def test_devices_and_accounts_crud_and_isolation(self):
        d1 = self.db.upsert_device(
            device_id="UDID-AAA",
            name="iPhone XS Max",
            model="iPhone11,6",
            wda_url="http://127.0.0.1:8100",
            local_port=8100,
        )
        d2 = self.db.upsert_device(
            device_id="UDID-BBB",
            name="iPhone 16e",
            model="iPhone17,5",
            wda_url="http://127.0.0.1:8101",
            local_port=8101,
        )
        self.assertEqual(d1["device_id"], "UDID-AAA")
        self.assertEqual(d2["local_port"], 8101)
        self.assertEqual(len(self.db.get_devices()), 2)

        a1 = self.db.create_account(
            device_id="UDID-AAA",
            handle="@scooter_one",
            display_name="Scooter 1",
            config_overrides={"niche": {"target_keywords": ["kukirin"]}},
        )
        a2 = self.db.create_account(
            device_id="UDID-AAA",
            handle="drift_two",
            display_name="Drift 2",
            config_overrides={"niche": {"target_keywords": ["drift"]}},
        )
        a3 = self.db.create_account(
            device_id="UDID-BBB",
            handle="@tech_three",
        )
        self.assertEqual(a1["handle"], "scooter_one")
        self.assertEqual(self.db.get_device("UDID-AAA")["active_account_id"], a1["account_id"])

        # Create isolated sessions on a1, a2, a3
        self.db.create_session("s1", target_keywords=["kukirin"], device_id="UDID-AAA", account_id=a1["account_id"])
        self.db.log_video_interaction("s1", caption="kukirin g3 pro", matched_keywords=["kukirin"], is_niche=True, dwell_time_seconds=15.0, action_liked=True)
        self.db.finalize_session("s1", 120, 10, 1, 0, 0, 0, 0, 0, 8, state="COMPLETED")

        self.db.create_session("s2", target_keywords=["drift"], device_id="UDID-AAA", account_id=a2["account_id"])
        self.db.log_video_interaction("s2", caption="jdm drift", matched_keywords=["drift"], is_niche=True, dwell_time_seconds=9.0, action_liked=False)
        self.db.finalize_session("s2", 90, 5, 0, 0, 0, 0, 0, 0, 1, state="COMPLETED")

        self.db.create_session("s3", target_keywords=["ai"], device_id="UDID-BBB", account_id=a3["account_id"])
        self.db.finalize_session("s3", 60, 4, 2, 1, 0, 1, 0, 0, 2, state="COMPLETED")

        # Today usage per account
        u1 = self.db.get_today_usage(account_id=a1["account_id"])
        u2 = self.db.get_today_usage(account_id=a2["account_id"])
        self.assertEqual(u1["videos_watched"], 10)
        self.assertEqual(u1["likes_count"], 1)
        self.assertEqual(u2["videos_watched"], 5)

        # Scoped analytics
        sum_a1 = self.analytics.get_summary_metrics(account_id=a1["account_id"])
        sum_dev1 = self.analytics.get_summary_metrics(device_id="UDID-AAA")
        sum_fleet = self.analytics.get_summary_metrics()
        self.assertEqual(sum_a1["lifetime"]["total_videos_watched"], 10)
        self.assertEqual(sum_dev1["lifetime"]["total_videos_watched"], 15)
        self.assertEqual(sum_fleet["lifetime"]["total_videos_watched"], 19)

        trends_a1 = self.analytics.get_trends(account_id=a1["account_id"])
        self.assertEqual(len(trends_a1["session_progression"]), 1)
        self.assertEqual([k["keyword"] for k in trends_a1["top_keywords"]], ["kukirin"])

        # Delete device cascades accounts
        self.db.delete_device("UDID-BBB")
        self.assertIsNone(self.db.get_account(a3["account_id"]))


if __name__ == "__main__":
    unittest.main()
