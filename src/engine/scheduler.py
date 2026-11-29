import logging
import random
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from .session_runner import SessionRunner

logger = logging.getLogger(__name__)


class DailyRoutineScheduler:
    """
    Schedules 2-4 realistic human browsing sessions per day within natural time windows,
    injecting randomized start jitter and duration variations.
    """

    def __init__(self, runner: SessionRunner, config: Dict[str, Any]):
        self.runner = runner
        self.config = config.get("scheduler", {})
        self.enabled = self.config.get("enabled", False)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._daily_schedule: List[Dict[str, Any]] = []
        self._last_schedule_date: Optional[str] = None

    def start(self):
        """Starts the autonomous daily scheduler in background."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self._thread.start()
        logger.info("Autonomous daily routine scheduler started.")

    def stop(self):
        """Stops the scheduler."""
        self._stop_event.set()

    def _generate_today_plan(self):
        """Generates randomized schedule times for today."""
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        if self._last_schedule_date == today_str:
            return

        self._daily_schedule = []
        windows = self.config.get("windows", {})
        jitter_mins = self.config.get("start_jitter_minutes", 20)
        dur_min = self.config.get("session_duration_min", 12)
        dur_max = self.config.get("session_duration_max", 24)

        for win_name, (start_str, end_str) in windows.items():
            start_h, start_m = map(int, start_str.split(":"))
            base_time = now.replace(hour=start_h, minute=start_m, second=0, microsecond=0)
            jitter_sec = random.randint(-jitter_mins * 60, jitter_mins * 60)
            scheduled_start = base_time + timedelta(seconds=jitter_sec)
            duration_minutes = random.randint(dur_min, dur_max)

            self._daily_schedule.append({
                "window": win_name,
                "start_time": scheduled_start,
                "duration_minutes": duration_minutes,
                "executed": scheduled_start <= now,
            })

        self._last_schedule_date = today_str
        logger.info(f"Generated daily plan for {today_str}: {len(self._daily_schedule)} sessions.")

    def get_upcoming_sessions(self) -> List[Dict[str, Any]]:
        """Returns the current day's planned sessions for UI display."""
        self._generate_today_plan()
        result = []
        for s in self._daily_schedule:
            result.append({
                "window": s["window"],
                "start_time": s["start_time"].strftime("%H:%M"),
                "duration_minutes": s["duration_minutes"],
                "executed": s["executed"],
            })
        return result

    def _scheduler_loop(self):
        while not self._stop_event.is_set():
            if not self.enabled:
                time.sleep(10)
                continue

            self._generate_today_plan()
            now = datetime.now()

            for item in self._daily_schedule:
                if not item["executed"] and now >= item["start_time"]:
                    # Check if window hasn't expired (within 45 mins of scheduled start)
                    if (now - item["start_time"]).total_seconds() < 2700:
                        logger.info(f"Triggering scheduled {item['window']} session ({item['duration_minutes']}m)...")
                        item["executed"] = True
                        self.runner.start(duration_minutes=item["duration_minutes"])
                        # Wait for session to finish
                        while self.runner._thread and self.runner._thread.is_alive():
                            if self._stop_event.is_set():
                                break
                            time.sleep(5)
                    else:
                        item["executed"] = True  # Missed window

            time.sleep(30)


