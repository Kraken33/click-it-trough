import asyncio
import base64
import copy
import csv
import io
import json
import logging
import os
import threading
import time
import traceback
from typing import Any, Dict, List, Optional
import yaml
from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from ..bridge.device_discovery import DeviceDiscovery, WDALauncher
from ..bridge.device_manager import DeviceManager
from ..bridge.wda_client import WDAClient
from ..engine.fleet_manager import DeviceWorker, FleetManager, deep_merge
from ..engine.scheduler import DailyRoutineScheduler
from ..engine.session_runner import SessionRunner
from ..engine.warming_strategy import WarmingStrategyResolver, normalize_stages_payload
from ..platforms.base import normalize_platform
from ..platforms.registry import list_platforms
from ..safety.failure_reporter import render_markdown_report, safe_delete_report_dir
from ..storage import AnalyticsEngine, SessionDatabase
from ..vision.niche_expander import NicheExpander

logger = logging.getLogger(__name__)


def deep_update(base: dict, update: dict) -> dict:
    """Recursively updates nested dictionaries in base with values from update."""
    for k, v in update.items():
        if isinstance(v, dict) and k in base and isinstance(base[k], dict):
            deep_update(base[k], v)
        else:
            base[k] = v
    return base


def _replace_warming_stage_subdicts(
    target_cfg: Dict[str, Any],
    payload: Dict[str, Any],
    base_stages: Optional[Dict[str, Any]] = None,
) -> None:
    """Ensure warming.stages sub-dicts (probabilities, dwell_time) replace cleanly and normalize bounds."""
    warming_payload = payload.get("warming")
    if not isinstance(warming_payload, dict) or not isinstance(warming_payload.get("stages"), dict):
        return
    target_cfg.setdefault("warming", {})
    raw_stages = warming_payload["stages"]
    merged_base = (
        base_stages
        if isinstance(base_stages, dict)
        else (target_cfg["warming"].get("stages") if isinstance(target_cfg["warming"].get("stages"), dict) else None)
    )
    normalized = normalize_stages_payload(raw_stages, base_stages=merged_base)
    # Only persist stage IDs that were present in raw_stages or already in target_cfg
    existing_stages = target_cfg["warming"].get("stages") if isinstance(target_cfg["warming"].get("stages"), dict) else {}
    out_stages: Dict[str, Any] = dict(existing_stages)
    for sid, st_val in normalized.items():
        if sid in raw_stages or sid in existing_stages:
            out_stages[sid] = st_val
    target_cfg["warming"]["stages"] = out_stages


def _scope_limit(scope: str) -> Optional[int]:
    return {"last_1": 1, "last_5": 5, "last_10": 10, "all": None}.get(scope, 5)


def _persist_yaml_config(cfg_path: str, cfg: Dict[str, Any]):
    dir_name = os.path.dirname(cfg_path)
    if dir_name:
        os.makedirs(dir_name, exist_ok=True)
    temp_path = f"{cfg_path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, default_flow_style=False, sort_keys=False)
    os.replace(temp_path, cfg_path)


