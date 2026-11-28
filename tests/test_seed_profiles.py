import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from src.storage.session_db import SessionDatabase
from src.web.app import create_app


class TestSeedProfiles(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "seed_profiles_test.db")
        self.db = SessionDatabase(db_path=self.db_path)
        self.cfg = {
            "device": {"wda_url": "http://localhost:8100", "bundle_id": "com.zhiliaoapp.musically"},
            "niche": {
                "target_keywords": ["global_kw"],
                "seed_terms": ["global seed 1", "global seed 2"],
            },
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

    def test_idempotent_migration_adds_seed_profile_id_column(self):
        legacy_path = os.path.join(self.temp_dir, "legacy.db")
        conn = sqlite3.connect(legacy_path)
        conn.execute("""
            CREATE TABLE accounts (
                account_id TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                handle TEXT NOT NULL,
                display_name TEXT DEFAULT '',
                config_overrides TEXT DEFAULT '{}',
                enabled INTEGER DEFAULT 1,
                sort_order INTEGER DEFAULT 0,
                last_warmed_at TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        conn.commit()
        conn.close()

        migrated_db = SessionDatabase(db_path=legacy_path)
        with migrated_db._get_connection() as c:
            cols = {row["name"] for row in c.execute("PRAGMA table_info(accounts);").fetchall()}
            tables = {row["name"] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
        self.assertIn("seed_profile_id", cols)
        self.assertIn("seed_profiles", tables)

    def test_seed_profile_crud_live_linking_and_worker_propagation(self):
        # Register device and two accounts
        self.client.post("/api/devices", json={"device_id": "DEV-1", "name": "iPhone A", "local_port": 8100})
        a1 = self.client.post("/api/devices/DEV-1/accounts", json={"handle": "@crypto_one"}).json()["account"]
        a2 = self.client.post("/api/devices/DEV-1/accounts", json={"handle": "@crypto_two"}).json()["account"]
        a3 = self.client.post("/api/devices/DEV-1/accounts", json={"handle": "@other_niche"}).json()["account"]

        # Give a1 an old custom override seed_terms to verify profile takes precedence
        self.client.post(f"/api/accounts/{a1['account_id']}/config", json={
            "niche": {"seed_terms": ["old custom seed"]},
        })

        # Create Cryptocurrency Blog seed profile (with duplicates & whitespace to test normalization)
        create_res = self.client.post("/api/seed-profiles", json={
            "name": "Cryptocurrency Blog",
            "description": "Crypto, Bitcoin, DeFi",
            "seed_terms": ["bitcoin news", "Ethereum DeFi", "bitcoin news", "  solana ecosystem  ", ""],
        })
        self.assertEqual(create_res.status_code, 200)
        profile = create_res.json()["profile"]
        pid = profile["profile_id"]
        self.assertEqual(profile["name"], "Cryptocurrency Blog")
        self.assertEqual(profile["seed_terms"], ["bitcoin news", "Ethereum DeFi", "solana ecosystem"])
        self.assertEqual(profile["account_count"], 0)

        # Bulk-assign profile to a1 and a2
        assign_res = self.client.put(f"/api/seed-profiles/{pid}/accounts", json={
            "account_ids": [a1["account_id"], a2["account_id"]],
        })
        self.assertEqual(assign_res.status_code, 200)
        self.assertEqual(assign_res.json()["profile"]["account_count"], 2)

        # Effective config for a1 and a2 should return profile seeds (overriding a1's legacy override & global)
        cfg_a1 = self.client.get(f"/api/accounts/{a1['account_id']}/config").json()
        cfg_a2 = self.client.get(f"/api/accounts/{a2['account_id']}/config").json()
        cfg_a3 = self.client.get(f"/api/accounts/{a3['account_id']}/config").json()

        self.assertEqual(cfg_a1["seed_source"], "profile")
        self.assertEqual(cfg_a1["seed_profile"]["profile_id"], pid)
        self.assertEqual(cfg_a1["config"]["niche"]["seed_terms"], ["bitcoin news", "Ethereum DeFi", "solana ecosystem"])
        self.assertEqual(cfg_a2["config"]["niche"]["seed_terms"], ["bitcoin news", "Ethereum DeFi", "solana ecosystem"])
        # a3 remains on global defaults
        self.assertEqual(cfg_a3["seed_source"], "global")
        self.assertEqual(cfg_a3["config"]["niche"]["seed_terms"], ["global seed 1", "global seed 2"])

        # Point worker for DEV-1 to a1 and verify live update propagation when profile changes
        fm = self.app.state.fleet_manager
        worker = fm.sync_worker_for_account("DEV-1", a1["account_id"])
        self.assertEqual(worker.runner.trainer.seed_terms, ["bitcoin news", "Ethereum DeFi", "solana ecosystem"])

        # Update profile seeds -> both a1, a2, and live worker immediately see updated seeds
        upd_res = self.client.put(f"/api/seed-profiles/{pid}", json={
            "seed_terms": ["bitcoin news", "web3 builders", "crypto macro"],
        })
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(worker.runner.trainer.seed_terms, ["bitcoin news", "web3 builders", "crypto macro"])
        self.assertEqual(
            self.client.get(f"/api/accounts/{a2['account_id']}/config").json()["config"]["niche"]["seed_terms"],
            ["bitcoin news", "web3 builders", "crypto macro"],
        )

        # Saving unrelated account config (e.g. warming stage) must preserve profile link and seeds
        save_other = self.client.post(f"/api/accounts/{a1['account_id']}/config", json={
            "warming": {"stage_override": "stage_2_blend"},
            "niche": {"seed_terms": ["should be ignored while linked"], "seed_search_enabled": True},
        })
        self.assertEqual(save_other.status_code, 200)
        self.assertEqual(save_other.json()["seed_source"], "profile")
        self.assertEqual(
            save_other.json()["config"]["niche"]["seed_terms"],
            ["bitcoin news", "web3 builders", "crypto macro"],
        )

        # Devices enriched endpoint includes seed_profile_name badge metadata
        devs = self.client.get("/api/devices").json()["devices"]
        dev1 = next(d for d in devs if d["device_id"] == "DEV-1")
        dev1_a1 = next(a for a in dev1["accounts"] if a["account_id"] == a1["account_id"])
        self.assertEqual(dev1_a1["seed_profile_id"], pid)
        self.assertEqual(dev1_a1["seed_profile_name"], "Cryptocurrency Blog")
        self.assertEqual(dev1_a1["seed_profile_seed_count"], 3)

    def test_account_creation_cloning_detach_and_delete_behaviors(self):
        self.client.post("/api/devices", json={"device_id": "DEV-2", "name": "iPhone B", "local_port": 8101})
        sp = self.client.post("/api/seed-profiles", json={
            "name": "AI SaaS",
            "seed_terms": ["cursor ai", "claude code"],
        }).json()["profile"]
        pid = sp["profile_id"]

        # Create account directly linked to profile
        a1 = self.client.post("/api/devices/DEV-2/accounts", json={
            "handle": "@ai_builder_1",
            "seed_profile_id": pid,
        }).json()["account"]
        self.assertEqual(a1["seed_profile_id"], pid)

        # Clone from a1 -> inherits seed_profile_id
        a2 = self.client.post("/api/devices/DEV-2/accounts", json={
            "handle": "@ai_builder_2",
            "clone_from_account_id": a1["account_id"],
        }).json()["account"]
        self.assertEqual(a2["seed_profile_id"], pid)

        # AI apply-tags on linked account appends new seeds to the shared profile
        apply_res = self.client.post("/api/niche/apply-tags", json={
            "account_id": a1["account_id"],
            "search_seeds": ["vibe coding", "cursor ai"],
            "target_keywords": ["saas"],
        })
        self.assertEqual(apply_res.status_code, 200)
        self.assertEqual(apply_res.json()["updated_seed_profile_id"], pid)
        self.assertEqual(apply_res.json()["added_seeds"], ["vibe coding"])
        # a2 automatically gets "vibe coding" too
        a2_cfg = self.client.get(f"/api/accounts/{a2['account_id']}/config").json()
        self.assertEqual(a2_cfg["config"]["niche"]["seed_terms"], ["cursor ai", "claude code", "vibe coding"])

        # Detach a1 keeping current seeds as custom
        det_res = self.client.post(f"/api/accounts/{a1['account_id']}/seed-profile", json={
            "seed_profile_id": "",
            "mode": "detach_keep",
        })
        self.assertEqual(det_res.status_code, 200)
        self.assertEqual(det_res.json()["seed_source"], "custom")
        self.assertIsNone(det_res.json()["seed_profile"])
        self.assertEqual(det_res.json()["config"]["niche"]["seed_terms"], ["cursor ai", "claude code", "vibe coding"])

        # Reset a1 back to global defaults
        glob_res = self.client.post(f"/api/accounts/{a1['account_id']}/seed-profile", json={
            "seed_profile_id": "",
            "mode": "use_global",
        })
        self.assertEqual(glob_res.status_code, 200)
        self.assertEqual(glob_res.json()["seed_source"], "global")
        self.assertEqual(glob_res.json()["config"]["niche"]["seed_terms"], ["global seed 1", "global seed 2"])

        # Delete profile with keep_seeds=True -> a2 keeps snapshot of profile's seeds as custom
        del_res = self.client.delete(f"/api/seed-profiles/{pid}?keep_seeds=true")
        self.assertEqual(del_res.status_code, 200)
        self.assertIn(a2["account_id"], del_res.json()["affected_account_ids"])
        a2_after = self.client.get(f"/api/accounts/{a2['account_id']}/config").json()
        self.assertEqual(a2_after["seed_source"], "custom")
        self.assertEqual(a2_after["config"]["niche"]["seed_terms"], ["cursor ai", "claude code", "vibe coding"])

    def test_delete_profile_without_keep_seeds_unlinks_back_to_global(self):
        self.client.post("/api/devices", json={"device_id": "DEV-3", "name": "iPhone C", "local_port": 8102})
        sp = self.client.post("/api/seed-profiles", json={
            "name": "Temp Profile",
            "seed_terms": ["temp seed"],
        }).json()["profile"]
        a1 = self.client.post("/api/devices/DEV-3/accounts", json={
            "handle": "@temp_acct",
            "seed_profile_id": sp["profile_id"],
        }).json()["account"]

        del_res = self.client.delete(f"/api/seed-profiles/{sp['profile_id']}?keep_seeds=false")
        self.assertEqual(del_res.status_code, 200)
        a1_after = self.client.get(f"/api/accounts/{a1['account_id']}/config").json()
        self.assertEqual(a1_after["seed_source"], "global")
        self.assertEqual(a1_after["config"]["niche"]["seed_terms"], ["global seed 1", "global seed 2"])

    def test_duplicate_and_import_global_profile_creation(self):
        p_global = self.client.post("/api/seed-profiles", json={
            "name": "From Global",
            "import_global_seeds": True,
        }).json()["profile"]
        self.assertEqual(p_global["seed_terms"], ["global seed 1", "global seed 2"])

        p_dup = self.client.post("/api/seed-profiles", json={
            "name": "From Global Copy",
            "duplicate_from_profile_id": p_global["profile_id"],
        }).json()["profile"]
        self.assertEqual(p_dup["seed_terms"], ["global seed 1", "global seed 2"])


if __name__ == "__main__":
    unittest.main()
