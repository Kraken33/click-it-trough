import json
import logging
import os
import re
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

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
                    config_overrides TEXT DEFAULT '{}',
                    enabled INTEGER DEFAULT 1,
                    sort_order INTEGER DEFAULT 0,
                    last_warmed_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE CASCADE
                );
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    device_id TEXT DEFAULT 'default',
                    account_id TEXT DEFAULT 'default',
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

            # Idempotent migration for existing databases
            cursor.execute("PRAGMA table_info(sessions);")
            existing_cols = {row["name"] for row in cursor.fetchall()}
            if "device_id" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN device_id TEXT DEFAULT 'default';")
            if "account_id" not in existing_cols:
                cursor.execute("ALTER TABLE sessions ADD COLUMN account_id TEXT DEFAULT 'default';")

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
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_video_session_id ON video_interactions(session_id);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_start_time ON sessions(start_time DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_device_account ON sessions(device_id, account_id, start_time DESC);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_accounts_device_id ON accounts(device_id);")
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
    ) -> Dict[str, Any]:
        clean_handle = (handle or "").strip().lstrip("@")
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
                    account_id, device_id, handle, display_name, config_overrides,
                    enabled, sort_order, last_warmed_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?)
                """,
                (
                    account_id,
                    device_id,
                    clean_handle,
                    display_name or clean_handle,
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

        allowed = {"handle", "display_name", "config_overrides", "enabled", "sort_order", "last_warmed_at", "device_id"}
        updates = []
        params: List[Any] = []
        for k, v in fields.items():
            if k not in allowed or v is None:
                continue
            if k == "handle":
                v = str(v).strip().lstrip("@")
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

    def create_session(
        self,
        session_id: str,
        start_time: Optional[str] = None,
        target_keywords: Optional[List[str]] = None,
        session_follow_target: int = 0,
        device_id: str = "default",
        account_id: str = "default",
    ) -> bool:
        start_time = start_time or datetime.now().isoformat()
        keywords_json = json.dumps(target_keywords or [])
        device_id = device_id or "default"
        account_id = account_id or "default"
        try:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO sessions (
                        session_id, device_id, account_id, start_time, state, target_keywords, session_follow_target
                    ) VALUES (?, ?, ?, ?, 'RUNNING', ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state = 'RUNNING',
                        device_id = excluded.device_id,
                        account_id = excluded.account_id,
                        start_time = excluded.start_time,
                        target_keywords = excluded.target_keywords,
                        session_follow_target = excluded.session_follow_target
                    """,
                    (session_id, device_id, account_id, start_time, keywords_json, session_follow_target),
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
                        state = ?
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
    ) -> bool:
        timestamp = timestamp or datetime.now().isoformat()
        kws_json = json.dumps(matched_keywords or [])
        try:
            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO video_interactions (
                        session_id, timestamp, caption, matched_keywords,
                        is_niche, is_ad, is_live, dwell_time_seconds,
                        action_liked, action_favorited, action_comment_viewed,
                        action_followed, action_skipped_early
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                        exit_reason = ?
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
        if not clauses:
            return "", []
        return "WHERE " + " AND ".join(clauses), params

    def get_today_usage(
        self,
        account_id: Optional[str] = None,
        device_id: Optional[str] = None,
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

    def get_sessions(
        self,
        limit: int = 50,
        offset: int = 0,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        where_sql, params = self._build_session_filters(device_id=device_id, account_id=account_id)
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
    ) -> List[Dict[str, Any]]:
        """
        Retrieves curated OCR video interaction records across recent sessions.
        Excludes ads and live streams. Prioritizes interactions with high dwell or positive actions.
        """
        where_sql, filter_params = self._build_session_filters(device_id=device_id, account_id=account_id)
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