class DeviceScheduler:
    """
    Smart per-device daily scheduler supporting multiple accounts on the same iPhone.
    Schedules each enabled account's time windows and automatically spaces colliding
    slots with randomized cooldown gaps so sessions on the same device never overlap.
    """

    def __init__(self, device_id: str, fleet_manager: Any, db: Any):
        self.device_id = device_id
        self.fleet_manager = fleet_manager
        self.db = db
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._daily_schedule: List[Dict[str, Any]] = []
        self._last_schedule_date: Optional[str] = None

    @property
    def enabled(self) -> bool:
        device = self.db.get_device(self.device_id)
        if not device or not device.get("enabled", True):
            return False
        accounts = [a for a in self.db.get_accounts(self.device_id) if a.get("enabled", True)]
        for acct in accounts:
            eff_cfg = self.fleet_manager.get_effective_config(acct["account_id"])
            if eff_cfg.get("scheduler", {}).get("enabled", False):
                return True
        return False

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self._thread.start()
        logger.info(f"[{self.device_id}] Multi-account DeviceScheduler started.")

    def stop(self):
        self._stop_event.set()

    def invalidate_plan(self):
        """Forces plan regeneration on next read/tick (e.g. after account or config edits)."""
        with self._lock:
            self._last_schedule_date = None

    def _generate_today_plan(self):
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        with self._lock:
            if self._last_schedule_date == today_str:
                return

            accounts = [a for a in self.db.get_accounts(self.device_id) if a.get("enabled", True)]
            candidates: List[Dict[str, Any]] = []

            for acct in accounts:
                eff_cfg = self.fleet_manager.get_effective_config(acct["account_id"])
                sched_cfg = eff_cfg.get("scheduler", {})
                if not sched_cfg.get("enabled", False):
                    continue

                windows = sched_cfg.get("windows", {})
                jitter_mins = int(sched_cfg.get("start_jitter_minutes", 20))
                dur_min = int(sched_cfg.get("session_duration_min", 12))
                dur_max = int(sched_cfg.get("session_duration_max", 24))

                for win_name, win_bounds in windows.items():
                    if not isinstance(win_bounds, (list, tuple)) or len(win_bounds) < 2:
                        continue
                    start_str, end_str = win_bounds[0], win_bounds[1]
                    start_h, start_m = map(int, str(start_str).split(":"))
                    end_h, end_m = map(int, str(end_str).split(":"))
                    base_time = now.replace(hour=start_h, minute=start_m, second=0, microsecond=0)
                    window_end = now.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
                    if window_end <= base_time:
                        window_end += timedelta(days=1)

                    jitter_sec = random.randint(-jitter_mins * 60, jitter_mins * 60)
                    scheduled_start = base_time + timedelta(seconds=jitter_sec)
                    duration_minutes = random.randint(min(dur_min, dur_max), max(dur_min, dur_max))

                    candidates.append({
                        "account_id": acct["account_id"],
                        "account_handle": acct.get("handle") or acct.get("display_name") or acct["account_id"],
                        "platform": acct.get("platform", "tiktok"),
                        "window": win_name,
                        "start_time": scheduled_start,
                        "window_end": window_end,
                        "duration_minutes": duration_minutes,
                        "executed": False,
                    })

            candidates.sort(key=lambda s: s["start_time"])

            # Space overlapping slots on the same device with 10-15m cooldowns
            spaced: List[Dict[str, Any]] = []
            prev_end: Optional[datetime] = None
            for slot in candidates:
                if prev_end is not None:
                    gap_mins = random.randint(10, 15)
                    min_start = prev_end + timedelta(minutes=gap_mins)
                    if slot["start_time"] < min_start:
                        slot["start_time"] = min_start

                if slot["start_time"] > slot["window_end"] + timedelta(minutes=45):
                    logger.debug(
                        f"[{self.device_id}] Dropping overflow slot for @{slot['account_handle']} ({slot['window']})"
                    )
                    continue

                # Mark slots whose scheduled start is already in the past as executed so
                # server restarts or config edits never retroactively fire sessions.
                slot["executed"] = slot["start_time"] <= now
                prev_end = slot["start_time"] + timedelta(minutes=slot["duration_minutes"])
                spaced.append(slot)

            self._daily_schedule = spaced
            self._last_schedule_date = today_str
            logger.info(
                f"[{self.device_id}] Generated non-overlapping plan for {today_str}: "
                f"{len(self._daily_schedule)} session(s) across {len(accounts)} account(s)."
            )

    def get_upcoming_sessions(self) -> List[Dict[str, Any]]:
        self._generate_today_plan()
        with self._lock:
            return [
                {
                    "account_id": s["account_id"],
                    "account_handle": s["account_handle"],
                    "platform": s.get("platform", "tiktok"),
                    "window": s["window"],
                    "start_time": s["start_time"].strftime("%H:%M"),
                    "duration_minutes": s["duration_minutes"],
                    "executed": s["executed"],
                }
                for s in self._daily_schedule
            ]

    def _scheduler_loop(self):
        while not self._stop_event.is_set():
            if not self.enabled:
                time.sleep(10)
                continue

            self._generate_today_plan()
            now = datetime.now()

            due_item: Optional[Dict[str, Any]] = None
            with self._lock:
                for item in self._daily_schedule:
                    if not item["executed"] and now >= item["start_time"]:
                        item["executed"] = True
                        if (now - item["start_time"]).total_seconds() < 2700:
                            due_item = item
                            break

            if due_item:
                logger.info(
                    f"[{self.device_id}] Triggering scheduled {due_item['window']} session "
                    f"for @{due_item['account_handle']} ({due_item['duration_minutes']}m)..."
                )
                ok, msg = self.fleet_manager.start_account_session(
                    self.device_id,
                    due_item["account_id"],
                    duration_minutes=due_item["duration_minutes"],
                )
                if not ok:
                    logger.warning(f"[{self.device_id}] Scheduled start skipped: {msg}")
                else:
                    worker = self.fleet_manager.get_worker(self.device_id)
                    while worker.runner._thread and worker.runner._thread.is_alive():
                        if self._stop_event.is_set():
                            break
                        time.sleep(5)

            time.sleep(30)
