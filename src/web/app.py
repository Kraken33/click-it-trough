import asyncio
import base64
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

    app = FastAPI(title="TikTok iOS Automation Suite", version="1.0.0")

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

    if runner is None:
        runner = SessionRunner(
            config=config,
            device_manager=device_manager,
            on_status_update=on_runner_update,
            db=db,
        )
    elif getattr(runner, "db", None) is None:
        runner.db = db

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

    def _resolve_worker(device_id: Optional[str] = None) -> DeviceWorker:
        try:
            return fleet_manager.get_worker(device_id)
        except KeyError as e:
            raise HTTPException(status_code=404, detail=str(e))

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
                    rn.gesture.screen_width = size[0]
                    rn.gesture.screen_height = size[1]
        except Exception as e:
            logger.debug(f"Device WDA sync note: {e}")

    def _exec_capture_screen(worker: DeviceWorker):
        img = worker.device_manager.get_screen()
        if img:
            thumb = img.copy()
            thumb.thumbnail((360, 780))
            buf = io.BytesIO()
            thumb.save(buf, format="JPEG", quality=75)
            b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
            return {"status": "ok", "image": b64}
        return {"status": "error"}

    def _exec_screen_raw(worker: DeviceWorker):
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
        opened = worker.runner.open_comments_verified()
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
            return {"status": "failed", "message": str(e), "traceback": traceback.format_exc()}

    def _exec_test_author_follow(worker: DeviceWorker):
        _sync_worker_wda(worker, check_conn=True)
        try:
            return worker.runner.test_author_follow()
        except Exception as e:
            logger.exception("Error in action_test_author_follow:")
            return {"status": "failed", "followed": False, "message": str(e), "traceback": traceback.format_exc()}

    def _exec_open_app(worker: DeviceWorker):
        _sync_worker_wda(worker, check_conn=True)
        opened = worker.runner.ensure_app_open()
        return {"status": "ok" if opened else "failed", "opened": opened}

    def _exec_recover_feed(worker: DeviceWorker):
        _sync_worker_wda(worker)
        recovered, state = worker.runner.recover_to_feed()
        return {"status": "ok" if recovered else "failed", "recovered": recovered, "state": state}

    def _exec_trigger_search(worker: DeviceWorker, term: Optional[str] = None, videos_to_watch: Optional[int] = None):
        query = term
        if not query:
            seed_terms = worker.runner.config.get("niche", {}).get("seed_terms", [])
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

    # ------------------------------------------------------------------
    # Fleet, Device & Account Management Endpoints
    # ------------------------------------------------------------------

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

    @app.get("/api/devices/{device_id}/accounts")
    def list_device_accounts(device_id: str):
        if not db.get_device(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        accounts = db.get_accounts(device_id)
        for acct in accounts:
            acct["today_usage"] = db.get_today_usage(account_id=acct["account_id"])
        return {"accounts": accounts}

    @app.post("/api/devices/{device_id}/accounts")
    def create_device_account(device_id: str, payload: Dict[str, Any]):
        if not db.get_device(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        handle = str(payload.get("handle") or "").strip()
        if not handle:
            raise HTTPException(status_code=400, detail="handle is required")

        overrides = payload.get("config_overrides")
        clone_from_id = payload.get("clone_from_account_id")
        if clone_from_id and overrides is None:
            src_acct = db.get_account(str(clone_from_id))
            if src_acct:
                overrides = src_acct.get("config_overrides", {})

        acct = db.create_account(
            device_id=device_id,
            handle=handle,
            display_name=str(payload.get("display_name") or ""),
            config_overrides=overrides if isinstance(overrides, dict) else {},
            enabled=bool(payload.get("enabled", True)),
        )
        worker = fleet_manager.ensure_worker(device_id)
        worker.scheduler.invalidate_plan()
        return {"status": "ok", "account": acct}

    @app.put("/api/accounts/{account_id}")
    def update_account_route(account_id: str, payload: Dict[str, Any]):
        updated = db.update_account(
            account_id,
            handle=payload.get("handle"),
            display_name=payload.get("display_name"),
            config_overrides=payload.get("config_overrides"),
            enabled=payload.get("enabled"),
            sort_order=payload.get("sort_order"),
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Account not found")
        worker = fleet_manager.ensure_worker(updated["device_id"])
        worker.scheduler.invalidate_plan()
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
        return {
            "account": acct,
            "config": eff,
            "overrides": acct.get("config_overrides", {}),
        }

    @app.post("/api/accounts/{account_id}/config")
    def update_account_config(account_id: str, payload: Dict[str, Any]):
        acct = db.get_account(account_id)
        if not acct:
            raise HTTPException(status_code=404, detail="Account not found")

        if payload.get("reset"):
            new_overrides: Dict[str, Any] = {}
        else:
            existing_overrides = dict(acct.get("config_overrides") or {})
            body_update = {k: v for k, v in payload.items() if k != "reset"}
            new_overrides = deep_merge(existing_overrides, body_update)

        updated = db.update_account(account_id, config_overrides=new_overrides)
        eff = fleet_manager.get_effective_config(account_id)
        worker = fleet_manager.ensure_worker(acct["device_id"])
        if worker.runner.account_id == account_id:
            worker.runner.update_config(eff)
        worker.scheduler.invalidate_plan()
        return {"status": "ok", "account": updated, "config": eff, "overrides": new_overrides}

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
        runner.update_config(app.state.config)
        scheduler.config = app.state.config.get("scheduler", {})
        scheduler.enabled = scheduler.config.get("enabled", True)

        for w in fleet_manager.workers.values():
            w.scheduler.invalidate_plan()

        try:
            _persist_yaml_config(app.state.config_path, app.state.config)
            logger.info(f"Persisted updated config to {app.state.config_path}")
        except Exception as e:
            logger.error(f"Failed to persist config to disk ({app.state.config_path}): {e}")
            raise HTTPException(status_code=500, detail=f"Failed to save config: {e}")

        return {"status": "ok", "config": app.state.config}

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
    def action_test_swipe(device_id: Optional[str] = None):
        return _exec_test_swipe(_resolve_worker(device_id))

    @app.post("/api/actions/test-like")
    def action_test_like(device_id: Optional[str] = None):
        return _exec_test_like(_resolve_worker(device_id))

    @app.post("/api/actions/test-comment")
    def action_test_comment(device_id: Optional[str] = None):
        return _exec_test_comment(_resolve_worker(device_id))

    @app.api_route("/api/actions/test-author-profile", methods=["GET", "POST"])
    def action_test_author_profile(auto_return: bool = True, device_id: Optional[str] = None):
        return _exec_test_author_profile(_resolve_worker(device_id), auto_return=auto_return)

    @app.api_route("/api/actions/test-author-follow", methods=["GET", "POST"])
    def action_test_author_follow(device_id: Optional[str] = None):
        return _exec_test_author_follow(_resolve_worker(device_id))

    @app.api_route("/api/actions/open-app", methods=["GET", "POST"])
    def action_open_app(device_id: Optional[str] = None):
        return _exec_open_app(_resolve_worker(device_id))

    @app.api_route("/api/actions/close-app", methods=["GET", "POST"])
    def action_close_app(device_id: Optional[str] = None):
        _resolve_worker(device_id).runner.close_app()
        return {"status": "ok"}

    @app.post("/api/actions/recover-feed")
    def action_recover_feed(device_id: Optional[str] = None):
        return _exec_recover_feed(_resolve_worker(device_id))

    @app.post("/api/actions/trigger-search")
    def action_trigger_search(term: Optional[str] = None, videos_to_watch: Optional[int] = None, device_id: Optional[str] = None):
        return _exec_trigger_search(_resolve_worker(device_id), term=term, videos_to_watch=videos_to_watch)

    @app.api_route("/api/actions/test-tags", methods=["GET", "POST"])
    def action_test_tags(device_id: Optional[str] = None):
        return _exec_test_tags(_resolve_worker(device_id))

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
    def device_action_test_swipe(device_id: str):
        return _exec_test_swipe(_resolve_worker(device_id))

    @app.post("/api/devices/{device_id}/actions/test-like")
    def device_action_test_like(device_id: str):
        return _exec_test_like(_resolve_worker(device_id))

    @app.post("/api/devices/{device_id}/actions/test-comment")
    def device_action_test_comment(device_id: str):
        return _exec_test_comment(_resolve_worker(device_id))

    @app.api_route("/api/devices/{device_id}/actions/test-author-profile", methods=["GET", "POST"])
    def device_action_test_author_profile(device_id: str, auto_return: bool = True):
        return _exec_test_author_profile(_resolve_worker(device_id), auto_return=auto_return)

    @app.api_route("/api/devices/{device_id}/actions/test-author-follow", methods=["GET", "POST"])
    def device_action_test_author_follow(device_id: str):
        return _exec_test_author_follow(_resolve_worker(device_id))

    @app.api_route("/api/devices/{device_id}/actions/open-app", methods=["GET", "POST"])
    def device_action_open_app(device_id: str):
        return _exec_open_app(_resolve_worker(device_id))

    @app.api_route("/api/devices/{device_id}/actions/close-app", methods=["GET", "POST"])
    def device_action_close_app(device_id: str):
        _resolve_worker(device_id).runner.close_app()
        return {"status": "ok"}

    @app.post("/api/devices/{device_id}/actions/recover-feed")
    def device_action_recover_feed(device_id: str):
        return _exec_recover_feed(_resolve_worker(device_id))

    @app.post("/api/devices/{device_id}/actions/trigger-search")
    def device_action_trigger_search(device_id: str, term: Optional[str] = None, videos_to_watch: Optional[int] = None):
        return _exec_trigger_search(_resolve_worker(device_id), term=term, videos_to_watch=videos_to_watch)

    @app.api_route("/api/devices/{device_id}/actions/test-tags", methods=["GET", "POST"])
    def device_action_test_tags(device_id: str):
        return _exec_test_tags(_resolve_worker(device_id))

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
    ):
        cur_db = getattr(app.state, "db", db)
        return {"sessions": cur_db.get_sessions(limit=limit, offset=offset, device_id=device_id, account_id=account_id)}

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
    def get_analytics_summary(device_id: Optional[str] = None, account_id: Optional[str] = None):
        cur_analytics = getattr(app.state, "analytics", analytics)
        return cur_analytics.get_summary_metrics(device_id=device_id, account_id=account_id)

    @app.get("/api/analytics/trends")
    def get_analytics_trends(limit: int = 20, device_id: Optional[str] = None, account_id: Optional[str] = None):
        cur_analytics = getattr(app.state, "analytics", analytics)
        return cur_analytics.get_trends(limit=limit, device_id=device_id, account_id=account_id)

    @app.get("/api/niche/curated-ocr-prompt")
    def get_curated_ocr_prompt(
        scope: str = "last_5",
        device_id: Optional[str] = None,
        account_id: Optional[str] = None,
    ):
        cur_db = getattr(app.state, "db", db)
        interactions = cur_db.get_curated_ocr_interactions(
            session_limit=_scope_limit(scope),
            device_id=device_id,
            account_id=account_id,
        )
        eff_cfg = fleet_manager.get_effective_config(account_id) if account_id else app.state.config
        niche_cfg = eff_cfg.get("niche", {})
        active_seeds = niche_cfg.get("seed_terms", [])
        active_keywords = niche_cfg.get("target_keywords", [])

        expander = NicheExpander()
        prompt = expander.build_llm_prompt(interactions, active_seeds, active_keywords)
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
        api_key = payload.get("api_key") or os.environ.get("OPENAI_API_KEY")
        model = payload.get("model", "gpt-4o-mini")

        interactions = cur_db.get_curated_ocr_interactions(
            session_limit=_scope_limit(scope),
            device_id=device_id,
            account_id=account_id,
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
            overrides = dict(acct.get("config_overrides") or {})
            overrides_niche = dict(overrides.get("niche") or {})
            overrides_niche["seed_terms"] = existing_seeds
            overrides_niche["target_keywords"] = existing_keywords
            overrides["niche"] = overrides_niche
            db.update_account(str(account_id), config_overrides=overrides)
            updated_eff = fleet_manager.get_effective_config(str(account_id))
            worker = fleet_manager.ensure_worker(acct["device_id"])
            if worker.runner.account_id == account_id:
                worker.runner.update_config(updated_eff)
            return {
                "success": True,
                "added_seeds": added_seeds,
                "added_keywords": added_keywords,
                "config": updated_eff["niche"],
            }

        niche_cfg["seed_terms"] = existing_seeds
        niche_cfg["target_keywords"] = existing_keywords
        runner.update_config(app.state.config)
        scheduler.config = app.state.config.get("scheduler", {})
        scheduler.enabled = scheduler.config.get("enabled", True)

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
    ):
        cur_db = getattr(app.state, "db", db)
        sessions = cur_db.get_sessions(limit=1000, device_id=device_id, account_id=account_id)
        if format.lower() == "csv":
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow([
                "Session ID", "Device ID", "Account ID", "Start Time", "End Time", "Duration (s)", "State",
                "Videos Watched", "Likes", "Favorites", "Comments", "Follows",
                "Ads Skipped", "Niche Matches", "Niche Match Rate", "Exit Reason"
            ])
            for s in sessions:
                writer.writerow([
                    s.get("session_id"),
                    s.get("device_id", "default"),
                    s.get("account_id", "default"),
                    s.get("start_time"),
                    s.get("end_time"),
                    s.get("duration_seconds"),
                    s.get("state"),
                    s.get("videos_watched"),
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
                headers={"Content-Disposition": f"attachment; filename=tiktok_sessions_{int(time.time())}.csv"},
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
                headers={"Content-Disposition": f"attachment; filename=tiktok_sessions_{int(time.time())}.json"},
            )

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
