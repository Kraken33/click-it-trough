import logging
import os
import random
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np
from PIL import Image

from ..bridge.device_manager import DeviceManager
from ..physics.gesture import BiometricGestureEngine
from ..platforms.base import normalize_platform
from ..platforms.registry import get_driver
from ..safety.alert import SafetySentinel
from ..safety.failure_reporter import FailureReporter
from ..vision.detector import ScreenDetector
from ..vision.ocr import VisionOCR
from .niche_trainer import NicheTrainer
from .warming_strategy import WarmingStagePlan, WarmingStrategyResolver
from ..storage.session_db import SessionDatabase

logger = logging.getLogger(__name__)


class SessionState(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    CAPTCHA_HALTED = "CAPTCHA_HALTED"
    STOPPED = "STOPPED"


@dataclass
class SessionStats:
    session_id: str = ""
    device_id: str = "default"
    account_id: str = "default"
    account_handle: str = ""
    platform: str = "tiktok"
    start_time: str = ""
    duration_seconds: int = 0
    videos_watched: int = 0
    likes_count: int = 0
    favorites_count: int = 0
    comments_viewed: int = 0
    ads_skipped: int = 0
    lives_skipped: int = 0
    niche_matched_count: int = 0
    follows_count: int = 0
    session_follow_target: int = 0
    search_videos_watched: int = 0
    fyp_videos_watched: int = 0
    search_blocks_completed: int = 0
    warming_stage: str = ""
    current_source: str = "FYP"
    active_seed_term: str = ""
    current_action: str = "Ready"
    current_dwell_remaining: float = 0.0
    current_caption: str = ""
    current_matched_keywords: List[str] = field(default_factory=list)
    state: SessionState = SessionState.IDLE


class SessionRunner:
    """
    Executes the TikTok FYP loop with biometric gestures, OCR niche weighting,
    real-time safety checks, and WebSocket status broadcast.
    """

    def __init__(
        self,
        config: Dict[str, Any],
        device_manager: Optional[DeviceManager] = None,
        on_status_update: Optional[Callable[[Dict[str, Any]], None]] = None,
        db: Optional[Any] = None,
        device_id: str = "default",
        account_id: str = "default",
        account_handle: str = "",
        platform: Optional[str] = None,
        on_failure_report: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.config = config
        self.device_id = device_id or "default"
        self.account_id = account_id or "default"
        self.account_handle = account_handle or ""

        dev_cfg = config.get("device", {})
        if platform:
            resolved_platform = normalize_platform(platform)
        elif dev_cfg.get("platform"):
            resolved_platform = normalize_platform(dev_cfg.get("platform"))
        elif dev_cfg.get("bundle_id") == "com.burbn.instagram":
            resolved_platform = "instagram"
        elif dev_cfg.get("bundle_id") == "com.google.ios.youtube":
            resolved_platform = "youtube"
        elif dev_cfg.get("bundle_id") == "com.burbn.barcelona":
            resolved_platform = "threads"
        else:
            resolved_platform = "tiktok"

        self.platform = resolved_platform
        self.driver = get_driver(self.platform)
        self.profile = self.driver.profile

        self.device_manager = device_manager or DeviceManager(
            wda_url=dev_cfg.get("wda_url", "http://localhost:8100"),
            udid=None if self.device_id == "default" else self.device_id,
        )
        self.wda = self.device_manager.client
        self.on_status_update = on_status_update

        # Session Persistence
        if db is False:
            self.db = None
        elif db is not None:
            self.db = db
        else:
            try:
                self.db = SessionDatabase()
            except Exception as e:
                logger.warning(f"Could not initialize SessionDatabase: {e}")
                self.db = None

        # Vision & Safety Components
        recognition_level = config.get("vision", {}).get("recognition_level", "accurate")
        self.ocr = VisionOCR(recognition_level=recognition_level)
        self.detector = self.driver.create_detector(self.ocr)
        self.safety = SafetySentinel(
            screenshot_dir=config.get("safety", {}).get("screenshot_dir", "logs/captchas"),
            play_sound=config.get("safety", {}).get("play_sound_on_alert", True),
            macos_notification=config.get("safety", {}).get("macos_notification", True),
        )
        fr_cfg = config.get("failure_reporting", {}) or {}
        self.failure_reporter = FailureReporter(
            reports_dir=fr_cfg.get("reports_dir", "logs/failures"),
            enabled=fr_cfg.get("enabled", True),
            save_annotated_screenshot=fr_cfg.get("save_annotated_screenshot", True),
            max_reports_retained=int(fr_cfg.get("max_reports_retained", 200)),
            breadcrumb_limit=int(fr_cfg.get("breadcrumb_limit", 40)),
            dedupe_window_sec=float(fr_cfg.get("dedupe_window_sec", 10.0)),
            db=self.db,
            on_failure=on_failure_report,
        )

        # Niche Trainer
        niche_cfg = config.get("niche", {})
        self.trainer = NicheTrainer(
            target_keywords=niche_cfg.get("target_keywords", []),
            seed_terms=niche_cfg.get("seed_terms", []),
            platform=self.platform,
        )

        # Gesture Engine (initialized lazily or with defaults)
        phys_cfg = config.get("physics", {})
        platform_coords = self._extract_platform_coords(config, self.platform)
        self.gesture = BiometricGestureEngine(
            client=self.wda,
            screen_width=dev_cfg.get("screen_width", 393),
            screen_height=dev_cfg.get("screen_height", 852),
            handedness=phys_cfg.get("handedness", "right"),
            curve_deviation_px=phys_cfg.get("curve_deviation_px", 24.0),
            jitter_intensity_px=phys_cfg.get("jitter_intensity_px", 2.0),
            platform=self.platform,
            platform_coords=platform_coords,
        )

        # Threading & Control Flags
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._skip_flag = threading.Event()
        self._active_stage: Optional[WarmingStagePlan] = None
        self._configure_visual_verification()
        self.stats = SessionStats(
            device_id=self.device_id,
            account_id=self.account_id,
            account_handle=self.account_handle,
            platform=self.platform,
        )

    @staticmethod
    def _extract_platform_coords(config: Dict[str, Any], platform: str) -> Optional[Dict[str, Any]]:
        dev_coords = (config.get("device") or {}).get("platform_coords")
        if isinstance(dev_coords, dict) and dev_coords:
            return dev_coords
        plat_cfg = ((config.get("platforms") or {}).get(platform) or {}).get("coords")
        return plat_cfg if isinstance(plat_cfg, dict) else None

    def set_platform(self, platform: str, platform_coords: Optional[Dict[str, Any]] = None) -> None:
        """Switches active platform driver, detector, gesture geometry, and trainer."""
        new_platform = normalize_platform(platform)
        coords = platform_coords if platform_coords is not None else self._extract_platform_coords(self.config, new_platform)
        platform_changed = new_platform != self.platform

        self.platform = new_platform
        self.driver = get_driver(new_platform)
        self.profile = self.driver.profile
        self.stats.platform = new_platform

        if platform_changed:
            self.detector = self.driver.create_detector(self.ocr)

        if hasattr(self, "gesture") and hasattr(self.gesture, "set_platform"):
            self.gesture.set_platform(new_platform, coords)
        if hasattr(self, "trainer"):
            self.trainer.platform = new_platform
        self._configure_visual_verification()

    def _configure_visual_verification(self) -> None:
        """Applies visual_verification config (with device geometry profile) to platform detectors."""
        vv_cfg = self.config.get("visual_verification")
        if not isinstance(vv_cfg, dict):
            return
        scope = [
            normalize_platform(p)
            for p in (vv_cfg.get("platform_scope") or ["instagram", "tiktok", "youtube", "threads"])
        ]
        dev_cfg = self.config.get("device") or {}
        eff_w = getattr(getattr(self, "gesture", None), "screen_width", None) or dev_cfg.get("screen_width")
        eff_h = getattr(getattr(self, "gesture", None), "screen_height", None) or dev_cfg.get("screen_height")
        enriched_cfg = dict(vv_cfg)
        if eff_w:
            enriched_cfg["screen_width"] = int(eff_w)
        if eff_h:
            enriched_cfg["screen_height"] = int(eff_h)
        if dev_cfg.get("model"):
            enriched_cfg["device_model"] = str(dev_cfg.get("model"))
        if getattr(self, "device_id", None):
            enriched_cfg["device_id"] = str(self.device_id)
        if hasattr(self.detector, "configure_visual_verification"):
            if self.platform in scope:
                self.detector.configure_visual_verification(enriched_cfg)
            else:
                self.detector.configure_visual_verification({"enabled": False, "mode": "ocr_only"})

    def verify_page_state_fast(
        self,
        expected_states: Sequence[str],
        action_name: str,
        screen_image: Optional[Any] = None,
        min_confidence: Optional[float] = None,
    ) -> Tuple[bool, Optional[Any]]:
        """
        Zero-OCR (~10ms) pixel/color page-state confirmation using device-profiled VisualVerifier.
        Returns (True, fast_res) when visual verification is disabled, inconclusive, or matches
        expected_states; returns (False, fast_res) when a confident unexpected page/overlay is seen.
        """
        if not self._is_visual_check_enabled("verify_every_action") and not self._is_visual_check_enabled("verify_every_video"):
            return True, None
        if not hasattr(self.detector, "detect_screen_state_fast"):
            return True, None
        img = screen_image
        if img is None:
            try:
                img = self.device_manager.get_screen()
            except Exception:
                return True, None
        if img is None:
            return True, None

        fast_res = self.detector.detect_screen_state_fast(img)
        if fast_res is None:
            return True, None

        threshold = float(
            min_confidence
            if min_confidence is not None
            else (self.config.get("visual_verification") or {}).get("confidence_threshold", 0.70)
        )
        exp_set = set(expected_states)
        st = str(getattr(fast_res, "state", "unknown") or "unknown")
        conf = float(getattr(fast_res, "confidence", 0.0) or 0.0)

        # Overlay states (keyboard/comment_input/sheet) are unambiguous at slightly lower threshold (0.68)
        overlay_states = {"comment_input", "keyboard", "comments", "sheet", "ad_page", "shop"}
        eff_threshold = min(threshold, 0.68) if st in overlay_states else threshold

        is_expected = st in exp_set or (
            ("feed" in exp_set or "search_video" in exp_set) and self.driver.is_feed_state(st)
        )
        is_confident_mismatch = (
            not is_expected
            and st not in ("unknown", "transition")
            and conf >= eff_threshold
        )
        passed = not is_confident_mismatch

        if getattr(self.detector, "visual_tracker", None) is not None:
            try:
                from ..vision.visual_verifier import ActionVerificationResult

                self.detector.visual_tracker.record_action_check(
                    ActionVerificationResult(
                        action=action_name,
                        passed=passed,
                        score=conf,
                        latency_ms=float(getattr(fast_res, "latency_ms", 0.0) or 0.0),
                        details={
                            "visual_state": st,
                            "expected": sorted(exp_set),
                            "device_profile": getattr(
                                getattr(self.detector, "visual_verifier", None), "device_profile_id", ""
                            ),
                        },
                    )
                )
            except Exception:
                pass
        return passed, fast_res

    def _is_visual_check_enabled(self, flag_key: str) -> bool:
        vv_cfg = self.config.get("visual_verification")
        if not isinstance(vv_cfg, dict) or not vv_cfg.get("enabled", False):
            return False
        if not bool(vv_cfg.get(flag_key, True)):
            return False
        return getattr(self.detector, "_visual_mode", "ocr_only") != "ocr_only"

    def update_config(self, new_config: Dict[str, Any]):
        """Dynamically updates running configuration parameters from Web UI."""
        self.config.update(new_config)
        niche_cfg = self.config.get("niche", {})
        self.trainer.target_keywords = [k.lower().strip() for k in niche_cfg.get("target_keywords", [])]
        self.trainer.seed_terms = niche_cfg.get("seed_terms", [])
        vision_level = self.config.get("vision", {}).get("recognition_level")
        if vision_level and hasattr(self, "ocr"):
            self.ocr.recognition_level = vision_level
        dev_cfg = self.config.get("device", {})
        if dev_cfg.get("platform"):
            self.set_platform(dev_cfg["platform"])
        elif hasattr(self.gesture, "set_platform"):
            self.gesture.set_platform(self.platform, self._extract_platform_coords(self.config, self.platform))
        fr_cfg = self.config.get("failure_reporting", {}) or {}
        if hasattr(self, "failure_reporter") and self.failure_reporter:
            if "enabled" in fr_cfg:
                self.failure_reporter.enabled = bool(fr_cfg["enabled"])
            if "reports_dir" in fr_cfg and fr_cfg["reports_dir"]:
                self.failure_reporter.reports_dir = str(fr_cfg["reports_dir"])
            if "save_annotated_screenshot" in fr_cfg:
                self.failure_reporter.save_annotated_screenshot = bool(fr_cfg["save_annotated_screenshot"])
            if "max_reports_retained" in fr_cfg:
                self.failure_reporter.max_reports_retained = int(fr_cfg["max_reports_retained"])
            if "dedupe_window_sec" in fr_cfg:
                self.failure_reporter.dedupe_window_sec = float(fr_cfg["dedupe_window_sec"])
        self._configure_visual_verification()
        if self._active_stage is not None:
            warming_cfg = self.config.get("warming")
            if isinstance(warming_cfg, dict) and warming_cfg.get("mode", "search_first") == "search_first":
                self._active_stage = WarmingStrategyResolver.resolve(
                    self.config, self._active_stage.completed_sessions
                )
            else:
                self._active_stage = None

    def _get_effective_runtime_sections(self) -> Dict[str, Dict[str, Any]]:
        return WarmingStrategyResolver.get_effective_runtime_sections(self.config, self._active_stage)

    def _get_effective_follow_cfg(self) -> Dict[str, Any]:
        return self._get_effective_runtime_sections()["follow"]

    def _get_effective_probabilities_cfg(self) -> Dict[str, Any]:
        return self._get_effective_runtime_sections()["probabilities"]

    def _get_effective_dwell_cfg(self) -> Dict[str, Any]:
        return self._get_effective_runtime_sections()["dwell_time"]

    def get_stats(self) -> Dict[str, Any]:
        """Returns snapshot of current session metrics."""
        return asdict(self.stats)

    def _broadcast_status(self, action: str, **kwargs):
        self.stats.current_action = action
        for k, v in kwargs.items():
            if hasattr(self.stats, k):
                setattr(self.stats, k, v)
        if hasattr(self, "failure_reporter") and self.failure_reporter:
            self.failure_reporter.record_breadcrumb(action)
        if self.on_status_update:
            try:
                self.on_status_update(self.get_stats())
            except Exception as e:
                logger.debug(f"Broadcast error: {e}")

    def _report_failure(
        self,
        category: str,
        summary: str,
        severity: str = "error",
        component: str = "session_runner",
        step: str = "",
        screen_image: Optional[Any] = None,
        detected_state: Optional[str] = None,
        detected_markers: Optional[List[str]] = None,
        exception: Optional[BaseException] = None,
        context: Optional[Dict[str, Any]] = None,
        capture_if_missing: bool = False,
        force: bool = False,
    ) -> Optional[Dict[str, Any]]:
        reporter = getattr(self, "failure_reporter", None)
        if reporter is None:
            return None
        ctx = dict(context or {})
        if hasattr(self, "gesture") and self.gesture is not None:
            ctx.setdefault("screen_width", getattr(self.gesture, "screen_width", 393))
            ctx.setdefault("screen_height", getattr(self.gesture, "screen_height", 852))
        try:
            return reporter.capture_failure(
                category=category,
                summary=summary,
                severity=severity,
                component=component,
                step=step,
                screen_image=screen_image,
                device_manager=getattr(self, "device_manager", None),
                capture_if_missing=capture_if_missing,
                ocr=getattr(self, "ocr", None),
                detector=getattr(self, "detector", None),
                detected_state=detected_state,
                detected_markers=detected_markers,
                exception=exception,
                context=ctx,
                device_id=getattr(self, "device_id", "default"),
                account_id=getattr(self, "account_id", "default"),
                account_handle=getattr(self, "account_handle", ""),
                platform=getattr(self, "platform", "tiktok"),
                session_id=getattr(self.stats, "session_id", ""),
                stats_snapshot=self.get_stats(),
                force=force,
            )
        except Exception as e:
            logger.debug(f"Failure report capture error: {e}")
            return None

    def start(
        self,
        duration_minutes: Optional[int] = None,
        account_id: Optional[str] = None,
        account_handle: Optional[str] = None,
    ) -> bool:
        """Starts the warming session in a background worker thread."""
        if self._thread and self._thread.is_alive():
            logger.warning("Session is already running.")
            return False

        if account_id is not None:
            self.account_id = account_id
        if account_handle is not None:
            self.account_handle = account_handle

        self._stop_event.clear()
        self._pause_event.clear()
        self._skip_flag.clear()

        warming_stage_id = ""
        self._active_stage = None
        warming_cfg = self.config.get("warming")
        if isinstance(warming_cfg, dict) and warming_cfg.get("mode", "search_first") == "search_first":
            completed_cnt = 0
            if self.db and hasattr(self.db, "get_completed_session_count"):
                try:
                    completed_cnt = self.db.get_completed_session_count(account_id=self.account_id)
                except Exception:
                    completed_cnt = 0
            self._active_stage = WarmingStrategyResolver.resolve(self.config, completed_cnt)
            warming_stage_id = self._active_stage.stage_id

        follow_cfg = self._get_effective_follow_cfg()
        if not follow_cfg.get("enabled", True):
            follow_target = 0
        else:
            f_min = int(follow_cfg.get("follows_per_session_min", 1))
            f_max = int(follow_cfg.get("follows_per_session_max", 3))
            follow_target = random.randint(min(f_min, f_max), max(f_min, f_max))

        self.stats = SessionStats(
            session_id=datetime.now().strftime("sess_%Y%m%d_%H%M%S_%f")[:24],
            device_id=self.device_id,
            account_id=self.account_id,
            account_handle=self.account_handle,
            platform=self.platform,
            start_time=datetime.now().isoformat(),
            session_follow_target=follow_target,
            warming_stage=warming_stage_id,
            current_source=self.profile.feed_label,
            state=SessionState.RUNNING,
            current_action="Starting session...",
        )

        if self.db:
            try:
                self.db.create_session(
                    session_id=self.stats.session_id,
                    start_time=self.stats.start_time,
                    target_keywords=self.trainer.target_keywords,
                    session_follow_target=follow_target,
                    device_id=self.device_id,
                    account_id=self.account_id,
                    warming_stage=warming_stage_id,
                    platform=self.platform,
                )
            except Exception as e:
                logger.error(f"Failed to record session start in DB: {e}")

        self._thread = threading.Thread(
            target=self._run_loop,
            args=(duration_minutes,),
            daemon=True,
        )
        self._thread.start()
        return True

    def pause(self):
        """Pauses the active session."""
        self._pause_event.set()
        self.stats.state = SessionState.PAUSED
        self._broadcast_status("Session paused by user")

    def resume(self):
        """Resumes a paused or captcha-halted session."""
        self._pause_event.clear()
        self.stats.state = SessionState.RUNNING
        self._broadcast_status("Resuming session...")

    def _resolve_bundle_id(self) -> str:
        dev_bundle = self.config.get("device", {}).get("bundle_id")
        if self.platform != "tiktok":
            if dev_bundle and dev_bundle != "com.zhiliaoapp.musically":
                return str(dev_bundle)
            return self.profile.bundle_id
        return str(dev_bundle or self.profile.bundle_id)

    def _is_target_app_open(self, screen: Image.Image) -> Tuple[bool, List[str]]:
        return self.driver.is_app_open(self.detector, screen)

    def ensure_app_open(self, max_retries: int = 4) -> bool:
        """
        Launches the target platform app and uses OCR (plus foreground app state when available)
        to verify that the app UI is active on screen. Retries launch if not verified.
        """
        bundle_id = self._resolve_bundle_id()
        app_name = self.profile.display_name

        def _app_is_foreground() -> bool:
            fn = getattr(self.wda, "is_app_foreground", None)
            fg = fn(bundle_id) if callable(fn) else None
            if isinstance(fg, bool):
                return fg
            return True

        # Fast path: check if app is already open and verified on screen
        screen = self.device_manager.get_screen()
        last_screen = screen
        if screen and _app_is_foreground():
            is_open, markers = self._is_target_app_open(screen)
            if is_open:
                return True

        for attempt in range(1, max_retries + 1):
            if self._stop_event.is_set():
                return False
            self._broadcast_status(f"Opening {app_name} (attempt {attempt}/{max_retries})...")
            try:
                self.wda.launch_app(bundle_id)
            except Exception as e:
                logger.debug(f"Error launching app: {e}")
            time.sleep(2.5)

            # OCR + foreground app state verification
            screen = self._fresh_screen_img()
            if screen:
                last_screen = screen
            if screen and _app_is_foreground():
                is_open, markers = self._is_target_app_open(screen)
                if is_open:
                    self._broadcast_status(f"{app_name} verified open via OCR [{', '.join(markers[:3])}]")
                    logger.info(f"{app_name} launch verified via OCR: {markers}")
                    return True
                else:
                    logger.warning(f"{app_name} not detected on screen via OCR on attempt {attempt}")
            elif screen:
                logger.warning(f"Foreground app is not {bundle_id} on attempt {attempt}; retrying launch...")
            time.sleep(1.0)

        self._broadcast_status(f"{app_name} launch could not be confirmed via OCR.")
        self._report_failure(
            category="app_launch_failed",
            summary=f"{app_name} launch could not be confirmed via OCR after {max_retries} attempt(s).",
            severity="error",
            step="ensure_app_open",
            screen_image=last_screen,
            context={"bundle_id": bundle_id, "max_retries": max_retries},
        )
        return False

    def close_app(self, max_retries: int = 3) -> bool:
        """
        Terminates the target app and uses OCR to verify that the device is on the iOS home screen
        and the app is no longer visible.
        """
        if not self.config.get("device", {}).get("close_app_on_finish", True):
            return True

        bundle_id = self._resolve_bundle_id()
        app_name = self.profile.display_name
        last_screen = None
        for attempt in range(1, max_retries + 1):
            self._broadcast_status(f"Closing {app_name} & returning home (attempt {attempt}/{max_retries})...")
            try:
                self.wda.terminate_app(bundle_id)
            except Exception as e:
                logger.debug(f"Error terminating app {bundle_id}: {e}")
            try:
                self.wda.homescreen()
            except Exception as e:
                logger.debug(f"Error navigating to homescreen: {e}")
            time.sleep(1.2)

            # OCR verification
            screen = self.device_manager.get_screen()
            if screen:
                last_screen = screen
                is_home, home_markers = self.detector.is_homescreen_open(screen)
                is_app, _ = self._is_target_app_open(screen)
                if is_home or not is_app:
                    label = ', '.join(home_markers[:3]) if home_markers else f'{app_name} closed'
                    self._broadcast_status(f"Home screen verified via OCR [{label}]")
                    logger.info(f"App termination verified via OCR. Homescreen markers: {home_markers}")
                    return True
                else:
                    logger.warning(f"{app_name} still detected on screen via OCR on attempt {attempt}")
            time.sleep(0.8)

        self._broadcast_status("App close attempted.")
        self._report_failure(
            category="app_close_failed",
            summary=f"Could not verify {app_name} terminated after {max_retries} attempt(s).",
            severity="warning",
            step="close_app",
            screen_image=last_screen,
            context={"bundle_id": bundle_id, "max_retries": max_retries},
        )
        return False

    def restart_app(self) -> bool:
        """Cleanly terminates and re-launches target platform app."""
        bundle_id = self._resolve_bundle_id()
        app_name = self.profile.display_name
        self._broadcast_status(f"Restarting {app_name} cleanly...")
        logger.info(f"Restarting {app_name} app ({bundle_id})...")
        try:
            self.wda.terminate_app(bundle_id)
        except Exception as e:
            logger.debug(f"Error terminating app during restart: {e}")
        time.sleep(1.2)
        return self.ensure_app_open(max_retries=3)

    def _fresh_screen_img(self) -> Optional[Image.Image]:
        """Captures a fresh device screenshot, bypassing the 1.0s mirror cache when supported."""
        try:
            return self.device_manager.get_screen(force_fresh=True)
        except TypeError:
            return self.device_manager.get_screen()

    def open_comments_verified(self, max_retries: int = 3) -> bool:
        """
        Taps comment icon and uses OCR to verify that the comment drawer/sheet
        is actually open on screen. If keyboard/input accidentally opened, dismisses keyboard.
        """
        driver_open = self.driver.open_comments(self)
        if isinstance(driver_open, bool):
            return driver_open

        w, h = self.gesture.screen_width, self.gesture.screen_height

        def _tap_comment_at(tx: Optional[float] = None, ty: Optional[float] = None) -> bool:
            if tx is not None and ty is not None:
                try:
                    return self.gesture.tap_comments_icon(x=tx, y=ty)
                except TypeError:
                    return self.gesture.tap_comments_icon()
            return self.gesture.tap_comments_icon()

        pre_screen = None
        if self.platform in ("instagram", "youtube"):
            pre_screen = self._fresh_screen_img()
            if pre_screen is not None:
                pre_state, _ = self.detector.detect_screen_state(pre_screen)
                if pre_state == "comments":
                    return True
                if pre_state != "unknown" and not self.driver.is_feed_state(pre_state):
                    self.driver.prepare_session_feed(self)
                    pre_screen = self._fresh_screen_img()

        last_screen = pre_screen
        for attempt in range(1, max_retries + 1):
            if self._stop_event.is_set():
                return False
            self._broadcast_status(f"Opening comment section 💬 (attempt {attempt}/{max_retries})...")

            if self.platform in ("instagram", "youtube"):
                if attempt == 1:
                    cur_screen = pre_screen if pre_screen is not None else self._fresh_screen_img()
                    pre_screen = None
                    coords = None
                    if cur_screen is not None and hasattr(self.detector, "find_comment_icon_coords"):
                        coords = self.detector.find_comment_icon_coords(cur_screen)
                    if coords:
                        logger.info(
                            f"{self.profile.display_name} comment icon detected at ({coords[0]:.1f}, {coords[1]:.1f})"
                        )
                        _tap_comment_at(coords[0], coords[1])
                    else:
                        _tap_comment_at()
                elif attempt == 2:
                    if self.platform == "instagram":
                        # Reels with inline 'Not interested | Interested' pills shift the sidebar up ~5.4%
                        _tap_comment_at(w * 0.922, h * 0.519)
                    else:
                        _tap_comment_at(w * 0.920, h * 0.592)
                else:
                    if self.platform == "instagram":
                        _tap_comment_at(w * 0.922, h * 0.548)
                    else:
                        _tap_comment_at(w * 0.920, h * 0.612)
            else:
                _tap_comment_at()

            time.sleep(1.4)

            screen = self._fresh_screen_img()
            if screen:
                last_screen = screen
                is_kb, _ = self.detector.is_comment_input_open(screen)
                if is_kb:
                    self.wda.dismiss_keyboard()
                    time.sleep(0.5)
                    screen = self._fresh_screen_img() or screen
                    last_screen = screen
                is_open, markers = self.detector.is_comment_section_open(screen)
                if is_open:
                    self._broadcast_status(f"Comment drawer verified open via OCR [{', '.join(markers[:2])}]")
                    logger.info(f"Comment section opened successfully, OCR verified: {markers}")
                    return True
                logger.warning(f"Comment drawer not detected on screen via OCR on attempt {attempt}")

                if self.platform in ("instagram", "youtube") and attempt < max_retries:
                    is_share = self.detector.is_share_sheet_open(screen)[0]
                    is_more = (
                        hasattr(self.detector, "is_more_sheet_open")
                        and self.detector.is_more_sheet_open(screen)[0]
                    )
                    if is_share or is_more:
                        logger.info(f"Dismissing accidental Share/More sheet before retrying {self.profile.display_name} comments...")
                        if callable(getattr(self.gesture, "swipe_down_dismiss_sheet", None)):
                            self.gesture.swipe_down_dismiss_sheet()
                        else:
                            self.wda.tap(w * 0.50, h * 0.14)
                        time.sleep(0.5)
            time.sleep(0.4)

        self._broadcast_status("Could not verify comment drawer via OCR.")
        self._report_failure(
            category="comment_open_failed",
            summary=f"Could not verify comment drawer open via OCR after {max_retries} attempt(s).",
            severity="warning",
            step="open_comments_verified",
            screen_image=last_screen,
            context={"max_retries": max_retries},
        )
        return False

    def close_comments_verified(self, max_retries: int = 3) -> bool:
        """
        Closes the comment drawer and uses fresh OCR screenshots to verify that
        the comment drawer/input is closed and we are back on the video player.
        """
        driver_close = self.driver.close_comments(self)
        if isinstance(driver_close, bool):
            return driver_close

        w, h = self.gesture.screen_width, self.gesture.screen_height
        last_screen = None
        for attempt in range(1, max_retries + 1):
            self._broadcast_status(f"Closing comment section (attempt {attempt}/{max_retries})...")
            self.wda.dismiss_keyboard()
            if attempt == 1:
                self.gesture.close_comments_drawer()
            elif attempt == 2 and callable(getattr(self.gesture, "swipe_down_dismiss_sheet", None)):
                self.gesture.swipe_down_dismiss_sheet()
            elif self.platform in ("instagram", "youtube"):
                drag_ok = self.wda.press_and_drag_with_velocity(
                    w * 0.50,
                    h * 0.16,
                    w * 0.50,
                    h * 0.86,
                    velocity=2400.0,
                    press_duration=0.02,
                    hold_duration=0.0,
                )
                if not drag_ok:
                    self.wda.swipe(direction="down", x=w * 0.50, y=h * 0.16, velocity=2400.0)
                time.sleep(0.25)
                self.wda.tap(w * 0.50, h * 0.09)
            else:
                # Tap top-right 'X' on sheet header (calibrated ~0.941, 0.347) + upper backdrop
                self.wda.tap(w * 0.941, h * 0.347)
                time.sleep(0.25)
                self.wda.tap(w * 0.50, h * 0.16)
            time.sleep(1.0)

            screen = self._fresh_screen_img()
            if screen:
                last_screen = screen
                is_open, markers = self.detector.is_comment_section_open(screen)
                is_kb, _ = self.detector.is_comment_input_open(screen)
                if not is_open and not is_kb:
                    self._broadcast_status("Comment drawer verified closed via OCR.")
                    logger.info("Comment section closed successfully, verified via OCR.")
                    return True
                logger.warning(f"Comment drawer/input still detected on screen via OCR [{', '.join(markers)}], retrying close...")
            time.sleep(0.3)

        self._broadcast_status("Comment drawer close attempted.")
        self._report_failure(
            category="comment_close_failed",
            summary=f"Comment drawer remained open or unverified after {max_retries} close attempt(s).",
            severity="warning",
            step="close_comments_verified",
            screen_image=last_screen,
            context={"max_retries": max_retries},
        )
        return False

    def _tap_for_you_tab(self, screen: Optional[Image.Image] = None):
        """Taps the For You tab in the top header."""
        w, h = self.gesture.screen_width, self.gesture.screen_height
        # In modern multi-tab layout ('LIVE Community Following Shop For You [Search]'),
        # 'For You' is centered at cx ~ 0.80, cy ~ 0.074.
        self.wda.tap(w * 0.80, h * 0.074)

    def recover_to_feed(self, max_attempts: int = 5) -> Tuple[bool, str]:
        """
        Closed-Loop Hierarchical UI State Machine:
        At each step, captures screen, classifies screen state using OCR observations,
        queries the page-specific layout model to resolve exact target coordinates,
        performs one targeted action, and immediately re-evaluates the screen until
        clean FYP video feed is reached.
        If an 'unknown' screen is encountered, immediately triggers strict assertion
        failure and persists screenshot to logs/unrecognized_screens/.
        """
        w, h = self.gesture.screen_width, self.gesture.screen_height
        last_screen = None
        last_state = ""
        last_markers: List[str] = []

        for step in range(1, max_attempts + 1):
            screen = self.device_manager.get_screen()
            if not screen:
                time.sleep(1.0)
                continue

            state, markers = self.detector.detect_screen_state(screen)
            last_screen = screen
            last_state = state
            last_markers = list(markers or [])
            marker_str = f"[{', '.join(markers[:2])}]" if markers else ""

            if state == "transition":
                time.sleep(0.4)
                continue

            if self.driver.is_feed_state(state) or (self.detector.is_feed_navigation_visible(screen) and state not in ("comment_input", "keyboard", "comments", "more_sheet", "share", "likes_list", "tako", "popup", "search", "search_video", "profile", "feed_wrong_tab", "unknown")):
                self._broadcast_status("Confirmed on video feed ✅")
                logger.info(f"[Step {step}] Confirmed on video feed ✅")
                return True, "feed"

            if state == "unknown":
                # Double-check: wait 0.5s and re-evaluate to eliminate transient rendering glitches
                time.sleep(0.5)
                retry_screen = self._fresh_screen_img()
                if retry_screen:
                    r_state, r_markers = self.detector.detect_screen_state(retry_screen)
                    if self.driver.is_feed_state(r_state) or (self.detector.is_feed_navigation_visible(retry_screen) and r_state not in ("comment_input", "keyboard", "comments", "more_sheet", "share", "likes_list", "tako", "popup", "search", "search_video", "profile", "feed_wrong_tab", "unknown")):
                        self._broadcast_status("Confirmed on video feed ✅")
                        logger.info(f"[Step {step}] Confirmed on video feed after re-check ✅")
                        return True, "feed"
                    if r_state != "unknown":
                        screen = retry_screen
                        state = r_state
                        markers = r_markers

            if state == "unknown":
                # Strict Assertion Failure on Persistent Unknown Screens
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                os.makedirs("logs/unrecognized_screens", exist_ok=True)
                save_path = f"logs/unrecognized_screens/unrecognized_{timestamp}.png"
                screen.save(save_path)
                logger.error(
                    f"[Step {step}] [CRITICAL] Unrecognized screen state detected. "
                    f"Aborting blind navigation. Saved screenshot to {save_path}"
                )
                self._report_failure(
                    category="unrecognized_screen",
                    summary=f"Unrecognized screen state detected during recovery step {step}.",
                    severity="critical",
                    step=f"recover_step_{step}",
                    screen_image=screen,
                    detected_state="unknown",
                    detected_markers=markers,
                    context={"legacy_screenshot_path": save_path, "step": step},
                    force=True,
                )
                self.safety.trigger_alert("Unrecognized screen state detected.", screen_image=screen)
                self.stats.state = SessionState.CAPTCHA_HALTED
                self._broadcast_status(f"CRITICAL: Unrecognized screen state. Saved to {save_path}")
                return False, "unknown"

            # Closed-Loop Page Layout Decision (Platform driver override first, then shared handlers)
            driver_desc = self.driver.recover_step_action(self, state, markers, screen, step)
            action_desc = driver_desc or ""

            if action_desc:
                pass
            elif state in ("comment_input", "keyboard"):
                action_desc = "Dismissing keyboard and tapping upper dimmed backdrop"
                self.wda.dismiss_keyboard()
                self.wda.tap(w * 0.50, h * 0.25)
                time.sleep(0.4)
                self.gesture.close_comments_drawer()

            elif state == "more_sheet":
                action_desc = "Dismissing More options sheet via upper backdrop tap"
                self.wda.tap(w * 0.50, h * 0.18)
                time.sleep(0.4)
                if callable(getattr(self.gesture, "swipe_down_dismiss_sheet", None)):
                    self.gesture.swipe_down_dismiss_sheet()

            elif state == "likes_list":
                action_desc = "Dismissing likes list modal via upper backdrop tap"
                self.wda.tap(w * 0.50, h * 0.18)
                time.sleep(0.4)
                self.gesture.close_comments_drawer()

            elif state == "comments":
                action_desc = "Closing comment sheet drawer"
                self.wda.dismiss_keyboard()
                if step >= 2 and callable(getattr(self.gesture, "swipe_down_dismiss_sheet", None)):
                    self.gesture.swipe_down_dismiss_sheet()
                else:
                    self.gesture.close_comments_drawer()

            elif state == "share":
                action_desc = "Dismissing share sheet via upper backdrop tap"
                self.wda.tap(w * 0.50, h * 0.25)
                time.sleep(0.4)
                self.gesture.close_comments_drawer()

            elif state == "tako":
                action_desc = "TikTok Tako drawer: Dismissing keyboard and tapping upper backdrop at (0.50, 0.15)"
                self.wda.dismiss_keyboard()
                self.wda.tap(w * 0.50, h * 0.15)
                time.sleep(0.4)
                self.gesture.close_comments_drawer()

            elif state == "shop":
                for_you_coord = self.detector.find_button_coordinate(
                    screen, r"for you|foryou|для вас|für dich", region=(0.60, 0.03, 0.95, 0.15)
                )
                home_coord = self.detector.find_button_coordinate(
                    screen, r"home|startseite|головна|главная", region=(0.0, 0.88, 0.35, 1.0)
                )
                if for_you_coord:
                    action_desc = f"Shop active: Tapping OCR-detected 'For You' tab at ({for_you_coord[0]*w:.1f}, {for_you_coord[1]*h:.1f})"
                    self.wda.tap(for_you_coord[0] * w, for_you_coord[1] * h)
                elif home_coord:
                    action_desc = f"Shop active: Tapping OCR-detected Home tab at ({home_coord[0]*w:.1f}, {home_coord[1]*h:.1f})"
                    self.wda.tap(home_coord[0] * w, home_coord[1] * h)
                else:
                    action_desc = "Shop active: Tapping 'For You' tab at (0.80, 0.074)"
                    self._tap_for_you_tab()

            elif state == "sound":
                home_coord = self.detector.find_button_coordinate(
                    screen, r"home|startseite|головна|главная", region=(0.0, 0.88, 0.35, 1.0)
                )
                if home_coord:
                    action_desc = f"Sound page with nav: Tapping OCR-detected Home tab at ({home_coord[0]*w:.1f}, {home_coord[1]*h:.1f})"
                    self.wda.tap(home_coord[0] * w, home_coord[1] * h)
                else:
                    action_desc = "Sound detail page: Tapping top-left back chevron at (0.06, 0.073)"
                    self.wda.tap(w * 0.06, h * 0.073)

            elif state == "scan":
                action_desc = "QR scanner: Tapping top-left back chevron"
                self.wda.tap(w * 0.08, h * 0.073)

            elif state == "camera":
                action_desc = "Camera screen: Tapping top-left close 'X' at (0.075, 0.105)"
                self.wda.dismiss_keyboard()
                self.wda.tap(w * 0.075, h * 0.105)

            elif state == "live":
                action_desc = "LIVE broadcast: Tapping top-right close 'X'"
                self.wda.tap(w * 0.95, h * 0.07)

            elif state == "story":
                action_desc = "Story player: Tapping top-right close 'X'"
                self.wda.tap(w * 0.93, h * 0.09)

            elif state == "profile":
                self.wda.dismiss_keyboard()
                home_coord = self.detector.find_button_coordinate(
                    screen, r"home|startseite|головна|главная", region=(0.0, 0.88, 0.35, 1.0)
                )
                if home_coord:
                    action_desc = f"Profile: Tapping OCR-detected Home tab at ({home_coord[0]*w:.1f}, {home_coord[1]*h:.1f})"
                    self.wda.tap(home_coord[0] * w, home_coord[1] * h)
                elif markers and "profile_tab" in markers:
                    action_desc = f"Own profile tab: Tapping Home tab at ({w * 0.10:.1f}, {h * 0.955:.1f})"
                    self.wda.tap(w * 0.10, h * 0.955)
                elif step % 2 == 0 and callable(getattr(self.gesture, "swipe_back_edge", None)):
                    action_desc = "Author profile: Swiping back from left edge"
                    self.gesture.swipe_back_edge()
                else:
                    action_desc = "Author profile: Tapping top-left back chevron at (0.058, 0.075)"
                    self.wda.tap(w * 0.058, h * 0.075)

            elif state == "search_video":
                self.wda.dismiss_keyboard()
                if step % 2 == 0 and callable(getattr(self.gesture, "swipe_back_edge", None)):
                    action_desc = "Search video player: Swiping back from left edge"
                    self.gesture.swipe_back_edge()
                else:
                    action_desc = "Search video player: Tapping top-left back chevron at (0.058, 0.075)"
                    self.wda.tap(w * 0.058, h * 0.075)

            elif state == "ad_page":
                close_coord = self.detector.find_button_coordinate(
                    screen,
                    r"^(done|fertig|готово|close|schließen|закрыть|cancel|abbrechen|x|×|✕)$",
                    region=(0.0, 0.03, 1.0, 0.14),
                )
                if step == 1:
                    if close_coord:
                        action_desc = (
                            f"Ad page: Tapping OCR-detected close button at "
                            f"({close_coord[0]*w:.1f}, {close_coord[1]*h:.1f})"
                        )
                        self.wda.tap(close_coord[0] * w, close_coord[1] * h)
                    else:
                        action_desc = "Ad page: Tapping top-left close/done button at (0.075, 0.078)"
                        self.wda.tap(w * 0.075, h * 0.078)
                elif step == 2:
                    action_desc = "Ad page: Dragging in-app browser sheet down & tapping close"
                    drag_ok = self.wda.press_and_drag_with_velocity(
                        w * 0.50,
                        h * 0.09,
                        w * 0.50,
                        h * 0.85,
                        velocity=2400.0,
                        press_duration=0.02,
                        hold_duration=0.0,
                    )
                    if not drag_ok:
                        self.wda.swipe(direction="down", x=w * 0.50, y=h * 0.09, velocity=2400.0)
                    time.sleep(0.25)
                    self.wda.tap(w * 0.075, h * 0.078)
                else:
                    fg = self.wda.is_app_foreground(self.profile.bundle_id)
                    if fg is False:
                        action_desc = f"External Safari/App Store ad page: Relaunching {self.profile.display_name}"
                        self.wda.launch_app(self.profile.bundle_id)
                    else:
                        action_desc = "Ad page: Edge-swiping back & tapping top-right close"
                        if callable(getattr(self.gesture, "swipe_back_edge", None)):
                            self.gesture.swipe_back_edge()
                            time.sleep(0.2)
                        self.wda.tap(w * 0.92, h * 0.078)

            elif state == "search":
                self.wda.dismiss_keyboard()
                cancel_coord = self.detector.find_button_coordinate(
                    screen, r"cancel|abbrechen|отмена|відміна", region=(0.60, 0.02, 1.0, 0.14)
                )
                if cancel_coord:
                    action_desc = f"Search page: Tapping OCR-detected 'Cancel' at ({cancel_coord[0]*w:.1f}, {cancel_coord[1]*h:.1f})"
                    self.wda.tap(cancel_coord[0] * w, cancel_coord[1] * h)
                elif markers and "discover_sheet" in markers:
                    action_desc = "Discover sheet / overlay: Tapping top-right close 'X' at (0.93, 0.073)"
                    self.wda.tap(w * 0.93, h * 0.073)
                else:
                    action_desc = "Search page: Dismissing keyboard and tapping top-left back chevron at (0.058, 0.075)"
                    self.wda.tap(w * 0.058, h * 0.075)

            elif state == "feed_wrong_tab":
                for_you_coord = self.detector.find_button_coordinate(
                    screen, r"for you|foryou|для вас|für dich", region=(0.60, 0.03, 0.95, 0.15)
                )
                if for_you_coord:
                    action_desc = f"Wrong feed tab: Tapping OCR-detected 'For You' tab at ({for_you_coord[0]*w:.1f}, {for_you_coord[1]*h:.1f})"
                    self.wda.tap(for_you_coord[0] * w, for_you_coord[1] * h)
                else:
                    action_desc = "Wrong feed tab: Tapping 'For You' tab at (0.80, 0.074)"
                    self._tap_for_you_tab()

            elif state == "popup":
                btn_coord = self.detector.find_button_coordinate(
                    screen, r"not now|don['’]?t allow|dont allow|cancel|dismiss|later|не зараз|отмена|позже"
                )
                if btn_coord:
                    action_desc = f"Modal popup: Tapping OCR-detected dismiss button at ({btn_coord[0]*w:.1f}, {btn_coord[1]*h:.1f})"
                    self.wda.tap(btn_coord[0] * w, btn_coord[1] * h)
                else:
                    popup_type = markers[0] if markers else "generic_modal"
                    dismiss_x, dismiss_y = self.detector.get_dismiss_coordinate(popup_type, w, h)
                    action_desc = f"Modal popup: Tapping dismiss coordinate ({dismiss_x:.1f}, {dismiss_y:.1f})"
                    self.wda.tap(dismiss_x, dismiss_y)

            elif state == "homescreen":
                action_desc = "Device on homescreen: Relaunching TikTok"
                self.ensure_app_open()

            else:
                action_desc = f"Alternative tab '{state}': Tapping Home tab at (0.10, 0.955)"
                self.wda.dismiss_keyboard()
                self.wda.tap(w * 0.10, h * 0.955)

            logger.info(f"[Step {step}/{max_attempts}] Screen: '{state}' {marker_str} -> Action: {action_desc}")
            self._broadcast_status(f"[Step {step}] '{state}': {action_desc}")
            time.sleep(0.8)

            # Closed-Loop Verification: Immediately re-capture fresh screen and verify state transition
            post_screen = self._fresh_screen_img()
            if post_screen:
                post_state, post_markers = self.detector.detect_screen_state(post_screen)
                if self.driver.is_feed_state(post_state) or (self.detector.is_feed_navigation_visible(post_screen) and post_state not in ("comment_input", "keyboard", "comments", "more_sheet", "share", "likes_list", "tako", "popup", "search", "search_video", "profile", "feed_wrong_tab", "unknown")):
                    self._broadcast_status(f"Successfully recovered from '{state}' to video feed ✅")
                    logger.info(f"[Step {step}] Verified recovery from '{state}' to 'feed' ✅")
                    return True, state
                else:
                    logger.info(f"[Step {step}] Post-action OCR evaluated screen state as '{post_state}' [{', '.join(post_markers[:2]) if post_markers else ''}]")

        # Emergency Fallback after max closed-loop steps on known states
        logger.warning(f"Failed to recover to feed after {max_attempts} closed-loop steps. Executing clean app restart...")
        self._broadcast_status(f"Recovery failed: clean restarting {self.profile.display_name} app...")
        self._report_failure(
            category="recovery_restart_fallback",
            summary=f"Failed to recover from '{last_state or 'unknown'}' after {max_attempts} step(s); falling back to app restart.",
            severity="warning",
            step="recover_max_attempts",
            screen_image=last_screen,
            detected_state=last_state,
            detected_markers=last_markers,
            context={"max_attempts": max_attempts},
        )
        restarted = self.restart_app()
        if restarted:
            self.driver.post_restart_to_feed(self)
            final_screen = self.device_manager.get_screen()
            if final_screen:
                final_state, _ = self.detector.detect_screen_state(final_screen)
                if self.driver.is_feed_state(final_state):
                    self._broadcast_status("App restart recovered screen to video feed ✅")
                    return True, "feed"

        logger.error("Screen could not be recovered to FYP even after app restart. Triggering sentinel alert.")
        curr_screen = self.device_manager.get_screen()
        self._report_failure(
            category="recovery_failed",
            summary="Screen could not be recovered to feed even after app restart.",
            severity="critical",
            step="post_restart",
            screen_image=curr_screen or last_screen,
            detected_state="unrecoverable",
            context={"last_state": last_state, "restarted": restarted},
            force=True,
        )
        self.safety.trigger_alert("Unrecoverable screen state: cannot return to FYP.", screen_image=curr_screen)
        self.stats.state = SessionState.CAPTCHA_HALTED
        self._broadcast_status("Screen recovery failed: paused for safety 🛡️")
        return False, "unrecoverable"

    def swipe_next_video_verified(self, max_retries: int = 3) -> Tuple[bool, str]:
        """
        Executes swipe to next video and verifies that the video changed
        using multi-modal verification (sidebar metrics, visual scene diff, content signature).
        If the video did not change, it retries the swipe with adaptive fling velocity.
        If max retries fail, detects current screen state and recovers back to the video feed.
        Returns (has_changed, reason_description).
        """
        before_img = self.device_manager.get_screen()
        if before_img and self.detector.is_transition_frame(before_img):
            time.sleep(0.4)
            before_img = self.device_manager.get_screen()

        before_metrics = self.detector.extract_sidebar_metrics(before_img) if before_img else {}
        before_likes = before_metrics.get("likes")
        before_sig = self.detector.extract_content_signature(before_img) if before_img else ""

        # Pre-swipe guard: ONLY recover if an actual blocking overlay / non-feed modal is detected
        if before_img:
            state, markers = self.detector.detect_screen_state(before_img)
            blocking_states = (
                "comment_input", "keyboard", "comments", "more_sheet", "share", "profile",
                "likes_list", "popup", "homescreen", "other_tab", "feed_wrong_tab",
                "tako", "shop", "camera", "sound", "live", "scan", "search", "ad_page"
            )
            if state in blocking_states:
                logger.warning(
                    f"Blocking overlay/state '{state}' detected prior to swipe. Recovering to video feed..."
                )
                self._broadcast_status(f"Screen on '{state}', recovering to video feed...")
                self.recover_to_feed()
                time.sleep(0.8)
                before_img = self.device_manager.get_screen()
                before_metrics = self.detector.extract_sidebar_metrics(before_img) if before_img else {}
                before_likes = before_metrics.get("likes")
                before_sig = self.detector.extract_content_signature(before_img) if before_img else ""

        last_reason = "No transition detected"
        after_img = None
        for attempt in range(1, max_retries + 1):
            if self._stop_event.is_set():
                return False, "Stopped"

            self._broadcast_status(f"Swiping to next video 👆 (attempt {attempt}/{max_retries})...")
            fling_v = 3000.0 if attempt == 1 else (3300.0 + (attempt - 2) * 200.0)
            self.gesture.swipe_next_video(velocity=fling_v)

            # Wait natural video & UI element render time so frame and metrics stabilize
            time.sleep(1.0)

            after_img = self.device_manager.get_screen()
            # If after_img is in mid-transition / buffering, wait 0.4s to stabilize
            if after_img and self.detector.is_transition_frame(after_img):
                time.sleep(0.4)
                after_img = self.device_manager.get_screen()

            if after_img and before_img:
                changed, reason = self.detector.did_video_change(
                    before_img,
                    after_img,
                    before_metrics=before_metrics,
                    before_likes=before_likes,
                    before_sig=before_sig,
                )
                last_reason = reason
                if changed:
                    self._broadcast_status(f"Video changed [{reason}]")
                    logger.info(f"Swipe verified: {reason}")
                    return True, reason
                else:
                    logger.warning(
                        f"Swipe unconfirmed [{reason}], retrying ({attempt}/{max_retries})..."
                    )
                    self._broadcast_status(f"Swipe unconfirmed: {reason}, retrying...")
                    # Advance baseline to current screen so subsequent retry checks against the current video
                    before_img = after_img
                    before_metrics = self.detector.extract_sidebar_metrics(after_img)
                    before_likes = before_metrics.get("likes")
                    before_sig = self.detector.extract_content_signature(after_img)
                    time.sleep(0.5)

        # 3 swipe attempts failed: detect screen state and initiate recovery back to video feed
        logger.warning(
            f"All {max_retries} swipe attempts failed. Detecting screen state and initiating recovery to video feed..."
        )
        self._broadcast_status("3 swipe attempts failed. Detecting screen state to return to video feed...")
        self._report_failure(
            category="swipe_failed",
            summary=f"All {max_retries} swipe attempts failed to change video ({last_reason}).",
            severity="warning",
            step="swipe_retries_exhausted",
            screen_image=after_img or before_img,
            context={
                "last_reason": last_reason,
                "before_likes": before_likes,
                "before_sig": before_sig,
                "max_retries": max_retries,
            },
        )
        recovered, current_state = self.recover_to_feed()
        if recovered:
            self._broadcast_status(f"Recovered from '{current_state}' back to video feed. Retrying swipe...")
            logger.info(f"Successfully recovered from '{current_state}' back to feed. Executing verified swipe...")
            time.sleep(1.0)
            feed_img = self.device_manager.get_screen()
            if feed_img and self.detector.is_transition_frame(feed_img):
                time.sleep(0.4)
                feed_img = self.device_manager.get_screen()

            feed_metrics = self.detector.extract_sidebar_metrics(feed_img) if feed_img else {}
            feed_likes = feed_metrics.get("likes")
            feed_sig = self.detector.extract_content_signature(feed_img) if feed_img else ""

            self.gesture.swipe_next_video(velocity=3300.0)
            time.sleep(1.0)
            post_swipe_img = self.device_manager.get_screen()
            if post_swipe_img and self.detector.is_transition_frame(post_swipe_img):
                time.sleep(0.4)
                post_swipe_img = self.device_manager.get_screen()

            if post_swipe_img and feed_img:
                changed, reason = self.detector.did_video_change(
                    feed_img,
                    post_swipe_img,
                    before_metrics=feed_metrics,
                    before_likes=feed_likes,
                    before_sig=feed_sig,
                )
                if changed:
                    self._broadcast_status(f"Video changed after recovery [{reason}]")
                    return True, f"Recovered from {current_state} & changed [{reason}]"
                self._report_failure(
                    category="swipe_failed",
                    summary=f"Recovered from '{current_state}' but post-recovery swipe remained unconfirmed ({reason}).",
                    severity="error",
                    step="post_recovery_swipe",
                    screen_image=post_swipe_img or feed_img,
                    context={"current_state": current_state, "reason": reason},
                )
                return False, f"Recovered from {current_state} but swipe unconfirmed [{reason}]"
            return True, f"Recovered from {current_state}"

        self._report_failure(
            category="swipe_failed",
            summary=f"Swipe failed and could not recover to feed from '{current_state}'.",
            severity="error",
            step="post_recovery_swipe",
            screen_image=after_img or before_img,
            detected_state=current_state,
            context={"current_state": current_state, "last_reason": last_reason},
        )
        return False, f"Failed to recover to feed from '{current_state}'"

    def stop(self):
        """Signals the session to terminate gracefully."""
        self._stop_event.set()
        self._pause_event.clear()
        self.stats.state = SessionState.STOPPED
        self._broadcast_status("Session stopped by user")
        if not self._thread or not self._thread.is_alive():
            self.close_app()

    def skip_video(self):
        """Interrupts current video dwell and triggers immediate swipe up."""
        self._skip_flag.set()
        self._broadcast_status("Skipping current video...")

    def _get_screen_scale(self, screen_img: Optional[Image.Image]) -> Tuple[float, float]:
        """Calculates retina scale factor (e.g. 2.0 or 3.0) from image pixels to points."""
        if not screen_img:
            return 1.0, 1.0
        gw = getattr(self.gesture, "screen_width", 0)
        gh = getattr(self.gesture, "screen_height", 0)
        sx = (screen_img.width / gw) if isinstance(gw, (int, float)) and gw > 0 else 1.0
        sy = (screen_img.height / gh) if isinstance(gh, (int, float)) and gh > 0 else 1.0
        return sx, sy

    def _has_unfollowed_button(self, screen: Optional[Image.Image]) -> Tuple[bool, Optional[Tuple[float, float]]]:
        if not screen:
            return False, None
        if self.platform == "tiktok":
            return self.detector.has_pink_follow_button(screen)
        if hasattr(self.detector, "has_unfollowed_button"):
            return self.detector.has_unfollowed_button(screen)
        return self.detector.has_pink_follow_button(screen)

    def _perform_save_action(self) -> bool:
        """Executes platform-specific Save / Bookmark action."""
        return bool(self.driver.perform_save(self))

    def _navigate_to_author_profile(self) -> Tuple[bool, Optional[Image.Image]]:
        """Navigates from video feed to author profile using active platform driver."""
        return self.driver.navigate_to_author_profile(self)

    def _exit_author_profile(self, return_to_fyp: bool = True, max_attempts: int = 4) -> bool:
        """
        Reliably exits an author profile back to the caller stream (FYP or Search Video Player).
        Alternates between top-left back chevron tap and left-edge swipe back, verifying via OCR
        that the screen has actually left 'profile'. Only invokes recover_to_feed() if return_to_fyp=True.
        """
        for attempt in range(1, max_attempts + 1):
            if attempt % 2 == 1:
                self.gesture.tap_profile_back()
            elif callable(getattr(self.gesture, "swipe_back_edge", None)):
                self.gesture.swipe_back_edge()
            else:
                self.gesture.tap_profile_back()
            time.sleep(random.uniform(0.9, 1.2))

            post_screen = self._fresh_screen_img()
            if post_screen:
                st, _ = self.detector.detect_screen_state(post_screen)
                if st != "profile":
                    logger.info(f"Exited creator profile cleanly -> state='{st}' (attempt {attempt}/{max_attempts})")
                    if return_to_fyp and not self.driver.is_feed_state(st):
                        self.recover_to_feed()
                    return True
            else:
                # Headless / mocked frame without pixels: single back tap attempted
                break

        if return_to_fyp:
            recovered, _ = self.recover_to_feed()
            return recovered
        return False

    def _perform_profile_follow_sequence(self, matched_kws: List[str], return_to_fyp: bool = True) -> bool:
        """
        Executes organic author profile visit, watches profile videos, and follows:
        1. Opens creator profile via swipe / avatar tap.
        2. Verifies author profile screen is open.
        3. Checks if profile is already followed or private.
        4. Taps the first video thumbnail in creator's profile grid.
        5. Watches 1-3 videos with natural human dwell.
        6. Returns to author profile and taps Follow button.
        7. Verifies button change and exits back to FYP feed (or Search stream if return_to_fyp=False).
        """
        # Allow platform drivers to handle follow/subscribe directly (e.g. YouTube inline Subscribe)
        driver_follow = self.driver.perform_follow_sequence(
            self, matched_kws=matched_kws, return_to_fyp=return_to_fyp
        )
        if driver_follow is not None:
            return bool(driver_follow)

        follow_cfg = self._get_effective_follow_cfg()
        label_kws = ", ".join(matched_kws) if matched_kws else "seed"
        self._broadcast_status(f"🎯 [{label_kws}]: Visiting author profile...")
        logger.info(f"Initiating profile visit & follow sequence for [{label_kws}] (return_to_fyp={return_to_fyp})")

        # Navigate to author profile with multi-modal fallback
        opened, screen_img = self._navigate_to_author_profile()

        if not opened or not screen_img:
            logger.warning("Could not navigate to author profile. Advancing to next video...")
            self._report_failure(
                category="profile_open_failed",
                summary=f"Could not navigate to creator profile for [{label_kws}].",
                severity="warning",
                step="navigate_to_author_profile",
                screen_image=screen_img,
                context={"matched_kws": matched_kws, "return_to_fyp": return_to_fyp},
            )
            if return_to_fyp:
                self._broadcast_status("Could not open profile: advancing to next FYP video 👆...")
                self.recover_to_feed()
                time.sleep(random.uniform(0.6, 1.0))
                self.swipe_next_video_verified()
            else:
                self._broadcast_status("Could not open profile in Search stream; continuing...")
            return False

        # Check if already followed
        if self.detector.is_already_following_author(screen_img):
            logger.info("Author is already followed. Skipping follow sequence.")
            self._broadcast_status("Already following this creator. Returning...")
            self._exit_author_profile(return_to_fyp=return_to_fyp)
            return False

        # Check if private account
        if self.detector.is_private_account(screen_img):
            logger.info("Author profile is private. Skipping follow sequence.")
            self._broadcast_status("Creator profile is private. Returning...")
            self._exit_author_profile(return_to_fyp=return_to_fyp)
            return False

        # Step 4: Watch creator profile videos before following (if configured)
        watch_videos = follow_cfg.get("watch_profile_videos", True)
        if watch_videos:
            vid_min = int(follow_cfg.get("profile_videos_min", 1))
            vid_max = int(follow_cfg.get("profile_videos_max", 2))
            videos_to_watch = random.randint(min(vid_min, vid_max), max(vid_min, vid_max))
            dwell_min = float(follow_cfg.get("profile_video_dwell_min_sec", 4.0))
            dwell_max = float(follow_cfg.get("profile_video_dwell_max_sec", 8.0))

            self._broadcast_status(f"Opening creator video grid (watching {videos_to_watch} video{'s' if videos_to_watch > 1 else ''})...")
            self.gesture.tap_first_profile_video()
            time.sleep(random.uniform(1.2, 1.8))

            post_grid_screen = self._fresh_screen_img()
            grid_st, _ = self.detector.detect_screen_state(post_grid_screen) if post_grid_screen else ("unknown", [])
            # Only run video dwell if the screen actually navigated away from profile to a video player
            if grid_st != "profile":
                for v_idx in range(videos_to_watch):
                    if self._stop_event.is_set():
                        break
                    v_dwell = random.uniform(min(dwell_min, dwell_max), max(dwell_min, dwell_max))
                    v_start = time.time()
                    while time.time() - v_start < v_dwell:
                        if self._stop_event.is_set() or self._skip_flag.is_set():
                            self._skip_flag.clear()
                            break
                        rem = max(0.0, v_dwell - (time.time() - v_start))
                        self._broadcast_status(f"Watching creator video {v_idx + 1}/{videos_to_watch} ({rem:.1f}s remaining)")
                        time.sleep(0.3)

                    if v_idx < videos_to_watch - 1 and not self._stop_event.is_set():
                        self.gesture.swipe_next_video()
                        time.sleep(random.uniform(1.0, 1.6))

                # Return from creator video player back to creator profile page with verification
                returned_to_profile = False
                for ret_attempt in range(1, 4):
                    if ret_attempt % 2 == 1:
                        self.gesture.tap_profile_back()
                    elif callable(getattr(self.gesture, "swipe_back_edge", None)):
                        self.gesture.swipe_back_edge()
                    else:
                        self.gesture.tap_profile_back()
                    time.sleep(random.uniform(0.9, 1.3))
                    chk = self._fresh_screen_img()
                    if chk:
                        chk_st, _ = self.detector.detect_screen_state(chk)
                        if chk_st == "profile":
                            returned_to_profile = True
                            break
                if not returned_to_profile:
                    logger.warning("Could not return to creator profile after watching profile videos; aborting Follow tap.")
                    self._broadcast_status("Left creator profile unexpectedly — skipping Follow.")
                    if return_to_fyp:
                        self.recover_to_feed()
                    return False

        # Re-capture profile screen and confirm we are truly on 'profile' before tapping Follow
        profile_screen = self._fresh_screen_img() or screen_img
        if profile_screen is not None:
            prof_st, _ = self.detector.detect_screen_state(profile_screen)
            if prof_st != "profile":
                logger.warning(f"Aborting Follow tap: expected 'profile' but screen is '{prof_st}'.")
                self._broadcast_status(f"Not on author profile ('{prof_st}') — skipping Follow.")
                if return_to_fyp and not self.driver.is_feed_state(prof_st):
                    self.recover_to_feed()
                return False

        # Step 5: Follow creator on profile page
        coords = self.detector.find_follow_button_coords(profile_screen)
        self._broadcast_status("Tapping Follow button on creator profile...")
        scale_x, scale_y = self._get_screen_scale(profile_screen)
        if coords:
            pt_x = coords[0] / scale_x
            pt_y = coords[1] / scale_y
            self.gesture.tap_follow_button(x=pt_x, y=pt_y)
        else:
            self.gesture.tap_follow_button()

        time.sleep(random.uniform(1.2, 1.8))

        # Closed-loop verification of follow state
        post_screen = self._fresh_screen_img()
        is_now_followed = self.detector.is_already_following_author(post_screen) if post_screen else False
        has_unfollowed_still, _ = self._has_unfollowed_button(post_screen)

        if not is_now_followed and has_unfollowed_still:
            logger.info("Follow state unchanged after first tap, retrying with standard action-row coordinates...")
            self._broadcast_status("Retrying Follow button tap...")
            self.gesture.tap_follow_button()
            time.sleep(random.uniform(1.0, 1.5))
            post_screen = self._fresh_screen_img()
            is_now_followed = self.detector.is_already_following_author(post_screen) if post_screen else False
            has_unfollowed_still, _ = self._has_unfollowed_button(post_screen)

        followed_success = is_now_followed or not has_unfollowed_still
        if followed_success:
            self.stats.follows_count += 1
            self._broadcast_status(
                f"✅ Followed creator! (Session follows: {self.stats.follows_count}/{self.stats.session_follow_target})"
            )
            logger.info(f"Followed creator. Session follows: {self.stats.follows_count}/{self.stats.session_follow_target}")
        else:
            logger.warning("Follow button tap could not be confirmed.")
            self._broadcast_status("Follow button tap not confirmed.")
            self._report_failure(
                category="follow_failed",
                summary=f"Follow button tap could not be confirmed for [{label_kws}].",
                severity="warning",
                step="verify_follow_state",
                screen_image=post_screen or profile_screen,
                context={"matched_kws": matched_kws, "follow_coords": coords},
            )

        probs = self._get_effective_probabilities_cfg()
        pause_min = float(probs.get("post_action_pause_min_sec", 0.6))
        pause_max = float(probs.get("post_action_pause_max_sec", 1.4))
        time.sleep(random.uniform(min(pause_min, pause_max), max(pause_min, pause_max)))

        # Step 6: Return reliably to FYP feed (or back to Search video stream)
        self._exit_author_profile(return_to_fyp=return_to_fyp)
        return followed_success

    def test_author_profile(self, auto_return: bool = True) -> Dict[str, Any]:
        """
        Navigates to author profile from FYP, inspects profile state via detector,
        and optionally recovers back to the FYP feed.
        """
        self.ensure_app_open()
        self._broadcast_status("Testing profile visit: navigating to creator profile...")
        opened, screen_img = self._navigate_to_author_profile()

        if not opened or not screen_img:
            self.recover_to_feed()
            return {
                "status": "failed",
                "opened": False,
                "message": "Failed to open author profile via swipe and avatar tap fallback",
            }

        is_following = self.detector.is_already_following_author(screen_img)
        is_private = self.detector.is_private_account(screen_img)
        has_follow_btn, _ = self._has_unfollowed_button(screen_img)
        coords = self.detector.find_follow_button_coords(screen_img)
        scale_x, scale_y = self._get_screen_scale(screen_img)
        follow_coords_pt = [round(coords[0] / scale_x, 1), round(coords[1] / scale_y, 1)] if coords else None

        result: Dict[str, Any] = {
            "status": "ok",
            "opened": True,
            "is_following": is_following,
            "is_private": is_private,
            "has_pink_button": has_follow_btn,
            "has_follow_button": has_follow_btn,
            "follow_coords": follow_coords_pt,
            "message": f"Profile opened (Following: {is_following}, Private: {is_private}, Follow button: {has_follow_btn})",
        }

        if auto_return:
            self._broadcast_status("Returning from profile back to FYP...")
            self.gesture.tap_profile_back()
            time.sleep(random.uniform(0.8, 1.2))
            recovered, _ = self.recover_to_feed()
            result["recovered"] = recovered

        return result

    def test_author_follow(self) -> Dict[str, Any]:
        """
        Executes author follow test sequence on current video.
        """
        if self.stats.state != SessionState.RUNNING:
            self._stop_event.clear()
        self.ensure_app_open()
        self._broadcast_status("Testing author follow pipeline...")
        followed = self._perform_profile_follow_sequence(matched_kws=["manual_test"])
        return {
            "status": "ok" if followed else "failed",
            "followed": followed,
            "message": "Successfully followed creator & returned to FYP" if followed else "Author follow sequence finished without follow (already followed, private, or could not open)",
        }

    def _run_periodic_guard(self, context: str = "fyp") -> str:
        """
        Lightweight periodic safety guard triggered every N videos instead of every video.
        Captures 1 screenshot, checks CAPTCHA, dismisses interrupting modals, and recovers
        off-feed drift (in FYP context) without burning CPU/OCR on normal swipes.
        Returns: 'ok', 'recovered', or 'captcha_halted'.
        """
        try:
            try:
                screen_img = self.device_manager.get_screen(force_fresh=True)
            except TypeError:
                screen_img = self.device_manager.get_screen()

            if not screen_img:
                return "ok"

            self._broadcast_status(f"Running periodic safety check ({context.upper()})...")
            st, markers = self.detector.detect_screen_state(screen_img)
            marker_text = " ".join(str(m) for m in (markers or [])).lower()

            if "captcha" in marker_text or self.detector.check_for_captcha(screen_img):
                logger.warning("CAPTCHA / verification detected during periodic guard!")
                self._report_failure(
                    category="captcha_detected",
                    summary=f"CAPTCHA / verification challenge detected during periodic guard ({context}).",
                    severity="critical",
                    step=f"periodic_guard_{context}",
                    screen_image=screen_img,
                    detected_state="captcha",
                    detected_markers=markers,
                    force=True,
                )
                self.safety.trigger_alert(
                    "CAPTCHA / verification challenge detected.", screen_image=screen_img
                )
                self.stats.state = SessionState.CAPTCHA_HALTED
                self._broadcast_status("CAPTCHA detected! Session halted for safety.")
                self._stop_event.set()
                return "captcha_halted"

            if st == "popup":
                w, h = self.gesture.screen_width, self.gesture.screen_height
                btn_coord = self.detector.find_button_coordinate(
                    screen_img, r"not now|cancel|dismiss|later|не зараз|отмена|позже"
                )
                if btn_coord:
                    self.wda.tap(btn_coord[0] * w, btn_coord[1] * h)
                else:
                    popup_type = markers[0] if markers else "generic_modal"
                    dx, dy = self.detector.get_dismiss_coordinate(popup_type, int(w), int(h))
                    self.wda.tap(dx, dy)
                time.sleep(0.6)
                return "recovered"

            if st == "ad_page":
                logger.warning(f"Periodic guard ({context}) detected opened ad page. Closing and returning to feed...")
                self._broadcast_status("Ad page opened — closing and returning to feed...")
                self.recover_to_feed()
                return "recovered"

            if st == "unknown" and self.wda.is_app_foreground(self.profile.bundle_id) is False:
                logger.warning(f"Periodic guard ({context}): app no longer in foreground; relaunching {self.profile.display_name}...")
                self.wda.launch_app(self.profile.bundle_id)
                time.sleep(1.0)
                self.recover_to_feed()
                return "recovered"

            if context == "fyp" and not self.driver.is_feed_state(st) and st not in ("unknown", "transition"):
                logger.warning(f"Periodic FYP guard detected state '{st}'. Recovering to feed...")
                self._broadcast_status(f"Guard: returning from '{st}' to FYP...")
                self.recover_to_feed()
                return "recovered"
        except Exception as e:
            logger.debug(f"Periodic guard ({context}) non-fatal error: {e}")
            self._report_failure(
                category="guard_error",
                summary=f"Periodic guard ({context}) raised {type(e).__name__}: {e}",
                severity="warning",
                step=f"periodic_guard_{context}",
                exception=e,
            )

        return "ok"

    def _watch_and_engage_video(
        self,
        source: str = "fyp",
        seed_term: str = "",
        is_niche: bool = False,
        is_ad: bool = False,
        matched_kws: Optional[List[str]] = None,
        dwell_override: Optional[Tuple[float, float]] = None,
        prior_usage: Optional[Dict[str, int]] = None,
        allow_follow: bool = True,
        allow_rewatch: bool = True,
    ) -> Dict[str, Any]:
        """
        Shared organic video watching & engagement routine used by both Search Seeding
        streams and Zero-OCR / OCR FYP browsing. Enforces per-account daily safety caps
        and persists itemized video interactions to SQLite in real time.
        """
        probs = self._get_effective_probabilities_cfg()
        safety_cfg = self.config.get("safety", {})
        usage = prior_usage or {"videos_watched": 0, "likes_count": 0, "favorites_count": 0, "follows_count": 0}
        kws = list(matched_kws or [])

        today_videos = usage.get("videos_watched", 0) + self.stats.videos_watched
        if today_videos >= safety_cfg.get("max_daily_videos", 150):
            handle_note = f" for @{self.stats.account_handle}" if self.stats.account_handle else ""
            self._broadcast_status(f"Daily video safety limit reached{handle_note}.")
            return {"daily_limit_reached": True}

        is_search = source == "search"
        feed_lbl = self.profile.feed_label
        self.stats.current_source = "SEARCH" if is_search else feed_lbl
        self.stats.active_seed_term = seed_term if is_search else ""
        if is_search and seed_term:
            self.stats.current_caption = f"[Search: {seed_term}]"
            self.stats.current_matched_keywords = kws or [seed_term]
        elif not is_niche:
            self.stats.current_caption = ""
            self.stats.current_matched_keywords = []

        # Sample dwell time
        if is_ad:
            dwell = self._sample_dwell_time(False, True)
        elif dwell_override is not None:
            d_min, d_max = min(dwell_override[0], dwell_override[1]), max(dwell_override[0], dwell_override[1])
            dwell = round(random.uniform(d_min, d_max), 1)
        else:
            dwell = self._sample_dwell_time(is_niche, False)

        did_like = False
        did_favorite = False
        did_comment = False
        did_follow = False
        did_skip = False

        # Fast pixel-only (~10ms, zero-OCR) pre-watch page confirmation:
        # Never dwell or tap likes/bookmarks if an overlay (comments/keyboard/sheet/ad_page) is open.
        if self._is_visual_check_enabled("verify_every_video"):
            ok_pre, fast_pre = self.verify_page_state_fast(
                ("feed", "search_video"),
                action_name="pre_watch_page_check",
            )
            if not ok_pre and fast_pre is not None:
                logger.warning(
                    f"[VisualVerify] Pre-watch detected unexpected page '{fast_pre.state}' "
                    f"(conf={fast_pre.confidence:.2f}, {fast_pre.latency_ms:.1f}ms); recovering before watching..."
                )
                self._broadcast_status(f"Detected '{fast_pre.state}' instead of video — recovering...")
                if fast_pre.state in ("comment_input", "keyboard", "comments", "sheet"):
                    try:
                        self.wda.dismiss_keyboard()
                        w, h = self.gesture.screen_width, self.gesture.screen_height
                        self.wda.tap(w * 0.50, h * 0.16)
                        time.sleep(0.6)
                    except Exception:
                        pass
                    ok_after, _ = self.verify_page_state_fast(("feed", "search_video"), action_name="post_overlay_dismiss")
                    if not ok_after:
                        self.recover_to_feed()
                else:
                    self.recover_to_feed()

        dwell_start = time.time()
        if is_search and seed_term:
            action_desc = f"Searching '{seed_term}' — Watching {feed_lbl} video"
        elif is_niche and kws:
            action_desc = f"Watching Niche Video [{', '.join(kws)}]"
        else:
            action_desc = f"Watching {feed_lbl} Video"

        while time.time() - dwell_start < dwell:
            if self._stop_event.is_set():
                return {"stop": True}
            while self._pause_event.is_set() and not self._stop_event.is_set():
                time.sleep(0.4)
            if self._skip_flag.is_set():
                self._skip_flag.clear()
                did_skip = True
                break
            remaining = max(0.0, dwell - (time.time() - dwell_start))
            self.stats.current_dwell_remaining = round(remaining, 1)
            self._broadcast_status(f"{action_desc} ({remaining:.1f}s remaining)")
            time.sleep(0.3)

        actual_dwell = round(time.time() - dwell_start, 2)
        self.stats.videos_watched += 1
        if is_search:
            self.stats.search_videos_watched += 1
            self.stats.niche_matched_count += 1
        else:
            self.stats.fyp_videos_watched += 1
            if is_niche:
                self.stats.niche_matched_count += 1
        if is_ad:
            self.stats.ads_skipped += 1

        use_niche_probs = is_niche or is_search

        # Natural Interactions (Likes, Bookmarks, Comments, Follows) if not an Ad
        if not is_ad and not self._stop_event.is_set():
            if use_niche_probs:
                like_min = float(probs.get("like_niche_min", probs.get("like_niche", 0.35)))
                like_max = float(probs.get("like_niche_max", probs.get("like_niche", 0.55)))
            else:
                like_min = float(probs.get("like_base_min", probs.get("like_base", 0.05)))
                like_max = float(probs.get("like_base_max", probs.get("like_base", 0.15)))
            like_threshold = random.uniform(min(like_min, like_max), max(like_min, like_max))

            today_likes = usage.get("likes_count", 0) + self.stats.likes_count
            if random.random() < like_threshold and today_likes < safety_cfg.get("max_daily_likes", 35):
                driver_like = self.driver.perform_like(self)
                if isinstance(driver_like, bool):
                    did_like = driver_like
                else:
                    pre_like_img = None
                    if self._is_visual_check_enabled("verify_every_action"):
                        try:
                            pre_like_img = self.device_manager.get_screen()
                        except Exception:
                            pre_like_img = None
                    dt_min = float(probs.get("double_tap_ratio_min", probs.get("double_tap_ratio", 0.70)))
                    dt_max = float(probs.get("double_tap_ratio_max", probs.get("double_tap_ratio", 0.85)))
                    dt_threshold = random.uniform(min(dt_min, dt_max), max(dt_min, dt_max))

                    if random.random() < dt_threshold:
                        self._broadcast_status("Double-tapping video (Like ❤️)")
                        self.gesture.double_tap_like()
                    else:
                        self._broadcast_status("Tapping heart icon (Like ❤️)")
                        self.gesture.tap_heart_icon()
                    self.stats.likes_count += 1
                    did_like = True

                    pause_min = float(probs.get("post_action_pause_min_sec", 0.6))
                    pause_max = float(probs.get("post_action_pause_max_sec", 1.4))
                    time.sleep(random.uniform(min(pause_min, pause_max), max(pause_min, pause_max)))
                    if self._is_visual_check_enabled("verify_every_action") and getattr(self.detector, "action_verifier", None) is not None:
                        try:
                            post_like_img = self._fresh_screen_img()
                            if post_like_img is not None:
                                act_res = self.detector.action_verifier.verify_like(pre_like_img, post_like_img)
                                if getattr(self.detector, "visual_tracker", None) is not None:
                                    self.detector.visual_tracker.record_action_check(act_res)
                                if not act_res.passed:
                                    logger.info(f"[VisualAction] like check inconclusive/failed: {act_res.details}")
                                ok_after_like, fast_like = self.verify_page_state_fast(
                                    ("feed", "search_video"),
                                    action_name="post_like_page_check",
                                    screen_image=post_like_img,
                                )
                                if not ok_after_like and fast_like is not None:
                                    logger.warning(
                                        f"[VisualVerify] Like tap landed on '{fast_like.state}' "
                                        f"(conf={fast_like.confidence:.2f}); dismissing overlay..."
                                    )
                                    self.wda.dismiss_keyboard()
                                    w, h = self.gesture.screen_width, self.gesture.screen_height
                                    self.wda.tap(w * 0.50, h * 0.16)
                                    time.sleep(0.5)
                        except Exception as va_err:
                            logger.debug(f"Visual like check error: {va_err}")

            # Bookmark / Favorite
            if use_niche_probs:
                fav_min = float(probs.get("favorite_niche_min", probs.get("favorite_niche", 0.12)))
                fav_max = float(probs.get("favorite_niche_max", probs.get("favorite_niche", 0.22)))
            else:
                fav_min = float(probs.get("favorite_base_min", probs.get("favorite_base", 0.01)))
                fav_max = float(probs.get("favorite_base_max", probs.get("favorite_base", 0.04)))
            fav_threshold = random.uniform(min(fav_min, fav_max), max(fav_min, fav_max))

            today_favorites = usage.get("favorites_count", 0) + self.stats.favorites_count
            if random.random() < fav_threshold and today_favorites < safety_cfg.get("max_daily_favorites", 15):
                self._broadcast_status(f"Saving video ({self.profile.save_action_label} ⭐)")
                if self._perform_save_action():
                    self.stats.favorites_count += 1
                    did_favorite = True
                pause_min = float(probs.get("post_action_pause_min_sec", 0.6))
                pause_max = float(probs.get("post_action_pause_max_sec", 1.4))
                time.sleep(random.uniform(min(pause_min, pause_max), max(pause_min, pause_max)))

            # View Comment Drawer
            if use_niche_probs:
                comm_min = float(probs.get("comment_drawer_niche_min", probs.get("comment_drawer_view_niche", 0.06)))
                comm_max = float(probs.get("comment_drawer_niche_max", probs.get("comment_drawer_view_niche", 0.15)))
            else:
                comm_min = float(probs.get("comment_drawer_base_min", probs.get("comment_drawer_view_base", 0.01)))
                comm_max = float(probs.get("comment_drawer_base_max", probs.get("comment_drawer_view_base", 0.03)))
            comm_threshold = random.uniform(min(comm_min, comm_max), max(comm_min, comm_max))

            if random.random() < comm_threshold:
                opened = self.open_comments_verified()
                if opened:
                    self.stats.comments_viewed += 1
                    did_comment = True
                    comm_read_min = float(probs.get("comment_read_min_seconds", 3.0))
                    comm_read_max = float(probs.get("comment_read_max_seconds", 6.5))
                    read_time = random.uniform(min(comm_read_min, comm_read_max), max(comm_read_min, comm_read_max))
                    comm_start = time.time()
                    did_reply_scroll = False
                    while time.time() - comm_start < read_time:
                        if self._stop_event.is_set():
                            break
                        if (
                            self.platform == "threads"
                            and not did_reply_scroll
                            and read_time >= 3.5
                            and (time.time() - comm_start) >= (read_time * 0.45)
                        ):
                            did_reply_scroll = True
                            self.gesture.swipe_next_video()
                        time.sleep(0.2)
                    closed = self.close_comments_verified()
                    # Post-interaction guard for BOTH search and FYP: confirm via fast pixel check
                    if not closed:
                        self.wda.dismiss_keyboard()
                        if callable(getattr(self.gesture, "swipe_down_dismiss_sheet", None)):
                            self.gesture.swipe_down_dismiss_sheet()
                            time.sleep(0.5)
                    post_comm_screen = self._fresh_screen_img()
                    if post_comm_screen is not None:
                        ok_comm, fast_comm = self.verify_page_state_fast(
                            ("feed", "search_video"),
                            action_name="post_comment_close_check",
                            screen_image=post_comm_screen,
                        )
                        if not ok_comm and fast_comm is not None:
                            logger.warning(
                                f"[VisualVerify] Lingering '{fast_comm.state}' after comment close "
                                f"(conf={fast_comm.confidence:.2f}). Recovering..."
                            )
                            self.wda.dismiss_keyboard()
                            w, h = self.gesture.screen_width, self.gesture.screen_height
                            self.wda.tap(w * 0.50, h * 0.16)
                            time.sleep(0.6)
                            ok_comm2, _ = self.verify_page_state_fast(("feed", "search_video"), action_name="post_comment_retry")
                            if not ok_comm2:
                                self.recover_to_feed()
                        elif not is_search and not self._is_visual_check_enabled("verify_every_action"):
                            post_st, _ = self.detector.detect_screen_state(post_comm_screen)
                            if not self.driver.is_feed_state(post_st) and post_st != "unknown":
                                logger.warning(f"Lingering state '{post_st}' after comment view. Recovering...")
                                self.recover_to_feed()
                    pause_min = float(probs.get("post_action_pause_min_sec", 0.6))
                    pause_max = float(probs.get("post_action_pause_max_sec", 1.4))
                    time.sleep(random.uniform(min(pause_min, pause_max), max(pause_min, pause_max)))
                else:
                    logger.info("Comment drawer could not be verified open via OCR, continuing loop.")

            # Author profile visit & follow sequence
            follow_cfg = self._get_effective_follow_cfg()
            if allow_follow and follow_cfg.get("enabled", True) and not self._stop_event.is_set():
                min_tags = int(follow_cfg.get("min_matched_tags", 2))
                max_daily_follows = int(safety_cfg.get("max_daily_follows", 15))
                today_follows = usage.get("follows_count", 0) + self.stats.follows_count
                under_quota = (
                    self.stats.follows_count < self.stats.session_follow_target
                    and today_follows < max_daily_follows
                )
                if under_quota:
                    prob_min = float(follow_cfg.get("follow_probability_min", 0.50))
                    prob_max = float(follow_cfg.get("follow_probability_max", 0.70))
                    follow_threshold = random.uniform(min(prob_min, prob_max), max(prob_min, prob_max))
                    if is_search:
                        # Spread follow probability naturally across videos inside a search stream
                        search_follow_prob = min(0.40, follow_threshold * 0.35)
                        if random.random() < search_follow_prob:
                            did_follow = self._perform_profile_follow_sequence(
                                kws or [seed_term or "search"], return_to_fyp=False
                            )
                    elif len(kws) >= min_tags and random.random() < follow_threshold:
                        did_follow = self._perform_profile_follow_sequence(kws, return_to_fyp=True)

            # Occasional re-watch swipe back & micro-flick
            if allow_rewatch and not self._stop_event.is_set():
                rewatch_min = float(probs.get("rewatch_swipe_back_min", probs.get("rewatch_swipe_back", 0.02)))
                rewatch_max = float(probs.get("rewatch_swipe_back_max", probs.get("rewatch_swipe_back", 0.06)))
                rewatch_prob = random.uniform(min(rewatch_min, rewatch_max), max(rewatch_min, rewatch_max))
                if random.random() < rewatch_prob:
                    self._broadcast_status("Rewatching previous video (Swipe back ↩️)")
                    self.gesture.swipe_previous_video()
                    time.sleep(random.uniform(3.0, 6.0))

            if not self._stop_event.is_set():
                flick_min = float(probs.get("micro_flick_min", probs.get("micro_flick", 0.01)))
                flick_max = float(probs.get("micro_flick_max", probs.get("micro_flick", 0.05)))
                flick_prob = random.uniform(min(flick_min, flick_max), max(flick_min, flick_max))
                if random.random() < flick_prob:
                    self.gesture.micro_flick()
                    time.sleep(random.uniform(0.4, 0.8))

        # Persist video interaction & session progress to SQLite in real-time
        if self.db:
            try:
                self.db.log_video_interaction(
                    session_id=self.stats.session_id,
                    caption=self.stats.current_caption,
                    matched_keywords=kws,
                    is_niche=use_niche_probs,
                    is_ad=is_ad,
                    is_live=False,
                    dwell_time_seconds=actual_dwell,
                    action_liked=did_like,
                    action_favorited=did_favorite,
                    action_comment_viewed=did_comment,
                    action_followed=did_follow,
                    action_skipped_early=did_skip,
                    source=source,
                    seed_term=seed_term,
                )
                self.db.update_session_progress(
                    session_id=self.stats.session_id,
                    duration_seconds=self.stats.duration_seconds,
                    videos_watched=self.stats.videos_watched,
                    likes_count=self.stats.likes_count,
                    favorites_count=self.stats.favorites_count,
                    comments_viewed=self.stats.comments_viewed,
                    follows_count=self.stats.follows_count,
                    ads_skipped=self.stats.ads_skipped,
                    lives_skipped=self.stats.lives_skipped,
                    niche_matched_count=self.stats.niche_matched_count,
                    state=self.stats.state.value if hasattr(self.stats.state, "value") else str(self.stats.state),
                    search_videos_watched=self.stats.search_videos_watched,
                    fyp_videos_watched=self.stats.fyp_videos_watched,
                    search_blocks_completed=self.stats.search_blocks_completed,
                    warming_stage=self.stats.warming_stage,
                )
            except Exception as e:
                logger.error(f"Error persisting video interaction: {e}")

        return {
            "liked": did_like,
            "favorited": did_favorite,
            "commented": did_comment,
            "followed": did_follow,
            "skipped": did_skip,
            "dwell": actual_dwell,
            "captcha_halted": self.stats.state == SessionState.CAPTCHA_HALTED,
        }

    def trigger_search_seeding(
        self,
        term: Optional[str] = None,
        videos_to_watch: Optional[int] = None,
        dwell_min_sec: Optional[float] = None,
        dwell_max_sec: Optional[float] = None,
        video_handler: Optional[Callable[[int, int, str], Dict[str, Any]]] = None,
        periodic_guard: Optional[Callable[[], str]] = None,
        guard_every_min: int = 6,
        guard_every_max: int = 10,
        max_duration_sec: Optional[float] = None,
    ) -> bool:
        """Triggers search seeding for a given query or from configured seed terms."""
        query = term
        if not query:
            if self.trainer.seed_terms:
                query = random.choice(self.trainer.seed_terms)
            else:
                query = "technology"

        niche_cfg = self.config.get("niche", {})
        if videos_to_watch is None:
            seed_min = int(niche_cfg.get("seed_videos_min", 6))
            seed_max = int(niche_cfg.get("seed_videos_max", niche_cfg.get("seed_videos_per_term", 8)))
            actual_count = random.randint(min(seed_min, seed_max), max(seed_min, seed_max))
        else:
            actual_count = videos_to_watch

        dwell_min = float(dwell_min_sec if dwell_min_sec is not None else niche_cfg.get("seed_video_dwell_min_sec", 9.0))
        dwell_max = float(dwell_max_sec if dwell_max_sec is not None else niche_cfg.get("seed_video_dwell_max_sec", 18.0))

        # If not already running a main session, reset stop event so manual seeding can run
        if self.stats.state != SessionState.RUNNING:
            self._stop_event.clear()

        # Step 0: Ensure TikTok is running in the foreground and verified via OCR
        self.ensure_app_open()
        screen = self.device_manager.get_screen()
        if screen:
            st, _ = self.detector.detect_screen_state(screen)
            if not self.driver.is_feed_state(st) and st != "search" and not self.detector.is_feed_navigation_visible(screen):
                self._broadcast_status(f"Pre-seeding guard: Recovering from '{st}' to feed...")
                self.recover_to_feed()

        try:
            w, h = self.wda.get_window_size()
            if hasattr(self.gesture, "set_screen_size"):
                self.gesture.set_screen_size(w, h)
            else:
                self.gesture.screen_width, self.gesture.screen_height = (h, w) if w > h > 0 else (w, h)
        except Exception:
            pass

        self._broadcast_status(f"Triggering niche search: '{query}'", current_source="SEARCH", active_seed_term=query)
        probs = self.config.get("probabilities", {})
        post_min = float(probs.get("post_swipe_pause_min_sec", 0.7))
        post_max = float(probs.get("post_swipe_pause_max_sec", 1.5))

        call_kwargs: Dict[str, Any] = {
            "client": self.wda,
            "gesture": self.gesture,
            "term": query,
            "videos_to_watch": actual_count,
            "dwell_min_sec": dwell_min,
            "dwell_max_sec": dwell_max,
            "on_progress": lambda msg: self._broadcast_status(msg),
            "stop_checker": lambda: self._stop_event.is_set(),
            "device_manager": self.device_manager,
            "detector": self.detector,
            "recover_to_feed_fn": self.recover_to_feed,
            "failure_reporter": self._report_failure,
        }
        if video_handler is not None:
            call_kwargs["video_handler"] = video_handler
            call_kwargs["periodic_guard"] = periodic_guard
            call_kwargs["guard_every_min"] = guard_every_min
            call_kwargs["guard_every_max"] = guard_every_max
            call_kwargs["max_duration_sec"] = max_duration_sec
            call_kwargs["post_swipe_pause_range"] = (post_min, post_max)

        success = self.trainer.perform_search_seeding(**call_kwargs)
        self.stats.current_source = self.profile.feed_label
        self.stats.active_seed_term = ""

        if success:
            if video_handler is None:
                # Legacy / standalone manual Test Search summary counters
                self.stats.videos_watched += actual_count
                self.stats.search_videos_watched += actual_count
                self.stats.likes_count += 1
                self.stats.niche_matched_count += actual_count
            self._broadcast_status(f"Search seeding for '{query}' complete!")
        elif self._stop_event.is_set():
            self._broadcast_status(f"Search seeding for '{query}' stopped by user.")
        return success

    def _sample_dwell_time(self, is_niche_match: bool, is_ad: bool) -> float:
        dwell_cfg = self._get_effective_dwell_cfg()
        if is_ad:
            ad_min = float(dwell_cfg.get("ad_skip_min_seconds", dwell_cfg.get("ad_skip_seconds", 0.8)))
            ad_max = float(dwell_cfg.get("ad_skip_max_seconds", dwell_cfg.get("ad_skip_seconds", 1.8)))
            return float(round(random.uniform(min(ad_min, ad_max), max(ad_min, ad_max)), 1))

        min_sec = float(dwell_cfg.get("min_seconds", 4.0))
        max_sec = float(dwell_cfg.get("max_seconds", 22.0))
        if min_sec > max_sec:
            min_sec, max_sec = max_sec, min_sec

        # True continuous randomization across the configured range [min_sec, max_sec]
        base_sample = random.uniform(min_sec, max_sec)

        if is_niche_match:
            mult_min = float(dwell_cfg.get("niche_match_multiplier_min", dwell_cfg.get("niche_match_multiplier", 1.8)))
            mult_max = float(dwell_cfg.get("niche_match_multiplier_max", dwell_cfg.get("niche_match_multiplier", 2.8)))
            mult = random.uniform(min(mult_min, mult_max), max(mult_min, mult_max))
            # Niche videos watch longer without being crushed down to normal video max_seconds
            max_niche_sec = float(dwell_cfg.get("niche_max_seconds", max(max_sec * 2.5, 55.0)))
            sample = min(base_sample * mult, max_niche_sec)
        else:
            sample = base_sample

        return float(round(sample, 1))

    def _run_ocr_fyp_video(self, prior_usage: Dict[str, int]) -> bool:
        """
        Runs a single FYP video with full VisionOCR caption matching, ad detection,
        author profile follows, and OCR-verified swipe. Returns False if stopped/capped.
        """
        is_niche = False
        is_ad = False
        matched_kws: List[str] = []
        try:
            time.sleep(0.5)
            screen_img = self.device_manager.get_screen()
            if screen_img:
                st, _ = self.detector.detect_screen_state(screen_img)
                if not self.driver.is_feed_state(st) and st != "unknown":
                    logger.warning(f"Screen state '{st}' detected before dwell. Recovering to FYP feed...")
                    self._broadcast_status(f"Pre-dwell guard: returning from '{st}' to FYP...")
                    self.recover_to_feed()
                    screen_img = self.device_manager.get_screen()

            if screen_img:
                caption, full_text = self.ocr.extract_full_content(screen_img)
                is_ad = self.detector.is_sponsored(caption) or self.detector.is_sponsored(full_text)
                _, matched_kws = self.trainer.evaluate_relevance(caption)
                if not matched_kws and full_text:
                    _, matched_kws = self.trainer.evaluate_relevance(full_text)

                is_niche = len(matched_kws) > 0
                self.stats.current_caption = caption[:100] if caption else full_text[:100]
                self.stats.current_matched_keywords = matched_kws
                if is_niche:
                    logger.info(f"Niche matched: {matched_kws}")
                    self._broadcast_status(f"🎯 Niche match: [{', '.join(matched_kws)}]")
        except Exception as e:
            logger.debug(f"OCR error during loop: {e}")

        outcome = self._watch_and_engage_video(
            source="fyp",
            seed_term="",
            is_niche=is_niche,
            is_ad=is_ad,
            matched_kws=matched_kws,
            dwell_override=None,
            prior_usage=prior_usage,
            allow_follow=True,
            allow_rewatch=True,
        )
        if outcome.get("daily_limit_reached") or outcome.get("stop") or outcome.get("captcha_halted"):
            return False
        if self._stop_event.is_set():
            return False

        self.swipe_next_video_verified()
        probs = self._get_effective_probabilities_cfg()
        post_swipe_min = float(probs.get("post_swipe_pause_min_sec", 0.8))
        post_swipe_max = float(probs.get("post_swipe_pause_max_sec", 1.8))
        time.sleep(random.uniform(min(post_swipe_min, post_swipe_max), max(post_swipe_min, post_swipe_max)))
        return True

    def _run_loop(self, duration_minutes: Optional[int]):
        logger.info(f"Initializing {self.profile.display_name} session loop...")
        self._broadcast_status(f"Connecting to iPhone & Launching {self.profile.display_name}...")

        # 1. Ensure WDA connection, anti-freeze settings, and fetch screen dimensions
        try:
            if not self.wda.is_alive():
                self.device_manager.check_connection()
                self.wda = self.device_manager.client
                self.gesture.client = self.wda

            self.wda.ensure_session()
            self.wda._apply_session_settings()
            w, h = self.wda.get_window_size()
            if hasattr(self.gesture, "set_screen_size"):
                self.gesture.set_screen_size(w, h)
            else:
                self.gesture.screen_width, self.gesture.screen_height = (h, w) if w > h > 0 else (w, h)
        except Exception:
            try:
                self.device_manager.check_connection()
                self.wda = self.device_manager.client
                self.gesture.client = self.wda
                self.wda.ensure_session()
                self.wda._apply_session_settings()
                w, h = self.wda.get_window_size()
                if hasattr(self.gesture, "set_screen_size"):
                    self.gesture.set_screen_size(w, h)
                else:
                    self.gesture.screen_width, self.gesture.screen_height = (h, w) if w > h > 0 else (w, h)
            except Exception as e2:
                logger.error(f"Cannot initialize WDA session: {e2}")
                self._report_failure(
                    category="wda_connection_failed",
                    summary=f"Cannot initialize WDA session: {e2}",
                    severity="critical",
                    step="wda_init",
                    exception=e2,
                    force=True,
                )
                self.stats.state = SessionState.STOPPED
                self._broadcast_status(f"Error connecting to iPhone: {e2}")
                return

        start_ts = time.time()
        elapsed = 0
        max_duration_sec = (duration_minutes * 60) if duration_minutes else None
        probs = self.config.get("probabilities", {})
        safety_cfg = self.config.get("safety", {})
        prior_usage = {"videos_watched": 0, "likes_count": 0, "favorites_count": 0, "follows_count": 0}
        if self.db and hasattr(self.db, "get_today_usage"):
            try:
                prior_usage = self.db.get_today_usage(account_id=self.stats.account_id)
            except Exception as e:
                logger.debug(f"Could not fetch prior daily usage: {e}")

        has_warming_cfg = isinstance(self.config.get("warming"), dict)
        warming_cfg = self.config.get("warming") or {}
        warming_mode = warming_cfg.get("mode", "search_first") if has_warming_cfg else "legacy_ocr"
        fyp_ocr_enabled = (
            bool(warming_cfg.get("fyp_ocr_enabled", False))
            if has_warming_cfg
            else bool(self.config.get("vision", {}).get("enabled", True))
        )

        loop_exception: Optional[BaseException] = None
        try:
            # 2. Launch / ensure target app is active with OCR verification
            app_opened = self.ensure_app_open()
            if not app_opened or self._stop_event.is_set():
                if not self._stop_event.is_set():
                    self._broadcast_status(
                        f"Could not confirm {self.profile.display_name} open; stopping before swiping."
                    )
                return

            if not self.driver.prepare_session_feed(self):
                if not self._stop_event.is_set():
                    self._broadcast_status(
                        f"Could not confirm {self.profile.display_name} full-screen video; stopping before swiping."
                    )
                return
            niche_cfg = self.config.get("niche", {})
            used_seed_terms: List[str] = []
            fyp_videos_since_last_search = 0
            fyp_videos_since_guard = 0
            consecutive_off_feed_fast = 0

            fyp_guard_min = int(warming_cfg.get("fyp_guard_every_min_videos", 5))
            fyp_guard_max = int(warming_cfg.get("fyp_guard_every_max_videos", 8))
            next_fyp_guard = random.randint(min(fyp_guard_min, fyp_guard_max), max(fyp_guard_min, fyp_guard_max))

            srch_guard_min = int(warming_cfg.get("search_guard_every_min_videos", 6))
            srch_guard_max = int(warming_cfg.get("search_guard_every_max_videos", 10))

            if warming_mode == "search_first":
                completed_sessions = 0
                if self.db and hasattr(self.db, "get_completed_session_count"):
                    try:
                        completed_sessions = self.db.get_completed_session_count(account_id=self.stats.account_id)
                    except Exception:
                        completed_sessions = 0

                stage = WarmingStrategyResolver.resolve(self.config, completed_sessions)
                self._active_stage = stage
                session_plan = WarmingStrategyResolver.compute_session_plan(stage, duration_minutes, self.config)
                self.stats.warming_stage = stage.stage_id

                seed_search_enabled = bool(niche_cfg.get("seed_search_enabled", True))
                target_search_blocks = session_plan["target_search_blocks"] if (seed_search_enabled and self.trainer.seed_terms) else 0
                target_search_seconds = session_plan["target_search_seconds"]
                search_seconds_spent = 0.0
                searches_completed = 0
                next_search_target = session_plan["warmup_fyp_videos"] if target_search_blocks > 0 else 999999

                logger.info(
                    f"Search-First warming [{stage.label}] ({int(stage.search_time_ratio * 100)}% Search / "
                    f"{100 - int(stage.search_time_ratio * 100)}% FYP, fyp_ocr={fyp_ocr_enabled}). "
                    f"Plan: {target_search_blocks} search block(s), warmup {next_search_target} FYP video(s), "
                    f"follow target {self.stats.session_follow_target} (enabled={session_plan.get('follow_enabled', True)})."
                )
            else:
                stage = None
                self._active_stage = None
                session_plan = None
                seed_search_enabled = bool(niche_cfg.get("seed_search_enabled", False))
                target_search_blocks = 0
                if seed_search_enabled and self.trainer.seed_terms:
                    s_min = int(niche_cfg.get("searches_per_session_min", 0))
                    s_max = int(niche_cfg.get("searches_per_session_max", 2))
                    target_search_blocks = random.randint(min(s_min, s_max), max(s_min, s_max))
                target_search_seconds = 0
                search_seconds_spent = 0.0
                searches_completed = 0
                init_delay_min = int(niche_cfg.get("search_initial_delay_min", 5))
                init_delay_max = int(niche_cfg.get("search_initial_delay_max", 10))
                cooldown_min = int(niche_cfg.get("search_cooldown_min", 8))
                cooldown_max = int(niche_cfg.get("search_cooldown_max", 15))
                next_search_target = (
                    random.randint(min(init_delay_min, init_delay_max), max(init_delay_min, init_delay_max))
                    if target_search_blocks > 0
                    else 999999
                )

            # Main Browsing Loop
            while not self._stop_event.is_set():
                while self._pause_event.is_set():
                    if self._stop_event.is_set():
                        break
                    time.sleep(0.5)

                elapsed = int(time.time() - start_ts)
                self.stats.duration_seconds = elapsed
                if max_duration_sec and elapsed >= max_duration_sec:
                    self._broadcast_status("Session reached target duration.")
                    break

                today_videos = prior_usage.get("videos_watched", 0) + self.stats.videos_watched
                if today_videos >= safety_cfg.get("max_daily_videos", 150):
                    handle_note = f" for @{self.stats.account_handle}" if self.stats.account_handle else ""
                    self._broadcast_status(f"Daily video safety limit reached{handle_note}.")
                    break

                # Check if Search Seeding block should trigger
                time_for_search = False
                if (
                    searches_completed < target_search_blocks
                    and fyp_videos_since_last_search >= next_search_target
                    and self.trainer.seed_terms
                    and not self._stop_event.is_set()
                ):
                    if warming_mode == "search_first" and stage is not None:
                        enough_session_time = (max_duration_sec is None) or ((max_duration_sec - elapsed) >= 35)
                        under_search_budget = (
                            (max_duration_sec is None and stage.search_time_ratio > 0)
                            or (searches_completed == 0 and target_search_seconds > 0)
                            or (search_seconds_spent < target_search_seconds)
                        )
                        time_for_search = enough_session_time and under_search_budget
                    else:
                        time_for_search = True

                if time_for_search:
                    available_terms = [t for t in self.trainer.seed_terms if t not in used_seed_terms]
                    if not available_terms:
                        used_seed_terms.clear()
                        available_terms = list(self.trainer.seed_terms)
                    seed_term = random.choice(available_terms) if available_terms else random.choice(self.trainer.seed_terms)
                    used_seed_terms.append(seed_term)

                    if warming_mode == "search_first" and stage is not None and session_plan is not None:
                        seed_count = random.randint(stage.videos_per_term_min, stage.videos_per_term_max)
                        self._broadcast_status(
                            f"Search block ({searches_completed + 1}/{target_search_blocks}): '{seed_term}'",
                            current_source="SEARCH",
                            active_seed_term=seed_term,
                        )
                        remaining_session_budget = (max_duration_sec - elapsed) if max_duration_sec else None
                        remaining_search_budget = max(45.0, target_search_seconds - search_seconds_spent) if max_duration_sec else None
                        block_budget = (
                            min(remaining_search_budget, max(35.0, remaining_session_budget))
                            if (remaining_search_budget is not None and remaining_session_budget is not None)
                            else None
                        )

                        def _search_video_handler(v_idx: int, total_v: int, active_t: str) -> Dict[str, Any]:
                            self.stats.duration_seconds = int(time.time() - start_ts)
                            return self._watch_and_engage_video(
                                source="search",
                                seed_term=active_t,
                                is_niche=True,
                                is_ad=False,
                                matched_kws=[active_t],
                                dwell_override=(stage.search_dwell_min_sec, stage.search_dwell_max_sec),
                                prior_usage=prior_usage,
                                allow_follow=True,
                                allow_rewatch=(v_idx > 0),
                            )

                        block_start = time.time()
                        search_ok = self.trigger_search_seeding(
                            term=seed_term,
                            videos_to_watch=seed_count,
                            dwell_min_sec=stage.search_dwell_min_sec,
                            dwell_max_sec=stage.search_dwell_max_sec,
                            video_handler=_search_video_handler,
                            periodic_guard=lambda: self._run_periodic_guard(context="search"),
                            guard_every_min=srch_guard_min,
                            guard_every_max=srch_guard_max,
                            max_duration_sec=block_budget,
                        )
                        search_seconds_spent += (time.time() - block_start)
                        searches_completed += 1
                        self.stats.search_blocks_completed += 1
                        fyp_videos_since_last_search = 0
                        next_search_target = random.randint(
                            session_plan["interlude_fyp_min"],
                            session_plan["interlude_fyp_max"],
                        )
                    else:
                        seed_min = int(niche_cfg.get("seed_videos_min", 2))
                        seed_max = int(niche_cfg.get("seed_videos_max", niche_cfg.get("seed_videos_per_term", 4)))
                        seed_count = random.randint(min(seed_min, seed_max), max(seed_min, seed_max))
                        self._broadcast_status(
                            f"Random niche search ({searches_completed + 1}/{target_search_blocks}): '{seed_term}'"
                        )
                        search_ok = self.trigger_search_seeding(term=seed_term, videos_to_watch=seed_count)
                        searches_completed += 1
                        fyp_videos_since_last_search = 0
                        next_search_target = random.randint(min(cooldown_min, cooldown_max), max(cooldown_min, cooldown_max))

                    if self.stats.state == SessionState.CAPTCHA_HALTED or self._stop_event.is_set():
                        break
                    if not search_ok and self.platform != "tiktok":
                        if not self.driver.prepare_session_feed(self):
                            break
                    continue

                # FYP Browsing Step
                if fyp_ocr_enabled:
                    keep_going = self._run_ocr_fyp_video(prior_usage)
                    if not keep_going:
                        break
                    fyp_videos_since_last_search += 1
                else:
                    # Zero-OCR FYP: periodic safety guard every N videos + fast blind biometric swipes
                    if fyp_videos_since_guard >= next_fyp_guard:
                        guard_res = self._run_periodic_guard(context="fyp")
                        if guard_res == "captcha_halted" or self._stop_event.is_set():
                            break
                        fyp_videos_since_guard = 0
                        next_fyp_guard = random.randint(
                            min(fyp_guard_min, fyp_guard_max), max(fyp_guard_min, fyp_guard_max)
                        )

                    outcome = self._watch_and_engage_video(
                        source="fyp",
                        seed_term="",
                        is_niche=False,
                        is_ad=False,
                        matched_kws=[],
                        dwell_override=None,
                        prior_usage=prior_usage,
                        allow_follow=False,
                        allow_rewatch=True,
                    )
                    if outcome.get("daily_limit_reached") or outcome.get("stop") or outcome.get("captcha_halted"):
                        break
                    if self._stop_event.is_set():
                        break

                    fyp_videos_since_guard += 1
                    fyp_videos_since_last_search += 1

                    skip_swipe_after_recovery = False
                    if self._is_visual_check_enabled("verify_every_video") and hasattr(self.detector, "detect_screen_state_fast"):
                        try:
                            pre_swipe_img = self.device_manager.get_screen()
                            fast_res = self.detector.detect_screen_state_fast(pre_swipe_img)
                            is_white_suspect = (
                                pre_swipe_img is not None
                                and hasattr(self.detector, "looks_like_white_ad_page")
                                and self.detector.looks_like_white_ad_page(pre_swipe_img)[0]
                            )
                            if fast_res is not None:
                                is_feed_ok = self.driver.is_feed_state(fast_res.state)
                                if getattr(self.detector, "visual_tracker", None) is not None:
                                    from ..vision.visual_verifier import ActionVerificationResult
                                    self.detector.visual_tracker.record_action_check(
                                        ActionVerificationResult(
                                            action="pre_swipe_page_check",
                                            passed=is_feed_ok,
                                            score=fast_res.confidence,
                                            latency_ms=fast_res.latency_ms,
                                            details={"visual_state": fast_res.state, "mode": getattr(self.detector, "_visual_mode", "shadow")},
                                        )
                                    )
                                if is_feed_ok:
                                    consecutive_off_feed_fast = 0
                                else:
                                    consecutive_off_feed_fast += 1
                                    v_mode = getattr(self.detector, "_visual_mode", "shadow")
                                    if fast_res.state == "ad_page" or is_white_suspect:
                                        ocr_st, _ = self.detector.detect_screen_state(pre_swipe_img)
                                        if ocr_st == "ad_page" or (
                                            not self.driver.is_feed_state(ocr_st)
                                            and ocr_st not in ("unknown", "transition")
                                        ):
                                            logger.warning(
                                                f"Pre-swipe detected opened page '{ocr_st}' (visual={fast_res.state}); "
                                                "closing and returning to feed..."
                                            )
                                            self._broadcast_status("Opened ad page detected — closing and returning to feed...")
                                            self.recover_to_feed()
                                            consecutive_off_feed_fast = 0
                                            skip_swipe_after_recovery = True
                                    elif (
                                        v_mode == "hybrid"
                                        and not fast_res.escalate_to_ocr
                                        and fast_res.confidence >= float((self.config.get("visual_verification") or {}).get("confidence_threshold", 0.75))
                                    ):
                                        logger.warning(f"[VisualHybrid] Pre-swipe detected '{fast_res.state}' (conf={fast_res.confidence:.2f}); recovering to feed...")
                                        self.recover_to_feed()
                                        consecutive_off_feed_fast = 0
                                        skip_swipe_after_recovery = True
                                    else:
                                        logger.info(f"[VisualShadow] Pre-swipe check saw '{fast_res.state}' (conf={fast_res.confidence:.2f}, {fast_res.latency_ms:.1f}ms)")
                                        if consecutive_off_feed_fast >= 2:
                                            logger.info(
                                                f"[VisualShadow] {consecutive_off_feed_fast} consecutive off-feed frames; "
                                                "escalating to periodic safety check..."
                                            )
                                            guard_res = self._run_periodic_guard(context="fyp")
                                            consecutive_off_feed_fast = 0
                                            if guard_res == "recovered":
                                                skip_swipe_after_recovery = True
                            elif is_white_suspect:
                                ocr_st, _ = self.detector.detect_screen_state(pre_swipe_img)
                                if ocr_st == "ad_page" or (
                                    not self.driver.is_feed_state(ocr_st)
                                    and ocr_st not in ("unknown", "transition")
                                ):
                                    logger.warning(f"Pre-swipe white-page heuristic detected '{ocr_st}'; recovering...")
                                    self._broadcast_status("Opened ad page detected — closing and returning to feed...")
                                    self.recover_to_feed()
                                    consecutive_off_feed_fast = 0
                                    skip_swipe_after_recovery = True
                        except Exception as vv_err:
                            logger.debug(f"Pre-swipe visual check error: {vv_err}")

                    if not skip_swipe_after_recovery:
                        self.gesture.swipe_next_video()
                        eff_probs = self._get_effective_probabilities_cfg()
                        post_swipe_min = float(eff_probs.get("post_swipe_pause_min_sec", 0.8))
                        post_swipe_max = float(eff_probs.get("post_swipe_pause_max_sec", 1.8))
                        time.sleep(random.uniform(min(post_swipe_min, post_swipe_max), max(post_swipe_min, post_swipe_max)))
        except Exception as loop_err:
            loop_exception = loop_err
            logger.exception(f"Unhandled exception in session loop: {loop_err}")
            self._report_failure(
                category="session_exception",
                summary=f"Unhandled exception in session loop: {type(loop_err).__name__}: {loop_err}",
                severity="critical",
                step="main_loop",
                exception=loop_err,
                capture_if_missing=True,
                force=True,
            )
            self._broadcast_status(f"Session error: {type(loop_err).__name__}: {loop_err}")
        finally:
            prev_state = self.stats.state
            exit_reason = "Completed"
            if loop_exception is not None:
                exit_reason = f"Error: {type(loop_exception).__name__}: {loop_exception}"
            elif prev_state == SessionState.CAPTCHA_HALTED:
                exit_reason = "Halted by Safety Sentinel (CAPTCHA)"
            elif self._stop_event.is_set():
                exit_reason = "Stopped by user"
            elif max_duration_sec and elapsed >= max_duration_sec:
                exit_reason = "Target duration reached"
            elif (prior_usage.get("videos_watched", 0) + self.stats.videos_watched) >= safety_cfg.get("max_daily_videos", 150):
                handle_note = f" for @{self.stats.account_handle}" if self.stats.account_handle else ""
                exit_reason = f"Daily safety limit reached{handle_note}"

            final_state_str = "CAPTCHA_HALTED" if prev_state == SessionState.CAPTCHA_HALTED else "STOPPED"
            self.stats.state = SessionState.STOPPED
            self._broadcast_status("Session finished. Closing app...")
            self.close_app()
            self._broadcast_status("Session finished.")
            if hasattr(self.detector, "get_visual_verification_stats"):
                try:
                    vv_stats = self.detector.get_visual_verification_stats()
                    if vv_stats.get("total_checks", 0) > 0:
                        logger.info(
                            f"[VisualVerification:{vv_stats.get('mode')}] checks={vv_stats.get('total_checks')}, "
                            f"agreement={vv_stats.get('agreement_rate_percent')}%, "
                            f"fast_path_acc={vv_stats.get('fast_path_accuracy_percent')}%, "
                            f"avg_visual={vv_stats.get('avg_visual_ms')}ms, avg_ocr={vv_stats.get('avg_ocr_ms')}ms"
                        )
                except Exception:
                    pass
            if self.db:
                try:
                    self.db.finalize_session(
                        session_id=self.stats.session_id,
                        duration_seconds=self.stats.duration_seconds,
                        videos_watched=self.stats.videos_watched,
                        likes_count=self.stats.likes_count,
                        favorites_count=self.stats.favorites_count,
                        comments_viewed=self.stats.comments_viewed,
                        follows_count=self.stats.follows_count,
                        ads_skipped=self.stats.ads_skipped,
                        lives_skipped=self.stats.lives_skipped,
                        niche_matched_count=self.stats.niche_matched_count,
                        state=final_state_str,
                        exit_reason=exit_reason,
                        search_videos_watched=self.stats.search_videos_watched,
                        fyp_videos_watched=self.stats.fyp_videos_watched,
                        search_blocks_completed=self.stats.search_blocks_completed,
                        warming_stage=self.stats.warming_stage,
                    )
                except Exception as e:
                    logger.error(f"Error finalizing session in DB: {e}")
            logger.info(f"{self.profile.display_name} session loop terminated.")
