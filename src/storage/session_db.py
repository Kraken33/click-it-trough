import json
import logging
import os
import re
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from ..platforms.base import normalize_platform

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "data", "sessions.db")


class SessionDatabase:
    """
    SQLite persistence layer for TikTok automation sessions and itemized video interactions.
    Thread-safe and uses WAL (Write-Ahead Logging) mode.
    """

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = os.path.abspath(db_path)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    model TEXT DEFAULT '',
                    wda_url TEXT DEFAULT '',
                    local_port INTEGER DEFAULT 8100,
                    tunnel_ip TEXT DEFAULT '',
                    bundle_id TEXT DEFAULT 'com.zhiliaoapp.musically',
                    screen_width INTEGER DEFAULT 393,
                    screen_height INTEGER DEFAULT 852,
                    active_account_id TEXT DEFAULT '',
                    enabled INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS accounts (
                    account_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    handle TEXT NOT NULL,
                    display_name TEXT DEFAULT '',
                    platform TEXT DEFAULT 'tiktok',
                    config_overrides TEXT DEFAULT '{}',
                    enabled INTEGER DEFAULT 1,
                    sort_order INTEGER DEFAULT 0,
                    last_warmed_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE CASCADE
                );
            """)

            cursor.execute("PRAGMA table_info(accounts);")
            acct_cols = {row["name"] for row in cursor.fetchall()}
            if "platform" not in acct_cols:
                cursor.execute("ALTER TABLE accounts ADD COLUMN platform TEXT DEFAULT 'tiktok';")
            if "seed_profile_id" not in acct_cols:
                cursor.execute("ALTER TABLE accounts ADD COLUMN seed_profile_id TEXT DEFAULT '';")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS seed_profiles (
                    profile_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    seed_terms TEXT DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_seed_profiles_name ON seed_profiles(name);")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    device_id TEXT DEFAULT 'default',
                    account_id TEXT DEFAULT 'default',
                    platform TEXT DEFAULT 'tiktok',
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
                    search_videos_watched INTEGER DEFAULT 0,
                    fyp_videos_watched INTEGER DEFAULT 0,
                    search_blocks_completed INTEGER DEFAULT 0,
                    warming_stage TEXT DEFAULT '',
                    target_keywords TEXT DEFAULT '[]',
                    exit_reason TEXT DEFAULT ''
                );
            """)

            # Idempotent migration for existing databases
            cursor.execute("PRAGMA table_info(sessions);")
            existing_cols = {row["name"] for row in cursor.fetchall()}
            if "device_id" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN device_id TEXT DEFAULT 'default';")
            if "account_id" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN account_id TEXT DEFAULT 'default';")
            if "platform" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN platform TEXT DEFAULT 'tiktok';")
            if "search_videos_watched" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN search_videos_watched INTEGER DEFAULT 0;")
            if "fyp_videos_watched" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN fyp_videos_watched INTEGER DEFAULT 0;")
            if "search_blocks_completed" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN search_blocks_completed INTEGER DEFAULT 0;")
            if "warming_stage" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN warming_stage TEXT DEFAULT '';")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS video_interactions (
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
                    action_skipped_early INTEGER DEFAULT 0,
                    source TEXT DEFAULT 'fyp',
                    seed_term TEXT DEFAULT '',
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );
            """)

            cursor.execute("PRAGMA table_info(video_interactions);")
            vi_cols = {row["name"] for row in cursor.fetchall()}
            if "source" not in vi_cols:
                cursor.execute("ALTER TABLE video_interactions ADD COLUMN source TEXT DEFAULT 'fyp';")
            if "seed_term" not in vi_cols:
                cursor.execute("ALTER TABLE video_interactions ADD COLUMN seed_term TEXT DEFAULT '';")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_video_session_id ON video_interactions(session_id);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_start_time ON sessions(start_time DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_device_account ON sessions(device_id, account_id, start_time DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_platform ON sessions(platform, start_time DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_accounts_device_id ON accounts(device_id);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_accounts_device_platform ON accounts(device_id, platform);")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS failure_reports (
                    failure_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    session_id TEXT DEFAULT '',
                    device_id TEXT DEFAULT 'default',
                    account_id TEXT DEFAULT 'default',
                    account_handle TEXT DEFAULT '',
                    platform TEXT DEFAULT 'tiktok',
                    severity TEXT DEFAULT 'error',
                    category TEXT NOT NULL,
                    component TEXT DEFAULT '',
                    step TEXT DEFAULT '',
                    summary TEXT DEFAULT '',
                    detected_state TEXT DEFAULT '',
                    detected_markers TEXT DEFAULT '[]',
                    ocr_text TEXT DEFAULT '',
                    ocr_observations TEXT DEFAULT '[]',
                    exception_type TEXT DEFAULT '',
                    exception_message TEXT DEFAULT '',
                    traceback TEXT DEFAULT '',
                    breadcrumbs TEXT DEFAULT '[]',
                    context_json TEXT DEFAULT '{}',
                    suggested_hints TEXT DEFAULT '[]',
                    screenshot_path TEXT DEFAULT '',
                    annotated_screenshot_path TEXT DEFAULT '',
                    report_json_path TEXT DEFAULT '',
                    report_md_path TEXT DEFAULT '',
                    resolved INTEGER DEFAULT 0,
                    resolution_note TEXT DEFAULT ''
                );
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_failures_timestamp ON failure_reports(timestamp DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_failures_device_account ON failure_reports(device_id, account_id, timestamp DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_failures_cat_resolved ON failure_reports(category, resolved, timestamp DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_failures_session_id ON failure_reports(session_id);")
            conn.commit()

    # ------------------------------------------------------------------
    # Device & Account Management
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_device(row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["enabled"] = bool(d.get("enabled", 1))
        return d

    @staticmethod
    def _row_to_account(row: sqlite3.Row) -> Dict[str, Any]:
        a = dict(row)
        a["enabled"] = bool(a.get("enabled", 1))
        a["platform"] = normalize_platform(a.get("platform"))
        a["seed_profile_id"] = str(a.get("seed_profile_id") or "")
        try:
            parsed = json.loads(a.get("config_overrides") or "{}")
            a["config_overrides"] = parsed if isinstance(parsed, dict) else {}
        except Exception:
            a["config_overrides"] = {}
        return a

    def upsert_device(
        self,
        device_id: str,
        name: str,
        model: str = "",
        wda_url: str = "",
        local_port: int = 8100,
        tunnel_ip: str = "",
        bundle_id: str = "com.zhiliaoapp.musically",
        screen_width: int = 393,
        screen_height: int = 852,
        enabled: bool = True,
    ) -> Dict[str, Any]:
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO devices (
                    device_id, name, model, wda_url, local_port, tunnel_ip,
                    bundle_id, screen_width, screen_height, enabled, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    name = excluded.name,
                    model = CASE WHEN excluded.model != '' THEN excluded.model ELSE devices.model END,
                    wda_url = CASE WHEN excluded.wda_url != '' THEN excluded.wda_url ELSE devices.wda_url END,
                    local_port = excluded.local_port,
                    tunnel_ip = CASE WHEN excluded.tunnel_ip != '' THEN excluded.tunnel_ip ELSE devices.tunnel_ip END,
                    bundle_id = CASE WHEN excluded.bundle_id != '' THEN excluded.bundle_id ELSE devices.bundle_id END,
                    screen_width = excluded.screen_width,
                    screen_height = excluded.screen_height,
                    enabled = excluded.enabled,
                    updated_at = excluded.updated_at
                """,
                (
                    device_id,
                    name,
                    model,
                    wda_url,
                    int(local_port),
                    tunnel_ip,
                    bundle_id,
                    int(screen_width),
                    int(screen_height),
                    1 if enabled else 0,
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get_device(device_id) or {}

    def get_devices(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM devices ORDER BY local_port ASC, created_at ASC")
            return [self._row_to_device(r) for r in cursor.fetchall()]

    def get_device(self, device_id: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,))
            row = cursor.fetchone()
            return self._row_to_device(row) if row else None

    def delete_device(self, device_id: str) -> bool:
        try:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM accounts WHERE device_id = ?", (device_id,))
                conn.execute("DELETE FROM devices WHERE device_id = ?", (device_id,))
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting device {device_id}: {e}")
            return False

    def set_device_active_account(self, device_id: str, account_id: str) -> bool:
        try:
            with self._get_connection() as conn:
                conn.execute(
                    "UPDATE devices SET active_account_id = ?, updated_at = ? WHERE device_id = ?",
                    (account_id, datetime.now().isoformat(), device_id),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error setting active account for device {device_id}: {e}")
            return False

    def create_account(
        self,
        device_id: str,
        handle: str,
        display_name: str = "",
        config_overrides: Optional[Dict[str, Any]] = None,
        enabled: bool = True,
        account_id: Optional[str] = None,
        sort_order: Optional[int] = None,
        platform: str = "tiktok",
        seed_profile_id: str = "",
    ) -> Dict[str, Any]:
        clean_handle = (handle or "").strip().lstrip("@")
        clean_platform = normalize_platform(platform)
        clean_seed_profile_id = str(seed_profile_id or "").strip()
        if not account_id:
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", clean_handle.lower()).strip("_")[:16] or "acct"
            account_id = f"acc_{slug}_{uuid.uuid4().hex[:6]}"
        now = datetime.now().isoformat()
        overrides_json = json.dumps(config_overrides or {})

        with self._get_connection() as conn:
            if sort_order is None:
                cur = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM accounts WHERE device_id = ?",
                    (device_id,),
                )
                sort_order = int(cur.fetchone()["next_order"])

            conn.execute(
                """
                INSERT INTO accounts (
                    account_id, device_id, handle, display_name, platform, seed_profile_id, config_overrides,
                    enabled, sort_order, last_warmed_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
                """,
                (
                    account_id,
                    device_id,
                    clean_handle,
                    display_name or clean_handle,
                    clean_platform,
                    clean_seed_profile_id,
                    overrides_json,
                    1 if enabled else 0,
                    int(sort_order),
                    now,
                    now,
                ),
            )
            # If device has no active account yet, set this as active
            conn.execute(
                """
                UPDATE devices
                SET active_account_id = CASE WHEN COALESCE(active_account_id, '') = '' THEN ? ELSE active_account_id END,
                    updated_at = ?
                WHERE device_id = ?
                """,
                (account_id, now, device_id),
            )
            conn.commit()
        return self.get_account(account_id) or {}

    def get_accounts(self, device_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if device_id is not None:
                cursor.execute(
                    "SELECT * FROM accounts WHERE device_id = ? ORDER BY sort_order ASC, created_at ASC",
                    (device_id,),
                )
            else:
                cursor.execute("SELECT * FROM accounts ORDER BY device_id ASC, sort_order ASC, created_at ASC")
            return [self._row_to_account(r) for r in cursor.fetchall()]

    def get_account(self, account_id: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM accounts WHERE account_id = ?", (account_id,))
            row = cursor.fetchone()
            return self._row_to_account(row) if row else None

    def update_account(self, account_id: str, **fields) -> Optional[Dict[str, Any]]:
        existing = self.get_account(account_id)
        if not existing:
            return None

        allowed = {"handle", "display_name", "platform", "seed_profile_id", "config_overrides", "enabled", "sort_order", "last_warmed_at", "device_id"}
        updates = []
        params: List[Any] = []
        for k, v in fields.items():
            if k not in allowed or v is None:
                continue
            if k == "handle":
                v = str(v).strip().lstrip("@")
            elif k == "platform":
                v = normalize_platform(str(v))
            elif k == "seed_profile_id":
                v = str(v).strip()
            elif k == "config_overrides":
                v = json.dumps(v if isinstance(v, dict) else {})
            elif k == "enabled":
                v = 1 if v else 0
            elif k == "sort_order":
                v = int(v)
            updates.append(f"{k} = ?")
            params.append(v)

        if updates:
            updates.append("updated_at = ?")
            params.append(datetime.now().isoformat())
            params.append(account_id)
            with self._get_connection() as conn:
                conn.execute(f"UPDATE accounts SET {', '.join(updates)} WHERE account_id = ?", params)
                conn.commit()
        return self.get_account(account_id)

    def delete_account(self, account_id: str) -> bool:
        try:
            acct = self.get_account(account_id)
            with self._get_connection() as conn:
                conn.execute("DELETE FROM accounts WHERE account_id = ?", (account_id,))
                if acct:
                    # Reassign device active_account_id if needed
                    cur = conn.execute(
                        "SELECT account_id FROM accounts WHERE device_id = ? ORDER BY sort_order ASC LIMIT 1",
                        (acct["device_id"],),
                    )
                    nxt = cur.fetchone()
                    next_id = nxt["account_id"] if nxt else ""
                    conn.execute(
                        """
                        UPDATE devices
                        SET active_account_id = CASE WHEN active_account_id = ? THEN ? ELSE active_account_id END,
                            updated_at = ?
                        WHERE device_id = ?
                        """,
                        (account_id, next_id, datetime.now().isoformat(), acct["device_id"]),
                    )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting account {account_id}: {e}")
            return False

    # ------------------------------------------------------------------
    # Seed Search Profiles Management
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_seed_terms(terms: Optional[List[Any]]) -> List[str]:
        if not isinstance(terms, list):
            return []
        cleaned: List[str] = []
        seen: set = set()
        for raw in terms:
            val = str(raw or "").strip()
            if not val:
                continue
            key = val.lower()
            if key not in seen:
                seen.add(key)
                cleaned.append(val)
        return cleaned

    @staticmethod
    def _row_to_seed_profile(
        row: sqlite3.Row,
        assigned_account_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        p = dict(row)
        try:
            parsed = json.loads(p.get("seed_terms") or "[]")
            p["seed_terms"] = parsed if isinstance(parsed, list) else []
        except Exception:
            p["seed_terms"] = []
        p["description"] = str(p.get("description") or "")
        assigned = list(assigned_account_ids or [])
        p["assigned_account_ids"] = assigned
        p["account_count"] = len(assigned)
        return p

    def create_seed_profile(
        self,
        name: str,
        seed_terms: Optional[List[str]] = None,
        description: str = "",
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("Seed profile name is required")
        clean_desc = str(description or "").strip()
        clean_terms = self._normalize_seed_terms(seed_terms)
        if not profile_id:
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", clean_name.lower()).strip("_")[:20] or "profile"
            profile_id = f"sp_{slug}_{uuid.uuid4().hex[:6]}"
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO seed_profiles (profile_id, name, description, seed_terms, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (profile_id, clean_name, clean_desc, json.dumps(clean_terms), now, now),
            )
            conn.commit()
        return self.get_seed_profile(profile_id) or {}

    def get_seed_profiles(self) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            acct_rows = conn.execute(
                "SELECT account_id, seed_profile_id FROM accounts WHERE COALESCE(seed_profile_id, '') != '' ORDER BY sort_order ASC, created_at ASC"
            ).fetchall()
            assigned_map: Dict[str, List[str]] = {}
            for ar in acct_rows:
                pid = str(ar["seed_profile_id"] or "")
                if pid:
                    assigned_map.setdefault(pid, []).append(str(ar["account_id"]))

            rows = conn.execute(
                "SELECT * FROM seed_profiles ORDER BY name COLLATE NOCASE ASC, created_at ASC"
            ).fetchall()
            return [
                self._row_to_seed_profile(r, assigned_account_ids=assigned_map.get(r["profile_id"], []))
                for r in rows
            ]

    def get_seed_profile(self, profile_id: str) -> Optional[Dict[str, Any]]:
        pid = str(profile_id or "").strip()
        if not pid:
            return None
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM seed_profiles WHERE profile_id = ?",
                (pid,),
            ).fetchone()
            if not row:
                return None
            acct_rows = conn.execute(
                "SELECT account_id FROM accounts WHERE seed_profile_id = ? ORDER BY sort_order ASC, created_at ASC",
                (pid,),
            ).fetchall()
            assigned = [str(r["account_id"]) for r in acct_rows]
            return self._row_to_seed_profile(row, assigned_account_ids=assigned)

    def update_seed_profile(
        self,
        profile_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        seed_terms: Optional[List[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        existing = self.get_seed_profile(profile_id)
        if not existing:
            return None
        updates: List[str] = []
        params: List[Any] = []
        if name is not None:
            clean_name = str(name).strip()
            if not clean_name:
                raise ValueError("Seed profile name cannot be empty")
            updates.append("name = ?")
            params.append(clean_name)
        if description is not None:
            updates.append("description = ?")
            params.append(str(description).strip())
        if seed_terms is not None:
            updates.append("seed_terms = ?")
            params.append(json.dumps(self._normalize_seed_terms(seed_terms)))
        if updates:
            updates.append("updated_at = ?")
            params.append(datetime.now().isoformat())
            params.append(profile_id)
            with self._get_connection() as conn:
                conn.execute(f"UPDATE seed_profiles SET {', '.join(updates)} WHERE profile_id = ?", params)
                conn.commit()
        return self.get_seed_profile(profile_id)

    def delete_seed_profile(
        self,
        profile_id: str,
        keep_seeds_on_accounts: bool = False,
    ) -> Tuple[bool, List[str]]:
        existing = self.get_seed_profile(profile_id)
        if not existing:
            return False, []
        affected_ids: List[str] = []
        now = datetime.now().isoformat()
        profile_terms = list(existing.get("seed_terms") or [])
        try:
            with self._get_connection() as conn:
                rows = conn.execute(
                    "SELECT account_id, config_overrides FROM accounts WHERE seed_profile_id = ?",
                    (profile_id,),
                ).fetchall()
                for row in rows:
                    aid = str(row["account_id"])
                    affected_ids.append(aid)
                    if keep_seeds_on_accounts:
                        try:
                            ov = json.loads(row["config_overrides"] or "{}")
                            if not isinstance(ov, dict):
                                ov = {}
                        except Exception:
                            ov = {}
                        niche_ov = dict(ov.get("niche") or {}) if isinstance(ov.get("niche"), dict) else {}
                        niche_ov["seed_terms"] = list(profile_terms)
                        ov["niche"] = niche_ov
                        conn.execute(
                            "UPDATE accounts SET seed_profile_id = '', config_overrides = ?, updated_at = ? WHERE account_id = ?",
                            (json.dumps(ov), now, aid),
                        )
                    else:
                        conn.execute(
                            "UPDATE accounts SET seed_profile_id = '', updated_at = ? WHERE account_id = ?",
                            (now, aid),
                        )
                conn.execute("DELETE FROM seed_profiles WHERE profile_id = ?", (profile_id,))
                conn.commit()
            return True, affected_ids
        except Exception as e:
            logger.error(f"Error deleting seed profile {profile_id}: {e}")
            return False, []

    def get_accounts_by_seed_profile(self, profile_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM accounts WHERE seed_profile_id = ? ORDER BY device_id ASC, sort_order ASC, created_at ASC",
                (profile_id,),
            ).fetchall()
            return [self._row_to_account(r) for r in rows]

    def set_seed_profile_accounts(
        self,
        profile_id: str,
        account_ids: List[str],
    ) -> Dict[str, List[str]]:
        if not self.get_seed_profile(profile_id):
            raise KeyError(f"Seed profile not found: {profile_id}")
        wanted = {str(aid).strip() for aid in (account_ids or []) if str(aid).strip()}
        now = datetime.now().isoformat()
        assigned: List[str] = []
        unassigned: List[str] = []

        with self._get_connection() as conn:
            cur_rows = conn.execute(
                "SELECT account_id FROM accounts WHERE seed_profile_id = ?",
                (profile_id,),
            ).fetchall()
            currently_linked = {str(r["account_id"]) for r in cur_rows}

            to_unlink = sorted(currently_linked - wanted)
            for aid in to_unlink:
                conn.execute(
                    "UPDATE accounts SET seed_profile_id = '', updated_at = ? WHERE account_id = ?",
                    (now, aid),
                )
                unassigned.append(aid)

            to_link = sorted(wanted - currently_linked)
            for aid in to_link:
                cur = conn.execute(
                    "UPDATE accounts SET seed_profile_id = ?, updated_at = ? WHERE account_id = ?",
                    (profile_id, now, aid),
                )
                if cur.rowcount > 0:
                    assigned.append(aid)

            conn.commit()

        affected = sorted(set(assigned) | set(unassigned))
        return {"assigned": assigned, "unassigned": unassigned, "affected": affected}

    def create_session(
        self,
        session_id: str,
        start_time: Optional[str] = None,
        target_keywords: Optional[List[str]] = None,
        session_follow_target: int = 0,
        device_id: str = "default",
        account_id: str = "default",
        warming_stage: str = "",
        platform: str = "tiktok",
    ) -> bool:
        start_time = start_time or datetime.now().isoformat()
        keywords_json = json.dumps(target_keywords or [])
        device_id = device_id or "default"
        account_id = account_id or "default"
        warming_stage = warming_stage or ""
        clean_platform = normalize_platform(platform)
        try:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO sessions (
                        session_id, device_id, account_id, platform, start_time, state, target_keywords, session_follow_target, warming_stage
                    ) VALUES (?, ?, ?, ?, ?, 'RUNNING', ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state = 'RUNNING',
                        device_id = excluded.device_id,
                        account_id = excluded.account_id,
                        platform = excluded.platform,
                        start_time = excluded.start_time,
                        target_keywords = excluded.target_keywords,
                        session_follow_target = excluded.session_follow_target,
                        warming_stage = excluded.warming_stage
                    """,
                    (session_id, device_id, account_id, clean_platform, start_time, keywords_json, session_follow_target, warming_stage),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error creating session {session_id} in SQLite: {e}")
            return False

    def update_session_progress(
        self,
        session_id: str,
        duration_seconds: int,
        videos_watched: int,
        likes_count: int,
        favorites_count: int,
        comments_viewed: int,
        follows_count: int,
        ads_skipped: int,
        lives_skipped: int,
        niche_matched_count: int,
        state: str = "RUNNING",
        search_videos_watched: Optional[int] = None,
        fyp_videos_watched: Optional[int] = None,
        search_blocks_completed: Optional[int] = None,
        warming_stage: Optional[str] = None,
    ) -> bool:
        niche_match_rate = round(niche_matched_count / max(videos_watched, 1), 4)
        try:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE sessions SET
                        duration_seconds = ?,
                        videos_watched = ?,
                        likes_count = ?,
                        favorites_count = ?,
                        comments_viewed = ?,
                        follows_count = ?,
                        ads_skipped = ?,
                        lives_skipped = ?,
                        niche_matched_count = ?,
                        niche_match_rate = ?,
                        state = ?,
                        search_videos_watched = COALESCE(?, search_videos_watched),
                        fyp_videos_watched = COALESCE(?, fyp_videos_watched),
                        search_blocks_completed = COALESCE(?, search_blocks_completed),
                        warming_stage = COALESCE(?, warming_stage)
                    WHERE session_id = ?
                    """,
                    (
                        duration_seconds,
                        videos_watched,
                        likes_count,
                        favorites_count,
                        comments_viewed,
                        follows_count,
                        ads_skipped,
                        lives_skipped,
                        niche_matched_count,
                        niche_match_rate,
                        state,
                        search_videos_watched,
                        fyp_videos_watched,
                        search_blocks_completed,
                        warming_stage,
                        session_id,
                    ),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error updating session progress {session_id}: {e}")
            return False

    def log_video_interaction(
        self,
        session_id: str,
        caption: str = "",
        matched_keywords: Optional[List[str]] = None,
        is_niche: bool = False,
        is_ad: bool = False,
        is_live: bool = False,
        dwell_time_seconds: float = 0.0,
        action_liked: bool = False,
        action_favorited: bool = False,
        action_comment_viewed: bool = False,
        action_followed: bool = False,
        action_skipped_early: bool = False,
        timestamp: Optional[str] = None,
        source: str = "fyp",
        seed_term: str = "",
    ) -> bool:
        timestamp = timestamp or datetime.now().isoformat()
        kws_json = json.dumps(matched_keywords or [])
        source_val = "search" if source == "search" else "fyp"
        seed_val = (seed_term or "")[:200]
        try:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO video_interactions (
                        session_id, timestamp, caption, matched_keywords,
                        is_niche, is_ad, is_live, dwell_time_seconds,
                        action_liked, action_favorited, action_comment_viewed,
                        action_followed, action_skipped_early,
                        source, seed_term
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        timestamp,
                        caption[:1000],
                        kws_json,
                        1 if is_niche else 0,
                        1 if is_ad else 0,
                        1 if is_live else 0,
                        round(dwell_time_seconds, 2),
                        1 if action_liked else 0,
                        1 if action_favorited else 0,
                        1 if action_comment_viewed else 0,
                        1 if action_followed else 0,
                        1 if action_skipped_early else 0,
                        source_val,
                        seed_val,
                    ),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error logging video interaction for session {session_id}: {e}")
            return False

    def finalize_session(
        self,
        session_id: str,
        duration_seconds: int,
        videos_watched: int,
        likes_count: int,
        favorites_count: int,
        comments_viewed: int,
        follows_count: int,
        ads_skipped: int,
        lives_skipped: int,
        niche_matched_count: int,
        state: str = "COMPLETED",
        exit_reason: str = "",
        end_time: Optional[str] = None,
        search_videos_watched: Optional[int] = None,
        fyp_videos_watched: Optional[int] = None,
        search_blocks_completed: Optional[int] = None,
        warming_stage: Optional[str] = None,
    ) -> bool:
        end_time = end_time or datetime.now().isoformat()
        niche_match_rate = round(niche_matched_count / max(videos_watched, 1), 4)
        try:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE sessions SET
                        end_time = ?,
                        duration_seconds = ?,
                        videos_watched = ?,
                        likes_count = ?,
                        favorites_count = ?,
                        comments_viewed = ?,
                        follows_count = ?,
                        ads_skipped = ?,
                        lives_skipped = ?,
                        niche_matched_count = ?,
                        niche_match_rate = ?,
                        state = ?,
                        exit_reason = ?,
                        search_videos_watched = COALESCE(?, search_videos_watched),
                        fyp_videos_watched = COALESCE(?, fyp_videos_watched),
                        search_blocks_completed = COALESCE(?, search_blocks_completed),
                        warming_stage = COALESCE(?, warming_stage)
                    WHERE session_id = ?
                    """,
                    (
                        end_time,
                        duration_seconds,
                        videos_watched,
                        likes_count,
                        favorites_count,
                        comments_viewed,
                        follows_count,
                        ads_skipped,
                        lives_skipped,
                        niche_matched_count,
                        niche_match_rate,
                        state,
                        exit_reason,
                        search_videos_watched,
                        fyp_videos_watched,
                        search_blocks_completed,
                        warming_stage,
                        session_id,
                    ),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error finalizing session {session_id}: {e}")
            return False

    @staticmethod
    def _build_session_filters(
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
        alias: str = "",
    ) -> Tuple[str, List[Any]]:
        prefix = f"{alias}." if alias else ""
        clauses: List[str] = []
        params: List[Any] = []
        if device_id:
            clauses.append(f"{prefix}device_id = ?")
            params.append(device_id)
        if account_id:
            clauses.append(f"{prefix}account_id = ?")
            params.append(account_id)
        if platform and platform.lower() != "all":
            clauses.append(f"COALESCE({prefix}platform, 'tiktok') = ?")
            params.append(normalize_platform(platform))
        if not clauses:
            return "", []
        return "WHERE " + " AND ".join(clauses), params

    def get_today_usage(
        self,
        account_id: Optional[str] = None,
        device_id: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> Dict[str, int]:
        today_str = datetime.now().strftime("%Y-%m-%d")
        clauses = ["start_time LIKE ?"]
        params: List[Any] = [f"{today_str}%"]
        if account_id:
            clauses.append("account_id = ?")
            params.append(account_id)
        if device_id:
            clauses.append("device_id = ?")
            params.append(device_id)
        if platform and platform.lower() != "all":
            clauses.append("COALESCE(platform, 'tiktok') = ?")
            params.append(normalize_platform(platform))
        where_sql = " AND ".join(clauses)
        with self._get_connection() as conn:
            row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS sessions,
                    COALESCE(SUM(videos_watched), 0) AS videos_watched,
                    COALESCE(SUM(likes_count), 0) AS likes_count,
                    COALESCE(SUM(favorites_count), 0) AS favorites_count,
                    COALESCE(SUM(follows_count), 0) AS follows_count
                FROM sessions
                WHERE {where_sql}
                """,
                params,
            ).fetchone()
            return {k: int(row[k]) for k in row.keys()}

    def get_completed_session_count(
        self,
        account_id: Optional[str] = None,
        device_id: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> int:
        clauses = ["state IN ('COMPLETED', 'STOPPED')", "videos_watched > 0"]
        params: List[Any] = []
        if account_id:
            clauses.append("account_id = ?")
            params.append(account_id)
        if device_id:
            clauses.append("device_id = ?")
            params.append(device_id)
        if platform and platform.lower() != "all":
            clauses.append("COALESCE(platform, 'tiktok') = ?")
            params.append(normalize_platform(platform))
        where_sql = " AND ".join(clauses)
        with self._get_connection() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM sessions WHERE {where_sql}",
                params,
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def get_seed_term_stats(
        self,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
        limit: int = 12,
    ) -> List[Dict[str, Any]]:
        where_sql, params = self._build_session_filters(
            device_id=device_id, account_id=account_id, platform=platform, alias="s"
        )
        extra_filter = "vi.source = 'search' AND trim(vi.seed_term) != ''"
        if where_sql:
            combined_where = f"{where_sql} AND {extra_filter}"
        else:
            combined_where = f"WHERE {extra_filter}"

        with self._get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    lower(trim(vi.seed_term)) AS seed_term,
                    COUNT(*) AS videos_watched,
                    COALESCE(SUM(vi.action_liked), 0) AS likes_count,
                    COALESCE(SUM(vi.action_favorited), 0) AS favorites_count,
                    COALESCE(AVG(vi.dwell_time_seconds), 0.0) AS avg_dwell_seconds
                FROM video_interactions vi
                JOIN sessions s ON vi.session_id = s.session_id
                {combined_where}
                GROUP BY lower(trim(vi.seed_term))
                ORDER BY videos_watched DESC, likes_count DESC
                LIMIT ?
                """,
                (*params, limit),
            ).fetchall()
            return [
                {
                    "seed_term": r["seed_term"],
                    "videos_watched": int(r["videos_watched"]),
                    "likes_count": int(r["likes_count"]),
                    "favorites_count": int(r["favorites_count"]),
                    "avg_dwell_seconds": round(float(r["avg_dwell_seconds"]), 1),
                }
                for r in rows
            ]

    def get_sessions(
        self,
        limit: int = 50,
        offset: int = 0,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        where_sql, params = self._build_session_filters(device_id=device_id, account_id=account_id, platform=platform)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"""
                SELECT * FROM sessions
                {where_sql}
                ORDER BY start_time DESC
                LIMIT ? OFFSET ?
                """,
                (*params, limit, offset),
            )
            rows = cursor.fetchall()
            results = []
            for row in rows:
                item = dict(row)
                item["platform"] = normalize_platform(item.get("platform"))
                try:
                    item["target_keywords"] = json.loads(item["target_keywords"] or "[]")
                except Exception:
                    item["target_keywords"] = []
                results.append(item)
            return results

    def get_session_by_id(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,))
            row = cursor.fetchone()
            if not row:
                return None
            session_data = dict(row)
            session_data["platform"] = normalize_platform(session_data.get("platform"))
            try:
                session_data["target_keywords"] = json.loads(session_data["target_keywords"] or "[]")
            except Exception:
                session_data["target_keywords"] = []

            # Get video interactions
            cursor.execute(
                """
                SELECT * FROM video_interactions
                WHERE session_id = ?
                ORDER BY id ASC
                """,
                (session_id,),
            )
            video_rows = cursor.fetchall()
            videos = []
            for vr in video_rows:
                v = dict(vr)
                try:
                    v["matched_keywords"] = json.loads(v["matched_keywords"] or "[]")
                except Exception:
                    v["matched_keywords"] = []
                v["is_niche"] = bool(v["is_niche"])
                v["is_ad"] = bool(v["is_ad"])
                v["is_live"] = bool(v["is_live"])
                v["action_liked"] = bool(v["action_liked"])
                v["action_favorited"] = bool(v["action_favorited"])
                v["action_comment_viewed"] = bool(v["action_comment_viewed"])
                v["action_followed"] = bool(v["action_followed"])
                v["action_skipped_early"] = bool(v["action_skipped_early"])
                v["source"] = v.get("source") or "fyp"
                v["seed_term"] = v.get("seed_term") or ""
                videos.append(v)

            session_data["videos"] = videos
            return session_data

    def get_curated_ocr_interactions(
        self,
        session_limit: Optional[int] = 5,
        min_dwell: float = 2.0,
        limit_interactions: int = 150,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieves curated OCR video interaction records across recent sessions.
        Excludes ads and live streams. Prioritizes interactions with high dwell or positive actions.
        """
        where_sql, filter_params = self._build_session_filters(
            device_id=device_id, account_id=account_id, platform=platform
        )
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if session_limit and session_limit > 0:
                cursor.execute(
                    f"""
                    WITH target_sessions AS (
                        SELECT session_id FROM sessions {where_sql} ORDER BY start_time DESC LIMIT ?
                    )
                    SELECT v.* FROM video_interactions v
                    JOIN target_sessions s ON v.session_id = s.session_id
                    WHERE v.is_ad = 0 AND v.is_live = 0 AND length(trim(v.caption)) > 3
                      AND (v.dwell_time_seconds >= ? OR v.is_niche = 1 OR v.action_liked = 1 OR v.action_favorited = 1 OR v.action_followed = 1)
                    ORDER BY (v.action_liked * 3 + v.action_favorited * 3 + v.action_followed * 4 + v.is_niche * 2 + (v.dwell_time_seconds / 5.0)) DESC, v.id DESC
                    LIMIT ?
                    """,
                    (*filter_params, session_limit, min_dwell, limit_interactions),
                )
            elif where_sql:
                cursor.execute(
                    f"""
                    WITH target_sessions AS (
                        SELECT session_id FROM sessions {where_sql}
                    )
                    SELECT v.* FROM video_interactions v
                    JOIN target_sessions s ON v.session_id = s.session_id
                    WHERE v.is_ad = 0 AND v.is_live = 0 AND length(trim(v.caption)) > 3
                      AND (v.dwell_time_seconds >= ? OR v.is_niche = 1 OR v.action_liked = 1 OR v.action_favorited = 1 OR v.action_followed = 1)
                    ORDER BY (v.action_liked * 3 + v.action_favorited * 3 + v.action_followed * 4 + v.is_niche * 2 + (v.dwell_time_seconds / 5.0)) DESC, v.id DESC
                    LIMIT ?
                    """,
                    (*filter_params, min_dwell, limit_interactions),
                )
            else:
                cursor.execute(
                    """
                    SELECT v.* FROM video_interactions v
                    WHERE v.is_ad = 0 AND v.is_live = 0 AND length(trim(v.caption)) > 3
                      AND (v.dwell_time_seconds >= ? OR v.is_niche = 1 OR v.action_liked = 1 OR v.action_favorited = 1 OR v.action_followed = 1)
                    ORDER BY (v.action_liked * 3 + v.action_favorited * 3 + v.action_followed * 4 + v.is_niche * 2 + (v.dwell_time_seconds / 5.0)) DESC, v.id DESC
                    LIMIT ?
                    """,
                    (min_dwell, limit_interactions),
                )
            rows = cursor.fetchall()
            results = []
            for r in rows:
                item = dict(r)
                try:
                    item["matched_keywords"] = json.loads(item["matched_keywords"] or "[]")
                except Exception:
                    item["matched_keywords"] = []
                item["is_niche"] = bool(item["is_niche"])
                item["is_ad"] = bool(item["is_ad"])
                item["is_live"] = bool(item["is_live"])
                item["action_liked"] = bool(item["action_liked"])
                item["action_favorited"] = bool(item["action_favorited"])
                item["action_comment_viewed"] = bool(item["action_comment_viewed"])
                item["action_followed"] = bool(item["action_followed"])
                item["action_skipped_early"] = bool(item["action_skipped_early"])
                results.append(item)
            return results

    def delete_session(self, session_id: str) -> bool:
        try:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM video_interactions WHERE session_id = ?", (session_id,))
                conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting session {session_id}: {e}")
            return False

    def clear_all_sessions(self) -> bool:
        try:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM video_interactions")
                conn.execute("DELETE FROM sessions")
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error clearing sessions: {e}")
            return False

    # ------------------------------------------------------------------
    # Failure Reports Persistence & Queries
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_json_field(raw: Any, default: Any) -> Any:
        if isinstance(raw, type(default)):
            return raw
        try:
            parsed = json.loads(raw or json.dumps(default))
            return parsed if isinstance(parsed, type(default)) else default
        except Exception:
            return default

    def _row_to_failure_report(self, row: sqlite3.Row, include_heavy: bool = True) -> Dict[str, Any]:
        d = dict(row)
        d["platform"] = normalize_platform(d.get("platform"))
        d["resolved"] = bool(d.get("resolved", 0))
        d["detected_markers"] = self._parse_json_field(d.get("detected_markers"), [])
        d["suggested_hints"] = self._parse_json_field(d.get("suggested_hints"), [])
        d["context"] = self._parse_json_field(d.pop("context_json", "{}"), {})

        obs = self._parse_json_field(d.get("ocr_observations"), [])
        bcs = self._parse_json_field(d.get("breadcrumbs"), [])
        d["ocr_observations_count"] = len(obs)
        d["breadcrumbs_count"] = len(bcs)

        if include_heavy:
            d["ocr_observations"] = obs
            d["breadcrumbs"] = bcs
        else:
            d.pop("ocr_observations", None)
            d.pop("breadcrumbs", None)

        raw_p = d.get("screenshot_path") or ""
        ann_p = d.get("annotated_screenshot_path") or ""
        d["has_screenshot"] = bool(raw_p and os.path.exists(raw_p))
        d["has_annotated_screenshot"] = bool(ann_p and os.path.exists(ann_p))
        return d

    def create_failure_report(self, report: Dict[str, Any]) -> bool:
        try:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO failure_reports (
                        failure_id, timestamp, session_id, device_id, account_id, account_handle,
                        platform, severity, category, component, step, summary,
                        detected_state, detected_markers, ocr_text, ocr_observations,
                        exception_type, exception_message, traceback, breadcrumbs,
                        context_json, suggested_hints, screenshot_path, annotated_screenshot_path,
                        report_json_path, report_md_path, resolved, resolution_note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(failure_id) DO UPDATE SET
                        summary = excluded.summary,
                        resolved = excluded.resolved,
                        resolution_note = excluded.resolution_note
                    """,
                    (
                        str(report.get("failure_id") or ""),
                        str(report.get("timestamp") or datetime.now().isoformat()),
                        str(report.get("session_id") or ""),
                        str(report.get("device_id") or "default"),
                        str(report.get("account_id") or "default"),
                        str(report.get("account_handle") or ""),
                        normalize_platform(report.get("platform")),
                        str(report.get("severity") or "error"),
                        str(report.get("category") or "unknown_failure"),
                        str(report.get("component") or ""),
                        str(report.get("step") or ""),
                        str(report.get("summary") or "")[:2000],
                        str(report.get("detected_state") or ""),
                        json.dumps(report.get("detected_markers") or [], default=str),
                        str(report.get("ocr_text") or "")[:8000],
                        json.dumps(report.get("ocr_observations") or [], default=str),
                        str(report.get("exception_type") or ""),
                        str(report.get("exception_message") or "")[:2000],
                        str(report.get("traceback") or "")[:16000],
                        json.dumps(report.get("breadcrumbs") or [], default=str),
                        json.dumps(report.get("context") or {}, default=str),
                        json.dumps(report.get("suggested_hints") or [], default=str),
                        str(report.get("screenshot_path") or ""),
                        str(report.get("annotated_screenshot_path") or ""),
                        str(report.get("report_json_path") or ""),
                        str(report.get("report_md_path") or ""),
                        1 if report.get("resolved") else 0,
                        str(report.get("resolution_note") or ""),
                    ),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error creating failure report {report.get('failure_id')}: {e}")
            return False

    @staticmethod
    def _build_failure_filters(
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        resolved: Optional[bool] = None,
        session_id: Optional[str] = None,
    ) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if device_id:
            clauses.append("device_id = ?")
            params.append(device_id)
        if account_id:
            clauses.append("account_id = ?")
            params.append(account_id)
        if platform and platform.lower() != "all":
            clauses.append("COALESCE(platform, 'tiktok') = ?")
            params.append(normalize_platform(platform))
        if category and category.lower() != "all":
            clauses.append("category = ?")
            params.append(category)
        if severity and severity.lower() != "all":
            clauses.append("severity = ?")
            params.append(severity)
        if resolved is not None:
            clauses.append("resolved = ?")
            params.append(1 if resolved else 0)
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if not clauses:
            return "", []
        return "WHERE " + " AND ".join(clauses), params

    def get_failure_reports(
        self,
        limit: int = 50,
        offset: int = 0,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        resolved: Optional[bool] = None,
        session_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        where_sql, params = self._build_failure_filters(
            device_id=device_id,
            account_id=account_id,
            platform=platform,
            category=category,
            severity=severity,
            resolved=resolved,
            session_id=session_id,
        )
        with self._get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM failure_reports
                {where_sql}
                ORDER BY timestamp DESC
                LIMIT ? OFFSET ?
                """,
                (*params, limit, offset),
            ).fetchall()
            return [self._row_to_failure_report(r, include_heavy=False) for r in rows]

    def get_failure_report_by_id(self, failure_id: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM failure_reports WHERE failure_id = ?",
                (failure_id,),
            ).fetchone()
            return self._row_to_failure_report(row, include_heavy=True) if row else None

    def get_failure_summary(
        self,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> Dict[str, Any]:
        where_sql, params = self._build_failure_filters(
            device_id=device_id, account_id=account_id, platform=platform
        )
        cutoff_24h = datetime.fromtimestamp(datetime.now().timestamp() - 86400).isoformat()
        with self._get_connection() as conn:
            row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN resolved = 0 THEN 1 ELSE 0 END), 0) AS unresolved,
                    COALESCE(SUM(CASE WHEN severity = 'critical' AND resolved = 0 THEN 1 ELSE 0 END), 0) AS critical,
                    COALESCE(SUM(CASE WHEN timestamp >= ? THEN 1 ELSE 0 END), 0) AS last_24h
                FROM failure_reports
                {where_sql}
                """,
                (cutoff_24h, *params),
            ).fetchone()
            cat_rows = conn.execute(
                f"""
                SELECT category, COUNT(*) AS cnt
                FROM failure_reports
                {where_sql}
                GROUP BY category
                ORDER BY cnt DESC
                """,
                params,
            ).fetchall()
            return {
                "total": int(row["total"]) if row else 0,
                "unresolved": int(row["unresolved"]) if row else 0,
                "critical": int(row["critical"]) if row else 0,
                "last_24h": int(row["last_24h"]) if row else 0,
                "by_category": {str(r["category"]): int(r["cnt"]) for r in cat_rows},
            }

    def update_failure_resolution(
        self,
        failure_id: str,
        resolved: bool,
        resolution_note: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        existing = self.get_failure_report_by_id(failure_id)
        if not existing:
            return None
        with self._get_connection() as conn:
            if resolution_note is not None:
                conn.execute(
                    "UPDATE failure_reports SET resolved = ?, resolution_note = ? WHERE failure_id = ?",
                    (1 if resolved else 0, str(resolution_note)[:1000], failure_id),
                )
            else:
                conn.execute(
                    "UPDATE failure_reports SET resolved = ? WHERE failure_id = ?",
                    (1 if resolved else 0, failure_id),
                )
            conn.commit()
        return self.get_failure_report_by_id(failure_id)

    def delete_failure_report(self, failure_id: str) -> Optional[Dict[str, Any]]:
        existing = self.get_failure_report_by_id(failure_id)
        if not existing:
            return None
        try:
            with self._get_connection() as conn:
                conn.execute("DELETE FROM failure_reports WHERE failure_id = ?", (failure_id,))
                conn.commit()
            return existing
        except Exception as e:
            logger.error(f"Error deleting failure report {failure_id}: {e}")
            return None

    def clear_failure_reports(self, resolved_only: bool = False) -> List[Dict[str, Any]]:
        try:
            with self._get_connection() as conn:
                if resolved_only:
                    rows = conn.execute("SELECT * FROM failure_reports WHERE resolved = 1").fetchall()
                    deleted = [self._row_to_failure_report(r, include_heavy=False) for r in rows]
                    conn.execute("DELETE FROM failure_reports WHERE resolved = 1")
                else:
                    rows = conn.execute("SELECT * FROM failure_reports").fetchall()
                    deleted = [self._row_to_failure_report(r, include_heavy=False) for r in rows]
                    conn.execute("DELETE FROM failure_reports")
                conn.commit()
            return deleted
        except Exception as e:
            logger.error(f"Error clearing failure reports: {e}")
            return []
