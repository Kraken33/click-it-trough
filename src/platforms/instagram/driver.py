import logging
import random
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..base import PlatformDriver
from .detector import InstagramScreenDetector
from .profile import INSTAGRAM_PROFILE

logger = logging.getLogger(__name__)


class InstagramDriver(PlatformDriver):
    """Instagram Reels & Explore/Search warming driver."""

    profile = INSTAGRAM_PROFILE

    _NON_HANDLE_TOKENS = {
        "instagram",
        "reels",
        "posts",
        "followers",
        "following",
        "edit",
        "profile",
        "share",
        "home",
        "search",
        "professional",
        "dashboard",
        "for",
        "you",
        "friends",
        "favorites",
        "story",
        "your",
        "live",
        "explore",
    }

    def is_feed_state(self, state: str) -> bool:
        # Both Reels tab ('feed') and Explore full-screen player ('search_video') are single-video scrollable feeds.
        return state in ("feed", "search_video")

    def _tap_explore_video_tile(self, client: Any, w: int, h: int, attempt: int = 1) -> None:
        tile_slots = [
            (0.76, 0.86, 0.28, 0.44),  # Block 1 right tall Reel slot
            (0.14, 0.24, 0.58, 0.74),  # Block 2 left tall Reel slot
            (0.45, 0.55, 0.28, 0.42),  # Block 1 center tile
            (0.14, 0.24, 0.28, 0.42),  # Block 1 top-left tile
        ]
        cx_min, cx_max, cy_min, cy_max = tile_slots[(max(1, attempt) - 1) % len(tile_slots)]
        tx = w * random.uniform(cx_min, cx_max)
        ty = h * random.uniform(cy_min, cy_max)
        client.tap(tx, ty)

    def prepare_session_feed(self, runner: Any) -> bool:
        """
        Ensures Instagram transitions from the default Home/'For you' feed to the
        Search/Explore tab (4th bottom icon), opens a video in full screen, and
        verifies full-screen playback ('search_video') before any swiping begins.
        """
        if runner._stop_event.is_set():
            return False

        w, h = runner.gesture.screen_width, runner.gesture.screen_height

        def _get_screen() -> Optional[Any]:
            scr = None
            if hasattr(runner, "_fresh_screen_img"):
                scr = runner._fresh_screen_img()
            if scr is None and getattr(runner, "device_manager", None) is not None:
                scr = runner.device_manager.get_screen()
            return scr

        def _find_btn(
            scr: Any,
            pattern: str,
            region: Optional[Tuple[float, float, float, float]] = None,
        ) -> Optional[Tuple[float, float]]:
            fn = getattr(runner.detector, "find_button_coordinate", None)
            if not callable(fn) or scr is None:
                return None
            try:
                res = fn(scr, pattern, region=region) if region is not None else fn(scr, pattern)
            except Exception:
                return None
            if (
                isinstance(res, tuple)
                and len(res) >= 2
                and isinstance(res[0], (int, float))
                and isinstance(res[1], (int, float))
            ):
                return float(res[0]), float(res[1])
            return None

        def _is_captcha(scr: Any, markers: List[str]) -> bool:
            marker_text = " ".join(str(m) for m in (markers or [])).lower()
            if "captcha" in marker_text:
                return True
            fn = getattr(runner.detector, "check_for_captcha", None)
            if callable(fn) and scr is not None:
                try:
                    res = fn(scr)
                    if isinstance(res, bool):
                        return res
                except Exception:
                    pass
            return False

        def _halt_for_captcha(scr: Any, markers: List[str], step: str) -> None:
            runner._report_failure(
                category="captcha_detected",
                summary="CAPTCHA / verification challenge detected while opening Instagram Explore video.",
                severity="critical",
                component="instagram_driver",
                step=step,
                screen_image=scr,
                detected_state="captcha",
                detected_markers=markers,
                force=True,
            )
            if getattr(runner, "safety", None) is not None:
                runner.safety.trigger_alert("CAPTCHA / verification challenge detected.", screen_image=scr)
            try:
                runner.stats.state = type(runner.stats.state)("CAPTCHA_HALTED")
            except Exception:
                pass
            runner._broadcast_status("CAPTCHA detected! Session halted for safety.")
            runner._stop_event.set()

        def _dismiss_popup(scr: Any, markers: List[str]) -> None:
            btn = _find_btn(
                scr,
                r"not now|don['’]?t allow|dont allow|cancel|dismiss|later|не зараз|отмена|позже",
            )
            if btn:
                runner.wda.tap(btn[0] * w, btn[1] * h)
            else:
                popup_type = markers[0] if markers else "generic_modal"
                dx, dy = runner.detector.get_dismiss_coordinate(popup_type, int(w), int(h))
                runner.wda.tap(dx, dy)
            time.sleep(0.7)

        def _is_search_video_confirmed(scr: Any, st: str) -> bool:
            return st == "search_video"

        def _record_visual_action(action_name: str, scr: Any, **kw) -> None:
            if getattr(runner.detector, "_visual_mode", "ocr_only") == "ocr_only":
                return
            av = getattr(runner.detector, "action_verifier", None)
            vv = getattr(runner.detector, "visual_verifier", None)
            vt = getattr(runner.detector, "visual_tracker", None)
            if av is None or vv is None or vt is None or scr is None:
                return
            try:
                if action_name == "tab_switch":
                    res = av.verify_tab_switch(scr, target_tab_idx=int(kw.get("tab_idx", 3)), verifier=vv)
                elif action_name == "fullscreen_video":
                    res = av.verify_fullscreen_video(scr, verifier=vv)
                else:
                    return
                vt.record_action_check(res)
            except Exception:
                pass

        screen = _get_screen()
        if screen is None:
            time.sleep(0.6)
            screen = _get_screen()
        if screen is None:
            runner._report_failure(
                category="instagram_feed_entry_failed",
                summary="Device screen not accessible before Instagram Reels tab entry.",
                severity="error",
                component="instagram_driver",
                step="prepare_session_feed_screen",
            )
            return False

        last_screen = screen
        state, markers = runner.detector.detect_screen_state(screen)
        if state == "feed":
            _record_visual_action("fullscreen_video", screen)
            runner._broadcast_status("Instagram Reels full-screen feed confirmed ✅")
            return True

        # Navigate directly to Instagram's 2nd bottom tab (Reels) and verify full-screen feed
        for attempt in range(1, 5):
            if runner._stop_event.is_set():
                return False

            if attempt > 1 or state == "transition":
                if state == "transition":
                    time.sleep(0.5)
                refreshed = _get_screen()
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state == "homescreen":
                runner.ensure_app_open()
                refreshed = _get_screen()
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state == "popup":
                if _is_captcha(screen, markers):
                    _halt_for_captcha(screen, markers, "prepare_session_feed_reels")
                    return False
                _dismiss_popup(screen, markers)
                refreshed = _get_screen()
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state in ("more_sheet", "comments", "comment_input", "keyboard", "share", "likes_list"):
                runner.wda.dismiss_keyboard()
                runner.wda.tap(w * 0.50, h * 0.20)
                time.sleep(0.7)
                refreshed = _get_screen()
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state == "search":
                cancel_coord = _find_btn(
                    screen, r"cancel|abbrechen|отмена|відміна", region=(0.60, 0.02, 1.0, 0.14)
                )
                if cancel_coord or (markers and "search_results" in markers):
                    runner.wda.dismiss_keyboard()
                    if cancel_coord:
                        runner.wda.tap(cancel_coord[0] * w, cancel_coord[1] * h)
                    else:
                        runner.gesture.tap_profile_back()
                    time.sleep(0.7)
                    refreshed = _get_screen()
                    if refreshed is not None:
                        screen = refreshed
                        last_screen = refreshed
                        state, markers = runner.detector.detect_screen_state(screen)

            if state == "feed":
                _record_visual_action("fullscreen_video", screen)
                runner._broadcast_status("Instagram Reels full-screen feed confirmed ✅")
                return True

            if state == "search_video":
                runner._broadcast_status("Backing out of Explore video to reach Reels tab...")
                runner.gesture.tap_profile_back()
            elif state == "story":
                runner._broadcast_status("Closing Instagram Story overlay (top-right 'X')...")
                runner.wda.tap(w * 0.94, h * 0.088)
            elif state == "profile" and not (markers and "profile_tab" in markers) and attempt % 2 == 1:
                runner.gesture.tap_profile_back()
            else:
                runner._broadcast_status("Opening Instagram Reels tab (2nd bottom icon)...")
                runner.gesture.tap_reels_tab()

            t_end = time.time() + 2.4
            while time.time() < t_end:
                if runner._stop_event.is_set():
                    return False
                time.sleep(0.4)
                post_screen = _get_screen()
                if post_screen is None:
                    continue
                last_screen = post_screen
                post_st, post_markers = runner.detector.detect_screen_state(post_screen)
                if post_st == "feed":
                    _record_visual_action("tab_switch", post_screen, tab_idx=1)
                    _record_visual_action("fullscreen_video", post_screen)
                    runner._broadcast_status("Instagram Reels full-screen feed confirmed ✅")
                    return True
                if post_st == "popup" and _is_captcha(post_screen, post_markers):
                    _halt_for_captcha(post_screen, post_markers, "prepare_session_feed_reels")
                    return False
                if post_st != "transition":
                    screen, state, markers = post_screen, post_st, post_markers
                    if post_st not in ("search_video", "profile", "popup"):
                        break

        # Fallback via recover_to_feed and strict abort guard
        if not runner._stop_event.is_set():
            recovered, _ = runner.recover_to_feed(max_attempts=5)
            if recovered:
                final_screen = _get_screen()
                if final_screen is None:
                    return True
                last_screen = final_screen
                final_st, _ = runner.detector.detect_screen_state(final_screen)
                if self.is_feed_state(final_st):
                    return True

        if not runner._stop_event.is_set():
            runner._report_failure(
                category="instagram_feed_entry_failed",
                summary="Could not confirm Instagram Reels (2nd bottom tab) full-screen feed before swiping.",
                severity="error",
                component="instagram_driver",
                step="prepare_session_feed",
                screen_image=last_screen,
            )
            runner._broadcast_status("Could not confirm Instagram full-screen Reels; aborting before swiping.")
        return False

    def create_detector(self, ocr: Any) -> Any:
        return InstagramScreenDetector(ocr)

    def is_app_open(
        self, detector: Any, screen_image: Any, text: Optional[str] = None
    ) -> Tuple[bool, List[str]]:
        if hasattr(detector, "is_instagram_open"):
            return detector.is_instagram_open(screen_image, text=text)
        if hasattr(detector, "is_app_open"):
            return detector.is_app_open(screen_image, text=text)
        return detector.is_tiktok_open(screen_image, text=text)

    def _dismiss_more_sheet(self, runner: Any) -> None:
        w, h = runner.gesture.screen_width, runner.gesture.screen_height
        # Tap the dimmed upper backdrop above the bottom sheet (y < 0.50);
        # avoid swipe_down_dismiss_sheet() which starts at y=0.35 and can scroll Reels behind it.
        runner.wda.tap(w * 0.50, h * 0.25)
        time.sleep(0.6)

    def perform_save(self, runner: Any) -> bool:
        """
        Instagram Reels Save lives inside the '...' / '=' More options bottom sheet.
        Opens More sheet, skips if already Saved, taps Save via OCR (or fallback slot),
        and ensures the sheet is dismissed cleanly.
        """
        w, h = runner.gesture.screen_width, runner.gesture.screen_height
        runner.gesture.tap_more_icon()
        time.sleep(1.0)

        sheet_screen = runner._fresh_screen_img()
        if not sheet_screen:
            return False

        if hasattr(runner.detector, "is_more_sheet_open") and not runner.detector.is_more_sheet_open(sheet_screen)[0]:
            time.sleep(0.6)
            sheet_screen = runner._fresh_screen_img()
            if not sheet_screen:
                return False

        # Skip if already saved
        already_saved = runner.detector.find_button_coordinate(
            sheet_screen,
            r"\bsaved\b|\bgespeichert\b|\bсохранено\b|\bзбережено\b|\bguardado\b|\benregistré\b",
            region=(0.0, 0.35, 1.0, 0.92),
        )
        if already_saved:
            logger.info("Instagram Reel is already Saved; dismissing '...' sheet.")
            self._dismiss_more_sheet(runner)
            return False

        save_coord = runner.detector.find_button_coordinate(
            sheet_screen,
            r"\bsave\b|\bspeichern\b|\bсохранить\b|\bзберегти\b|\bguardar\b|\benregistrer\b",
            region=(0.0, 0.35, 1.0, 0.92),
        )
        tapped = False
        if save_coord:
            runner.wda.tap(save_coord[0] * w, save_coord[1] * h)
            tapped = True
        elif hasattr(runner.detector, "is_more_sheet_open") and runner.detector.is_more_sheet_open(sheet_screen)[0]:
            runner.wda.tap(w * 0.22, h * 0.607)
            tapped = True
        else:
            logger.info("Instagram '...' sheet did not expose Save option; dismissing.")
            self._dismiss_more_sheet(runner)
            return False

        time.sleep(0.8)
        post_screen = runner._fresh_screen_img()
        if post_screen and hasattr(runner.detector, "is_more_sheet_open"):
            if runner.detector.is_more_sheet_open(post_screen)[0]:
                self._dismiss_more_sheet(runner)

        return tapped

    def navigate_to_author_profile(self, runner: Any) -> Tuple[bool, Optional[Any]]:
        """
        Instagram Reels does NOT open author profiles on horizontal swipe left.
        Instead, locates and taps the bottom-left creator username/handle.
        """
        init_screen = runner.device_manager.get_screen()
        if not init_screen:
            return False, None

        st, _ = runner.detector.detect_screen_state(init_screen)
        if st == "profile":
            return True, init_screen

        runner._broadcast_status("Tapping creator handle to open Instagram profile...")
        handle_coords = runner.detector.find_author_handle_coords(init_screen)
        if handle_coords:
            scale_x, scale_y = runner._get_screen_scale(init_screen)
            runner.gesture.tap_author_handle(x=handle_coords[0] / scale_x, y=handle_coords[1] / scale_y)
        else:
            runner.gesture.tap_author_handle()

        time.sleep(random.uniform(1.2, 1.5))
        screen1 = runner._fresh_screen_img()
        if screen1:
            st1, _ = runner.detector.detect_screen_state(screen1)
            if st1 == "profile":
                return True, screen1

        # Fallback tap on default bottom-left author handle band
        runner.gesture.tap_author_handle()
        time.sleep(1.2)
        screen2 = runner._fresh_screen_img()
        if screen2:
            st2, _ = runner.detector.detect_screen_state(screen2)
            if st2 == "profile":
                return True, screen2

        return False, screen2

    def recover_step_action(
        self, runner: Any, state: str, markers: List[str], screen: Any, step: int
    ) -> Optional[str]:
        w, h = runner.gesture.screen_width, runner.gesture.screen_height

        if state == "more_sheet":
            if step >= 2:
                runner.wda.swipe(w * 0.50, h * 0.56, w * 0.50, h * 0.92, duration=0.25)
                return "Instagram More sheet: Dragging sheet handle down to dismiss"
            runner.wda.tap(w * 0.50, h * 0.25)
            return "Instagram More sheet: Tapping upper backdrop to dismiss"

        if state in ("feed_wrong_tab", "other_tab"):
            runner.gesture.tap_reels_tab()
            return f"Instagram '{state}': Tapping Reels 2nd bottom tab"

        if state == "profile":
            runner.wda.dismiss_keyboard()
            if markers and "profile_tab" in markers:
                runner.gesture.tap_reels_tab()
                return "Own Instagram profile tab: Tapping Reels 2nd bottom tab"
            runner.gesture.tap_profile_back()
            return "Creator profile: Tapping top-left back chevron"

        if state == "search":
            runner.wda.dismiss_keyboard()
            cancel_coord = runner.detector.find_button_coordinate(
                screen, r"cancel|abbrechen|отмена|відміна", region=(0.60, 0.02, 1.0, 0.14)
            )
            if cancel_coord:
                runner.wda.tap(cancel_coord[0] * w, cancel_coord[1] * h)
                return "Instagram Search: Tapping Cancel"
            if markers and "search_results" in markers:
                runner.gesture.tap_profile_back()
                return "Instagram Search results: Tapping top-left back chevron"
            runner.gesture.tap_reels_tab()
            return "Instagram Explore grid: Tapping Reels 2nd bottom tab"

        if state == "search_video":
            return None

        if state == "ad_page":
            close_coord = runner.detector.find_button_coordinate(
                screen,
                r"^(done|fertig|готово|close|schließen|закрыть|cancel|abbrechen|x|×|✕)$",
                region=(0.0, 0.03, 1.0, 0.14),
            )
            if step == 1:
                if close_coord:
                    runner.wda.tap(close_coord[0] * w, close_coord[1] * h)
                    return (
                        f"Opened ad page: Tapping OCR close button at "
                        f"({close_coord[0]*w:.1f}, {close_coord[1]*h:.1f})"
                    )
                runner.wda.tap(w * 0.075, h * 0.078)
                return "Opened ad page: Tapping top-left browser close/done button"
            if step == 2:
                drag_ok = runner.wda.press_and_drag_with_velocity(
                    w * 0.50,
                    h * 0.09,
                    w * 0.50,
                    h * 0.85,
                    velocity=2400.0,
                    press_duration=0.02,
                    hold_duration=0.0,
                )
                if not drag_ok:
                    runner.wda.swipe(direction="down", x=w * 0.50, y=h * 0.09, velocity=2400.0)
                time.sleep(0.25)
                runner.wda.tap(w * 0.075, h * 0.078)
                return "Opened ad page: Dragging in-app browser sheet down & tapping close"

            fg = runner.wda.is_app_foreground(runner.profile.bundle_id)
            if fg is False:
                runner.wda.launch_app(runner.profile.bundle_id)
                return "External Safari/App Store ad page: Relaunching Instagram"
            runner.gesture.swipe_back_edge()
            time.sleep(0.2)
            runner.wda.tap(w * 0.92, h * 0.078)
            return "Opened ad page: Edge-swiping back & tapping top-right close"

        if state == "homescreen":
            runner.ensure_app_open()
            runner.gesture.tap_reels_tab()
            return "Device on homescreen: Relaunching Instagram & opening Reels tab"

        return None

    def post_restart_to_feed(self, runner: Any) -> None:
        time.sleep(1.5)
        self.prepare_session_feed(runner)

    def perform_search_seeding(self, trainer: Any, **kwargs) -> bool:
        """
        Closed-loop OCR-verified Instagram Explore/Search seeding:
        0. Ensure Instagram is foreground & on Reels feed.
        1. Tap bottom-bar Search/Explore tab -> verify Explore/Search open.
        2. Tap top Search input bar & type query -> verify query tokens via OCR.
        3. Submit search & select the 'Reels' results tab -> verify search results.
        4. Tap top Reel tile -> verify full-screen Reel active & playing.
        5. Watch seed Reels with shared video_handler or fallback dwell/likes.
        6. Step-by-step verified back navigation to main Instagram Reels feed.
        """
        from ...engine.niche_trainer import _fresh_screen, _matches_query_in_text

        client = kwargs["client"]
        gesture = kwargs["gesture"]
        term = kwargs["term"]
        videos_to_watch = kwargs.get("videos_to_watch", 3)
        dwell_min_sec = kwargs.get("dwell_min_sec", 7.0)
        dwell_max_sec = kwargs.get("dwell_max_sec", 15.0)
        on_progress: Optional[Callable[[str], None]] = kwargs.get("on_progress")
        stop_checker: Optional[Callable[[], bool]] = kwargs.get("stop_checker")
        device_manager = kwargs.get("device_manager")
        detector = kwargs.get("detector")
        recover_to_feed_fn: Optional[Callable[[], Tuple[bool, str]]] = kwargs.get("recover_to_feed_fn")
        video_handler: Optional[Callable[[int, int, str], Dict[str, Any]]] = kwargs.get("video_handler")
        periodic_guard: Optional[Callable[[], str]] = kwargs.get("periodic_guard")
        guard_every_min: int = kwargs.get("guard_every_min", 6)
        guard_every_max: int = kwargs.get("guard_every_max", 10)
        max_duration_sec: Optional[float] = kwargs.get("max_duration_sec")
        post_swipe_pause_range: Tuple[float, float] = kwargs.get("post_swipe_pause_range", (0.7, 1.5))
        failure_reporter: Optional[Callable[..., Any]] = kwargs.get("failure_reporter")

        w, h = gesture.screen_width, gesture.screen_height
        last_captured_screen = None

        def _report(
            step: str,
            summary: str,
            screen_image: Any = None,
            severity: str = "error",
            exception: Optional[BaseException] = None,
            extra_ctx: Optional[Dict[str, Any]] = None,
            capture_if_missing: bool = False,
        ) -> None:
            if not failure_reporter:
                return
            try:
                ctx = {"term": term, "platform": "instagram"}
                if extra_ctx:
                    ctx.update(extra_ctx)
                failure_reporter(
                    category="search_seeding_failed",
                    summary=summary,
                    severity=severity,
                    component="instagram_driver",
                    step=step,
                    screen_image=screen_image if screen_image is not None else last_captured_screen,
                    exception=exception,
                    context=ctx,
                    capture_if_missing=capture_if_missing,
                )
            except Exception as rep_err:
                logger.debug(f"Instagram search seeding failure report error: {rep_err}")

        def notify(msg: str):
            logger.info(msg)
            if on_progress:
                try:
                    on_progress(msg)
                except Exception:
                    pass

        def should_stop() -> bool:
            return bool(stop_checker and stop_checker())

        def _inspect_results_layout(scr: Any) -> Dict[str, Any]:
            default_layout: Dict[str, Any] = {
                "has_accounts_section": False,
                "accounts_header_y": None,
                "posts_header_y": None,
                "account_row_count": 0,
                "body_obs_count": 1,
                "ready_to_tap": True,
                "needs_scroll": False,
                "tap_y_range": (0.28, 0.36),
                "reason": "direct_media_grid",
            }
            if scr is None or detector is None:
                return default_layout
            analyzer = getattr(detector, "analyze_search_results_layout", None)
            if callable(analyzer):
                try:
                    res = analyzer(scr)
                    if isinstance(res, dict):
                        return res
                except Exception:
                    pass
            return default_layout

        def _safe_bool_check(fn_name: str, scr: Any) -> bool:
            if scr is None or detector is None:
                return False
            fn = getattr(detector, fn_name, None)
            if not callable(fn):
                return False
            try:
                res = fn(scr)
                if isinstance(res, tuple) and len(res) >= 1:
                    return bool(res[0])
            except Exception:
                pass
            return False

        def _scroll_results_down() -> None:
            sx = w * random.uniform(0.46, 0.54)
            ex = w * random.uniform(0.46, 0.54)
            if callable(getattr(client, "drag_from_to", None)):
                client.drag_from_to(sx, h * 0.74, ex, h * 0.30, duration_sec=0.35)
            else:
                client.swipe(direction="up", x=sx, y=h * 0.60, velocity=1400.0)
            time.sleep(0.95)

        try:
            if should_stop():
                notify("Instagram search seeding cancelled.")
                return False

            # Step 0: App readiness
            initial_st = None
            initial_screen = None
            if device_manager and detector:
                screen = device_manager.get_screen() or _fresh_screen(device_manager)
                if not screen:
                    notify("Device screen not accessible. Aborting Instagram search seeding.")
                    _report("step_0_screen_check", "Device screen not accessible before Instagram search seeding.")
                    return False

                last_captured_screen = screen
                is_home, _ = detector.is_homescreen_open(screen)
                is_open, _ = self.is_app_open(detector, screen)
                if is_home or not is_open:
                    notify("Instagram not in foreground. Relaunching Instagram...")
                    if recover_to_feed_fn:
                        recovered, r_st = recover_to_feed_fn()
                        if not recovered:
                            notify(f"Could not reach Instagram scrollable feed from '{r_st}'. Aborting.")
                            _report("step_0_relaunch_recover", f"Could not reach Instagram feed from '{r_st}'.", screen_image=screen)
                            return False
                        screen = _fresh_screen(device_manager)
                        if screen is not None:
                            last_captured_screen = screen
                    else:
                        _report("step_0_app_inactive", "Instagram not in foreground and no recovery function provided.", screen_image=screen)
                        return False

                if screen:
                    st, _ = detector.detect_screen_state(screen)
                    initial_st = st
                    initial_screen = screen
                    if st not in ("feed", "search_video", "search"):
                        if recover_to_feed_fn:
                            recovered, _ = recover_to_feed_fn()
                            if not recovered:
                                _report("step_0_feed_guard", f"Could not recover Instagram from '{st}' before search seeding.", screen_image=screen)
                                return False
                            initial_screen = _fresh_screen(device_manager)
                            if initial_screen is not None:
                                last_captured_screen = initial_screen
                            initial_st = "search_video"

            # Step 1: Open Explore / Search (back out from Explore video or tap Explore bottom tab)
            notify(f"Opening Instagram Explore Search for '{term}'...")
            search_opened = False
            search_page_screen = None

            if (
                device_manager
                and detector
                and initial_st == "search"
                and initial_screen is not None
                and not _safe_bool_check("is_search_results_open", initial_screen)
            ):
                notify("Already on Instagram Explore/Search grid ✅")
                search_opened = True
                search_page_screen = initial_screen

            last_st = initial_st
            for attempt in range(1, 4):
                if search_opened:
                    break
                if should_stop():
                    return False
                if attempt >= 2 and last_st == "ad_page":
                    notify("Instagram in-app browser/ad page detected during Explore entry; closing...")
                    close_coord = (
                        detector.find_button_coordinate(
                            last_captured_screen,
                            r"^(done|fertig|готово|close|schließen|закрыть|cancel|abbrechen|x|×|✕)$",
                            region=(0.0, 0.03, 1.0, 0.14),
                        )
                        if (detector is not None and last_captured_screen is not None)
                        else None
                    )
                    if attempt == 2:
                        if close_coord:
                            client.tap(close_coord[0] * w, close_coord[1] * h)
                        else:
                            client.tap(w * 0.075, h * 0.078)
                    else:
                        drag_ok = (
                            client.press_and_drag_with_velocity(
                                w * 0.50,
                                h * 0.09,
                                w * 0.50,
                                h * 0.85,
                                velocity=2400.0,
                                press_duration=0.02,
                                hold_duration=0.0,
                            )
                            if hasattr(client, "press_and_drag_with_velocity")
                            else False
                        )
                        if not drag_ok:
                            client.tap(w * 0.075, h * 0.078)
                    time.sleep(0.8)
                    if device_manager and detector:
                        post_close = _fresh_screen(device_manager)
                        if post_close is not None:
                            last_captured_screen = post_close
                            last_st, _ = detector.detect_screen_state(post_close)
                            if last_st == "search":
                                search_opened = True
                                search_page_screen = post_close
                                break
                            if last_st != "ad_page":
                                if callable(getattr(gesture, "tap_explore_tab", None)):
                                    gesture.tap_explore_tab()
                                else:
                                    ex, ey = self.profile.coords.explore_tab
                                    client.tap(w * ex, h * ey)
                elif attempt >= 2 and last_st in ("comments", "comment_input", "keyboard", "more_sheet", "share", "likes_list"):
                    notify(f"Instagram overlay ('{last_st}') detected during Explore entry; dismissing...")
                    if hasattr(client, "dismiss_keyboard"):
                        client.dismiss_keyboard()
                    if attempt >= 3 and callable(getattr(gesture, "swipe_down_dismiss_sheet", None)):
                        gesture.swipe_down_dismiss_sheet()
                    else:
                        client.tap(w * 0.50, h * 0.16)
                    time.sleep(0.75)
                    if device_manager and detector:
                        post_dismiss = _fresh_screen(device_manager)
                        if post_dismiss is not None:
                            last_captured_screen = post_dismiss
                            last_st, _ = detector.detect_screen_state(post_dismiss)
                            if last_st == "search":
                                search_opened = True
                                search_page_screen = post_dismiss
                                break
                            if last_st == "search_video" or (
                                last_st == "feed"
                                and callable(getattr(detector, "_has_reels_bottom_nav", None))
                                and not detector._has_reels_bottom_nav(post_dismiss)
                            ):
                                if attempt >= 3 and callable(getattr(gesture, "swipe_back_edge", None)):
                                    gesture.swipe_back_edge()
                                else:
                                    gesture.tap_profile_back()
                            elif last_st not in ("comments", "comment_input", "keyboard", "more_sheet", "share", "likes_list"):
                                if callable(getattr(gesture, "tap_explore_tab", None)):
                                    gesture.tap_explore_tab()
                                else:
                                    ex, ey = self.profile.coords.explore_tab
                                    client.tap(w * ex, h * ey)
                elif attempt == 1 and initial_st == "search_video":
                    gesture.tap_profile_back()
                elif attempt >= 2 and last_st == "search_video":
                    if callable(getattr(gesture, "swipe_back_edge", None)):
                        gesture.swipe_back_edge()
                    else:
                        gesture.tap_profile_back()
                elif callable(getattr(gesture, "tap_explore_tab", None)):
                    gesture.tap_explore_tab()
                else:
                    ex, ey = self.profile.coords.explore_tab
                    client.tap(w * ex, h * ey)

                if device_manager and detector:
                    t_end = time.time() + 2.8
                    while time.time() < t_end:
                        if should_stop():
                            return False
                        time.sleep(0.35)
                        post_screen = _fresh_screen(device_manager)
                        if not post_screen:
                            continue
                        last_captured_screen = post_screen
                        is_srch, markers = detector.is_search_page_open(post_screen)
                        st, _ = detector.detect_screen_state(post_screen)
                        last_st = st
                        if is_srch or st == "search":
                            notify(f"Instagram Explore/Search verified open [{', '.join(markers[:2]) or 'search'}] ✅")
                            search_opened = True
                            search_page_screen = post_screen
                            break
                    if search_opened:
                        break
                    notify(f"Explore/Search not confirmed on attempt {attempt}. Retrying...")
                else:
                    time.sleep(1.2)
                    search_opened = True
                    break

            if not search_opened:
                notify("Failed to open Instagram Explore/Search. Recovering to Reels...")
                _report("step_1_open_search", f"Failed to open Instagram Explore/Search for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 2: Focus Search bar and type query
            query_verified = False
            confirmed_search_screen = None

            for attempt in range(1, 4):
                if should_stop():
                    return False
                notify(f"Typing Instagram query: '{term}' (attempt {attempt}/3)...")
                if device_manager and detector:
                    screen = search_page_screen if (attempt == 1 and search_page_screen is not None) else _fresh_screen(device_manager)
                    input_coord = (
                        detector.find_button_coordinate(
                            screen, r"search|ask meta ai|поиск|пошук|suchen", region=(0.08, 0.04, 0.90, 0.14)
                        )
                        if screen
                        else None
                    )
                    if input_coord:
                        client.tap(input_coord[0] * w, input_coord[1] * h)
                    else:
                        client.tap(w * 0.45, h * 0.082)
                    time.sleep(0.35)

                    client.send_keys(term)
                    time.sleep(0.6)

                    post_screen = _fresh_screen(device_manager)
                    if post_screen:
                        last_captured_screen = post_screen
                        header_text = detector.ocr.extract_header_text(post_screen) if hasattr(detector.ocr, "extract_header_text") else ""
                        full_text = detector.ocr.extract_text(post_screen)
                        if _matches_query_in_text(term, f"{header_text} {full_text}"):
                            notify(f"Query '{term}' confirmed in Instagram search bar via OCR ✅")
                            query_verified = True
                            confirmed_search_screen = post_screen
                            break
                        client.send_keys("\b" * (len(term) + 3))
                        time.sleep(0.3)
                else:
                    client.send_keys(term)
                    time.sleep(0.7)
                    query_verified = True
                    break

            if not query_verified:
                notify(f"Instagram query entry for '{term}' failed. Recovering to Reels...")
                _report("step_2_query_entry", f"Instagram query '{term}' not confirmed in search bar.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 3: Submit search and switch to Reels tab
            results_verified = False
            results_screen = None
            for attempt in range(1, 4):
                if should_stop():
                    return False
                notify(f"Submitting Instagram search for '{term}' (attempt {attempt}/3)...")
                if attempt == 1:
                    client.send_keys("\n")
                else:
                    # Fallback: tap iOS keyboard blue 'Search' key at bottom-right
                    client.tap(w * 0.88, h * 0.91)

                if device_manager and detector:
                    t_end = time.time() + 3.5
                    while time.time() < t_end:
                        if should_stop():
                            return False
                        time.sleep(0.4)
                        post_screen = _fresh_screen(device_manager)
                        if not post_screen:
                            continue
                        last_captured_screen = post_screen
                        is_res, markers = detector.is_search_results_open(post_screen)
                        if is_res:
                            notify(f"Instagram Search results verified [{', '.join(markers[:2])}] ✅")
                            results_verified = True
                            results_screen = post_screen
                            break
                    if results_verified:
                        break
                else:
                    time.sleep(1.8)
                    results_verified = True
                    break

            if not results_verified:
                notify(f"Instagram search results failed to load for '{term}'. Recovering...")
                _report("step_3_search_results", f"Instagram search results failed to load for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Switch to 'Reels' tab inside search results if shown; otherwise wait briefly for 'For you' tiles to settle
            if device_manager and detector and results_screen is not None:
                reels_tab_coord = detector.find_button_coordinate(
                    results_screen, r"\breels\b|\bрилс\b", region=(0.05, 0.10, 0.98, 0.24)
                )
                if reels_tab_coord:
                    notify("Selecting 'Reels' tab in Instagram search results...")
                    client.tap(reels_tab_coord[0] * w, reels_tab_coord[1] * h)
                time.sleep(1.1)

            # Step 3.5: Wait for search results body to finish loading (spinner -> content), then scroll past any 'Accounts' section
            tap_y_range: Tuple[float, float] = (0.28, 0.36)
            if device_manager and detector:
                cur_res_screen = _fresh_screen(device_manager) or results_screen
                load_deadline = time.time() + 3.5
                while time.time() < load_deadline:
                    if should_stop():
                        return False
                    probe_layout = _inspect_results_layout(cur_res_screen)
                    if probe_layout.get("body_obs_count", 1) > 0:
                        if (
                            probe_layout.get("has_accounts_section")
                            and probe_layout.get("posts_header_y") is None
                            and probe_layout.get("account_row_count", 0) <= 3
                        ):
                            # Accounts header can render before Posts below a loading spinner finishes
                            time.sleep(1.2)
                            fresh_after_spin = _fresh_screen(device_manager)
                            if fresh_after_spin is not None:
                                cur_res_screen = fresh_after_spin
                        break
                    time.sleep(0.4)
                    fresh_res = _fresh_screen(device_manager)
                    if fresh_res is not None:
                        cur_res_screen = fresh_res

                max_scrolls = 6
                for scroll_idx in range(max_scrolls):
                    if should_stop():
                        return False
                    layout = _inspect_results_layout(cur_res_screen)
                    if layout.get("ready_to_tap"):
                        tap_y_range = layout.get("tap_y_range", (0.28, 0.36))
                        if layout.get("posts_header_y") is not None:
                            notify(
                                f"Posts section visible (y={layout['posts_header_y']:.2f}); targeting media grid y={tap_y_range[0]:.2f}-{tap_y_range[1]:.2f} ✅"
                            )
                        break

                    if not layout.get("needs_scroll"):
                        break

                    notify(
                        f"Accounts section detected above Posts ({layout.get('reason')}); scrolling down to Posts ({scroll_idx + 1}/{max_scrolls})..."
                    )
                    _scroll_results_down()
                    next_res_screen = _fresh_screen(device_manager)
                    if next_res_screen is not None and cur_res_screen is not None:
                        diff_fn = getattr(detector, "compute_visual_difference", None)
                        if callable(diff_fn):
                            try:
                                diff_res = diff_fn(cur_res_screen, next_res_screen, min_diff=0.02)
                                if isinstance(diff_res, tuple) and len(diff_res) >= 2 and not diff_res[1]:
                                    cur_res_screen = next_res_screen
                                    notify("Reached end of search results scroll.")
                                    break
                            except Exception:
                                pass
                    if next_res_screen is not None:
                        cur_res_screen = next_res_screen

                final_layout = _inspect_results_layout(cur_res_screen)
                if final_layout.get("ready_to_tap"):
                    tap_y_range = final_layout.get("tap_y_range", (0.28, 0.36))
                else:
                    notify(f"No Posts/Reels section found below Accounts for '{term}'. Recovering to Reels...")
                    _report(
                        "step_3_5_posts_layout",
                        f"No Posts/Reels section found below Accounts for '{term}'.",
                        screen_image=cur_res_screen,
                        extra_ctx={"layout": final_layout},
                    )
                    if recover_to_feed_fn:
                        recover_to_feed_fn()
                    return False

            # Step 4: Open top Post/Reel result from the media grid (guarding against accidental profile taps)
            video_opened = False
            col_x_ranges = [(0.20, 0.30), (0.70, 0.80), (0.20, 0.30)]
            for attempt in range(1, 4):
                if should_stop():
                    return False
                notify(f"Opening Post/Reel for '{term}' (attempt {attempt}/3)...")
                cx_min, cx_max = col_x_ranges[(attempt - 1) % len(col_x_ranges)]
                tile_x = w * random.uniform(cx_min, cx_max)
                tile_y = h * random.uniform(tap_y_range[0], tap_y_range[1])
                client.tap(tile_x, tile_y)

                if device_manager and detector:
                    time.sleep(1.2)
                    post_screen = _fresh_screen(device_manager)
                    if post_screen:
                        last_captured_screen = post_screen
                        is_vid, v_markers = detector.is_search_video_open(post_screen)
                        if is_vid:
                            notify(f"Search Reel/Post confirmed open & playing ({v_markers}) ✅")
                            video_opened = True
                            break

                        # Guard: if tap landed on an account row/profile instead of a post, back out & scroll to Posts
                        if _safe_bool_check("is_profile_page_open", post_screen):
                            notify("Tap opened an account profile instead of Posts; returning and scrolling down to Posts...")
                            gesture.tap_profile_back()
                            time.sleep(1.0)
                            _scroll_results_down()
                            recovered_screen = _fresh_screen(device_manager)
                            if recovered_screen:
                                rec_layout = _inspect_results_layout(recovered_screen)
                                if rec_layout.get("ready_to_tap"):
                                    tap_y_range = rec_layout.get("tap_y_range", (0.28, 0.36))
                                elif rec_layout.get("needs_scroll"):
                                    _scroll_results_down()
                                    recovered_screen2 = _fresh_screen(device_manager)
                                    if recovered_screen2:
                                        rec_layout2 = _inspect_results_layout(recovered_screen2)
                                        if rec_layout2.get("ready_to_tap"):
                                            tap_y_range = rec_layout2.get("tap_y_range", (0.28, 0.36))
                            continue

                        # Guard: if still on search results / search page, never confirm via motion fallback
                        if _safe_bool_check("is_search_results_open", post_screen) or _safe_bool_check("is_search_page_open", post_screen):
                            cur_layout = _inspect_results_layout(post_screen)
                            if cur_layout.get("needs_scroll"):
                                _scroll_results_down()
                                post_screen2 = _fresh_screen(device_manager)
                                if post_screen2:
                                    cur_layout2 = _inspect_results_layout(post_screen2)
                                    if cur_layout2.get("ready_to_tap"):
                                        tap_y_range = cur_layout2.get("tap_y_range", (0.28, 0.36))
                            elif cur_layout.get("ready_to_tap"):
                                tap_y_range = cur_layout.get("tap_y_range", (0.28, 0.36))
                            continue

                        time.sleep(0.4)
                        motion_frame = _fresh_screen(device_manager)
                        if motion_frame:
                            if _safe_bool_check("is_profile_page_open", motion_frame) or _safe_bool_check("is_search_results_open", motion_frame):
                                continue
                            diff, changed = detector.compute_visual_difference(post_screen, motion_frame, min_diff=0.05)
                            if changed:
                                notify(f"Search Reel confirmed open via motion (diff={diff:.2f}) ✅")
                                video_opened = True
                                break
                else:
                    time.sleep(1.5)
                    video_opened = True
                    break

            if not video_opened:
                notify(f"Could not open Reel from Instagram search results for '{term}'. Recovering...")
                _report("step_4_open_video", f"Could not open Reel/Post from Instagram search results for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 5: Shared watch loop
            halted_by_captcha = False
            if video_handler is not None:
                block_start = time.time()
                g_min = max(1, min(guard_every_min, guard_every_max))
                g_max = max(g_min, max(guard_every_min, guard_every_max))
                next_guard_at = random.randint(g_min, g_max)

                for i in range(videos_to_watch):
                    if should_stop():
                        return False
                    if max_duration_sec and i > 0 and (time.time() - block_start) >= max_duration_sec:
                        notify(f"Search block budget reached after {i} Reel(s) for '{term}'. Returning to Reels...")
                        break
                    if periodic_guard and i > 0 and i >= next_guard_at:
                        if periodic_guard() == "captcha_halted":
                            halted_by_captcha = True
                            break
                        next_guard_at = i + random.randint(g_min, g_max)

                    notify(f"Instagram Search '{term}': Reel {i + 1}/{videos_to_watch}")
                    outcome = video_handler(i, videos_to_watch, term) or {}
                    if outcome.get("captcha_halted"):
                        halted_by_captcha = True
                        break
                    if outcome.get("stop") or outcome.get("daily_limit_reached"):
                        break

                    if i < videos_to_watch - 1 and not should_stop():
                        gesture.swipe_next_video()
                        p_min = min(post_swipe_pause_range[0], post_swipe_pause_range[1])
                        p_max = max(post_swipe_pause_range[0], post_swipe_pause_range[1])
                        time.sleep(random.uniform(p_min, p_max))

                if halted_by_captcha:
                    return False
            else:
                for i in range(videos_to_watch):
                    if should_stop():
                        return False
                    dwell = random.uniform(min(dwell_min_sec, dwell_max_sec), max(dwell_min_sec, dwell_max_sec))
                    t_start = time.time()
                    while time.time() - t_start < dwell:
                        if should_stop():
                            return False
                        time.sleep(0.4)
                    if i == 0 or (videos_to_watch > 1 and i == 1):
                        gesture.double_tap_like()
                        time.sleep(random.uniform(0.9, 1.4))
                    if i < videos_to_watch - 1:
                        gesture.swipe_next_video()
                        time.sleep(random.uniform(1.1, 1.7))

            # Step 6: Exit seed search stream back to Instagram Reels (2nd bottom tab)
            notify("Returning from seed search to Instagram Reels feed...")
            on_scrollable_feed = False
            exited_seed_stream = False
            if device_manager and detector:
                for step in range(1, 9):
                    if should_stop():
                        return False
                    screen = _fresh_screen(device_manager)
                    if not screen:
                        time.sleep(0.5)
                        continue
                    last_captured_screen = screen
                    st, markers = detector.detect_screen_state(screen)
                    if st == "feed" and not detector.is_wrong_feed_tab(screen)[0]:
                        notify("Confirmed back on Instagram Reels feed ✅")
                        on_scrollable_feed = True
                        break
                    if exited_seed_stream and st == "search_video":
                        notify("Confirmed back in scrollable Explore video player ✅")
                        on_scrollable_feed = True
                        break
                    if st in ("comments", "comment_input", "keyboard", "share", "likes_list", "more_sheet"):
                        client.dismiss_keyboard()
                        if callable(getattr(gesture, "swipe_down_dismiss_sheet", None)) and step % 2 == 0:
                            gesture.swipe_down_dismiss_sheet()
                        else:
                            client.tap(w * 0.50, h * 0.16)
                    elif st in ("search_video", "profile"):
                        gesture.tap_profile_back()
                    elif st == "search":
                        exited_seed_stream = True
                        if markers and "search_results" in markers:
                            gesture.tap_profile_back()
                        else:
                            if callable(getattr(gesture, "tap_reels_tab", None)):
                                gesture.tap_reels_tab()
                            else:
                                rx, ry = self.profile.coords.reels_tab
                                client.tap(w * rx, h * ry)
                    else:
                        if callable(getattr(gesture, "tap_reels_tab", None)):
                            gesture.tap_reels_tab()
                        else:
                            rx, ry = self.profile.coords.reels_tab
                            client.tap(w * rx, h * ry)
                        exited_seed_stream = True
                    time.sleep(0.95)

                if not on_scrollable_feed and recover_to_feed_fn:
                    recovered, _ = recover_to_feed_fn()
                    on_scrollable_feed = recovered
            else:
                gesture.tap_profile_back()
                time.sleep(0.8)
                if callable(getattr(gesture, "tap_reels_tab", None)):
                    gesture.tap_reels_tab()
                on_scrollable_feed = True

            if on_scrollable_feed:
                notify(f"Instagram search seeding for '{term}' completed successfully ✅")
            else:
                _report(
                    "step_6_return_to_feed",
                    f"Instagram search seeding for '{term}' could not confirm return to scrollable feed.",
                    severity="warning",
                )
            return on_scrollable_feed

        except Exception as e:
            logger.warning(f"Instagram search seeding encountered an issue: {e}")
            notify(f"Instagram search seeding error: {e}")
            _report(
                "exception",
                f"Instagram search seeding exception for '{term}': {type(e).__name__}: {e}",
                severity="error",
                exception=e,
                capture_if_missing=True,
            )
            if recover_to_feed_fn:
                try:
                    recover_to_feed_fn()
                except Exception:
                    pass
            return False

    def detect_profile_handle(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Optional[str]:
        """
        Instagram displays the active handle at top-left without an '@' prefix,
        ONLY on the Profile screen. Rejects Home/Reels/Explore/Story screens so
        AccountSwitcher navigates to the Profile tab first.
        """
        from ...engine.account_switcher import normalize_handle

        joined = " ".join(str(t or "").strip().lower() for t, *_ in observations)
        non_profile_cues = (
            "your story",
            "for you",
            "suggested for you",
            "send message",
            "original audio",
            "watch more reels",
        )
        if any(cue in joined for cue in non_profile_cues):
            return None
        if re.search(r"\b(instagram|reels|friends)\b", joined) and not re.search(
            r"\b(edit profile|share profile|professional dashboard)\b", joined
        ):
            return None

        profile_cues = (
            "edit profile",
            "share profile",
            "professional dashboard",
            "followers",
            "following",
            "posts",
            "profil bearbeiten",
            "редактировать профиль",
            "редагувати профіль",
        )
        if not any(cue in joined for cue in profile_cues):
            return None

        for text, cx, cy, _bw, _bh in observations:
            if not (0.04 <= float(cy) <= 0.115 and 0.04 <= float(cx) <= 0.65):
                continue
            token = text.strip().split()[0] if text.strip() else ""
            if not token:
                continue
            cleaned = normalize_handle(token)
            if cleaned in self._NON_HANDLE_TOKENS or len(cleaned) < 2:
                continue
            if re.match(r"^[a-z0-9_.]{2,30}$", cleaned):
                return cleaned
        return None

    def find_profile_tab(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        # Instagram bottom navigation bar is icon-only; return calibrated bottom-right profile slot.
        return self.profile.coords.profile_tab

    def find_profile_dropdown(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        for text, cx, cy, _bw, _bh in observations:
            if 0.04 <= float(cy) <= 0.115 and 0.04 <= float(cx) <= 0.65:
                cleaned = re.sub(r"\s+", "", text.strip().lstrip("@")).lower()
                if len(cleaned) >= 2 and cleaned not in self._NON_HANDLE_TOKENS:
                    return float(cx), float(cy)
        return 0.24, 0.075

    def return_to_feed_after_switch(self, switcher: Any, w: int, h: int) -> None:
        if switcher.recover_to_feed_fn:
            try:
                ok, _state = switcher.recover_to_feed_fn()
                if ok:
                    return
            except Exception as e:
                logger.debug(f"recover_to_feed_fn failed during Instagram switch: {e}")
        rx, ry = self.profile.coords.reels_tab
        switcher._tap(rx * w, ry * h)
        time.sleep(0.8)
