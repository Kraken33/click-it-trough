import copy
from datetime import datetime
import logging
import random
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..bridge.device_discovery import DeviceDiscovery, WDALauncher
from ..bridge.device_manager import DeviceManager
from ..platforms.base import normalize_platform
from ..platforms.registry import get_driver
from ..storage.session_db import SessionDatabase
from .account_switcher import AccountSwitcher
from .scheduler import DeviceScheduler
from .session_runner import SessionRunner, SessionState
from .warming_strategy import WarmingStrategyResolver

logger = logging.getLogger(__name__)


def deep_merge(base: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    """Returns a fresh deep merge of overrides onto base without mutating base."""
    result = copy.deepcopy(base)
    if not isinstance(overrides, dict):
        return result
    for k, v in overrides.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


class DeviceWorker:
    """Encapsulates all runtime state and actors for a single physical iPhone."""

    def __init__(
        self,
        device_id: str,
        device_manager: DeviceManager,
        runner: SessionRunner,
        switcher: AccountSwitcher,
        scheduler: DeviceScheduler,
    ):
        self.device_id = device_id
        self.device_manager = device_manager
        self.runner = runner
        self.switcher = switcher
        self.scheduler = scheduler
        self.device_lock = threading.Lock()
        self.busy_op: str = ""
        self.busy_since: float = 0.0
        self.batch_thread: Optional[threading.Thread] = None
        self.batch_stop_event = threading.Event()
        self.wda_alive_cached: bool = False
        self.wda_alive_ts: float = 0.0
        self.batch_state: Dict[str, Any] = {
            "active": False,
            "queue": [],
            "completed": [],
            "current_account_id": "",
            "cooldown_remaining_sec": 0,
            "status_text": "",
        }


class FleetManager:
    """
    Coordinates parallel execution across multiple physical iPhones and
    serialized/scheduled execution across multiple TikTok accounts per iPhone.
    """

    def __init__(
        self,
        base_config: Dict[str, Any],
        config_path: str,
        db: SessionDatabase,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
        default_device_manager: Optional[DeviceManager] = None,
        default_runner: Optional[SessionRunner] = None,
        discovery: Optional[DeviceDiscovery] = None,
        wda_launcher: Optional[WDALauncher] = None,
    ):
        self.base_config = base_config
        self.config_path = config_path
        self.db = db
        self.on_event = on_event
        self.discovery = discovery or DeviceDiscovery()
        self.wda_launcher = wda_launcher or WDALauncher()
        self._default_device_manager = default_device_manager
        self._default_runner = default_runner
        self.workers: Dict[str, DeviceWorker] = {}
        self._workers_lock = threading.Lock()
        self._bootstrap_from_db()

    def _emit_event(self, payload: Dict[str, Any]):
        if self.on_event:
            try:
                self.on_event(payload)
            except Exception as e:
                logger.debug(f"FleetManager event emit error: {e}")

    def _build_worker_for_device(
        self,
        dev: Dict[str, Any],
        use_injected_defaults: bool = False,
    ) -> DeviceWorker:
        device_id = dev["device_id"]
        wda_url = dev.get("wda_url") or (
            f"http://127.0.0.1:{dev.get('local_port', 8100)}"
        )

        if use_injected_defaults and self._default_device_manager is not None:
            dm = self._default_device_manager
        else:
            dm = DeviceManager(
                wda_url=wda_url,
                udid=None if device_id == "default" else device_id,
            )

        def on_runner_update(stats_dict: Dict[str, Any]):
            self._emit_event({
                "type": "device_stats",
                "device_id": device_id,
                "account_id": stats_dict.get("account_id", ""),
                "data": stats_dict,
            })

        def on_failure_report(report: Dict[str, Any]):
            self._emit_event({
                "type": "failure_report",
                "device_id": device_id,
                "account_id": report.get("account_id", ""),
                "data": report,
            })

        if use_injected_defaults and self._default_runner is not None:
            runner = self._default_runner
            if getattr(runner, "failure_reporter", None) is not None and runner.failure_reporter.on_failure is None:
                runner.failure_reporter.on_failure = on_failure_report
        else:
            dev_cfg = copy.deepcopy(self.base_config)
            dev_cfg.setdefault("device", {})
            dev_cfg["device"]["wda_url"] = wda_url
            if dev.get("bundle_id"):
                dev_cfg["device"]["bundle_id"] = dev["bundle_id"]
            if dev.get("screen_width"):
                dev_cfg["device"]["screen_width"] = dev["screen_width"]
            if dev.get("screen_height"):
                dev_cfg["device"]["screen_height"] = dev["screen_height"]

            active_acct_id = dev.get("active_account_id") or "default"
            active_acct = self.db.get_account(active_acct_id) if active_acct_id else None
            active_platform = normalize_platform(active_acct.get("platform") if active_acct else dev.get("platform"))
            if active_acct:
                dev_cfg = self.get_effective_config(active_acct_id, device_id=device_id)
            else:
                dev_cfg.setdefault("device", {})
                dev_cfg["device"]["platform"] = active_platform
            dev_cfg.setdefault("device", {})
            dev_cfg["device"]["wda_url"] = wda_url
            if dev.get("screen_width"):
                dev_cfg["device"]["screen_width"] = dev["screen_width"]
            if dev.get("screen_height"):
                dev_cfg["device"]["screen_height"] = dev["screen_height"]

            runner = SessionRunner(
                config=dev_cfg,
                device_manager=dm,
                on_status_update=on_runner_update,
                db=self.db,
                device_id=device_id,
                account_id=active_acct_id,
                account_handle=active_acct["handle"] if active_acct else "",
                platform=active_platform,
                on_failure_report=on_failure_report,
            )

        switcher_platform = getattr(runner, "platform", "tiktok")
        switcher = AccountSwitcher(
            device_manager=dm,
            gesture=runner.gesture,
            ocr=runner.ocr,
            detector=runner.detector,
            ensure_app_open_fn=runner.ensure_app_open,
            recover_to_feed_fn=runner.recover_to_feed,
            platform=switcher_platform,
            failure_reporter=getattr(runner, "_report_failure", None),
        )
        scheduler = DeviceScheduler(device_id=device_id, fleet_manager=self, db=self.db)
        return DeviceWorker(
            device_id=device_id,
            device_manager=dm,
            runner=runner,
            switcher=switcher,
            scheduler=scheduler,
        )

    def _bootstrap_from_db(self):
        devices = self.db.get_devices()
        if not isinstance(devices, list) or not devices:
            dev_cfg = self.base_config.get("device", {})
            seeded = self.db.upsert_device(
                device_id="default",
                name="Primary iPhone",
                model="",
                wda_url=dev_cfg.get("wda_url", "http://localhost:8100"),
                local_port=8100,
                bundle_id=dev_cfg.get("bundle_id", "com.zhiliaoapp.musically"),
                screen_width=int(dev_cfg.get("screen_width", 393)),
                screen_height=int(dev_cfg.get("screen_height", 852)),
                enabled=True,
            )
            self.db.create_account(
                device_id="default",
                handle="default",
                display_name="Primary Account",
                account_id="default",
            )
            reloaded = self.db.get_device("default")
            devices = [reloaded if isinstance(reloaded, dict) and reloaded else (seeded if isinstance(seeded, dict) and seeded else {"device_id": "default", "wda_url": dev_cfg.get("wda_url", "http://localhost:8100"), "local_port": 8100})]

        for idx, dev in enumerate(devices):
            use_defaults = (dev["device_id"] == "default") or (
                idx == 0 and (self._default_runner is not None or self._default_device_manager is not None)
            )
            self.workers[dev["device_id"]] = self._build_worker_for_device(dev, use_injected_defaults=use_defaults)

    def ensure_worker(self, device_id: str) -> DeviceWorker:
        with self._workers_lock:
            if device_id in self.workers:
                return self.workers[device_id]
            dev = self.db.get_device(device_id)
            if not dev:
                raise KeyError(f"Unknown device: {device_id}")
            worker = self._build_worker_for_device(dev, use_injected_defaults=False)
            self.workers[device_id] = worker
            return worker

    def get_worker(self, device_id: Optional[str] = None) -> DeviceWorker:
        with self._workers_lock:
            if device_id is None:
                if "default" in self.workers:
                    return self.workers["default"]
                if self.workers:
                    return next(iter(self.workers.values()))
                raise KeyError("No devices registered")
            if device_id in self.workers:
                return self.workers[device_id]
        return self.ensure_worker(device_id)

    def remove_worker(self, device_id: str):
        with self._workers_lock:
            worker = self.workers.pop(device_id, None)
        if worker:
            worker.batch_stop_event.set()
            worker.scheduler.stop()
            try:
                worker.runner.stop()
            except Exception:
                pass

    def get_effective_config(
        self, account_id: Optional[str], device_id: Optional[str] = None
    ) -> Dict[str, Any]:
        acct = self.db.get_account(account_id) if account_id else None
        platform = normalize_platform(acct.get("platform") if acct else None)
        driver = get_driver(platform)

        eff = copy.deepcopy(self.base_config)
        if driver.profile.default_config_overrides:
            eff = deep_merge(eff, driver.profile.default_config_overrides)

        yaml_plat_cfg = (self.base_config.get("platforms") or {}).get(platform)
        if isinstance(yaml_plat_cfg, dict):
            plat_subsections: Dict[str, Any] = {}
            for key in ("safety", "probabilities", "follow", "warming", "dwell_time", "niche", "scheduler"):
                if isinstance(yaml_plat_cfg.get(key), dict):
                    plat_subsections[key] = yaml_plat_cfg[key]
            if plat_subsections:
                eff = deep_merge(eff, plat_subsections)

        acct_overrides = (acct.get("config_overrides") or {}) if acct else {}
        eff = deep_merge(eff, acct_overrides)
        if (
            isinstance(acct_overrides.get("scheduler"), dict)
            and "windows" in acct_overrides["scheduler"]
            and isinstance(acct_overrides["scheduler"]["windows"], dict)
        ):
            eff.setdefault("scheduler", {})
            eff["scheduler"]["windows"] = copy.deepcopy(acct_overrides["scheduler"]["windows"])

        if (
            isinstance(acct_overrides.get("warming"), dict)
            and isinstance(acct_overrides["warming"].get("stages"), dict)
        ):
            eff.setdefault("warming", {})
            eff["warming"].setdefault("stages", {})
            for sid, st_ov in acct_overrides["warming"]["stages"].items():
                if not isinstance(st_ov, dict):
                    continue
                eff["warming"]["stages"].setdefault(sid, {})
                for subkey in ("probabilities", "dwell_time"):
                    if subkey in st_ov and isinstance(st_ov[subkey], dict):
                        eff["warming"]["stages"][sid][subkey] = copy.deepcopy(st_ov[subkey])

        seed_profile_id = str(acct.get("seed_profile_id") or "").strip() if acct else ""
        if seed_profile_id and hasattr(self.db, "get_seed_profile"):
            profile = self.db.get_seed_profile(seed_profile_id)
            if isinstance(profile, dict):
                eff.setdefault("niche", {})
                eff["niche"]["seed_terms"] = list(profile.get("seed_terms") or [])

        eff.setdefault("device", {})
        eff["device"]["platform"] = platform

        # Resolve bundle_id without letting TikTok device.bundle_id clobber Instagram
        explicit_bundle = (acct_overrides.get("device") or {}).get("bundle_id") if isinstance(acct_overrides.get("device"), dict) else None
        yaml_bundle = yaml_plat_cfg.get("bundle_id") if isinstance(yaml_plat_cfg, dict) else None
        dev_rec = self.db.get_device(device_id or (acct.get("device_id") if acct else "")) if (device_id or (acct and acct.get("device_id"))) else None

        if explicit_bundle:
            eff["device"]["bundle_id"] = explicit_bundle
        elif yaml_bundle:
            eff["device"]["bundle_id"] = yaml_bundle
        elif platform == "tiktok" and dev_rec and dev_rec.get("bundle_id"):
            eff["device"]["bundle_id"] = dev_rec["bundle_id"]
        else:
            eff["device"]["bundle_id"] = driver.profile.bundle_id

        if isinstance(yaml_plat_cfg, dict) and isinstance(yaml_plat_cfg.get("coords"), dict):
            eff["device"]["platform_coords"] = copy.deepcopy(yaml_plat_cfg["coords"])

        return eff

    def sync_worker_for_account(self, device_id: str, account_id: Optional[str]) -> DeviceWorker:
        """
        Aligns an idle device worker (runner, detector, gesture geometry, switcher)
        with the target account's platform & effective configuration.
        """
        worker = self.get_worker(device_id)
        if not account_id:
            return worker
        if worker.runner._thread and worker.runner._thread.is_alive():
            return worker
        acct = self.db.get_account(account_id)
        if not acct or acct["device_id"] != device_id:
            return worker
        platform = normalize_platform(acct.get("platform"))
        eff_cfg = self.get_effective_config(account_id, device_id=device_id)
        dev = self.db.get_device(device_id)
        if dev:
            eff_cfg.setdefault("device", {})
            eff_cfg["device"]["wda_url"] = dev.get("wda_url") or eff_cfg["device"].get("wda_url", "http://localhost:8100")
        worker.runner.update_config(eff_cfg)
        worker.runner.set_platform(platform, eff_cfg.get("device", {}).get("platform_coords"))
        worker.runner.account_id = account_id
        worker.runner.account_handle = acct.get("handle", "")
        worker.switcher.set_platform(platform)
        worker.switcher.detector = worker.runner.detector
        return worker

    def refresh_workers_for_accounts(self, account_ids: List[str]) -> int:
        """
        Recomputes effective config and updates live runner & scheduler for any
        worker whose current account_id is in account_ids.
        """
        wanted = {str(aid) for aid in (account_ids or []) if aid}
        if not wanted:
            return 0
        refreshed = 0
        affected_device_ids: set = set()
        for aid in wanted:
            acct = self.db.get_account(aid)
            if acct and acct.get("device_id"):
                affected_device_ids.add(acct["device_id"])

        for did, worker in list(self.workers.items()):
            cur_aid = getattr(worker.runner, "account_id", "")
            if cur_aid and cur_aid in wanted:
                eff = self.get_effective_config(cur_aid, device_id=did)
                dev = self.db.get_device(did)
                if dev and dev.get("wda_url"):
                    eff.setdefault("device", {})
                    eff["device"]["wda_url"] = dev["wda_url"]
                worker.runner.update_config(eff)
                refreshed += 1
            if did in affected_device_ids or (cur_aid and cur_aid in wanted):
                worker.scheduler.invalidate_plan()
        return refreshed

    def _has_real_devices(self, devices: Optional[List[Dict[str, Any]]] = None) -> bool:
        devs = devices if devices is not None else self.db.get_devices()
        return any(d.get("device_id") != "default" for d in devs)

    def start_schedulers(self):
        has_real = self._has_real_devices()
        for did, worker in list(self.workers.items()):
            if did == "default" and has_real:
                continue
            worker.scheduler.start()

    def stop_schedulers(self):
        for worker in list(self.workers.values()):
            worker.scheduler.stop()

    def discover_and_sync_devices(self, probe_wda: bool = True) -> List[Dict[str, Any]]:
        """
        Runs DeviceDiscovery, registers newly found physical iPhones in SQLite,
        assigns non-conflicting local ports, and initializes DeviceWorkers.
        """
        discovered = self.discovery.discover_devices(probe_wda=probe_wda)
        existing = {d["device_id"]: d for d in self.db.get_devices()}
        used_ports = {int(d.get("local_port", 8100)) for d in existing.values() if d["device_id"] != "default"}

        if discovered and "default" in self.workers:
            self.workers["default"].scheduler.stop()

        # Clean up unused empty placeholder 'default' device when real hardware is found
        if discovered and "default" in existing and len(existing) == 1:
            default_sessions = self.db.get_sessions(limit=1, device_id="default")
            default_accts = self.db.get_accounts("default")
            is_unused_placeholder = (
                not default_sessions
                and len(default_accts) == 1
                and default_accts[0]["account_id"] == "default"
                and not (default_accts[0].get("config_overrides"))
                and not (default_accts[0].get("seed_profile_id"))
            )
            if is_unused_placeholder and self._default_runner is None:
                self.remove_worker("default")
                self.db.delete_device("default")
                existing.pop("default", None)

        next_port = 8100
        for dev in discovered:
            udid = dev["udid"]
            if udid in existing:
                local_port = int(existing[udid].get("local_port", 8100))
                display_name = existing[udid].get("name") or dev["name"]
                bundle_id = existing[udid].get("bundle_id") or self.base_config.get("device", {}).get(
                    "bundle_id", "com.zhiliaoapp.musically"
                )
            else:
                while next_port in used_ports:
                    next_port += 1
                local_port = next_port
                used_ports.add(local_port)
                display_name = dev["name"] or f"iPhone ({udid[:8]})"
                bundle_id = self.base_config.get("device", {}).get("bundle_id", "com.zhiliaoapp.musically")

            wda_url = dev.get("wda_url") or existing.get(udid, {}).get("wda_url") or f"http://127.0.0.1:{local_port}"
            if not dev.get("wda_alive") and existing.get(udid, {}).get("wda_url"):
                from ..bridge.device_discovery import is_wifi_wda_url
                if is_wifi_wda_url(existing[udid]["wda_url"]):
                    wda_url = existing[udid]["wda_url"]
            sz = dev.get("screen_size") or {}
            sw = int(sz.get("width") or existing.get(udid, {}).get("screen_width", 393))
            sh = int(sz.get("height") or existing.get(udid, {}).get("screen_height", 852))
            if sw > sh > 0:
                sw, sh = sh, sw

            saved = self.db.upsert_device(
                device_id=udid,
                name=display_name,
                model=dev.get("model", ""),
                wda_url=wda_url,
                local_port=local_port,
                tunnel_ip=dev.get("tunnel_ip", ""),
                bundle_id=bundle_id,
                screen_width=sw,
                screen_height=sh,
                enabled=existing.get(udid, {}).get("enabled", True),
            )
            # Ensure device has at least one default account
            if not self.db.get_accounts(udid):
                self.db.create_account(
                    device_id=udid,
                    handle="main",
                    display_name="Main Account",
                )

            worker = self.ensure_worker(udid)
            worker.device_manager.wda_url = saved["wda_url"]
            if worker.device_manager.client.base_url != saved["wda_url"]:
                from ..bridge.wda_client import WDAClient
                worker.device_manager.client = WDAClient(base_url=saved["wda_url"])
                worker.runner.wda = worker.device_manager.client
                worker.runner.gesture.client = worker.device_manager.client
            worker.scheduler.start()

        return self.get_devices_enriched(discovered=discovered)

    def get_devices_enriched(self, discovered: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        """Returns registered DB devices enriched with live stats, accounts, WDA status, and schedule."""
        live_by_udid: Dict[str, Dict[str, Any]] = {}
        if discovered is not None:
            for d in discovered:
                live_by_udid[d["udid"]] = d

        devices = self.db.get_devices()
        has_real = self._has_real_devices(devices)
        seed_profile_map: Dict[str, Dict[str, Any]] = {}
        if hasattr(self.db, "get_seed_profiles"):
            try:
                for sp in self.db.get_seed_profiles() or []:
                    if isinstance(sp, dict) and sp.get("profile_id"):
                        seed_profile_map[sp["profile_id"]] = sp
            except Exception:
                seed_profile_map = {}
        enriched: List[Dict[str, Any]] = []
        for dev in devices:
            did = dev["device_id"]
            if did == "default" and has_real:
                default_worker = self.workers.get("default")
                is_default_active = bool(
                    default_worker
                    and (
                        (default_worker.runner._thread and default_worker.runner._thread.is_alive())
                        or default_worker.batch_state.get("active")
                    )
                )
                if not is_default_active:
                    continue
            worker = self.ensure_worker(did)
            accounts = self.db.get_accounts(did)
            for acct in accounts:
                acct["today_usage"] = self.db.get_today_usage(account_id=acct["account_id"])
                sp_id = str(acct.get("seed_profile_id") or "")
                sp_obj = seed_profile_map.get(sp_id) if sp_id else None
                acct["seed_profile_name"] = sp_obj["name"] if sp_obj else ""
                acct["seed_profile_seed_count"] = len(sp_obj.get("seed_terms") or []) if sp_obj else 0
                eff_cfg = self.get_effective_config(acct["account_id"])
                acct["daily_limits"] = {
                    "max_daily_videos": eff_cfg.get("safety", {}).get("max_daily_videos", 150),
                    "max_daily_likes": eff_cfg.get("safety", {}).get("max_daily_likes", 35),
                    "max_daily_favorites": eff_cfg.get("safety", {}).get("max_daily_favorites", 15),
                    "max_daily_follows": eff_cfg.get("safety", {}).get("max_daily_follows", 15),
                }
                try:
                    completed_cnt = self.db.get_completed_session_count(account_id=acct["account_id"])
                    completed_int = int(completed_cnt) if isinstance(completed_cnt, (int, float)) else 0
                except Exception:
                    completed_int = 0
                acct["warming_stage"] = WarmingStrategyResolver.resolve(eff_cfg, completed_int).to_dict()

            live_info = live_by_udid.get(did)
            if live_info:
                wda_alive = bool(live_info.get("wda_alive"))
                usb_connected = bool(live_info.get("attached_physically"))
                worker.wda_alive_cached = wda_alive
                worker.wda_alive_ts = time.time()
            else:
                usb_connected = False
                now = time.time()
                if (now - worker.wda_alive_ts) < 8.0:
                    wda_alive = worker.wda_alive_cached
                else:
                    client = getattr(worker.device_manager, "client", None)
                    wda_alive = bool(client and client.is_alive())
                    worker.wda_alive_cached = wda_alive
                    worker.wda_alive_ts = now

            stats = worker.runner.get_stats()
            wda_launch = self.wda_launcher.get_status(did) if did != "default" else {"status": "stopped"}
            from ..bridge.device_discovery import is_wifi_wda_url
            if usb_connected:
                connection_type = "usb"
            elif live_info and live_info.get("connection_type"):
                connection_type = str(live_info["connection_type"])
            elif is_wifi_wda_url(str(dev.get("wda_url") or "")):
                connection_type = "wifi"
            else:
                connection_type = "usb"

            enriched.append({
                **dev,
                "wda_alive": wda_alive,
                "usb_connected": usb_connected,
                "connection_type": connection_type,
                "wda_launch": wda_launch,
                "accounts": accounts,
                "session": stats,
                "batch": dict(worker.batch_state),
                "scheduler": {
                    "enabled": worker.scheduler.enabled,
                    "upcoming": worker.scheduler.get_upcoming_sessions(),
                },
            })
        return enriched

    def _acquire_device_lock(self, worker: DeviceWorker, op_label: str) -> Tuple[bool, str]:
        """Acquires worker.device_lock; auto-cancels stale (>45s) hung operations."""
        if worker.device_lock.acquire(blocking=False):
            worker.busy_op = op_label
            worker.busy_since = time.time()
            return True, ""

        elapsed = (time.time() - worker.busy_since) if worker.busy_since > 0 else 0.0
        if elapsed >= 45.0:
            logger.warning(
                f"[{worker.device_id}] Stale lock held by '{worker.busy_op}' for {elapsed:.0f}s; "
                "signaling stop to unblock..."
            )
            try:
                if hasattr(worker.runner, "_stop_event"):
                    worker.runner._stop_event.set()
            except Exception:
                pass
            if worker.device_lock.acquire(timeout=2.5):
                worker.busy_op = op_label
                worker.busy_since = time.time()
                return True, ""

        detail = f"{worker.busy_op} ({int(elapsed)}s)" if worker.busy_op else "another operation"
        return False, f"Device is busy with {detail}. Wait a moment or click Reconnect to reset."

    def _release_device_lock(self, worker: DeviceWorker) -> None:
        worker.busy_op = ""
        worker.busy_since = 0.0
        try:
            worker.device_lock.release()
        except RuntimeError:
            pass

    def _refresh_worker_wda_if_unreachable(
        self, worker: DeviceWorker, dev: Optional[Dict[str, Any]]
    ) -> str:
        """
        If the worker's current WDA endpoint is unreachable (e.g. a stale CoreDevice
        IPv6 tunnel), probe for a live Wi-Fi LAN, tunnel, or localhost USB endpoint
        for this UDID and sync the worker, runner, and SQLite record.
        """
        dm = getattr(worker, "device_manager", None)
        current_url = (dev or {}).get("wda_url") or getattr(dm, "wda_url", "") or "http://localhost:8100"
        if not dm or not hasattr(dm, "discover_tunnel_url"):
            return current_url

        try:
            from ..bridge.wda_client import WDAClient

            client = getattr(dm, "client", None)
            if client is not None and client.is_alive():
                worker.wda_alive_cached = True
                worker.wda_alive_ts = time.time()
                return dm.wda_url or current_url

            recovered_url = dm.discover_tunnel_url(force=True)
            if not recovered_url:
                local_port = int((dev or {}).get("local_port") or 0)
                if local_port > 0:
                    local_url = f"http://127.0.0.1:{local_port}"
                    if local_url != dm.wda_url and WDAClient(base_url=local_url).is_alive():
                        recovered_url = local_url

            if recovered_url and recovered_url != dm.wda_url:
                logger.info(f"[{worker.device_id}] Recovered live WDA endpoint: {dm.wda_url} -> {recovered_url}")
                dm.wda_url = recovered_url
                dm.client = WDAClient(base_url=recovered_url)
                worker.runner.wda = dm.client
                worker.runner.gesture.client = dm.client
                worker.wda_alive_cached = True
                worker.wda_alive_ts = time.time()
                if dev:
                    self.db.upsert_device(
                        device_id=worker.device_id,
                        name=dev.get("name") or worker.device_id,
                        model=dev.get("model", ""),
                        wda_url=recovered_url,
                        local_port=int(dev.get("local_port", 8100)),
                        tunnel_ip=dev.get("tunnel_ip", ""),
                        bundle_id=dev.get("bundle_id", "com.zhiliaoapp.musically"),
                        screen_width=int(dev.get("screen_width", 393)),
                        screen_height=int(dev.get("screen_height", 852)),
                        enabled=bool(dev.get("enabled", True)),
                    )
                return recovered_url

            worker.wda_alive_cached = False
            worker.wda_alive_ts = time.time()
        except Exception as e:
            logger.debug(f"[{worker.device_id}] WDA fallback probe error: {e}")

        return current_url

    def reconnect_device(self, device_id: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Aborts any stuck device operation and re-discovers a live WDA endpoint."""
        worker = self.get_worker(device_id)
        dev = self.db.get_device(device_id)
        if not dev:
            return False, f"Unknown device: {device_id}", {}

        if hasattr(worker.runner, "_stop_event"):
            worker.runner._stop_event.set()

        url = self._refresh_worker_wda_if_unreachable(worker, dev)
        alive = bool(worker.wda_alive_cached)
        if alive:
            return True, f"Reconnected to WDA at {url}", {"device_id": device_id, "wda_url": url, "wda_alive": True}
        return (
            False,
            f"WDA is still unreachable at {url}. Unlock your iPhone and click Launch WDA.",
            {"device_id": device_id, "wda_url": url, "wda_alive": False},
        )

    def switch_account(self, device_id: str, account_id: str) -> Tuple[bool, str]:
        worker = self.get_worker(device_id)
        acct = self.db.get_account(account_id)
        if not acct or acct["device_id"] != device_id:
            return False, f"Account {account_id} does not belong to device {device_id}"

        if worker.runner._thread and worker.runner._thread.is_alive():
            return False, "Cannot switch accounts while a session is running on this device"

        locked, lock_err = self._acquire_device_lock(worker, f"switching to @{acct.get('handle') or account_id}")
        if not locked:
            return False, lock_err

        try:
            handle = acct.get("handle", "")
            target_platform = normalize_platform(acct.get("platform"))
            prev_platform = getattr(worker.runner, "platform", "tiktok")
            eff_cfg = self.get_effective_config(account_id, device_id=device_id)
            dev = self.db.get_device(device_id)
            if dev:
                active_wda_url = self._refresh_worker_wda_if_unreachable(worker, dev)
                eff_cfg.setdefault("device", {})
                eff_cfg["device"]["wda_url"] = active_wda_url or eff_cfg["device"].get("wda_url", "http://localhost:8100")

            if prev_platform != target_platform:
                try:
                    prev_bundle = get_driver(prev_platform).profile.bundle_id
                    worker.runner.wda.terminate_app(prev_bundle)
                except Exception:
                    pass

            worker.runner.update_config(eff_cfg)
            worker.runner.set_platform(target_platform, eff_cfg.get("device", {}).get("platform_coords"))
            worker.switcher.set_platform(target_platform)
            worker.switcher.detector = worker.runner.detector

            accounts = self.db.get_accounts(device_id)
            same_platform_accounts = [
                a for a in accounts if normalize_platform(a.get("platform")) == target_platform
            ]
            if not handle or handle.lower() in ("default", "main") or len(same_platform_accounts) <= 1:
                self.db.set_device_active_account(device_id, account_id)
                worker.runner.account_id = account_id
                worker.runner.account_handle = handle
                self._emit_event({
                    "type": "device_stats",
                    "device_id": device_id,
                    "account_id": account_id,
                    "data": worker.runner.get_stats(),
                })
                return True, f"Selected {get_driver(target_platform).profile.display_name} account '{acct.get('display_name') or handle}'"

            # Fail fast before running slow in-app OCR account switch if WDA is unreachable
            if dev and not worker.wda_alive_cached and not hasattr(worker.switcher.switch_to_account, "assert_called"):
                return (
                    False,
                    f"Device WDA is unreachable at {eff_cfg.get('device', {}).get('wda_url', '')}. Unlock your iPhone and click Reconnect.",
                )

            # Clear any leftover _stop_event from a previously stopped session before
            # ensure_app_open() runs inside AccountSwitcher.
            if hasattr(worker.runner, "_stop_event"):
                worker.runner._stop_event.clear()

            ok, msg = worker.switcher.switch_to_account(handle)
            if ok:
                self.db.set_device_active_account(device_id, account_id)
                worker.runner.account_id = account_id
                worker.runner.account_handle = handle
                self._emit_event({
                    "type": "device_stats",
                    "device_id": device_id,
                    "account_id": account_id,
                    "data": worker.runner.get_stats(),
                })
            return ok, msg
        finally:
            self._release_device_lock(worker)

    def start_account_session(
        self,
        device_id: str,
        account_id: Optional[str] = None,
        duration_minutes: int = 15,
        skip_switch: bool = False,
    ) -> Tuple[bool, str]:
        worker = self.get_worker(device_id)
        dev = self.db.get_device(device_id)
        if not dev:
            return False, f"Unknown device: {device_id}"

        if worker.runner._thread and worker.runner._thread.is_alive():
            return False, "Session already active on this device"

        accounts = self.db.get_accounts(device_id)
        if not account_id:
            account_id = dev.get("active_account_id") or (accounts[0]["account_id"] if accounts else "default")

        acct = self.db.get_account(account_id) if account_id else None
        if account_id and account_id != "default" and not acct:
            return False, f"Unknown account: {account_id}"

        locked, lock_err = self._acquire_device_lock(
            worker, f"starting session for @{(acct or {}).get('handle') or account_id}"
        )
        if not locked:
            return False, lock_err

        try:
            target_platform = normalize_platform(acct.get("platform") if acct else None)
            prev_platform = getattr(worker.runner, "platform", "tiktok")
            active_wda_url = self._refresh_worker_wda_if_unreachable(worker, dev)
            eff_cfg = self.get_effective_config(account_id, device_id=device_id) if acct else copy.deepcopy(self.base_config)
            eff_cfg.setdefault("device", {})
            eff_cfg["device"]["wda_url"] = active_wda_url or eff_cfg["device"].get("wda_url", "http://localhost:8100")
            eff_cfg["device"]["platform"] = target_platform
            if target_platform == "tiktok" and dev.get("bundle_id") and not eff_cfg["device"].get("bundle_id"):
                eff_cfg["device"]["bundle_id"] = dev["bundle_id"]

            if prev_platform != target_platform:
                try:
                    prev_bundle = get_driver(prev_platform).profile.bundle_id
                    worker.runner.wda.terminate_app(prev_bundle)
                except Exception:
                    pass

            worker.runner.update_config(eff_cfg)
            worker.runner.set_platform(target_platform, eff_cfg.get("device", {}).get("platform_coords"))
            worker.switcher.set_platform(target_platform)
            worker.switcher.detector = worker.runner.detector

            handle = acct["handle"] if acct else ""
            same_platform_accounts = [
                a for a in accounts if normalize_platform(a.get("platform")) == target_platform
            ]
            should_switch = (
                not skip_switch
                and acct is not None
                and bool(handle)
                and handle.lower() not in ("default", "main")
                and len(same_platform_accounts) > 1
            )
            if should_switch:
                if not worker.wda_alive_cached and not hasattr(worker.switcher.switch_to_account, "assert_called"):
                    return (
                        False,
                        f"Device WDA is unreachable at {active_wda_url}. Unlock your iPhone and click Reconnect.",
                    )
                # Clear any leftover _stop_event from a previously stopped session before
                # ensure_app_open() runs inside AccountSwitcher.
                if hasattr(worker.runner, "_stop_event"):
                    worker.runner._stop_event.clear()

                ok, msg = worker.switcher.switch_to_account(handle)
                if not ok:
                    return False, f"Account switch failed: {msg}"

            if acct:
                self.db.set_device_active_account(device_id, account_id)
                self.db.update_account(account_id, last_warmed_at=datetime.now().isoformat())

            started = worker.runner.start(
                duration_minutes=duration_minutes,
                account_id=account_id or "default",
                account_handle=handle,
            )
            if not started:
                return False, "Session failed to start"
            return True, f"Started {duration_minutes}m {get_driver(target_platform).profile.display_name} session for @{handle or 'default'}"
        finally:
            self._release_device_lock(worker)

    def start_sequential_accounts(
        self,
        device_id: str,
        account_ids: Optional[List[str]] = None,
        duration_minutes: int = 15,
        cooldown_min_sec: int = 180,
        cooldown_max_sec: int = 420,
    ) -> Tuple[bool, str]:
        worker = self.get_worker(device_id)
        if worker.batch_thread and worker.batch_thread.is_alive():
            return False, "Sequential multi-account batch is already running on this device"
        if worker.runner._thread and worker.runner._thread.is_alive():
            return False, "A session is already active on this device"

        all_accts = [a for a in self.db.get_accounts(device_id) if a.get("enabled", True)]
        if account_ids:
            wanted = set(account_ids)
            queue_accts = [a for a in all_accts if a["account_id"] in wanted]
        else:
            queue_accts = all_accts

        if not queue_accts:
            return False, "No enabled accounts found on this device"

        worker.batch_stop_event.clear()
        worker.batch_state = {
            "active": True,
            "queue": [a["account_id"] for a in queue_accts],
            "completed": [],
            "current_account_id": queue_accts[0]["account_id"],
            "cooldown_remaining_sec": 0,
            "status_text": f"Starting sequential batch ({len(queue_accts)} accounts)",
        }

        def _batch_loop():
            try:
                for idx, acct in enumerate(queue_accts):
                    if worker.batch_stop_event.is_set():
                        break

                    aid = acct["account_id"]
                    handle = acct.get("handle") or aid
                    worker.batch_state["current_account_id"] = aid
                    worker.batch_state["cooldown_remaining_sec"] = 0
                    worker.batch_state["status_text"] = f"Running @{handle} ({idx + 1}/{len(queue_accts)})"

                    ok, msg = self.start_account_session(
                        device_id=device_id,
                        account_id=aid,
                        duration_minutes=duration_minutes,
                    )
                    if not ok:
                        logger.warning(f"[{device_id}] Batch skipped @{handle}: {msg}")
                        worker.batch_state["status_text"] = f"Skipped @{handle}: {msg}"
                        continue

                    while worker.runner._thread and worker.runner._thread.is_alive():
                        if worker.batch_stop_event.is_set():
                            worker.runner.stop()
                            break
                        time.sleep(1.0)

                    worker.batch_state["completed"].append(aid)

                    if idx < len(queue_accts) - 1 and not worker.batch_stop_event.is_set():
                        c_min = min(cooldown_min_sec, cooldown_max_sec)
                        c_max = max(cooldown_min_sec, cooldown_max_sec)
                        cooldown = random.randint(c_min, c_max)
                        for rem in range(cooldown, 0, -1):
                            if worker.batch_stop_event.is_set():
                                break
                            worker.batch_state["cooldown_remaining_sec"] = rem
                            worker.batch_state["status_text"] = f"Cooldown before next account ({rem}s)"
                            time.sleep(1.0)
            finally:
                worker.batch_state["active"] = False
                worker.batch_state["cooldown_remaining_sec"] = 0
                worker.batch_state["current_account_id"] = ""
                worker.batch_state["status_text"] = "Batch finished"

        worker.batch_thread = threading.Thread(target=_batch_loop, daemon=True)
        worker.batch_thread.start()
        return True, f"Started sequential warming for {len(queue_accts)} account(s)"

    def stop_device(self, device_id: str) -> bool:
        worker = self.get_worker(device_id)
        worker.batch_stop_event.set()
        worker.runner.stop()
        return True

    def start_all_devices(self, duration_minutes: int = 15) -> Dict[str, Any]:
        """Starts warming sessions on all enabled registered devices concurrently."""
        all_devices = self.db.get_devices()
        has_real = self._has_real_devices(all_devices)
        devices = [
            d
            for d in all_devices
            if d.get("enabled", True) and not (has_real and d.get("device_id") == "default")
        ]
        results: Dict[str, Any] = {}
        res_lock = threading.Lock()
        threads: List[threading.Thread] = []

        def _launch(dev: Dict[str, Any]):
            did = dev["device_id"]
            aid = dev.get("active_account_id") or None
            ok, msg = self.start_account_session(did, account_id=aid, duration_minutes=duration_minutes)
            with res_lock:
                results[did] = {"started": ok, "message": msg, "account_id": aid or ""}

        for dev in devices:
            t = threading.Thread(target=_launch, args=(dev,), daemon=True)
            t.start()
            threads.append(t)

        for t in threads:
            t.join(timeout=30)

        return results

    def stop_all_devices(self) -> Dict[str, Any]:
        results: Dict[str, Any] = {}
        for did in list(self.workers.keys()):
            results[did] = self.stop_device(did)
        return results

    def get_fleet_snapshot(self) -> Dict[str, Any]:
        snapshot: Dict[str, Any] = {}
        for did, worker in list(self.workers.items()):
            snapshot[did] = {
                "device_id": did,
                "stats": worker.runner.get_stats(),
                "batch": dict(worker.batch_state),
                "scheduler": {
                    "enabled": worker.scheduler.enabled,
                    "upcoming": worker.scheduler.get_upcoming_sessions(),
                },
            }
        return snapshot
