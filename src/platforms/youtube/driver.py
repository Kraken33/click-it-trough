import logging
import random
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..base import PlatformDriver
from .detector import YouTubeScreenDetector
from .profile import YOUTUBE_PROFILE

logger = logging.getLogger(__name__)


class YouTubeDriver(PlatformDriver):
    """YouTube Shorts iOS warming driver (Shorts feed, Shorts search seeding, inline Subscribe)."""

    profile = YOUTUBE_PROFILE
    account_sheet_min_y: float = 0.16

    def is_feed_state(self, state: str) -> bool:
        return state in ("feed", "search_video")

    def create_detector(self, ocr: Any) -> Any:
        return YouTubeScreenDetector(ocr)

    def is_app_open(
        self, detector: Any, screen_image: Any, text: Optional[str] = None
    ) -> Tuple[bool, List[str]]:
        if hasattr(detector, "is_youtube_open"):
            return detector.is_youtube_open(screen_image, text=text)
        if hasattr(detector, "is_app_open"):
            return detector.is_app_open(screen_image, text=text)
        return detector.is_tiktok_open(screen_image, text=text)

    @staticmethod
    def _portrait_dims(gesture: Any) -> Tuple[int, int]:
        w = int(getattr(gesture, "screen_width", 414) or 414)
        h = int(getattr(gesture, "screen_height", 896) or 896)
        if w > h > 0:
            w, h = h, w
            try:
                gesture.screen_width = w
                gesture.screen_height = h
            except Exception:
                pass
        return w, h

    def _tap_shorts_tab(
        self,
        runner_or_gesture: Any,
        client: Any = None,
        w: int = 414,
        h: int = 896,
        detector: Any = None,
        screen: Any = None,
    ) -> None:
        gesture = getattr(runner_or_gesture, "gesture", runner_or_gesture)
        if w > h > 0:
            w, h = h, w
        det = detector if detector is not None else getattr(runner_or_gesture, "detector", None)
        if det is not None and screen is not None and callable(getattr(det, "find_bottom_tab_coord", None)):
            try:
                ocr_coord = det.find_bottom_tab_coord(screen, "shorts")
            except Exception:
                ocr_coord = None
            if ocr_coord is not None and client is not None:
                client.tap(w * ocr_coord[0], h * ocr_coord[1])
                return
        if callable(getattr(gesture, "tap_shorts_tab", None)):
            gesture.tap_shorts_tab()
        elif callable(getattr(gesture, "tap_reels_tab", None)):
            gesture.tap_reels_tab()
        elif client is not None:
            sx, sy = self.profile.coords.reels_tab
            client.tap(w * sx, h * sy)

    def _tap_home_tab(
        self,
        runner_or_gesture: Any,
        client: Any = None,
        w: int = 414,
        h: int = 896,
        detector: Any = None,
        screen: Any = None,
    ) -> None:
        gesture = getattr(runner_or_gesture, "gesture", runner_or_gesture)
        if w > h > 0:
            w, h = h, w
        det = detector if detector is not None else getattr(runner_or_gesture, "detector", None)
        if det is not None and screen is not None and callable(getattr(det, "find_bottom_tab_coord", None)):
            try:
                ocr_coord = det.find_bottom_tab_coord(screen, "home")
            except Exception:
                ocr_coord = None
            if ocr_coord is not None and client is not None:
                client.tap(w * ocr_coord[0], h * ocr_coord[1])
                return
        if callable(getattr(gesture, "tap_home_tab", None)):
            gesture.tap_home_tab()
        elif client is not None:
            hx, hy = self.profile.coords.home_tab
            client.tap(w * hx, h * hy)

    def _tap_search_icon(self, gesture: Any, client: Any, w: int, h: int) -> None:
        if callable(getattr(gesture, "tap_search_icon", None)):
            gesture.tap_search_icon()
        else:
            sx = w * random.uniform(*self.profile.coords.search_icon_x_range)
            sy = h * random.uniform(*self.profile.coords.search_icon_y_range)
            client.tap(sx, sy)

    @staticmethod
    def _tap_home_search_icon(client: Any, w: int, h: int) -> None:
        """Taps the permanent top-right Search magnifying glass on the YouTube Home tab (~0.932, 0.072)."""
        sx = w * random.uniform(0.912, 0.946)
        sy = h * random.uniform(0.064, 0.082)
        client.tap(sx, sy)

    def prepare_session_feed(self, runner: Any) -> bool:
        """
        Ensures YouTube transitions from Home / Subscriptions / You / overlays to the
        bottom-bar Shorts tab (2nd icon) and verifies full-screen Shorts playback ('feed').
        """
        if runner._stop_event.is_set():
            return False

        w, h = self._portrait_dims(runner.gesture)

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
                summary="CAPTCHA / verification challenge detected while opening YouTube Shorts.",
                severity="critical",
                component="youtube_driver",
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
                r"not now|no thanks|skip trial|dismiss|cancel|later|don['’]?t allow|не зараз|отмена|позже",
            )
            if btn:
                runner.wda.tap(btn[0] * w, btn[1] * h)
            else:
                popup_type = markers[0] if markers else "generic_modal"
                dx, dy = runner.detector.get_dismiss_coordinate(popup_type, int(w), int(h))
                runner.wda.tap(dx, dy)
            time.sleep(0.7)

        screen = _get_screen()
        if screen is None:
            time.sleep(0.6)
            screen = _get_screen()
        if screen is None:
            runner._report_failure(
                category="youtube_feed_entry_failed",
                summary="Device screen not accessible before YouTube Shorts tab entry.",
                severity="error",
                component="youtube_driver",
                step="prepare_session_feed_screen",
            )
            return False

        def _is_home_opened_short(scr: Any) -> bool:
            fn = getattr(runner.detector, "detect_active_pill_tab", None)
            if not callable(fn) or scr is None:
                return False
            try:
                return fn(scr) == 0
            except Exception:
                return False

        last_screen = screen
        state, markers = runner.detector.detect_screen_state(screen)
        if state == "feed" and not _is_home_opened_short(screen):
            runner._broadcast_status("YouTube Shorts full-screen feed confirmed ✅")
            return True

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
                    _halt_for_captcha(screen, markers, "prepare_session_feed_shorts")
                    return False
                _dismiss_popup(screen, markers)
                refreshed = _get_screen()
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state in ("more_sheet", "comments", "comment_input", "keyboard", "share"):
                runner.wda.dismiss_keyboard()
                runner.wda.tap(w * 0.50, h * 0.18)
                time.sleep(0.7)
                refreshed = _get_screen()
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state == "feed" and not _is_home_opened_short(screen):
                runner._broadcast_status("YouTube Shorts full-screen feed confirmed ✅")
                return True

            if state == "feed" and _is_home_opened_short(screen):
                runner._broadcast_status("Switching from Home-opened Short to Shorts tab...")
                self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)
            elif state == "search_video":
                runner._broadcast_status("Backing out of Search Short to Shorts tab...")
                runner.gesture.tap_profile_back()
            elif state == "long_video":
                runner._broadcast_status("Minimizing long-form YouTube video & opening Shorts tab...")
                if attempt == 1:
                    runner.wda.swipe(direction="down", x=w * 0.50, y=h * 0.18, velocity=2200.0)
                else:
                    drag_ok = runner.wda.press_and_drag_with_velocity(
                        w * 0.50, h * 0.16, w * 0.50, h * 0.74,
                        velocity=2400.0, press_duration=0.02, hold_duration=0.0,
                    )
                    if not drag_ok:
                        runner.wda.swipe(direction="down", x=w * 0.50, y=h * 0.18, velocity=2200.0)
                time.sleep(0.6)
                self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)
            elif state == "search":
                runner.wda.dismiss_keyboard()
                runner.gesture.tap_profile_back()
            else:
                runner._broadcast_status("Opening YouTube Shorts tab (2nd bottom icon)...")
                self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)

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
                if post_st == "feed" and (not _is_home_opened_short(post_screen) or attempt >= 3):
                    runner._broadcast_status("YouTube Shorts full-screen feed confirmed ✅")
                    return True
                if post_st == "popup" and _is_captcha(post_screen, post_markers):
                    _halt_for_captcha(post_screen, post_markers, "prepare_session_feed_shorts")
                    return False
                if post_st != "transition":
                    screen, state, markers = post_screen, post_st, post_markers
                    if post_st not in ("search_video", "profile", "popup"):
                        break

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
                category="youtube_feed_entry_failed",
                summary="Could not confirm YouTube Shorts (2nd bottom tab) full-screen feed before swiping.",
                severity="error",
                component="youtube_driver",
                step="prepare_session_feed",
                screen_image=last_screen,
            )
            runner._broadcast_status("Could not confirm YouTube Shorts feed; aborting before swiping.")
        return False

    def perform_save(self, runner: Any) -> bool:
        """Save / Bookmark is intentionally disabled on YouTube initially."""
        logger.info("YouTube Save is disabled; skipping save action.")
        return False

    def perform_follow_sequence(
        self, runner: Any, matched_kws: List[str], return_to_fyp: bool = True
    ) -> Optional[bool]:
        """
        Clean inline Subscribe directly on the playing YouTube Short:
        1. Verify the Short is not already Subscribed.
        2. Locate the inline 'Subscribe' pill via OCR (y in [0.76, 0.90]).
        3. Tap it with retina-safe scaling and verify state transitions to 'Subscribed'.
        """
        label_kws = ", ".join(matched_kws) if matched_kws else "seed"
        screen_img = runner._fresh_screen_img() if hasattr(runner, "_fresh_screen_img") else runner.device_manager.get_screen()
        if not screen_img:
            return False

        if runner.detector.is_already_following_author(screen_img):
            logger.info("YouTube channel already subscribed; skipping inline Subscribe.")
            runner._broadcast_status("Already subscribed to this channel.")
            return False

        coords = runner.detector.find_follow_button_coords(screen_img)
        if not coords:
            logger.info("Inline YouTube 'Subscribe' pill not visible on current Short; skipping.")
            return False

        runner._broadcast_status(f"🎯 [{label_kws}]: Tapping inline Subscribe pill...")
        scale_x, scale_y = runner._get_screen_scale(screen_img)
        pt_x = coords[0] / scale_x
        pt_y = coords[1] / scale_y
        runner.gesture.tap_at(pt_x, pt_y)
        time.sleep(random.uniform(0.9, 1.3))

        post_screen = runner._fresh_screen_img() if hasattr(runner, "_fresh_screen_img") else runner.device_manager.get_screen()
        if not post_screen:
            runner.stats.follows_count += 1
            return True

        is_now_sub = runner.detector.is_already_following_author(post_screen)
        still_unsub = runner.detector.find_follow_button_coords(post_screen) is not None

        if not is_now_sub and still_unsub:
            logger.info("Inline Subscribe state unchanged after first tap; retrying once...")
            retry_coords = runner.detector.find_follow_button_coords(post_screen) or coords
            rx, ry = runner._get_screen_scale(post_screen)
            runner.gesture.tap_at(retry_coords[0] / rx, retry_coords[1] / ry)
            time.sleep(random.uniform(0.8, 1.2))
            post_screen = runner._fresh_screen_img() if hasattr(runner, "_fresh_screen_img") else runner.device_manager.get_screen()
            is_now_sub = runner.detector.is_already_following_author(post_screen) if post_screen else False
            still_unsub = (
                runner.detector.find_follow_button_coords(post_screen) is not None if post_screen else False
            )

        subscribed = is_now_sub or not still_unsub
        if subscribed:
            runner.stats.follows_count += 1
            runner._broadcast_status(
                f"✅ Subscribed inline! (Session subscribes: {runner.stats.follows_count}/{runner.stats.session_follow_target})"
            )
            logger.info(
                f"Inline YouTube Subscribe confirmed ({runner.stats.follows_count}/{runner.stats.session_follow_target})"
            )
            return True

        logger.warning("Could not confirm YouTube inline Subscribe after retry.")
        return False

    def navigate_to_author_profile(self, runner: Any) -> Tuple[bool, Optional[Any]]:
        """Taps the bottom-left creator '@handle' on a YouTube Short to open their Channel page."""
        init_screen = runner.device_manager.get_screen()
        if not init_screen:
            return False, None

        st, _ = runner.detector.detect_screen_state(init_screen)
        if st == "profile":
            return True, init_screen

        handle_coords = runner.detector.find_author_handle_coords(init_screen)
        if handle_coords:
            scale_x, scale_y = runner._get_screen_scale(init_screen)
            runner.gesture.tap_author_handle(x=handle_coords[0] / scale_x, y=handle_coords[1] / scale_y)
        else:
            runner.gesture.tap_author_handle()

        time.sleep(random.uniform(1.1, 1.4))
        screen1 = runner._fresh_screen_img()
        if screen1:
            st1, _ = runner.detector.detect_screen_state(screen1)
            if st1 == "profile":
                return True, screen1
        return False, screen1

    def recover_step_action(
        self, runner: Any, state: str, markers: List[str], screen: Any, step: int
    ) -> Optional[str]:
        w, h = self._portrait_dims(runner.gesture)

        if state == "more_sheet":
            if step >= 2:
                runner.wda.drag_from_to(w * 0.50, h * 0.56, w * 0.50, h * 0.92, duration_sec=0.25)
                return "YouTube More sheet: Dragging sheet down to dismiss"
            runner.wda.tap(w * 0.50, h * 0.22)
            return "YouTube More sheet: Tapping upper backdrop to dismiss"

        if state == "long_video":
            if step == 1:
                runner.wda.swipe(direction="down", x=w * 0.50, y=h * 0.18, velocity=2200.0)
                time.sleep(0.45)
                self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)
                return "YouTube long-form video: Minimizing player & tapping Shorts tab"
            drag_ok = runner.wda.press_and_drag_with_velocity(
                w * 0.50,
                h * 0.16,
                w * 0.50,
                h * 0.76,
                velocity=2400.0,
                press_duration=0.02,
                hold_duration=0.0,
            )
            if not drag_ok:
                runner.wda.swipe(direction="down", x=w * 0.50, y=h * 0.18, velocity=2200.0)
            time.sleep(0.5)
            self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)
            return "YouTube long-form video: Dragging player down & tapping Shorts 2nd bottom tab"

        if state in ("feed_wrong_tab", "other_tab"):
            self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)
            return f"YouTube '{state}': Tapping Shorts 2nd bottom tab"

        if state == "profile":
            runner.wda.dismiss_keyboard()
            if markers and "yt_accounts_sheet" in markers:
                runner.wda.tap(w * 0.08, h * 0.075)
                return "YouTube Accounts sheet: Tapping top-left close 'X'"
            self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)
            return "YouTube profile/You tab: Tapping Shorts 2nd bottom tab"

        if state == "search":
            runner.wda.dismiss_keyboard()
            if markers and "search_results" in markers:
                self._tap_shorts_tab(runner, runner.wda, w, h, detector=runner.detector, screen=screen)
                return "YouTube Search results: Tapping Shorts 2nd bottom tab"
            runner.gesture.tap_profile_back()
            return "YouTube Search input: Tapping top-left back chevron"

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
                    return f"Opened ad page: Tapping OCR close button at ({close_coord[0]*w:.1f}, {close_coord[1]*h:.1f})"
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
                return "External Safari/App Store ad page: Relaunching YouTube"
            runner.gesture.swipe_back_edge()
            time.sleep(0.2)
            runner.wda.tap(w * 0.92, h * 0.078)
            return "Opened ad page: Edge-swiping back & tapping top-right close"

        if state == "homescreen":
            runner.ensure_app_open()
            self._tap_shorts_tab(runner, runner.wda, w, h)
            return "Device on homescreen: Relaunching YouTube & opening Shorts tab"

        return None

    def post_restart_to_feed(self, runner: Any) -> None:
        time.sleep(1.5)
        self.prepare_session_feed(runner)

    def perform_search_seeding(self, trainer: Any, **kwargs) -> bool:
        """
        Closed-loop OCR-verified YouTube Shorts search seeding:
        0. Ensure YouTube is foreground & ready.
        1. Tap top-right Search icon -> verify 'Search YouTube' input open.
        2. Type query -> verify query tokens via OCR.
        3. Submit search -> verify search results -> tap 'Shorts' filter chip.
        4. Tap top vertical Short tile in the 2-column Shorts grid -> verify 'search_video'
           playing (guarding against accidental long-form video or channel taps).
        5. Watch seed Shorts via shared video_handler or fallback dwell/likes.
        6. Step-by-step verified return to the main YouTube Shorts tab ('feed').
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

        w, h = self._portrait_dims(gesture)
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
                ctx = {"term": term, "platform": "youtube"}
                if extra_ctx:
                    ctx.update(extra_ctx)
                failure_reporter(
                    category="search_seeding_failed",
                    summary=summary,
                    severity=severity,
                    component="youtube_driver",
                    step=step,
                    screen_image=screen_image if screen_image is not None else last_captured_screen,
                    exception=exception,
                    context=ctx,
                    capture_if_missing=capture_if_missing,
                )
            except Exception as rep_err:
                logger.debug(f"YouTube search seeding failure report error: {rep_err}")

        def notify(msg: str):
            logger.info(msg)
            if on_progress:
                try:
                    on_progress(msg)
                except Exception:
                    pass

        def should_stop() -> bool:
            return bool(stop_checker and stop_checker())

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

        try:
            if should_stop():
                notify("YouTube search seeding cancelled.")
                return False

            # Step 0: App readiness
            initial_st = None
            initial_screen = None
            if device_manager and detector:
                screen = device_manager.get_screen() or _fresh_screen(device_manager)
                if not screen:
                    notify("Device screen not accessible. Aborting YouTube search seeding.")
                    _report("step_0_screen_check", "Device screen not accessible before YouTube search seeding.")
                    return False

                last_captured_screen = screen
                is_home, _ = detector.is_homescreen_open(screen)
                is_open, _ = self.is_app_open(detector, screen)
                if is_home or not is_open:
                    notify("YouTube not in foreground. Relaunching YouTube...")
                    if recover_to_feed_fn:
                        recovered, r_st = recover_to_feed_fn()
                        if not recovered:
                            notify(f"Could not reach YouTube Shorts feed from '{r_st}'. Aborting.")
                            _report("step_0_relaunch_recover", f"Could not reach YouTube feed from '{r_st}'.", screen_image=screen)
                            return False
                        screen = _fresh_screen(device_manager)
                        if screen is not None:
                            last_captured_screen = screen
                    else:
                        _report("step_0_app_inactive", "YouTube not in foreground and no recovery function provided.", screen_image=screen)
                        return False

                if screen:
                    st, _ = detector.detect_screen_state(screen)
                    initial_st = st
                    initial_screen = screen
                    if st not in ("feed", "search_video", "search", "feed_wrong_tab"):
                        if recover_to_feed_fn:
                            recovered, _ = recover_to_feed_fn()
                            if not recovered:
                                _report("step_0_feed_guard", f"Could not recover YouTube from '{st}' before search seeding.", screen_image=screen)
                                return False
                            initial_screen = _fresh_screen(device_manager)
                            if initial_screen is not None:
                                last_captured_screen = initial_screen
                            initial_st = "feed"

            # Step 1: Open YouTube Search input
            notify(f"Opening YouTube Search for '{term}'...")
            search_opened = False
            search_page_screen = None

            if (
                device_manager
                and detector
                and initial_st == "search"
                and initial_screen is not None
                and not _safe_bool_check("is_search_results_open", initial_screen)
            ):
                notify("Already on YouTube Search input ✅")
                search_opened = True
                search_page_screen = initial_screen

            cur_screen = initial_screen
            cur_st = initial_st

            def _has_top_search_bar(scr: Any) -> bool:
                if scr is None or detector is None or not hasattr(detector.ocr, "extract_header_text"):
                    return False
                try:
                    hdr = (detector.ocr.extract_header_text(scr) or "").lower()
                    return "search" in hdr
                except Exception:
                    return False

            for attempt in range(1, 4):
                if search_opened:
                    break
                if should_stop():
                    return False

                if attempt == 1:
                    if cur_st == "feed_wrong_tab":
                        # Home tab has permanent Search magnifying glass at top-right (~0.932, 0.072)
                        self._tap_home_search_icon(client, w, h)
                    elif cur_st == "search_video" or _has_top_search_bar(cur_screen):
                        # Top search pill ('Search related content' or query pill) at (0.45, 0.076)
                        client.tap(w * 0.45, h * 0.076)
                    else:
                        self._tap_search_icon(gesture, client, w, h)
                elif attempt == 2:
                    # Fallback when Shorts top-right Search icon is auto-hidden (or Home-opened Short):
                    # switch to Home tab where the top-right Search magnifying glass is permanently visible.
                    if cur_st == "feed_wrong_tab":
                        self._tap_home_search_icon(client, w, h)
                    else:
                        notify("Shorts Search icon hidden; opening YouTube Home tab for Search...")
                        self._tap_home_tab(gesture, client, w, h, detector=detector, screen=cur_screen)
                        time.sleep(1.0)
                        if device_manager and detector:
                            home_scr = _fresh_screen(device_manager)
                            if home_scr is not None:
                                last_captured_screen = home_scr
                                cur_screen = home_scr
                                cur_st, _ = detector.detect_screen_state(home_scr)
                        self._tap_home_search_icon(client, w, h)
                else:
                    # Attempt 3: ensure Home tab & tap Search icon (or back out if Notifications opened)
                    if cur_screen is not None and detector is not None and hasattr(detector.ocr, "extract_header_text"):
                        try:
                            hdr = (detector.ocr.extract_header_text(cur_screen) or "").lower()
                            if "notification" in hdr:
                                gesture.tap_profile_back()
                                time.sleep(0.7)
                        except Exception:
                            pass
                    if cur_st != "feed_wrong_tab":
                        self._tap_home_tab(gesture, client, w, h, detector=detector, screen=cur_screen)
                        time.sleep(1.0)
                    self._tap_home_search_icon(client, w, h)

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
                        cur_screen = post_screen
                        is_srch, markers = detector.is_search_page_open(post_screen)
                        if is_srch and not _safe_bool_check("is_search_results_open", post_screen):
                            notify(f"YouTube Search input verified open [{', '.join(markers[:2]) or 'search'}] ✅")
                            search_opened = True
                            search_page_screen = post_screen
                            break
                    if search_opened:
                        break
                    if cur_screen is not None:
                        try:
                            cur_st, _ = detector.detect_screen_state(cur_screen)
                        except Exception:
                            pass
                    notify(f"YouTube Search input not confirmed on attempt {attempt}. Retrying...")
                else:
                    time.sleep(1.0)
                    search_opened = True
                    break

            if not search_opened:
                notify("Failed to open YouTube Search. Recovering to Shorts...")
                _report("step_1_open_search", f"Failed to open YouTube Search for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 2: Type query and verify via OCR
            query_verified = False
            for attempt in range(1, 4):
                if should_stop():
                    return False
                notify(f"Typing YouTube query: '{term}' (attempt {attempt}/3)...")
                if attempt > 1:
                    client.tap(w * 0.42, h * 0.075)
                    time.sleep(0.3)

                client.send_keys(term)
                time.sleep(0.6)

                if device_manager and detector:
                    post_screen = _fresh_screen(device_manager)
                    if post_screen:
                        last_captured_screen = post_screen
                        header_text = detector.ocr.extract_header_text(post_screen) if hasattr(detector.ocr, "extract_header_text") else ""
                        full_text = detector.ocr.extract_text(post_screen)
                        if _matches_query_in_text(term, f"{header_text} {full_text}"):
                            notify(f"Query '{term}' confirmed in YouTube search bar via OCR ✅")
                            query_verified = True
                            break
                        client.send_keys("\b" * (len(term) + 3))
                        time.sleep(0.3)
                else:
                    query_verified = True
                    break

            if not query_verified:
                notify(f"YouTube query entry for '{term}' failed. Recovering to Shorts...")
                _report("step_2_query_entry", f"YouTube query '{term}' not confirmed in search bar.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 3: Submit search & select 'Shorts' filter chip
            results_verified = False
            results_screen = None
            for attempt in range(1, 4):
                if should_stop():
                    return False
                notify(f"Submitting YouTube search for '{term}' (attempt {attempt}/3)...")
                if attempt == 1:
                    client.send_keys("\n")
                else:
                    # Fallback: tap iOS keyboard 'search' key at bottom-right
                    client.tap(w * 0.87, h * 0.885)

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
                            notify(f"YouTube Search results verified [{', '.join(markers[:2])}] ✅")
                            results_verified = True
                            results_screen = post_screen
                            break
                    if results_verified:
                        break
                else:
                    time.sleep(1.5)
                    results_verified = True
                    break

            if not results_verified:
                notify(f"YouTube search results failed to load for '{term}'. Recovering...")
                _report("step_3_search_results", f"YouTube search results failed to load for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Tap the 'Shorts' filter chip in the top chip bar (y ≈ 0.126) so only vertical Shorts appear
            tap_y_range: Tuple[float, float] = (0.30, 0.44)
            if device_manager and detector and results_screen is not None:
                layout = (
                    detector.analyze_search_results_layout(results_screen)
                    if hasattr(detector, "analyze_search_results_layout")
                    else {}
                )
                shorts_chip = layout.get("shorts_chip_coord") or detector.find_button_coordinate(
                    results_screen, r"^shorts$", region=(0.02, 0.09, 0.96, 0.18)
                )
                if shorts_chip:
                    notify("Selecting 'Shorts' filter chip in YouTube search results...")
                    client.tap(shorts_chip[0] * w, shorts_chip[1] * h)
                    time.sleep(1.5)
                    filtered_screen = _fresh_screen(device_manager)
                    if filtered_screen is not None:
                        last_captured_screen = filtered_screen
                        results_screen = filtered_screen
                        if hasattr(detector, "analyze_search_results_layout"):
                            f_layout = detector.analyze_search_results_layout(filtered_screen)
                            tap_y_range = f_layout.get("tap_y_range", tap_y_range)
                elif layout.get("tap_y_range"):
                    tap_y_range = layout["tap_y_range"]

            # Step 4: Open top vertical Short tile from the 2-column Shorts grid
            video_opened = False
            col_x_ranges = [(0.18, 0.34), (0.66, 0.82), (0.18, 0.34)]
            for attempt in range(1, 4):
                if should_stop():
                    return False
                notify(f"Opening Short for '{term}' (attempt {attempt}/3)...")
                cx_min, cx_max = col_x_ranges[(attempt - 1) % len(col_x_ranges)]
                tile_x = w * random.uniform(cx_min, cx_max)
                tile_y = h * random.uniform(tap_y_range[0], tap_y_range[1])
                client.tap(tile_x, tile_y)

                if device_manager and detector:
                    time.sleep(1.3)
                    post_screen = _fresh_screen(device_manager)
                    if post_screen:
                        last_captured_screen = post_screen
                        st_post, v_markers = detector.detect_screen_state(post_screen)
                        if st_post in ("search_video", "feed"):
                            notify(f"YouTube Search Short confirmed open & playing ({st_post}: {v_markers[:2]}) ✅")
                            video_opened = True
                            break

                        # Guard: if tap accidentally opened a long-form video or channel, back out & retry next slot
                        if st_post == "long_video":
                            notify("Tap opened a long-form video instead of a Short; minimizing & retrying...")
                            client.swipe(direction="down", x=w * 0.50, y=h * 0.18, velocity=2200.0)
                            time.sleep(0.9)
                            continue
                        if st_post == "profile":
                            notify("Tap opened a channel page instead of a Short; backing out...")
                            gesture.tap_profile_back()
                            time.sleep(0.9)
                            continue
                else:
                    time.sleep(1.2)
                    video_opened = True
                    break

            if not video_opened:
                notify(f"Could not open Short from YouTube search results for '{term}'. Recovering...")
                _report("step_4_open_video", f"Could not open Short from YouTube search results for '{term}'.")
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
                        notify(f"Search block budget reached after {i} Short(s) for '{term}'. Returning to Shorts...")
                        break
                    if periodic_guard and i > 0 and i >= next_guard_at:
                        if periodic_guard() == "captcha_halted":
                            halted_by_captcha = True
                            break
                        next_guard_at = i + random.randint(g_min, g_max)

                    notify(f"YouTube Search '{term}': Short {i + 1}/{videos_to_watch}")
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

            # Step 6: Return from Search Short back to main YouTube Shorts tab ('feed')
            notify("Returning from seed search to YouTube Shorts feed...")
            on_feed = False
            if device_manager and detector:
                for step in range(1, 8):
                    if should_stop():
                        return False
                    screen = _fresh_screen(device_manager)
                    if not screen:
                        time.sleep(0.5)
                        continue
                    last_captured_screen = screen
                    st, markers = detector.detect_screen_state(screen)
                    if st == "feed":
                        notify("Confirmed back on YouTube Shorts feed ✅")
                        on_feed = True
                        break
                    if st in ("comments", "comment_input", "keyboard", "share", "more_sheet"):
                        client.dismiss_keyboard()
                        client.tap(w * 0.50, h * 0.16)
                    elif st == "search_video":
                        if step % 2 == 1:
                            gesture.tap_profile_back()
                        else:
                            self._tap_shorts_tab(gesture, client, w, h, detector=detector, screen=screen)
                    else:
                        self._tap_shorts_tab(gesture, client, w, h, detector=detector, screen=screen)
                    time.sleep(0.95)

                if not on_feed and recover_to_feed_fn:
                    recovered, _ = recover_to_feed_fn()
                    on_feed = recovered
            else:
                self._tap_shorts_tab(gesture, client, w, h)
                on_feed = True

            if on_feed:
                notify(f"YouTube search seeding for '{term}' completed successfully ✅")
            else:
                _report(
                    "step_6_return_to_feed",
                    f"YouTube search seeding for '{term}' could not confirm return to Shorts feed.",
                    severity="warning",
                )
            return on_feed

        except Exception as e:
            logger.warning(f"YouTube search seeding encountered an issue: {e}")
            notify(f"YouTube search seeding error: {e}")
            _report(
                "exception",
                f"YouTube search seeding exception for '{term}': {type(e).__name__}: {e}",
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
        """YouTube 'You' tab displays '@handle' near the top (y <= 0.25), e.g. '@edmosio Premium member'."""
        from ...engine.account_switcher import normalize_handle

        for text, _cx, cy, _bw, _bh in observations:
            if float(cy) > 0.28:
                continue
            m = re.search(r"@([A-Za-z0-9_.-]{2,32})", text)
            if m:
                return normalize_handle(m.group(1))
        return None

    def find_profile_tab(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        """Locates the bottom-right 'You' tab on YouTube's 5-tab bar."""
        you_labels = {"you", "mein youtube", "вы", "ви", "tú", "vous"}
        for text, cx, cy, _bw, _bh in observations:
            if float(cy) >= 0.88 and float(cx) >= 0.78:
                cleaned = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ\s]", "", text).strip().lower()
                if cleaned in you_labels:
                    return float(cx), float(cy)
        return self.profile.coords.profile_tab

    def find_profile_dropdown(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        """
        Locates the 'Accounts v' top-left pill (or 'Switch account' pill on older layouts)
        on the YouTube 'You' tab.
        """
        for text, cx, cy, _bw, _bh in observations:
            low = str(text or "").strip().lower()
            if 0.04 <= float(cy) <= 0.13 and float(cx) <= 0.45:
                if any(k in low for k in ("accounts", "konten", "аккаунты", "облікові")):
                    return float(cx), float(cy)
            if 0.18 <= float(cy) <= 0.34 and any(
                k in low for k in ("switch account", "konto wechseln", "сменить аккаунт", "змінити обліковий")
            ):
                return float(cx), float(cy)
        return 0.159, 0.074

    def return_to_feed_after_switch(self, switcher: Any, w: int, h: int) -> None:
        if switcher.recover_to_feed_fn:
            try:
                ok, _state = switcher.recover_to_feed_fn()
                if ok:
                    return
            except Exception as e:
                logger.debug(f"recover_to_feed_fn failed during YouTube switch: {e}")
        sx, sy = self.profile.coords.reels_tab
        switcher._tap(sx * w, sy * h)
        time.sleep(0.8)