def create_app(
    config_path: str = "config/default_config.yaml",
    device_manager: Optional[DeviceManager] = None,
    runner: Optional[SessionRunner] = None,
    config: Optional[dict] = None,
    db: Optional[SessionDatabase] = None,
) -> FastAPI:
    abs_config_path = os.path.abspath(config_path)
    if config is None:
        with open(abs_config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

    app = FastAPI(title="FeedTune", version="2.0.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if device_manager is None:
        device_manager = DeviceManager(
            wda_url=config.get("device", {}).get("wda_url", "http://localhost:8100")
        )
    active_websockets: List[WebSocket] = []

    def _broadcast_ws_payload(payload: Dict[str, Any]):
        loop = getattr(app.state, "loop", None)
        if not loop:
            return
        msg = json.dumps(payload, default=str)
        for ws in list(active_websockets):
            try:
                asyncio.run_coroutine_threadsafe(ws.send_text(msg), loop=loop)
            except Exception:
                pass

    def on_fleet_event(payload: Dict[str, Any]):
        _broadcast_ws_payload(payload)
        # Also emit legacy `stats` frame for the primary/default device
        default_id = getattr(fleet_manager.get_worker(None), "device_id", "default")
        if payload.get("type") == "device_stats" and payload.get("device_id") == default_id:
            _broadcast_ws_payload({"type": "stats", "data": payload.get("data", {})})

    if db is None:
        candidate_db = getattr(runner, "db", None) if runner else None
        if isinstance(candidate_db, SessionDatabase):
            db = candidate_db
    if db is None:
        db = SessionDatabase()
    analytics = AnalyticsEngine(db)
    discovery = DeviceDiscovery()
    wda_launcher = WDALauncher()

    def on_runner_update(stats_dict: Dict[str, Any]):
        did = stats_dict.get("device_id", "default")
        on_fleet_event({
            "type": "device_stats",
            "device_id": did,
            "account_id": stats_dict.get("account_id", ""),
            "data": stats_dict,
        })

    def on_runner_failure(report: Dict[str, Any]):
        did = report.get("device_id", "default")
        on_fleet_event({
            "type": "failure_report",
            "device_id": did,
            "account_id": report.get("account_id", ""),
            "data": report,
        })

    if runner is None:
        runner = SessionRunner(
            config=copy.deepcopy(config),
            device_manager=device_manager,
            on_status_update=on_runner_update,
            db=db,
            on_failure_report=on_runner_failure,
        )
    else:
        if getattr(runner, "db", None) is None:
            runner.db = db
        if getattr(runner, "failure_reporter", None) is not None and getattr(runner.failure_reporter, "on_failure", None) is None:
            runner.failure_reporter.on_failure = on_runner_failure

    fleet_manager = FleetManager(
        base_config=config,
        config_path=abs_config_path,
        db=db,
        on_event=on_fleet_event,
        default_device_manager=device_manager,
        default_runner=runner,
        discovery=discovery,
        wda_launcher=wda_launcher,
    )

    scheduler = DailyRoutineScheduler(runner=runner, config=config)

    app.state.config = config
    app.state.config_path = abs_config_path
    app.state.device_manager = device_manager
    app.state.runner = runner
    app.state.scheduler = scheduler
    app.state.fleet_manager = fleet_manager
    app.state.discovery = discovery
    app.state.wda_launcher = wda_launcher
    app.state.active_websockets = active_websockets
    app.state.db = db
    app.state.analytics = analytics

    @app.on_event("startup")
    async def startup_event():
        app.state.loop = asyncio.get_running_loop()
        fleet_manager.start_schedulers()

    # ------------------------------------------------------------------
    # Shared Device Action Helpers (used by both /api/actions/* and /api/devices/{id}/actions/*)
    # ------------------------------------------------------------------

    def _resolve_account_stage(account_id: Optional[str] = None) -> Dict[str, Any]:
        cur_db = getattr(app.state, "db", db)
        eff_cfg = fleet_manager.get_effective_config(account_id) if account_id else app.state.config
        completed = 0
        if cur_db and hasattr(cur_db, "get_completed_session_count"):
            try:
                cnt = cur_db.get_completed_session_count(account_id=account_id)
                if isinstance(cnt, int):
                    completed = cnt
            except Exception:
                completed = 0
        return WarmingStrategyResolver.resolve(eff_cfg, completed).to_dict()

    def _resolve_worker(device_id: Optional[str] = None, account_id: Optional[str] = None) -> DeviceWorker:
        try:
            worker = fleet_manager.get_worker(device_id)
        except KeyError as e:
            raise HTTPException(status_code=404, detail=str(e))
        if account_id:
            fleet_manager.sync_worker_for_account(worker.device_id, account_id)
        return worker

    def _sync_worker_wda(worker: DeviceWorker, check_conn: bool = False):
        dm = worker.device_manager
        rn = worker.runner
        try:
            if check_conn:
                dm.check_connection()
            if getattr(dm, "client", None) is not None:
                rn.wda = dm.client
                rn.gesture.client = dm.client
                size = dm.client.get_window_size()
                if size and len(size) == 2:
                    sw, sh = size[0], size[1]
                    if sw > sh > 0:
                        sw, sh = sh, sw
                    rn.gesture.screen_width = sw
                    rn.gesture.screen_height = sh
        except Exception as e:
            logger.debug(f"Device WDA sync note: {e}")

    def _exec_capture_screen(worker: DeviceWorker):
        is_running = bool(worker.runner._thread and worker.runner._thread.is_alive())
        try:
            img = (
                worker.device_manager.get_screen(max_age=3.0, skip_if_busy=True)
                if is_running
                else worker.device_manager.get_screen()
            )
        except TypeError:
            # Mocked DeviceManagers in tests may only accept ()
            img = worker.device_manager.get_screen()
        if img:
            thumb = img.copy()
            thumb.thumbnail((360, 780))
            if thumb.mode != "RGB":
                thumb = thumb.convert("RGB")
            buf = io.BytesIO()
            thumb.save(buf, format="JPEG", quality=75)
            b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
            return {"status": "ok", "image": b64}
        return {"status": "error"}

    def _exec_screen_raw(worker: DeviceWorker):
        is_running = bool(worker.runner._thread and worker.runner._thread.is_alive())
        try:
            img = (
                worker.device_manager.get_screen(max_age=3.0, skip_if_busy=True)
                if is_running
                else worker.device_manager.get_screen()
            )
        except TypeError:
            img = worker.device_manager.get_screen()
        if not img:
            raise HTTPException(status_code=503, detail="Screen unavailable")
        buf = io.BytesIO()
        rgb_img = img.convert("RGB") if img.mode != "RGB" else img
        rgb_img.save(buf, format="JPEG", quality=80)
        return Response(content=buf.getvalue(), media_type="image/jpeg")

    def _exec_start(worker: DeviceWorker, duration_minutes: int = 15, account_id: Optional[str] = None):
        if worker.device_id in [d["device_id"] for d in db.get_devices()]:
            ok, msg = fleet_manager.start_account_session(
                device_id=worker.device_id,
                account_id=account_id,
                duration_minutes=duration_minutes,
            )
            if not ok:
                raise HTTPException(status_code=400, detail=msg)
            return {"status": "started", "duration_minutes": duration_minutes, "message": msg}
        success = worker.runner.start(duration_minutes=duration_minutes)
        if not success:
            raise HTTPException(status_code=400, detail="Session already active")
        return {"status": "started", "duration_minutes": duration_minutes}

    def _exec_test_swipe(worker: DeviceWorker):
        _sync_worker_wda(worker)
        worker.runner.ensure_app_open()
        changed, reason = worker.runner.swipe_next_video_verified()
        return {"status": "ok" if changed else "failed", "changed": changed, "details": reason}

    def _exec_test_like(worker: DeviceWorker):
        _sync_worker_wda(worker)
        success = worker.runner.gesture.double_tap_like()
        return {"status": "ok" if success else "failed"}

    def _exec_test_comment(worker: DeviceWorker):
        _sync_worker_wda(worker)
        worker.runner.ensure_app_open()
        if hasattr(worker.runner, "driver") and hasattr(worker.runner.driver, "prepare_session_feed"):
            worker.runner.driver.prepare_session_feed(worker.runner)
        opened = worker.runner.open_comments_verified()
        closed = False
        if opened:
            time.sleep(1.5)
            closed = worker.runner.close_comments_verified()
        return {
            "status": "ok" if (opened and closed) else "failed",
            "opened": opened,
            "closed": closed,
            "message": (
                "Comment drawer opened & closed successfully (OCR verified)"
                if (opened and closed)
                else "Could not verify comments via OCR"
            ),
        }

    def _exec_test_author_profile(worker: DeviceWorker, auto_return: bool = True):
        _sync_worker_wda(worker, check_conn=True)
        try:
            return worker.runner.test_author_profile(auto_return=auto_return)
        except Exception as e:
            logger.exception("Error in action_test_author_profile:")
            if hasattr(worker.runner, "_report_failure"):
                worker.runner._report_failure(
                    category="manual_action_failed",
                    summary=f"test_author_profile failed: {e}",
                    severity="error",
                    component="web_api",
                    step="test_author_profile",
                    exception=e,
                    capture_if_missing=True,
                )
            return {"status": "failed", "message": str(e), "traceback": traceback.format_exc()}

    def _exec_test_author_follow(worker: DeviceWorker):
        _sync_worker_wda(worker, check_conn=True)
        try:
            return worker.runner.test_author_follow()
        except Exception as e:
            logger.exception("Error in action_test_author_follow:")
            if hasattr(worker.runner, "_report_failure"):
                worker.runner._report_failure(
                    category="manual_action_failed",
                    summary=f"test_author_follow failed: {e}",
                    severity="error",
                    component="web_api",
                    step="test_author_follow",
                    exception=e,
                    capture_if_missing=True,
                )
            return {"status": "failed", "followed": False, "message": str(e), "traceback": traceback.format_exc()}

    def _exec_open_app(worker: DeviceWorker):
        _sync_worker_wda(worker, check_conn=True)
        opened = worker.runner.ensure_app_open()
        return {"status": "ok" if opened else "failed", "opened": opened}

    def _exec_recover_feed(worker: DeviceWorker):
        _sync_worker_wda(worker)
        recovered, state = worker.runner.recover_to_feed()
        return {"status": "ok" if recovered else "failed", "recovered": recovered, "state": state}

    def _resolve_account_seed_context(acct: Optional[Dict[str, Any]]) -> tuple[Optional[Dict[str, Any]], str]:
        if not acct:
            return None, "global"
        cur_db = getattr(app.state, "db", db)
        sp_id = str(acct.get("seed_profile_id") or "").strip()
        if sp_id and hasattr(cur_db, "get_seed_profile"):
            profile = cur_db.get_seed_profile(sp_id)
            if isinstance(profile, dict):
                return profile, "profile"
        ov = acct.get("config_overrides") or {}
        if isinstance(ov, dict) and isinstance(ov.get("niche"), dict) and "seed_terms" in ov["niche"]:
            return None, "custom"
        return None, "global"

    def _exec_trigger_search(worker: DeviceWorker, term: Optional[str] = None, videos_to_watch: Optional[int] = None):
        query = term
        if not query:
            seed_terms = worker.runner.config.get("niche", {}).get("seed_terms", [])
            cur_aid = getattr(worker.runner, "account_id", "")
            acct = db.get_account(cur_aid) if cur_aid and cur_aid != "default" else None
            linked_profile, _ = _resolve_account_seed_context(acct)
            if linked_profile is not None:
                if not seed_terms:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Assigned seed profile '{linked_profile['name']}' has no search seed terms",
                    )
                query = seed_terms[0]
            else:
                if not seed_terms:
                    seed_terms = app.state.config.get("niche", {}).get("seed_terms", [])
                query = seed_terms[0] if seed_terms else "technology"

        def _worker():
            try:
                worker.runner.trigger_search_seeding(term=query, videos_to_watch=videos_to_watch)
            except Exception as e:
                logger.error(f"Error during search seeding: {e}")

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        return {"status": "started", "term": query, "videos_to_watch": videos_to_watch or "randomized"}

    def _exec_test_tags(worker: DeviceWorker):
        img = worker.device_manager.get_screen()
        if not img:
            raise HTTPException(status_code=503, detail="Unable to capture screen from device")

        caption, full_text = worker.runner.ocr.extract_full_content(img)
        is_ad = worker.runner.detector.is_sponsored(caption) or worker.runner.detector.is_sponsored(full_text)

        score, matched_kws = worker.runner.trainer.evaluate_relevance(caption)
        matched_in = "caption" if matched_kws else ""
        if not matched_kws and full_text:
            score, matched_kws = worker.runner.trainer.evaluate_relevance(full_text)
            if matched_kws:
                matched_in = "video overlay / screen"

        is_niche = len(matched_kws) > 0

        buf = io.BytesIO()
        rgb_img = img.convert("RGB") if img.mode != "RGB" else img
        rgb_img.save(buf, format="JPEG", quality=75)
        img_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

        return {
            "status": "ok",
            "is_niche": is_niche,
            "matched_keywords": matched_kws,
            "matched_in": matched_in,
            "score": round(score, 2),
            "is_ad": is_ad,
            "caption": caption,
            "full_text": full_text[:400],
            "image": f"data:image/jpeg;base64,{img_b64}",
        }

    def _exec_touch(worker: DeviceWorker, payload: Dict[str, Any]):
        state = str(getattr(getattr(worker.runner, "stats", None), "state", "IDLE") or "IDLE").upper()
        if state == "RUNNING":
            raise HTTPException(
                status_code=409,
                detail="Pause or stop the active session before interacting with the screen directly.",
            )
        _sync_worker_wda(worker)
        action = str(payload.get("action") or "tap").strip().lower()
        wda = worker.device_manager.wda
        screen_w, screen_h = wda.get_window_size()
        if not screen_w or not screen_h:
            screen_w = int(worker.runner.config.get("device", {}).get("screen_width", 393))
            screen_h = int(worker.runner.config.get("device", {}).get("screen_height", 852))

        if action == "swipe":
            fx = max(0.0, min(1.0, float(payload.get("from_x", 0.5)))) * screen_w
            fy = max(0.0, min(1.0, float(payload.get("from_y", 0.7)))) * screen_h
            tx = max(0.0, min(1.0, float(payload.get("to_x", 0.5)))) * screen_w
            ty = max(0.0, min(1.0, float(payload.get("to_y", 0.3)))) * screen_h
            dur = max(0.08, min(1.5, float(payload.get("duration_sec", 0.28))))
            ok = wda.drag_from_to(fx, fy, tx, ty, duration_sec=dur)
        else:
            nx = max(0.0, min(1.0, float(payload.get("x", 0.5)))) * screen_w
            ny = max(0.0, min(1.0, float(payload.get("y", 0.5)))) * screen_h
            ok = wda.tap(nx, ny)

        time.sleep(0.35)
        image_b64 = None
        try:
            img = worker.device_manager.get_screen()
            if img is not None:
                buf = io.BytesIO()
                rgb_img = img.convert("RGB") if img.mode != "RGB" else img
                rgb_img.save(buf, format="JPEG", quality=70)
                image_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        except Exception:
            pass

        return {
            "status": "ok" if ok else "failed",
            "ok": bool(ok),
            "action": action,
            "image": image_b64,
        }

    # ------------------------------------------------------------------
    # System Diagnostics (Onboarding & Connection Doctor)
    # ------------------------------------------------------------------

    @app.get("/api/system/doctor")
    def system_doctor():
        import shutil
        import sys

        checks: List[Dict[str, Any]] = []
        is_mac = sys.platform == "darwin"
        checks.append({
            "id": "macos",
            "label": "macOS Host",
            "status": "ok" if is_mac else "warn",
            "detail": f"{sys.platform} · Python {sys.version.split()[0]}",
        })

        xcode_path = shutil.which("xcodebuild")
        checks.append({
            "id": "xcode",
            "label": "Xcode Command Line Tools",
            "status": "ok" if xcode_path else "error",
            "detail": xcode_path or "Install Xcode or run xcode-select --install",
        })

        try:
            from src.vision.ocr import VisionOCR
            ocr = VisionOCR()
            has_vision = bool(getattr(ocr, "_has_vision", False))
            checks.append({
                "id": "vision_ocr",
                "label": "Apple Vision OCR",
                "status": "ok" if has_vision else "warn",
                "detail": "Hardware-accelerated" if has_vision else "Fallback mode active",
            })
        except Exception as e:
            checks.append({
                "id": "vision_ocr",
                "label": "Apple Vision OCR",
                "status": "warn",
                "detail": str(e),
            })

        devices_list = fleet_manager.get_devices_enriched()
        real_devices = [d for d in devices_list if d.get("device_id") != "default"]
        usb_connected = [d for d in real_devices if d.get("usb_connected") or d.get("wda_alive")]
        wda_online = [d for d in devices_list if d.get("wda_alive")]

        checks.append({
            "id": "usb_device",
            "label": "iPhone Connection (USB / Wi-Fi)",
            "status": "ok" if (usb_connected or wda_online) else "warn",
            "detail": (
                f"{len(usb_connected or wda_online)} iPhone(s) connected"
                if (usb_connected or wda_online)
                else "Plug in via USB or connect over Wi-Fi using your iPhone IP"
            ),
        })

        checks.append({
            "id": "bridge",
            "label": "Phone Bridge (WDA)",
            "status": "ok" if wda_online else "warn",
            "detail": (
                f"Online on {len(wda_online)} device(s)"
                if wda_online
                else "Bridge offline — click Launch Bridge to start"
            ),
        })

        overall_ready = bool(wda_online) and bool(xcode_path)
        return {
            "overall_ready": overall_ready,
            "checks": checks,
            "devices": devices_list,
        }

    # ------------------------------------------------------------------
    # Fleet, Device & Account Management Endpoints
    # ------------------------------------------------------------------

    @app.get("/api/platforms")
    def get_platforms():
        return {"platforms": list_platforms()}

    @app.get("/api/devices")
    def list_devices():
        cur_db = getattr(app.state, "db", db)
        if fleet_manager.db is not cur_db:
            fleet_manager.db = cur_db
        return {"devices": fleet_manager.get_devices_enriched()}

    @app.post("/api/devices/discover")
    def discover_devices():
        devices = fleet_manager.discover_and_sync_devices(probe_wda=True)
        return {"status": "ok", "devices": devices}

    @app.post("/api/devices/connect-wifi")
    def connect_wifi_device(payload: Dict[str, Any] = Body(default_factory=dict)):
        from src.bridge.device_discovery import normalize_wifi_wda_url, probe_wifi_endpoint

        address = str(payload.get("address") or payload.get("wda_url") or "").strip()
        port = int(payload.get("port") or 8100)
        requested_name = str(payload.get("name") or "").strip()
        requested_id = str(payload.get("device_id") or "").strip()

        try:
            wda_url = normalize_wifi_wda_url(address, default_port=port)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        probe = probe_wifi_endpoint(wda_url, timeout=2.5)
        if not probe.get("reachable"):
            raise HTTPException(status_code=502, detail=probe.get("error") or f"Could not reach {wda_url}")

        cur_db = getattr(app.state, "db", db)
        existing_list = cur_db.get_devices()
        detected_udid = str(probe.get("udid") or "").strip()

        # Resolve target device_id: explicit -> detected UDID -> existing matching URL -> wifi_<host>
        if requested_id:
            did = requested_id
        elif detected_udid:
            did = detected_udid
        else:
            matched = next((d for d in existing_list if d.get("wda_url") == wda_url), None)
            if matched:
                did = matched["device_id"]
            else:
                safe_host = address.replace("http://", "").replace("https://", "").split("/")[0].replace(":", "_")
                did = f"wifi_{safe_host}"

        existing = cur_db.get_device(did)
        sz = probe.get("screen_size") or {}
        sw = int(sz.get("width") or (existing.get("screen_width", 393) if existing else 393))
        sh = int(sz.get("height") or (existing.get("screen_height", 852) if existing else 852))
        if sw > sh > 0:
            sw, sh = sh, sw

        name = requested_name or (existing.get("name") if existing else "") or f"iPhone Wi-Fi ({address.split(':')[0]})"
        saved = cur_db.upsert_device(
            device_id=did,
            name=name,
            model=str((existing or {}).get("model") or "Wi-Fi"),
            wda_url=wda_url,
            local_port=int((existing or {}).get("local_port") or port),
            tunnel_ip=str((existing or {}).get("tunnel_ip") or ""),
            bundle_id=str((existing or {}).get("bundle_id") or "com.zhiliaoapp.musically"),
            screen_width=sw,
            screen_height=sh,
            enabled=True,
        )
        if not cur_db.get_accounts(did):
            cur_db.create_account(device_id=did, handle="main", display_name="Main Account")

        worker = fleet_manager.ensure_worker(did)
        worker.device_manager.wda_url = saved["wda_url"]
        worker.device_manager.client = WDAClient(base_url=saved["wda_url"])
        worker.runner.wda = worker.device_manager.client
        worker.runner.gesture.client = worker.device_manager.client
        worker.wda_alive_cached = True
        worker.wda_alive_ts = time.time()
        if did != "default" and "default" in fleet_manager.workers:
            fleet_manager.workers["default"].scheduler.stop()
        worker.scheduler.start()

        return {
            "status": "ok",
            "reachable": True,
            "wda_url": wda_url,
            "device": saved,
            "devices": fleet_manager.get_devices_enriched(),
        }

    @app.post("/api/devices")
    def create_or_register_device(payload: Dict[str, Any]):
        did = str(payload.get("device_id") or "").strip()
        name = str(payload.get("name") or "").strip()
        if not did or not name:
            raise HTTPException(status_code=400, detail="device_id and name are required")
        saved = db.upsert_device(
            device_id=did,
            name=name,
            model=str(payload.get("model") or ""),
            wda_url=str(payload.get("wda_url") or f"http://127.0.0.1:{int(payload.get('local_port', 8100))}"),
            local_port=int(payload.get("local_port", 8100)),
            tunnel_ip=str(payload.get("tunnel_ip") or ""),
            bundle_id=str(payload.get("bundle_id") or "com.zhiliaoapp.musically"),
            screen_width=int(payload.get("screen_width", 393)),
            screen_height=int(payload.get("screen_height", 852)),
            enabled=bool(payload.get("enabled", True)),
        )
        if not db.get_accounts(did):
            db.create_account(device_id=did, handle="main", display_name="Main Account")
        worker = fleet_manager.ensure_worker(did)
        if did != "default" and "default" in fleet_manager.workers:
            fleet_manager.workers["default"].scheduler.stop()
        worker.scheduler.start()
        return {"status": "ok", "device": saved}

    @app.put("/api/devices/{device_id}")
    def update_device(device_id: str, payload: Dict[str, Any]):
        existing = db.get_device(device_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Device not found")
        saved = db.upsert_device(
            device_id=device_id,
            name=str(payload.get("name", existing["name"])),
            model=str(payload.get("model", existing.get("model", ""))),
            wda_url=str(payload.get("wda_url", existing.get("wda_url", ""))),
            local_port=int(payload.get("local_port", existing.get("local_port", 8100))),
            tunnel_ip=str(payload.get("tunnel_ip", existing.get("tunnel_ip", ""))),
            bundle_id=str(payload.get("bundle_id", existing.get("bundle_id", "com.zhiliaoapp.musically"))),
            screen_width=int(payload.get("screen_width", existing.get("screen_width", 393))),
            screen_height=int(payload.get("screen_height", existing.get("screen_height", 852))),
            enabled=bool(payload.get("enabled", existing.get("enabled", True))),
        )
        if "active_account_id" in payload:
            db.set_device_active_account(device_id, str(payload["active_account_id"]))
            saved = db.get_device(device_id) or saved

        worker = fleet_manager.ensure_worker(device_id)
        if saved.get("wda_url") and worker.device_manager.wda_url != saved["wda_url"]:
            worker.device_manager.wda_url = saved["wda_url"]
            worker.device_manager.client = WDAClient(base_url=saved["wda_url"])
            worker.runner.wda = worker.device_manager.client
            worker.runner.gesture.client = worker.device_manager.client
        worker.scheduler.invalidate_plan()
        return {"status": "ok", "device": saved}

    @app.delete("/api/devices/{device_id}")
    def delete_device(device_id: str):
        if not db.get_device(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        fleet_manager.remove_worker(device_id)
        db.delete_device(device_id)
        return {"status": "ok", "deleted": device_id}

    @app.post("/api/devices/{device_id}/reconnect")
    def reconnect_device_wda(device_id: str):
        ok, msg, details = fleet_manager.reconnect_device(device_id)
        return {"status": "ok" if ok else "error", "message": msg, **details}

    @app.post("/api/devices/{device_id}/launch-wda")
    def launch_device_wda(device_id: str):
        return wda_launcher.launch(device_id)

    @app.post("/api/devices/{device_id}/stop-wda")
    def stop_device_wda(device_id: str):
        stopped = wda_launcher.stop(device_id)
        return {"status": "ok" if stopped else "not_running", "udid": device_id}

    @app.get("/api/devices/{device_id}/wda-status")
    def get_device_wda_status(device_id: str):
        return wda_launcher.get_status(device_id)

    @app.get("/api/devices/{device_id}/setup-status")
    def get_device_setup_status(device_id: str):
        """
        Live polling endpoint for the 'Add New iPhone' auto-installer.
        Syncs the device's WDA URL automatically as soon as ServerURLHere is live.
        """
        from src.bridge.device_discovery import is_wifi_wda_url

        launch_info = wda_launcher.get_status(device_id)
        dev = db.get_device(device_id)
        candidate_urls: List[str] = []
        if launch_info.get("server_url"):
            candidate_urls.append(launch_info["server_url"])
        if dev and dev.get("wda_url") and dev["wda_url"] not in candidate_urls:
            candidate_urls.append(dev["wda_url"])

        wda_alive = False
        active_url = dev.get("wda_url", "") if dev else ""
        for url in candidate_urls:
            try:
                client = WDAClient(base_url=url, timeout=1.5)
                if client.is_alive():
                    wda_alive = True
                    active_url = url
                    break
            except Exception:
                continue

        if wda_alive and dev and active_url:
            if dev.get("wda_url") != active_url:
                db.upsert_device(
                    device_id=device_id,
                    name=dev["name"],
                    model=dev.get("model", ""),
                    wda_url=active_url,
                    local_port=int(dev.get("local_port", 8100)),
                    tunnel_ip=dev.get("tunnel_ip", ""),
                    bundle_id=dev.get("bundle_id", "com.zhiliaoapp.musically"),
                    screen_width=int(dev.get("screen_width", 393)),
                    screen_height=int(dev.get("screen_height", 852)),
                    enabled=bool(dev.get("enabled", True)),
                )
            worker = fleet_manager.ensure_worker(device_id)
            if worker.device_manager.wda_url != active_url:
                worker.device_manager.wda_url = active_url
                worker.device_manager.client = WDAClient(base_url=active_url)
                worker.runner.wda = worker.device_manager.client
                worker.runner.gesture.client = worker.device_manager.client
            worker.wda_alive_cached = True
            worker.wda_alive_ts = time.time()

        return {
            "device_id": device_id,
            "wda_alive": wda_alive,
            "wda_url": active_url,
            "connection_type": "wifi" if is_wifi_wda_url(active_url) else "usb",
            "wda_launch": launch_info,
        }

    @app.post("/api/system/open-xcode-wda")
    def open_xcode_wda():
        import subprocess
        proj = wda_launcher.wda_xcodeproj
        if not os.path.exists(proj):
            raise HTTPException(status_code=404, detail=f"WebDriverAgent project not found at {proj}")
        try:
            subprocess.Popen(["open", proj])
            return {"status": "ok", "project": proj}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to open Xcode: {e}")

    @app.get("/api/devices/{device_id}/accounts")
    def list_device_accounts(device_id: str):
        if not db.get_device(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        accounts = db.get_accounts(device_id)
        sp_map = {sp["profile_id"]: sp for sp in db.get_seed_profiles()}
        for acct in accounts:
            acct["today_usage"] = db.get_today_usage(account_id=acct["account_id"])
            acct["warming_stage"] = _resolve_account_stage(acct["account_id"])
            sp_obj = sp_map.get(str(acct.get("seed_profile_id") or ""))
            acct["seed_profile_name"] = sp_obj["name"] if sp_obj else ""
            acct["seed_profile_seed_count"] = len(sp_obj.get("seed_terms") or []) if sp_obj else 0
        return {"accounts": accounts}

    @app.post("/api/devices/{device_id}/accounts")
    def create_device_account(device_id: str, payload: Dict[str, Any]):
        if not db.get_device(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        handle = str(payload.get("handle") or "").strip()
        if not handle:
            raise HTTPException(status_code=400, detail="handle is required")

        platform = normalize_platform(payload.get("platform") or "tiktok")
        overrides = payload.get("config_overrides")
        seed_profile_id = str(payload.get("seed_profile_id") or "").strip()
        clone_from_id = payload.get("clone_from_account_id")
        if clone_from_id:
            src_acct = db.get_account(str(clone_from_id))
            if src_acct:
                if overrides is None:
                    overrides = src_acct.get("config_overrides", {})
                if not payload.get("platform"):
                    platform = normalize_platform(src_acct.get("platform"))
                if not seed_profile_id and "seed_profile_id" not in payload:
                    seed_profile_id = str(src_acct.get("seed_profile_id") or "").strip()

        if seed_profile_id and not db.get_seed_profile(seed_profile_id):
            raise HTTPException(status_code=404, detail="Seed profile not found")

        acct = db.create_account(
            device_id=device_id,
            handle=handle,
            display_name=str(payload.get("display_name") or ""),
            config_overrides=overrides if isinstance(overrides, dict) else {},
            enabled=bool(payload.get("enabled", True)),
            platform=platform,
            seed_profile_id=seed_profile_id,
        )
        worker = fleet_manager.ensure_worker(device_id)
        worker.scheduler.invalidate_plan()
        return {"status": "ok", "account": acct}

    @app.put("/api/accounts/{account_id}")
    def update_account_route(account_id: str, payload: Dict[str, Any]):
        sp_id = payload.get("seed_profile_id")
        if sp_id is not None:
            sp_id = str(sp_id).strip()
            if sp_id and not db.get_seed_profile(sp_id):
                raise HTTPException(status_code=404, detail="Seed profile not found")
        updated = db.update_account(
            account_id,
            handle=payload.get("handle"),
            display_name=payload.get("display_name"),
            platform=payload.get("platform"),
            seed_profile_id=sp_id,
            config_overrides=payload.get("config_overrides"),
            enabled=payload.get("enabled"),
            sort_order=payload.get("sort_order"),
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Account not found")
        fleet_manager.refresh_workers_for_accounts([account_id])
        return {"status": "ok", "account": updated}

    @app.delete("/api/accounts/{account_id}")
    def delete_account_route(account_id: str):
        acct = db.get_account(account_id)
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")
        db.delete_account(account_id)
        worker = fleet_manager.ensure_worker(acct["device_id"])
        worker.scheduler.invalidate_plan()
        return {"status": "ok", "deleted": account_id}

    @app.get("/api/accounts/{account_id}/config")
    def get_account_config(account_id: str):
        acct = db.get_account(account_id)
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")
        eff = fleet_manager.get_effective_config(account_id)
        linked_profile, seed_source = _resolve_account_seed_context(acct)
        return {
            "account": acct,
            "config": eff,
            "overrides": acct.get("config_overrides", {}),
            "seed_profile": linked_profile,
            "seed_source": seed_source,
            "warming_stage": _resolve_account_stage(account_id),
        }

    @app.post("/api/accounts/{account_id}/config")
    def update_account_config(account_id: str, payload: Dict[str, Any]):
        acct = db.get_account(account_id)
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")

        linked_profile, _ = _resolve_account_seed_context(acct)

        if payload.get("reset"):
            new_overrides: Dict[str, Any] = {}
        else:
            existing_overrides = dict(acct.get("config_overrides") or {})
            body_update = {k: v for k, v in payload.items() if k != "reset"}
            if linked_profile is not None and isinstance(body_update.get("niche"), dict):
                niche_copy = dict(body_update["niche"])
                niche_copy.pop("seed_terms", None)
                body_update["niche"] = niche_copy
            new_overrides = deep_merge(existing_overrides, body_update)
            if (
                isinstance(body_update.get("scheduler"), dict)
                and "windows" in body_update["scheduler"]
                and isinstance(body_update["scheduler"]["windows"], dict)
            ):
                new_overrides.setdefault("scheduler", {})
                new_overrides["scheduler"]["windows"] = dict(body_update["scheduler"]["windows"])
            _replace_warming_stage_subdicts(
                new_overrides,
                body_update,
                base_stages=(app.state.config.get("warming") or {}).get("stages"),
            )

        updated = db.update_account(account_id, config_overrides=new_overrides)
        eff = fleet_manager.get_effective_config(account_id)
        worker = fleet_manager.ensure_worker(acct["device_id"])
        if worker.runner.account_id == account_id:
            worker.runner.update_config(eff)
        worker.scheduler.invalidate_plan()
        linked_profile, seed_source = _resolve_account_seed_context(updated)
        return {
            "status": "ok",
            "account": updated,
            "config": eff,
            "overrides": new_overrides,
            "seed_profile": linked_profile,
            "seed_source": seed_source,
            "warming_stage": _resolve_account_stage(account_id),
        }

    @app.post("/api/accounts/{account_id}/warming-stages/reset")
    def reset_account_warming_stages(account_id: str):
        acct = db.get_account(account_id)
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")
        overrides = dict(acct.get("config_overrides") or {})
        if isinstance(overrides.get("warming"), dict):
            warming_copy = dict(overrides["warming"])
            warming_copy.pop("stages", None)
            if warming_copy:
                overrides["warming"] = warming_copy
            else:
                overrides.pop("warming", None)
        updated = db.update_account(account_id, config_overrides=overrides)
        eff = fleet_manager.get_effective_config(account_id)
        worker = fleet_manager.ensure_worker(acct["device_id"])
        if worker.runner.account_id == account_id:
            worker.runner.update_config(eff)
        linked_profile, seed_source = _resolve_account_seed_context(updated)
        return {
            "status": "ok",
            "account": updated,
            "config": eff,
            "overrides": overrides,
            "seed_profile": linked_profile,
            "seed_source": seed_source,
            "warming_stage": _resolve_account_stage(account_id),
        }

    @app.post("/api/accounts/{account_id}/seed-profile")
    def set_account_seed_profile(account_id: str, payload: Dict[str, Any] = Body(default_factory=dict)):
        acct = db.get_account(account_id)
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")

        target_sp_id = str(payload.get("seed_profile_id") or "").strip()
        mode = str(payload.get("mode") or "").strip().lower()

        if target_sp_id:
            if not db.get_seed_profile(target_sp_id):
                raise HTTPException(status_code=404, detail="Seed profile not found")
            updated = db.update_account(account_id, seed_profile_id=target_sp_id)
        else:
            overrides = dict(acct.get("config_overrides") or {})
            niche_ov = dict(overrides.get("niche") or {}) if isinstance(overrides.get("niche"), dict) else {}
            if mode == "detach_keep":
                current_eff = fleet_manager.get_effective_config(account_id)
                niche_ov["seed_terms"] = list((current_eff.get("niche") or {}).get("seed_terms") or [])
                overrides["niche"] = niche_ov
                updated = db.update_account(account_id, seed_profile_id="", config_overrides=overrides)
            elif mode == "use_global":
                niche_ov.pop("seed_terms", None)
                if niche_ov:
                    overrides["niche"] = niche_ov
                else:
                    overrides.pop("niche", None)
                updated = db.update_account(account_id, seed_profile_id="", config_overrides=overrides)
            else:
                updated = db.update_account(account_id, seed_profile_id="")

        fleet_manager.refresh_workers_for_accounts([account_id])
        eff = fleet_manager.get_effective_config(account_id)
        linked_profile, seed_source = _resolve_account_seed_context(updated)
        return {
            "status": "ok",
            "account": updated,
            "config": eff,
            "overrides": (updated or {}).get("config_overrides", {}),
            "seed_profile": linked_profile,
            "seed_source": seed_source,
            "warming_stage": _resolve_account_stage(account_id),
        }

    # ------------------------------------------------------------------
    # Seed Search Profiles Endpoints
    # ------------------------------------------------------------------

    @app.get("/api/seed-profiles")
    def list_seed_profiles():
        return {"profiles": db.get_seed_profiles()}

    @app.post("/api/seed-profiles")
    def create_seed_profile(payload: Dict[str, Any]):
        name = str(payload.get("name") or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="name is required")
        description = str(payload.get("description") or "").strip()
        seed_terms = payload.get("seed_terms")
        dup_id = str(payload.get("duplicate_from_profile_id") or "").strip()

        if seed_terms is None:
            if dup_id:
                src = db.get_seed_profile(dup_id)
                if not src:
                    raise HTTPException(status_code=404, detail="Source seed profile not found")
                seed_terms = list(src.get("seed_terms") or [])
                if not description:
                    description = str(src.get("description") or "")
            elif payload.get("import_global_seeds"):
                seed_terms = list((app.state.config.get("niche") or {}).get("seed_terms") or [])
            else:
                seed_terms = []

        if not isinstance(seed_terms, list):
            raise HTTPException(status_code=400, detail="seed_terms must be a list of strings")

        created = db.create_seed_profile(
            name=name,
            seed_terms=seed_terms,
            description=description,
        )
        return {"status": "ok", "profile": created}

    @app.get("/api/seed-profiles/{profile_id}")
    def get_seed_profile_route(profile_id: str):
        profile = db.get_seed_profile(profile_id)
        if not profile:
            raise HTTPException(status_code=404, detail="Seed profile not found")
        return {"profile": profile}

    @app.put("/api/seed-profiles/{profile_id}")
    def update_seed_profile_route(profile_id: str, payload: Dict[str, Any]):
        existing = db.get_seed_profile(profile_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Seed profile not found")
        if "seed_terms" in payload and payload["seed_terms"] is not None and not isinstance(payload["seed_terms"], list):
            raise HTTPException(status_code=400, detail="seed_terms must be a list of strings")
        try:
            updated = db.update_seed_profile(
                profile_id,
                name=payload.get("name"),
                description=payload.get("description"),
                seed_terms=payload.get("seed_terms"),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if not updated:
            raise HTTPException(status_code=404, detail="Seed profile not found")
        fleet_manager.refresh_workers_for_accounts(updated.get("assigned_account_ids") or [])
        return {"status": "ok", "profile": updated}

    @app.delete("/api/seed-profiles/{profile_id}")
    def delete_seed_profile_route(profile_id: str, keep_seeds: bool = False):
        deleted, affected = db.delete_seed_profile(profile_id, keep_seeds_on_accounts=keep_seeds)
        if not deleted:
            raise HTTPException(status_code=404, detail="Seed profile not found")
        fleet_manager.refresh_workers_for_accounts(affected)
        return {"status": "ok", "deleted": profile_id, "affected_account_ids": affected}

    @app.put("/api/seed-profiles/{profile_id}/accounts")
    def assign_seed_profile_accounts(profile_id: str, payload: Dict[str, Any]):
        if not db.get_seed_profile(profile_id):
            raise HTTPException(status_code=404, detail="Seed profile not found")
        account_ids = payload.get("account_ids")
        if not isinstance(account_ids, list):
            raise HTTPException(status_code=400, detail="account_ids must be a list")
        result = db.set_seed_profile_accounts(profile_id, account_ids)
        fleet_manager.refresh_workers_for_accounts(result.get("affected") or [])
        updated_profile = db.get_seed_profile(profile_id)
        return {
            "status": "ok",
            "profile": updated_profile,
            "assigned": result["assigned"],
            "unassigned": result["unassigned"],
            "affected_account_ids": result["affected"],
        }

    @app.post("/api/devices/{device_id}/switch-account")
    def switch_device_account(
        device_id: str,
        account_id: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ):
        target_id = account_id or (payload.get("account_id") if payload else None)
        if not target_id:
            raise HTTPException(status_code=400, detail="account_id is required")
        ok, msg = fleet_manager.switch_account(device_id, str(target_id))
        if not ok:
            return {"status": "failed", "switched": False, "message": msg}
        return {"status": "ok", "switched": True, "account_id": target_id, "message": msg}

    @app.post("/api/devices/{device_id}/start-all-accounts")
    def start_device_all_accounts(
        device_id: str,
        duration_minutes: int = 15,
        cooldown_min_sec: int = 180,
        cooldown_max_sec: int = 420,
        payload: Optional[Dict[str, Any]] = Body(default=None),
    ):
        acct_ids = payload.get("account_ids") if payload else None
        ok, msg = fleet_manager.start_sequential_accounts(
            device_id=device_id,
            account_ids=acct_ids,
            duration_minutes=duration_minutes,
            cooldown_min_sec=cooldown_min_sec,
            cooldown_max_sec=cooldown_max_sec,
        )
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        return {"status": "started", "message": msg}

    @app.post("/api/fleet/start-all")
    def fleet_start_all(duration_minutes: int = 15):
        results = fleet_manager.start_all_devices(duration_minutes=duration_minutes)
        return {"status": "ok", "results": results}

    @app.post("/api/fleet/stop-all")
    def fleet_stop_all():
        results = fleet_manager.stop_all_devices()
        return {"status": "ok", "results": results}

    # ------------------------------------------------------------------
    # Status, Base Config & Device-Scoped Actions
    # ------------------------------------------------------------------

    @app.get("/api/status")
    def get_status(device_id: Optional[str] = None):
        worker = _resolve_worker(device_id)
        conn = worker.device_manager.check_connection()
        stats = worker.runner.get_stats()
        upcoming = worker.scheduler.get_upcoming_sessions()
        dev_record = db.get_device(worker.device_id)
        return {
            "device_id": worker.device_id,
            "active_account_id": dev_record.get("active_account_id", "") if dev_record else "",
            "device": conn,
            "session": stats,
            "batch": dict(worker.batch_state),
            "scheduler": {
                "enabled": worker.scheduler.enabled,
                "upcoming": upcoming,
            },
        }

    @app.get("/api/config")
    def get_config():
        return app.state.config

    @app.post("/api/config")
    def update_config(payload: Dict[str, Any]):
        deep_update(app.state.config, payload)
        if (
            isinstance(payload.get("scheduler"), dict)
            and "windows" in payload["scheduler"]
            and isinstance(payload["scheduler"]["windows"], dict)
        ):
            app.state.config.setdefault("scheduler", {})
            app.state.config["scheduler"]["windows"] = dict(payload["scheduler"]["windows"])
        _replace_warming_stage_subdicts(app.state.config, payload)
        if fleet_manager.base_config is not app.state.config:
            deep_update(fleet_manager.base_config, payload)
            if (
                isinstance(payload.get("scheduler"), dict)
                and "windows" in payload["scheduler"]
                and isinstance(payload["scheduler"]["windows"], dict)
            ):
                fleet_manager.base_config.setdefault("scheduler", {})
                fleet_manager.base_config["scheduler"]["windows"] = dict(payload["scheduler"]["windows"])
            _replace_warming_stage_subdicts(fleet_manager.base_config, payload)
        runner.update_config(app.state.config)
        scheduler.config = app.state.config.get("scheduler", {})
        scheduler.enabled = scheduler.config.get("enabled", False)

        for w in fleet_manager.workers.values():
            eff = fleet_manager.get_effective_config(w.runner.account_id or None)
            w.runner.update_config(eff)
            w.scheduler.invalidate_plan()

        try:
            _persist_yaml_config(app.state.config_path, app.state.config)
            logger.info(f"Persisted updated config to {app.state.config_path}")
        except Exception as e:
            logger.error(f"Failed to persist config to disk ({app.state.config_path}): {e}")
            raise HTTPException(status_code=500, detail=f"Failed to save config: {e}")

        return {"status": "ok", "config": app.state.config}

    @app.post("/api/config/warming-stages")
    def update_workspace_warming_stages(payload: Dict[str, Any] = Body(default_factory=dict)):
        raw_stages = payload.get("stages")
        if not isinstance(raw_stages, dict):
            raise HTTPException(status_code=400, detail="Missing 'stages' dictionary")
        apply_to_all = bool(payload.get("apply_to_all_accounts", False))

        normalized = normalize_stages_payload(
            raw_stages,
            base_stages=(app.state.config.get("warming") or {}).get("stages"),
        )
        app.state.config.setdefault("warming", {})
        app.state.config["warming"]["stages"] = normalized
        if fleet_manager.base_config is not app.state.config:
            fleet_manager.base_config.setdefault("warming", {})
            fleet_manager.base_config["warming"]["stages"] = normalized

        accounts_updated = 0
        if apply_to_all:
            for dev in db.get_devices():
                for acct in db.get_accounts(dev["device_id"]):
                    ov = dict(acct.get("config_overrides") or {})
                    if isinstance(ov.get("warming"), dict) and "stages" in ov["warming"]:
                        w_copy = dict(ov["warming"])
                        w_copy.pop("stages", None)
                        if w_copy:
                            ov["warming"] = w_copy
                        else:
                            ov.pop("warming", None)
                        db.update_account(acct["account_id"], config_overrides=ov)
                        accounts_updated += 1

        runner.update_config(app.state.config)
        for w in fleet_manager.workers.values():
            eff = fleet_manager.get_effective_config(w.runner.account_id or None)
            w.runner.update_config(eff)

        try:
            _persist_yaml_config(app.state.config_path, app.state.config)
            logger.info(f"Persisted workspace warming stages to {app.state.config_path}")
        except Exception as e:
            logger.error(f"Failed to persist workspace warming stages ({app.state.config_path}): {e}")
            raise HTTPException(status_code=500, detail=f"Failed to save warming stages: {e}")

        return {
            "status": "ok",
            "stages": normalized,
            "accounts_updated": accounts_updated,
        }

    # Legacy + optional ?device_id= action routes
    @app.post("/api/actions/capture-screen")
    def action_capture_screen(device_id: Optional[str] = None):
        return _exec_capture_screen(_resolve_worker(device_id))

    @app.post("/api/actions/start")
    def action_start(duration_minutes: int = 15, device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_start(_resolve_worker(device_id), duration_minutes=duration_minutes, account_id=account_id)

    @app.post("/api/actions/pause")
    def action_pause(device_id: Optional[str] = None):
        _resolve_worker(device_id).runner.pause()
        return {"status": "paused"}

    @app.post("/api/actions/resume")
    def action_resume(device_id: Optional[str] = None):
        _resolve_worker(device_id).runner.resume()
        return {"status": "resumed"}

    @app.post("/api/actions/stop")
    def action_stop(device_id: Optional[str] = None):
        worker = _resolve_worker(device_id)
        fleet_manager.stop_device(worker.device_id)
        return {"status": "stopped"}

    @app.post("/api/actions/skip")
    def action_skip(device_id: Optional[str] = None):
        _resolve_worker(device_id).runner.skip_video()
        return {"status": "skipping"}

    @app.post("/api/actions/test-swipe")
    def action_test_swipe(device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_test_swipe(_resolve_worker(device_id, account_id))

    @app.post("/api/actions/test-like")
    def action_test_like(device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_test_like(_resolve_worker(device_id, account_id))

    @app.post("/api/actions/test-comment")
    def action_test_comment(device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_test_comment(_resolve_worker(device_id, account_id))

    @app.api_route("/api/actions/test-author-profile", methods=["GET", "POST"])
    def action_test_author_profile(auto_return: bool = True, device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_test_author_profile(_resolve_worker(device_id, account_id), auto_return=auto_return)

    @app.api_route("/api/actions/test-author-follow", methods=["GET", "POST"])
    def action_test_author_follow(device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_test_author_follow(_resolve_worker(device_id, account_id))

    @app.api_route("/api/actions/open-app", methods=["GET", "POST"])
    def action_open_app(device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_open_app(_resolve_worker(device_id, account_id))

    @app.api_route("/api/actions/close-app", methods=["GET", "POST"])
    def action_close_app(device_id: Optional[str] = None, account_id: Optional[str] = None):
        _resolve_worker(device_id, account_id).runner.close_app()
        return {"status": "ok"}

    @app.post("/api/actions/recover-feed")
    def action_recover_feed(device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_recover_feed(_resolve_worker(device_id, account_id))

    @app.post("/api/actions/trigger-search")
    def action_trigger_search(term: Optional[str] = None, videos_to_watch: Optional[int] = None, device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_trigger_search(_resolve_worker(device_id, account_id), term=term, videos_to_watch=videos_to_watch)

    @app.api_route("/api/actions/test-tags", methods=["GET", "POST"])
    def action_test_tags(device_id: Optional[str] = None, account_id: Optional[str] = None):
        return _exec_test_tags(_resolve_worker(device_id, account_id))

    @app.post("/api/actions/touch")
    def action_touch(payload: Dict[str, Any] = Body(default_factory=dict), device_id: Optional[str] = None):
        return _exec_touch(_resolve_worker(device_id), payload)

    @app.get("/api/screen")
    def get_screen_raw(device_id: Optional[str] = None):
        return _exec_screen_raw(_resolve_worker(device_id))

    # Device-path-scoped action routes
    @app.post("/api/devices/{device_id}/actions/capture-screen")
    def device_action_capture_screen(device_id: str):
        return _exec_capture_screen(_resolve_worker(device_id))

    @app.post("/api/devices/{device_id}/actions/start")
    def device_action_start(device_id: str, duration_minutes: int = 15, account_id: Optional[str] = None):
        return _exec_start(_resolve_worker(device_id), duration_minutes=duration_minutes, account_id=account_id)

    @app.post("/api/devices/{device_id}/actions/pause")
    def device_action_pause(device_id: str):
        _resolve_worker(device_id).runner.pause()
        return {"status": "paused"}

    @app.post("/api/devices/{device_id}/actions/resume")
    def device_action_resume(device_id: str):
        _resolve_worker(device_id).runner.resume()
        return {"status": "resumed"}

    @app.post("/api/devices/{device_id}/actions/stop")
    def device_action_stop(device_id: str):
        fleet_manager.stop_device(_resolve_worker(device_id).device_id)
        return {"status": "stopped"}

    @app.post("/api/devices/{device_id}/actions/skip")
    def device_action_skip(device_id: str):
        _resolve_worker(device_id).runner.skip_video()
        return {"status": "skipping"}

    @app.post("/api/devices/{device_id}/actions/test-swipe")
    def device_action_test_swipe(device_id: str, account_id: Optional[str] = None):
        return _exec_test_swipe(_resolve_worker(device_id, account_id))

    @app.post("/api/devices/{device_id}/actions/test-like")
    def device_action_test_like(device_id: str, account_id: Optional[str] = None):
        return _exec_test_like(_resolve_worker(device_id, account_id))

    @app.post("/api/devices/{device_id}/actions/test-comment")
    def device_action_test_comment(device_id: str, account_id: Optional[str] = None):
        return _exec_test_comment(_resolve_worker(device_id, account_id))

    @app.api_route("/api/devices/{device_id}/actions/test-author-profile", methods=["GET", "POST"])
    def device_action_test_author_profile(device_id: str, auto_return: bool = True, account_id: Optional[str] = None):
        return _exec_test_author_profile(_resolve_worker(device_id, account_id), auto_return=auto_return)

    @app.api_route("/api/devices/{device_id}/actions/test-author-follow", methods=["GET", "POST"])
    def device_action_test_author_follow(device_id: str, account_id: Optional[str] = None):
        return _exec_test_author_follow(_resolve_worker(device_id, account_id))

    @app.api_route("/api/devices/{device_id}/actions/open-app", methods=["GET", "POST"])
    def device_action_open_app(device_id: str, account_id: Optional[str] = None):
        return _exec_open_app(_resolve_worker(device_id, account_id))

    @app.api_route("/api/devices/{device_id}/actions/close-app", methods=["GET", "POST"])
    def device_action_close_app(device_id: str, account_id: Optional[str] = None):
        _resolve_worker(device_id, account_id).runner.close_app()
        return {"status": "ok"}

    @app.post("/api/devices/{device_id}/actions/recover-feed")
    def device_action_recover_feed(device_id: str, account_id: Optional[str] = None):
        return _exec_recover_feed(_resolve_worker(device_id, account_id))

    @app.post("/api/devices/{device_id}/actions/trigger-search")
    def device_action_trigger_search(device_id: str, term: Optional[str] = None, videos_to_watch: Optional[int] = None, account_id: Optional[str] = None):
        return _exec_trigger_search(_resolve_worker(device_id, account_id), term=term, videos_to_watch=videos_to_watch)

    @app.api_route("/api/devices/{device_id}/actions/test-tags", methods=["GET", "POST"])
    def device_action_test_tags(device_id: str, account_id: Optional[str] = None):
        return _exec_test_tags(_resolve_worker(device_id, account_id))

    @app.post("/api/devices/{device_id}/actions/touch")
    def device_action_touch(device_id: str, payload: Dict[str, Any] = Body(default_factory=dict)):
        return _exec_touch(_resolve_worker(device_id), payload)

    @app.get("/api/devices/{device_id}/screen")
    def device_screen_raw(device_id: str):
        return _exec_screen_raw(_resolve_worker(device_id))

    # ------------------------------------------------------------------
    # Session History, Analytics & Niche Expansion (Scoped by device/account)
    # ------------------------------------------------------------------

    @app.get("/api/sessions")
    def get_sessions(
        limit: int = 50,
        offset: int = 0,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ):
        cur_db = getattr(app.state, "db", db)
        return {
            "sessions": cur_db.get_sessions(
                limit=limit,
                offset=offset,
                device_id=device_id,
                account_id=account_id,
                platform=platform,
            )
        }

    @app.get("/api/sessions/{session_id}")
    def get_session_detail(session_id: str):
        cur_db = getattr(app.state, "db", db)
        session_data = cur_db.get_session_by_id(session_id)
        if not session_data:
            raise HTTPException(status_code=404, detail="Session not found")
        return session_data

    @app.delete("/api/sessions/{session_id}")
    def delete_session(session_id: str):
        cur_db = getattr(app.state, "db", db)
        success = cur_db.delete_session(session_id)
        if not success:
            raise HTTPException(status_code=500, detail="Failed to delete session")
        return {"status": "ok", "deleted": session_id}

    @app.delete("/api/sessions")
    def clear_all_sessions():
        cur_db = getattr(app.state, "db", db)
        success = cur_db.clear_all_sessions()
        if not success:
            raise HTTPException(status_code=500, detail="Failed to clear sessions")
        return {"status": "ok", "message": "All sessions cleared"}

    @app.get("/api/analytics/summary")
    def get_analytics_summary(
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ):
        cur_analytics = getattr(app.state, "analytics", analytics)
        summary = cur_analytics.get_summary_metrics(
            device_id=device_id, account_id=account_id, platform=platform
        )
        if isinstance(summary, dict) and "warming_stage" not in summary:
            summary["warming_stage"] = _resolve_account_stage(account_id)
        return summary

    @app.get("/api/analytics/trends")
    def get_analytics_trends(
        limit: int = 20,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ):
        cur_analytics = getattr(app.state, "analytics", analytics)
        return cur_analytics.get_trends(
            limit=limit, device_id=device_id, account_id=account_id, platform=platform
        )

    @app.get("/api/niche/curated-ocr-prompt")
    def get_curated_ocr_prompt(
        scope: str = "last_5",
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ):
        cur_db = getattr(app.state, "db", db)
        acct_platform = platform
        if account_id and not acct_platform:
            acct = cur_db.get_account(account_id)
            if acct:
                acct_platform = acct.get("platform")
        interactions = cur_db.get_curated_ocr_interactions(
            session_limit=_scope_limit(scope),
            device_id=device_id,
            account_id=account_id,
            platform=acct_platform,
        )
        eff_cfg = fleet_manager.get_effective_config(account_id) if account_id else app.state.config
        niche_cfg = eff_cfg.get("niche", {})
        active_seeds = niche_cfg.get("seed_terms", [])
        active_keywords = niche_cfg.get("target_keywords", [])

        expander = NicheExpander()
        prompt = expander.build_llm_prompt(
            interactions, active_seeds, active_keywords, platform=normalize_platform(acct_platform)
        )
        curated_sample = expander.format_interactions_for_context(interactions)

        return {
            "scope": scope,
            "total_curated": len(curated_sample),
            "prompt": prompt,
            "curated_sample": curated_sample,
            "active_seeds": active_seeds,
            "active_keywords": active_keywords,
        }

    @app.post("/api/niche/generate-tags")
    def generate_niche_tags(payload: Dict[str, Any]):
        cur_db = getattr(app.state, "db", db)
        scope = payload.get("scope", "last_5")
        device_id = payload.get("device_id")
        account_id = payload.get("account_id")
        acct_platform = payload.get("platform")
        if account_id and not acct_platform:
            acct = cur_db.get_account(str(account_id))
            if acct:
                acct_platform = acct.get("platform")
        api_key = payload.get("api_key") or os.environ.get("OPENAI_API_KEY")
        model = payload.get("model", "gpt-4o-mini")

        interactions = cur_db.get_curated_ocr_interactions(
            session_limit=_scope_limit(scope),
            device_id=device_id,
            account_id=account_id,
            platform=acct_platform,
        )
        eff_cfg = fleet_manager.get_effective_config(account_id) if account_id else app.state.config
        niche_cfg = eff_cfg.get("niche", {})
        active_seeds = niche_cfg.get("seed_terms", [])
        active_keywords = niche_cfg.get("target_keywords", [])

        expander = NicheExpander(api_key=api_key, model=model)
        try:
            suggestions = expander.generate_with_openai(
                interactions=interactions,
                current_seeds=active_seeds,
                current_keywords=active_keywords,
                api_key=api_key,
                model=model,
                platform=normalize_platform(acct_platform),
            )
            return {"success": True, "suggestions": suggestions}
        except Exception as e:
            logger.exception("Failed to generate niche tags via OpenAI:")
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/niche/apply-tags")
    def apply_niche_tags(payload: Dict[str, Any]):
        search_seeds_to_add = payload.get("search_seeds", [])
        target_keywords_to_add = payload.get("target_keywords", [])
        account_id = payload.get("account_id")

        if account_id:
            acct = db.get_account(str(account_id))
            if not acct:
                raise HTTPException(status_code=404, detail="Account not found")
            eff_cfg = fleet_manager.get_effective_config(str(account_id))
            niche_cfg = eff_cfg.setdefault("niche", {})
        else:
            niche_cfg = app.state.config.setdefault("niche", {})

        existing_seeds = list(niche_cfg.get("seed_terms", []))
        existing_keywords = list(niche_cfg.get("target_keywords", []))

        existing_seed_norms = {NicheExpander.normalize_term(s) for s in existing_seeds}
        existing_kw_norms = {NicheExpander.normalize_term(k) for k in existing_keywords}

        added_seeds = []
        for s in search_seeds_to_add:
            clean_s = str(s).strip()
            norm = NicheExpander.normalize_term(clean_s)
            if norm and norm not in existing_seed_norms:
                existing_seeds.append(clean_s)
                existing_seed_norms.add(norm)
                added_seeds.append(clean_s)

        added_keywords = []
        for k in target_keywords_to_add:
            clean_k = str(k).strip()
            norm = NicheExpander.normalize_term(clean_k)
            if norm and norm not in existing_kw_norms:
                existing_keywords.append(clean_k)
                existing_kw_norms.add(norm)
                added_keywords.append(clean_k)

        if account_id:
            linked_profile, _ = _resolve_account_seed_context(acct)
            overrides = dict(acct.get("config_overrides") or {})
            overrides_niche = dict(overrides.get("niche") or {}) if isinstance(overrides.get("niche"), dict) else {}
            overrides_niche["target_keywords"] = existing_keywords

            if linked_profile is not None:
                if added_seeds:
                    updated_profile = db.update_seed_profile(
                        linked_profile["profile_id"],
                        seed_terms=existing_seeds,
                    )
                    if updated_profile:
                        fleet_manager.refresh_workers_for_accounts(
                            updated_profile.get("assigned_account_ids") or []
                        )
            else:
                overrides_niche["seed_terms"] = existing_seeds

            overrides["niche"] = overrides_niche
            db.update_account(str(account_id), config_overrides=overrides)
            updated_eff = fleet_manager.get_effective_config(str(account_id))
            fleet_manager.refresh_workers_for_accounts([str(account_id)])
            return {
                "success": True,
                "added_seeds": added_seeds,
                "added_keywords": added_keywords,
                "config": updated_eff["niche"],
                "updated_seed_profile_id": linked_profile["profile_id"] if linked_profile else "",
            }

        niche_cfg["seed_terms"] = existing_seeds
        niche_cfg["target_keywords"] = existing_keywords
        runner.update_config(app.state.config)
        scheduler.config = app.state.config.get("scheduler", {})
        scheduler.enabled = scheduler.config.get("enabled", False)

        try:
            _persist_yaml_config(app.state.config_path, app.state.config)
        except Exception as e:
            logger.error(f"Failed to persist updated config to {app.state.config_path}: {e}")

        return {
            "success": True,
            "added_seeds": added_seeds,
            "added_keywords": added_keywords,
            "config": app.state.config["niche"],
        }

    @app.get("/api/sessions/export/download")
    def export_sessions(
        format: str = "json",
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ):
        cur_db = getattr(app.state, "db", db)
        sessions = cur_db.get_sessions(
            limit=1000, device_id=device_id, account_id=account_id, platform=platform
        )
        file_prefix = f"{normalize_platform(platform)}_sessions" if (platform and platform.lower() != "all") else "social_sessions"
        if format.lower() == "csv":
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow([
                "Session ID", "Device ID", "Account ID", "Platform", "Warming Stage", "Start Time", "End Time", "Duration (s)", "State",
                "Videos Watched", "Search Videos", "FYP Videos", "Likes", "Favorites", "Comments", "Follows",
                "Ads Skipped", "Niche Matches", "Niche Match Rate", "Exit Reason"
            ])
            for s in sessions:
                writer.writerow([
                    s.get("session_id"),
                    s.get("device_id", "default"),
                    s.get("account_id", "default"),
                    s.get("platform", "tiktok"),
                    s.get("warming_stage", ""),
                    s.get("start_time"),
                    s.get("end_time"),
                    s.get("duration_seconds"),
                    s.get("state"),
                    s.get("videos_watched"),
                    s.get("search_videos_watched", 0),
                    s.get("fyp_videos_watched", 0),
                    s.get("likes_count"),
                    s.get("favorites_count"),
                    s.get("comments_viewed"),
                    s.get("follows_count"),
                    s.get("ads_skipped"),
                    s.get("niche_matched_count"),
                    s.get("niche_match_rate"),
                    s.get("exit_reason"),
                ])
            return Response(
                content=output.getvalue(),
                media_type="text/csv",
                headers={"Content-Disposition": f"attachment; filename={file_prefix}_{int(time.time())}.csv"},
            )
        else:
            detailed_sessions = []
            for s in sessions:
                detail = cur_db.get_session_by_id(s["session_id"])
                if detail:
                    detailed_sessions.append(detail)
            return Response(
                content=json.dumps(detailed_sessions, indent=2),
                media_type="application/json",
                headers={"Content-Disposition": f"attachment; filename={file_prefix}_{int(time.time())}.json"},
            )

    # ------------------------------------------------------------------
    # Failure Screenshots & Diagnostic Reports
    # ------------------------------------------------------------------

    def _get_failures_dir() -> str:
        fr_cfg = app.state.config.get("failure_reporting", {}) or {}
        return str(fr_cfg.get("reports_dir") or "logs/failures")

    @app.get("/api/failures")
    def list_failures(
        limit: int = 50,
        offset: int = 0,
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        resolved: Optional[bool] = None,
        session_id: Optional[str] = None,
    ):
        cur_db = getattr(app.state, "db", db)
        items = cur_db.get_failure_reports(
            limit=limit,
            offset=offset,
            device_id=device_id,
            account_id=account_id,
            platform=platform,
            category=category,
            severity=severity,
            resolved=resolved,
            session_id=session_id,
        )
        summary = cur_db.get_failure_summary(
            device_id=device_id,
            account_id=account_id,
            platform=platform,
        )
        return {"failures": items, "summary": summary}

    @app.get("/api/failures/summary")
    def get_failures_summary(
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
        platform: Optional[str] = None,
    ):
        cur_db = getattr(app.state, "db", db)
        return cur_db.get_failure_summary(
            device_id=device_id,
            account_id=account_id,
            platform=platform,
        )

    @app.get("/api/failures/{failure_id}")
    def get_failure_detail(failure_id: str):
        cur_db = getattr(app.state, "db", db)
        detail = cur_db.get_failure_report_by_id(failure_id)
        if not detail:
            raise HTTPException(status_code=404, detail="Failure report not found")
        md_path = detail.get("report_md_path") or ""
        if md_path and os.path.isfile(md_path):
            try:
                with open(md_path, "r", encoding="utf-8") as f:
                    detail["markdown_report"] = f.read()
            except Exception:
                detail["markdown_report"] = render_markdown_report(detail)
        else:
            detail["markdown_report"] = render_markdown_report(detail)
        return detail

    @app.get("/api/failures/{failure_id}/screenshot")
    def get_failure_screenshot(failure_id: str, annotated: bool = True):
        cur_db = getattr(app.state, "db", db)
        detail = cur_db.get_failure_report_by_id(failure_id)
        if not detail:
            raise HTTPException(status_code=404, detail="Failure report not found")

        ann_path = detail.get("annotated_screenshot_path") or ""
        raw_path = detail.get("screenshot_path") or ""
        chosen = ann_path if (annotated and ann_path and os.path.isfile(ann_path)) else raw_path
        if not chosen or not os.path.isfile(chosen):
            raise HTTPException(status_code=404, detail="Failure screenshot not available")

        base_real = os.path.realpath(_get_failures_dir())
        chosen_real = os.path.realpath(chosen)
        if not chosen_real.startswith(base_real + os.sep):
            raise HTTPException(status_code=403, detail="Invalid screenshot path")

        with open(chosen_real, "rb") as f:
            return Response(content=f.read(), media_type="image/png")

    @app.get("/api/failures/{failure_id}/download")
    def download_failure_report(failure_id: str, format: str = "md"):
        cur_db = getattr(app.state, "db", db)
        detail = cur_db.get_failure_report_by_id(failure_id)
        if not detail:
            raise HTTPException(status_code=404, detail="Failure report not found")

        fmt = (format or "md").lower()
        if fmt == "json":
            json_path = detail.get("report_json_path") or ""
            if json_path and os.path.isfile(json_path):
                with open(json_path, "r", encoding="utf-8") as f:
                    content = f.read()
            else:
                content = json.dumps(detail, indent=2, default=str, ensure_ascii=False)
            return Response(
                content=content,
                media_type="application/json",
                headers={"Content-Disposition": f"attachment; filename={failure_id}.json"},
            )

        md_path = detail.get("report_md_path") or ""
        if md_path and os.path.isfile(md_path):
            with open(md_path, "r", encoding="utf-8") as f:
                content = f.read()
        else:
            content = render_markdown_report(detail)
        return Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename={failure_id}.md"},
        )

    @app.patch("/api/failures/{failure_id}")
    @app.post("/api/failures/{failure_id}/resolve")
    def update_failure_status(failure_id: str, payload: Dict[str, Any] = Body(default_factory=dict)):
        cur_db = getattr(app.state, "db", db)
        resolved = bool(payload.get("resolved", True))
        note = payload.get("resolution_note")
        updated = cur_db.update_failure_resolution(
            failure_id,
            resolved=resolved,
            resolution_note=str(note) if note is not None else None,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Failure report not found")
        return {"status": "ok", "failure": updated}

    @app.delete("/api/failures/{failure_id}")
    def delete_failure(failure_id: str):
        cur_db = getattr(app.state, "db", db)
        deleted = cur_db.delete_failure_report(failure_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Failure report not found")
        safe_delete_report_dir(deleted, _get_failures_dir())
        return {"status": "ok", "deleted": failure_id}

    @app.delete("/api/failures")
    def clear_failures(resolved_only: bool = False):
        cur_db = getattr(app.state, "db", db)
        deleted_rows = cur_db.clear_failure_reports(resolved_only=resolved_only)
        base_dir = _get_failures_dir()
        for row in deleted_rows:
            safe_delete_report_dir(row, base_dir)
        return {"status": "ok", "deleted_count": len(deleted_rows)}

    @app.get("/api/visual-stats")
    def get_visual_stats(device_id: Optional[str] = None):
        worker = fleet_manager.get_worker(device_id)
        detector = getattr(worker.runner, "detector", None)
        if detector is not None and hasattr(detector, "get_visual_verification_stats"):
            stats = detector.get_visual_verification_stats()
            stats.setdefault("device_id", worker.device_id)
            return stats
        return {
            "enabled": False,
            "mode": "ocr_only",
            "platform": getattr(worker.runner, "platform", "tiktok"),
            "device_id": worker.device_id,
            "total_checks": 0,
        }

    @app.get("/api/devices/{device_id}/visual-stats")
    def get_device_visual_stats(device_id: str):
        try:
            worker = fleet_manager.get_worker(device_id)
        except KeyError as e:
            raise HTTPException(status_code=404, detail=str(e))
        detector = getattr(worker.runner, "detector", None)
        if detector is not None and hasattr(detector, "get_visual_verification_stats"):
            stats = detector.get_visual_verification_stats()
            stats.setdefault("device_id", worker.device_id)
            return stats
        return {
            "enabled": False,
            "mode": "ocr_only",
            "platform": getattr(worker.runner, "platform", "tiktok"),
            "device_id": worker.device_id,
            "total_checks": 0,
        }

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await websocket.accept()
        active_websockets.append(websocket)
        default_worker = fleet_manager.get_worker(None)
        await websocket.send_text(json.dumps({
            "type": "fleet_snapshot",
            "devices": fleet_manager.get_fleet_snapshot(),
        }, default=str))
        await websocket.send_text(json.dumps({
            "type": "stats",
            "data": default_worker.runner.get_stats(),
        }, default=str))
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            if websocket in active_websockets:
                active_websockets.remove(websocket)
        except Exception:
            if websocket in active_websockets:
                active_websockets.remove(websocket)

    frontend_dist = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../frontend/dist"))
    if os.path.exists(frontend_dist):
        app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")

    return app
