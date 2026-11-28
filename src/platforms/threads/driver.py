import logging
import random
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..base import PlatformDriver
from .detector import ThreadsScreenDetector
from .profile import THREADS_PROFILE

logger = logging.getLogger(__name__)


class ThreadsDriver(PlatformDriver):
    """Meta Threads (com.burbn.barcelona) iOS warming driver."""

    profile = THREADS_PROFILE

    _NON_HANDLE_TOKENS = {
        "threads",
        "replies",
        "media",
        "reposts",
        "followers",
        "following",
        "edit",
        "profile",
        "view",
        "insights",
        "create",
        "thread",
        "add",
        "interests",
        "for",
        "you",
    }

    def is_feed_state(self, state: str) -> bool:
        return state in ("feed", "search_video")

    def create_detector(self, ocr: Any) -> Any:
        return ThreadsScreenDetector(ocr)

    def is_app_open(
        self, detector: Any, screen_image: Any, text: Optional[str] = None
    ) -> Tuple[bool, List[str]]:
        if hasattr(detector, "is_threads_open"):
            return detector.is_threads_open(screen_image, text=text)
        if hasattr(detector, "is_app_open"):
            return detector.is_app_open(screen_image, text=text)
        return detector.is_tiktok_open(screen_image, text=text)

    @staticmethod
    def _get_screen_from_runner(runner: Any) -> Optional[Any]:
        scr = None
        if hasattr(runner, "_fresh_screen_img"):
            scr = runner._fresh_screen_img()
        if scr is None and getattr(runner, "device_manager", None) is not None:
            scr = runner.device_manager.get_screen()
        return scr

    @staticmethod
    def _fresh_screen(device_manager: Any) -> Optional[Any]:
        if device_manager is None:
            return None
        try:
            return device_manager.get_screen(force_fresh=True)
        except TypeError:
            return device_manager.get_screen()

    def ensure_bottom_bar_visible(
        self,
        gesture: Any,
        device_manager: Any,
        detector: Any,
        max_attempts: int = 2,
    ) -> bool:
        """
        Ensures Threads' auto-hiding bottom tab bar & top header are visible before
        tapping bottom-bar tabs (Home/Profile) or the top-right Search icon.
        """
        if device_manager is None or detector is None:
            return True
        if not hasattr(detector, "is_bottom_bar_visible"):
            return True

        for _ in range(max_attempts):
            scr = self._fresh_screen(device_manager)
            if scr is None:
                return True
            if detector.is_bottom_bar_visible(scr):
                return True
            if callable(getattr(gesture, "reveal_bottom_bar", None)):
                gesture.reveal_bottom_bar()
            else:
                w = getattr(gesture, "screen_width", 414)
                h = getattr(gesture, "screen_height", 896)
                client = getattr(gesture, "client", None)
                if client is not None:
                    client.drag_from_to(w * 0.72, h * 0.34, w * 0.72, h * 0.52, duration_sec=0.25)
            time.sleep(0.5)

        scr = self._fresh_screen(device_manager)
        return bool(detector.is_bottom_bar_visible(scr)) if scr is not None else True

    def _tap_home_tab(self, runner_or_gesture: Any, client: Any = None, w: int = 414, h: int = 896) -> None:
        gesture = getattr(runner_or_gesture, "gesture", runner_or_gesture)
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

    def prepare_session_feed(self, runner: Any) -> bool:
        """
        Ensures Threads transitions from overlays, Thread detail, Search, Profile, or
        other tabs cleanly onto the Home 'For You' feed before browsing/scrolling starts.
        """
        if runner._stop_event.is_set():
            return False

        w, h = runner.gesture.screen_width, runner.gesture.screen_height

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

        screen = self._get_screen_from_runner(runner)
        if screen is None:
            time.sleep(0.5)
            screen = self._get_screen_from_runner(runner)
        if screen is None:
            runner._report_failure(
                category="threads_feed_entry_failed",
                summary="Device screen not accessible before Threads Home feed entry.",
                severity="error",
                component="threads_driver",
                step="prepare_session_feed_screen",
            )
            return False

        last_screen = screen
        state, markers = runner.detector.detect_screen_state(screen)
        if state == "feed":
            runner._broadcast_status("Threads For You feed confirmed ✅")
            return True

        for attempt in range(1, 5):
            if runner._stop_event.is_set():
                return False

            if attempt > 1 or state == "transition":
                if state == "transition":
                    time.sleep(0.45)
                refreshed = self._get_screen_from_runner(runner)
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state == "homescreen":
                runner.ensure_app_open()
                refreshed = self._get_screen_from_runner(runner)
                if refreshed is not None:
                    screen = refreshed
                    last_screen = refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state == "popup":
                marker_text = " ".join(str(m) for m in (markers or [])).lower()
                if "captcha" in marker_text or runner.detector.check_for_captcha(screen):
                    runner._report_failure(
                        category="captcha_detected",
                        summary="CAPTCHA / verification challenge detected while opening Threads.",
                        severity="critical",
                        component="threads_driver",
                        step="prepare_session_feed",
                        screen_image=screen,
                        detected_state="captcha",
                        detected_markers=markers,
                        force=True,
                    )
                    if getattr(runner, "safety", None) is not None:
                        runner.safety.trigger_alert("CAPTCHA / verification challenge detected.", screen_image=screen)
                    try:
                        runner.stats.state = type(runner.stats.state)("CAPTCHA_HALTED")
                    except Exception:
                        pass
                    runner._broadcast_status("CAPTCHA detected! Session halted for safety.")
                    runner._stop_event.set()
                    return False

                btn = _find_btn(
                    screen,
                    r"not now|don['’]?t allow|dont allow|cancel|dismiss|later|skip|не зараз|отмена|позже",
                )
                if btn:
                    runner.wda.tap(btn[0] * w, btn[1] * h)
                else:
                    popup_type = markers[0] if markers else "generic_modal"
                    dx, dy = runner.detector.get_dismiss_coordinate(popup_type, int(w), int(h))
                    runner.wda.tap(dx, dy)
                time.sleep(0.7)
                refreshed = self._get_screen_from_runner(runner)
                if refreshed is not None:
                    screen, last_screen = refreshed, refreshed
                    state, markers = runner.detector.detect_screen_state(screen)

            if state == "feed":
                runner._broadcast_status("Threads For You feed confirmed ✅")
                return True

            if state in ("comment_input", "keyboard"):
                runner.wda.dismiss_keyboard()
                cancel_btn = _find_btn(screen, r"cancel|відміна|отмена", region=(0.0, 0.04, 0.35, 0.14))
                if cancel_btn:
                    runner.wda.tap(cancel_btn[0] * w, cancel_btn[1] * h)
                else:
                    runner.gesture.tap_profile_back()
            elif state in ("more_sheet", "share"):
                runner.wda.tap(w * 0.50, h * 0.14)
            elif state == "comments":
                if attempt % 2 == 1:
                    runner.gesture.tap_profile_back()
                elif callable(getattr(runner.gesture, "swipe_back_edge", None)):
                    runner.gesture.swipe_back_edge()
                else:
                    runner.gesture.tap_profile_back()
            elif state in ("search", "search_video"):
                runner.wda.dismiss_keyboard()
                runner.gesture.tap_profile_back()
            elif state == "other_tab" and markers and "feed_switcher" in markers:
                for_you_btn = _find_btn(screen, r"^for you$", region=(0.04, 0.20, 0.60, 0.45))
                if for_you_btn:
                    runner.wda.tap(for_you_btn[0] * w, for_you_btn[1] * h)
                else:
                    runner.wda.tap(w * 0.95, h * 0.50)
            elif state == "other_tab" and markers and "new_thread_composer" in markers:
                runner.wda.dismiss_keyboard()
                cancel_btn = _find_btn(screen, r"cancel|відміна|отмена", region=(0.0, 0.04, 0.35, 0.14))
                if cancel_btn:
                    runner.wda.tap(cancel_btn[0] * w, cancel_btn[1] * h)
                else:
                    runner.wda.tap(w * 0.113, h * 0.093)
            elif state == "ad_page":
                close_btn = _find_btn(screen, r"^(done|close|cancel|x|×|✕)$", region=(0.0, 0.03, 1.0, 0.14))
                if close_btn:
                    runner.wda.tap(close_btn[0] * w, close_btn[1] * h)
                else:
                    runner.wda.tap(w * 0.075, h * 0.075)
            else:
                self.ensure_bottom_bar_visible(runner.gesture, runner.device_manager, runner.detector)
                self._tap_home_tab(runner, runner.wda, w, h)

            time.sleep(0.85)
            post_screen = self._get_screen_from_runner(runner)
            if post_screen is not None:
                last_screen = post_screen
                state, markers = runner.detector.detect_screen_state(post_screen)
                if state == "feed":
                    runner._broadcast_status("Threads For You feed confirmed ✅")
                    return True

        if not runner._stop_event.is_set():
            recovered, _ = runner.recover_to_feed(max_attempts=5)
            if recovered:
                return True

        if not runner._stop_event.is_set():
            runner._report_failure(
                category="threads_feed_entry_failed",
                summary="Could not confirm Threads For You feed before scrolling.",
                severity="error",
                component="threads_driver",
                step="prepare_session_feed",
                screen_image=last_screen,
            )
        return False

    def perform_like(self, runner: Any) -> Optional[bool]:
        """
        Single-taps a visible inline heart icon on Threads (never center double-tap).
        Returns True if tapped, False if no heart could be targeted.
        """
        screen = self._get_screen_from_runner(runner)
        if screen is None:
            return False

        coords = runner.detector.find_inline_heart_coords(screen)
        if coords is None and callable(getattr(runner.gesture, "swipe_next_video", None)):
            runner.gesture.swipe_next_video()
            time.sleep(0.7)
            screen = self._get_screen_from_runner(runner)
            if screen is not None:
                coords = runner.detector.find_inline_heart_coords(screen)

        if coords is None or screen is None:
            logger.info("No visible unliked Threads heart icon found; skipping inline like.")
            return False

        scale_x, scale_y = runner._get_screen_scale(screen)
        pt_x = coords[0] / scale_x
        pt_y = coords[1] / scale_y
        norm_xy = (coords[0] / max(1.0, float(screen.width)), coords[1] / max(1.0, float(screen.height)))

        runner._broadcast_status("Tapping inline Threads heart (Like ❤️)")
        runner.gesture.tap_at(pt_x, pt_y)
        runner.stats.likes_count += 1

        probs = runner.config.get("probabilities", {})
        pause_min = float(probs.get("post_action_pause_min_sec", 0.6))
        pause_max = float(probs.get("post_action_pause_max_sec", 1.4))
        time.sleep(random.uniform(min(pause_min, pause_max), max(pause_min, pause_max)))

        if (
            callable(getattr(runner, "_is_visual_check_enabled", None))
            and runner._is_visual_check_enabled("verify_every_action")
            and hasattr(runner.detector, "verify_inline_like_red")
        ):
            try:
                post_img = self._get_screen_from_runner(runner)
                if post_img is not None:
                    act_res = runner.detector.verify_inline_like_red(screen, post_img, norm_xy)
                    if getattr(runner.detector, "visual_tracker", None) is not None:
                        runner.detector.visual_tracker.record_action_check(act_res)
                    if not act_res.passed:
                        logger.info(f"[VisualAction:threads] inline like check inconclusive: {act_res.details}")
            except Exception as va_err:
                logger.debug(f"Threads visual like check error: {va_err}")

        return True

    def open_comments(self, runner: Any) -> Optional[bool]:
        """Opens a Threads post's full-screen Thread detail view via inline reply icon."""
        pre_screen = self._get_screen_from_runner(runner)
        if pre_screen is not None:
            st, _ = runner.detector.detect_screen_state(pre_screen)
            if st == "comments":
                return True
            if st != "unknown" and not self.is_feed_state(st):
                self.prepare_session_feed(runner)
                pre_screen = self._get_screen_from_runner(runner)

        last_screen = pre_screen
        for attempt in range(1, 3):
            if runner._stop_event.is_set():
                return False
            runner._broadcast_status(f"Opening Thread replies 💬 (attempt {attempt}/2)...")
            cur = pre_screen if (attempt == 1 and pre_screen is not None) else self._get_screen_from_runner(runner)
            pre_screen = None
            coords = runner.detector.find_inline_comment_coords(cur) if cur is not None else None
            if coords is not None and cur is not None:
                sx, sy = runner._get_screen_scale(cur)
                runner.gesture.tap_at(coords[0] / sx, coords[1] / sy)
            else:
                runner.gesture.tap_comments_icon()

            time.sleep(1.1)
            post_screen = self._get_screen_from_runner(runner)
            if post_screen is not None:
                last_screen = post_screen
                is_kb, _ = runner.detector.is_comment_input_open(post_screen)
                if is_kb:
                    runner.wda.dismiss_keyboard()
                    time.sleep(0.5)
                    post_screen = self._get_screen_from_runner(runner) or post_screen
                    last_screen = post_screen
                is_open, markers = runner.detector.is_comment_section_open(post_screen)
                if is_open:
                    runner._broadcast_status(f"Thread detail verified open via OCR [{', '.join(markers[:2])}]")
                    return True

        runner._report_failure(
            category="comment_open_failed",
            summary="Could not verify Threads Thread detail open via OCR after 2 attempt(s).",
            severity="warning",
            step="open_comments",
            screen_image=last_screen,
        )
        return False

    def close_comments(self, runner: Any) -> Optional[bool]:
        """Exits Threads full-screen Thread detail view back to the feed/search stream."""
        last_screen = None
        for attempt in range(1, 4):
            runner._broadcast_status(f"Exiting Thread detail (attempt {attempt}/3)...")
            runner.wda.dismiss_keyboard()
            if attempt % 2 == 1:
                runner.gesture.tap_profile_back()
            elif callable(getattr(runner.gesture, "swipe_back_edge", None)):
                runner.gesture.swipe_back_edge()
            else:
                runner.gesture.tap_profile_back()
            time.sleep(0.9)

            screen = self._get_screen_from_runner(runner)
            if screen is not None:
                last_screen = screen
                is_open, _ = runner.detector.is_comment_section_open(screen)
                is_kb, _ = runner.detector.is_comment_input_open(screen)
                if not is_open and not is_kb:
                    runner._broadcast_status("Exited Thread detail cleanly ✅")
                    return True

        runner._report_failure(
            category="comment_close_failed",
            summary="Threads Thread detail remained open after 3 exit attempt(s).",
            severity="warning",
            step="close_comments",
            screen_image=last_screen,
        )
        return False

    def perform_save(self, runner: Any) -> bool:
        """Save / Bookmark is intentionally disabled on Threads initially."""
        logger.info("Threads Save is disabled; skipping save action.")
        return False

    def perform_follow_sequence(
        self, runner: Any, matched_kws: List[str], return_to_fyp: bool = True
    ) -> Optional[bool]:
        """
        Inline '+' avatar badge follow flow on Threads:
        1. Locate unfollowed creator's '+' avatar badge (y >= 0.21, left gutter).
        2. Tap '+' badge -> opens Follow / Visit profile popover (or follows directly).
        3. If 'Follow' popover button appears via OCR, tap it and verify dismissal.
        """
        label_kws = ", ".join(matched_kws) if matched_kws else "seed"
        screen_img = self._get_screen_from_runner(runner)
        if not screen_img:
            return False

        plus_coords = runner.detector.find_inline_avatar_plus_coords(screen_img)
        if not plus_coords:
            logger.info("No visible inline '+' avatar badge found on current Threads viewport; skipping follow.")
            return False

        runner._broadcast_status(f"🎯 [{label_kws}]: Tapping inline '+' follow badge...")
        scale_x, scale_y = runner._get_screen_scale(screen_img)
        pt_x = plus_coords[0] / scale_x
        pt_y = plus_coords[1] / scale_y
        runner.gesture.tap_at(pt_x, pt_y)
        time.sleep(random.uniform(0.85, 1.15))

        post_screen = self._get_screen_from_runner(runner)
        if not post_screen:
            runner.stats.follows_count += 1
            return True

        # Check if Threads opened the avatar '+' popover ('Follow' / 'Visit profile')
        w, h = runner.gesture.screen_width, runner.gesture.screen_height
        follow_btn = None
        if hasattr(runner.detector, "find_button_coordinate"):
            follow_btn = runner.detector.find_button_coordinate(
                post_screen,
                r"^follow$",
                region=(0.04, 0.15, 0.70, 0.85),
            )
        if follow_btn is not None:
            runner._broadcast_status("Confirming Follow in Threads avatar popover...")
            runner.gesture.tap_at(follow_btn[0] * w, follow_btn[1] * h)
            time.sleep(random.uniform(0.75, 1.05))
            post_screen = self._get_screen_from_runner(runner) or post_screen

        # Confirm popover is closed (if still open, dismiss safely)
        if hasattr(runner.detector, "find_button_coordinate"):
            still_popover = runner.detector.find_button_coordinate(
                post_screen,
                r"^follow$",
                region=(0.04, 0.15, 0.70, 0.85),
            )
            if still_popover is not None:
                runner.wda.tap(w * 0.85, h * 0.12)
                logger.warning("Threads inline Follow popover did not dismiss cleanly.")
                return False

        runner.stats.follows_count += 1
        runner._broadcast_status(
            f"✅ Followed creator via '+' badge! (Session follows: {runner.stats.follows_count}/{runner.stats.session_follow_target})"
        )
        logger.info(
            f"Threads inline '+' follow confirmed ({runner.stats.follows_count}/{runner.stats.session_follow_target})"
        )
        return True

    def navigate_to_author_profile(self, runner: Any) -> Tuple[bool, Optional[Any]]:
        """Taps the top visible post's author handle to open their Threads profile page."""
        init_screen = self._get_screen_from_runner(runner)
        if not init_screen:
            return False, None

        st, _ = runner.detector.detect_screen_state(init_screen)
        if st == "profile":
            return True, init_screen

        runner.gesture.tap_author_handle()
        time.sleep(1.2)
        post = self._get_screen_from_runner(runner)
        if post:
            pst, _ = runner.detector.detect_screen_state(post)
            if pst == "profile":
                return True, post
        return False, post

    def recover_step_action(
        self, runner: Any, state: str, markers: List[str], screen: Any, step: int
    ) -> Optional[str]:
        """Threads-specific closed-loop recovery back to the Home 'For You' feed."""
        w, h = runner.gesture.screen_width, runner.gesture.screen_height

        if state == "comments":
            runner.wda.dismiss_keyboard()
            if step % 2 == 0 and callable(getattr(runner.gesture, "swipe_back_edge", None)):
                runner.gesture.swipe_back_edge()
                return "Thread detail: Swiping back from left edge"
            runner.gesture.tap_profile_back()
            return "Thread detail: Tapping top-left '< Back'"

        if state in ("more_sheet", "share"):
            runner.wda.tap(w * 0.50, h * 0.14)
            return f"Threads {state}: Tapping upper dimmed backdrop"

        if state in ("search", "search_video"):
            runner.wda.dismiss_keyboard()
            if step % 2 == 0:
                self.ensure_bottom_bar_visible(runner.gesture, runner.device_manager, runner.detector)
                self._tap_home_tab(runner, runner.wda, w, h)
                return f"Threads {state}: Revealing bar & tapping Home tab"
            runner.gesture.tap_profile_back()
            return f"Threads {state}: Tapping top-left '<' back"

        if state == "other_tab":
            if markers and "feed_switcher" in markers:
                for_you_btn = runner.detector.find_button_coordinate(
                    screen, r"^for you$", region=(0.04, 0.20, 0.60, 0.45)
                )
                if for_you_btn and step % 2 == 1:
                    runner.wda.tap(for_you_btn[0] * w, for_you_btn[1] * h)
                    return "Threads Feeds drawer: Tapping OCR 'For you'"
                runner.wda.tap(w * 0.95, h * 0.50)
                return "Threads Feeds drawer: Tapping right-edge feed peek to dismiss"
            if markers and "new_thread_composer" in markers:
                runner.wda.dismiss_keyboard()
                cancel_btn = runner.detector.find_button_coordinate(
                    screen, r"cancel|відміна|отмена", region=(0.0, 0.04, 0.35, 0.14)
                )
                if cancel_btn:
                    runner.wda.tap(cancel_btn[0] * w, cancel_btn[1] * h)
                else:
                    runner.wda.tap(w * 0.113, h * 0.093)
                return "Threads New thread: Tapping Cancel"
            self.ensure_bottom_bar_visible(runner.gesture, runner.device_manager, runner.detector)
            self._tap_home_tab(runner, runner.wda, w, h)
            return "Threads other_tab: Revealing bar & tapping Home tab"

        if state == "profile":
            runner.wda.dismiss_keyboard()
            if self.ensure_bottom_bar_visible(runner.gesture, runner.device_manager, runner.detector):
                self._tap_home_tab(runner, runner.wda, w, h)
                return "Threads profile: Tapping Home tab"
            runner.gesture.tap_profile_back()
            return "Threads creator profile: Tapping '< Back'"

        return None

    def post_restart_to_feed(self, runner: Any) -> None:
        self.prepare_session_feed(runner)

    @staticmethod
    def _has_compact_top_search_pill(screen_image: Any) -> bool:
        """
        Lightweight (~1ms) pixel check for Threads' compact inline top-bar Search pill
        at y ∈ [0.055, 0.095] (used when iOS collapses the large '< Search' nav bar).
        Distinguishes the rounded gray/light pill from a plain black header (~0.02 vs ~0.90).
        """
        if screen_image is None or not hasattr(screen_image, "size") or not hasattr(screen_image, "crop"):
            return False
        try:
            import numpy as np

            w, h = screen_image.size
            if w < 16 or h < 32:
                return False
            box = (int(w * 0.20), int(h * 0.055), int(w * 0.80), int(h * 0.095))
            crop = screen_image.crop(box).convert("L")
            arr = np.asarray(crop, dtype=np.float32)
            if arr.size == 0:
                return False
            dark_pill = float(np.mean((arr >= 20.0) & (arr <= 68.0)))
            light_pill = float(np.mean((arr >= 220.0) & (arr <= 248.0)))
            return max(dark_pill, light_pill) >= 0.50
        except Exception:
            return False

    def _find_search_pill_coord(self, screen_image: Any, detector: Any) -> Tuple[float, float]:
        """
        Locates the Threads Search input pill across both iOS navigation layouts:
        1. Expanded two-row layout: '< Search' title at y≈0.074, Search pill below at y≈0.132.
        2. Compact inline-header layout: '<' chevron + 'Q Search' pill on the same top row at y≈0.074
           (where y≈0.132 is the first suggested user profile!).
        """
        if screen_image is not None and detector is not None and hasattr(detector, "find_button_coordinate"):
            # Check expanded lower pill first so we don't tap the '< Search' title in two-row layout.
            lower_pill = detector.find_button_coordinate(
                screen_image, r"search|пошук|поиск", region=(0.08, 0.095, 0.85, 0.18)
            )
            if lower_pill:
                return (max(0.25, min(0.78, float(lower_pill[0]))), float(lower_pill[1]))

            # Check compact inline top-bar pill (x >= 0.11 excludes the '<' back chevron at x≈0.057).
            top_pill = detector.find_button_coordinate(
                screen_image, r"search|пошук|поиск", region=(0.11, 0.048, 0.85, 0.105)
            )
            if top_pill:
                return (max(0.25, min(0.78, float(top_pill[0]))), float(top_pill[1]))

        if self._has_compact_top_search_pill(screen_image):
            return (0.45, 0.074)
        return (0.45, 0.132)

    def perform_search_seeding(
        self,
        trainer: Any,
        client: Any,
        gesture: Any,
        term: str,
        videos_to_watch: int = 3,
        dwell_min_sec: float = 7.0,
        dwell_max_sec: float = 15.0,
        on_progress: Optional[Callable[[str], None]] = None,
        stop_checker: Optional[Callable[[], bool]] = None,
        device_manager: Optional[Any] = None,
        detector: Optional[Any] = None,
        recover_to_feed_fn: Optional[Callable[[], Tuple[bool, str]]] = None,
        video_handler: Optional[Callable[[int, int, str], Dict[str, Any]]] = None,
        periodic_guard: Optional[Callable[[], str]] = None,
        guard_every_min: int = 6,
        guard_every_max: int = 10,
        max_duration_sec: Optional[float] = None,
        post_swipe_pause_range: Tuple[float, float] = (0.7, 1.5),
        failure_reporter: Optional[Callable[..., Any]] = None,
    ) -> bool:
        """
        Closed-Loop OCR-Verified Threads Search Seeding:
        0. Ensure Threads is open and on clean feed (recover if on Thread detail / overlay).
        1. Reveal bottom/top bars (`ensure_bottom_bar_visible`) -> tap top-right Search icon -> verify `search`.
        2. Focus Search input pill (compact `y ≈ 0.074` or expanded `y ≈ 0.132`) -> type query -> verify via OCR.
        3. Submit search (`\\n` / keyboard Search) -> poll up to 5.0s for `search_video` (Top posts stream).
        4. Engage directly in the scrollable search post stream via `video_handler` (no 2-col tile tap!).
        5. Verified return to Home 'For You' feed (`feed`).
        """
        w, h = gesture.screen_width, gesture.screen_height
        last_captured_screen = None

        def notify(msg: str) -> None:
            logger.info(msg)
            if on_progress:
                try:
                    on_progress(msg)
                except Exception:
                    pass

        def should_stop() -> bool:
            return bool(stop_checker and stop_checker())

        def _report(
            step: str,
            summary: str,
            screen_image: Any = None,
            severity: str = "error",
            exception: Optional[BaseException] = None,
            capture_if_missing: bool = False,
        ) -> None:
            if not failure_reporter:
                return
            try:
                failure_reporter(
                    category="search_seeding_failed",
                    summary=summary,
                    severity=severity,
                    component="threads_driver",
                    step=step,
                    screen_image=screen_image if screen_image is not None else last_captured_screen,
                    exception=exception,
                    context={"term": term, "platform": "threads"},
                    capture_if_missing=capture_if_missing,
                )
            except Exception as rep_err:
                logger.debug(f"Threads search seeding failure report error: {rep_err}")

        from ...engine.niche_trainer import _matches_query_in_text

        try:
            if should_stop():
                return False

            # Step 0: App readiness & clean feed
            if device_manager and detector:
                screen = self._fresh_screen(device_manager)
                if not screen:
                    time.sleep(0.5)
                    screen = self._fresh_screen(device_manager)
                if not screen:
                    _report("step_0_screen_check", "Device screen not accessible before Threads search seeding.")
                    return False
                last_captured_screen = screen
                st, _ = detector.detect_screen_state(screen)
                if st not in ("feed", "search") and recover_to_feed_fn:
                    recovered, r_st = recover_to_feed_fn()
                    if not recovered:
                        _report(
                            "step_0_feed_guard",
                            f"Could not reach Threads Home feed from '{r_st}' before search.",
                            screen_image=screen,
                        )
                        return False

            # Step 1: Reveal bars & open Search via top-right magnifying glass
            notify(f"Opening Threads Search for '{term}'...")
            search_opened = False
            search_page_screen = None
            for attempt in range(1, 4):
                if should_stop():
                    return False

                if device_manager and detector:
                    self.ensure_bottom_bar_visible(gesture, device_manager, detector)
                    self._tap_search_icon(gesture, client, w, h)
                    t_end = time.time() + 2.8
                    while time.time() < t_end:
                        if should_stop():
                            return False
                        time.sleep(0.4)
                        post_screen = self._fresh_screen(device_manager)
                        if not post_screen:
                            continue
                        last_captured_screen = post_screen
                        st, _ = detector.detect_screen_state(post_screen)
                        is_srch, _ = detector.is_search_page_open(post_screen)
                        if st == "search" or is_srch:
                            notify("Threads Search landing verified open via OCR ✅")
                            search_opened = True
                            search_page_screen = post_screen
                            break
                    if search_opened:
                        break
                    notify(f"Threads search landing not confirmed on attempt {attempt}. Retrying...")
                else:
                    self._tap_search_icon(gesture, client, w, h)
                    time.sleep(1.0)
                    search_opened = True
                    break

            if not search_opened:
                notify("Failed to open Threads Search. Recovering to feed...")
                _report("step_1_open_search", f"Failed to open Threads search screen for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 2: Focus Search pill & type query
            query_verified = False
            confirmed_search_screen = None
            for attempt in range(1, 4):
                if should_stop():
                    return False
                notify(f"Typing Threads query '{term}' (attempt {attempt}/3)...")
                if device_manager and detector:
                    scr = search_page_screen if (attempt == 1 and search_page_screen is not None) else self._fresh_screen(device_manager)
                    if attempt > 1 and scr is not None:
                        cur_st, _ = detector.detect_screen_state(scr)
                        if cur_st in ("profile", "comments"):
                            notify(f"Drifted to Threads '{cur_st}' during query entry; tapping Back...")
                            gesture.tap_profile_back()
                            time.sleep(0.7)
                            scr = self._fresh_screen(device_manager)
                        elif cur_st == "feed":
                            notify("Drifted to Threads feed during query entry; reopening Search...")
                            self.ensure_bottom_bar_visible(gesture, device_manager, detector)
                            self._tap_search_icon(gesture, client, w, h)
                            time.sleep(0.8)
                            scr = self._fresh_screen(device_manager)
                        elif cur_st in ("more_sheet", "share"):
                            client.tap(w * 0.50, h * 0.14)
                            time.sleep(0.5)
                            scr = self._fresh_screen(device_manager)

                    pill_x, pill_y = self._find_search_pill_coord(scr, detector)
                    client.tap(pill_x * w, pill_y * h)
                    time.sleep(0.4)

                    client.send_keys(term)
                    time.sleep(0.6)

                    post_screen = self._fresh_screen(device_manager)
                    if post_screen:
                        last_captured_screen = post_screen
                        header_raw = detector.ocr.extract_header_text(post_screen) if hasattr(detector.ocr, "extract_header_text") else ""
                        header_text = header_raw if isinstance(header_raw, str) else ""
                        full_text = detector.ocr.extract_text(post_screen)
                        if _matches_query_in_text(term, f"{header_text} {full_text}"):
                            notify(f"Query '{term}' confirmed in Threads search bar ✅")
                            query_verified = True
                            confirmed_search_screen = post_screen
                            break
                        post_st, _ = detector.detect_screen_state(post_screen)
                        if post_st in ("search", "keyboard", "comment_input"):
                            client.send_keys("\b" * (len(term) + 3))
                            time.sleep(0.3)
                else:
                    client.tap(w * 0.45, h * 0.074)
                    time.sleep(0.3)
                    client.send_keys(term)
                    query_verified = True
                    break

            if not query_verified:
                _report("step_2_query_entry", f"Threads search query '{term}' not confirmed in search bar.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 3: Submit Search & wait for Top Posts stream (skeleton can take 3-8s)
            results_verified = False
            for attempt in range(1, 3):
                if should_stop():
                    return False
                notify(f"Submitting Threads search for '{term}' (attempt {attempt}/2)...")
                if device_manager and detector:
                    scr = confirmed_search_screen if (attempt == 1 and confirmed_search_screen is not None) else self._fresh_screen(device_manager)
                    already_loading = False
                    if attempt > 1 and scr is not None:
                        _is_srch, _srch_m = detector.is_search_page_open(scr)
                        already_loading = "search_results_loading" in (_srch_m or [])
                    if not already_loading:
                        kb_search = detector.find_button_coordinate(
                            scr, r"^search$", region=(0.75, 0.84, 0.99, 0.94)
                        ) if scr is not None else None
                        if kb_search:
                            client.tap(kb_search[0] * w, kb_search[1] * h)
                        else:
                            client.send_keys("\n")

                    t_end = time.time() + (7.5 if attempt == 1 else 5.0)
                    while time.time() < t_end:
                        if should_stop():
                            return False
                        time.sleep(0.55)
                        post_screen = self._fresh_screen(device_manager)
                        if not post_screen:
                            continue
                        last_captured_screen = post_screen
                        is_res, r_markers = detector.is_search_results_open(post_screen)
                        if is_res:
                            notify(f"Threads search results stream verified [{', '.join(r_markers[:2])}] ✅")
                            results_verified = True
                            break
                    if results_verified:
                        break
                else:
                    client.send_keys("\n")
                    time.sleep(2.5)
                    results_verified = True
                    break

            if not results_verified:
                _report("step_3_search_results", f"Threads search results stream failed to load for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # Step 4: Direct post-stream engagement loop (no 2-column thumbnail grid)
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
                        notify(f"Search block budget reached after {i} viewport(s) for '{term}'. Returning to feed...")
                        break
                    if periodic_guard and i > 0 and i >= next_guard_at:
                        if periodic_guard() == "captcha_halted":
                            halted_by_captcha = True
                            break
                        next_guard_at = i + random.randint(g_min, g_max)

                    notify(f"Threads Search '{term}': Post viewport {i + 1}/{videos_to_watch}")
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
                    if i < videos_to_watch - 1:
                        gesture.swipe_next_video()
                        time.sleep(random.uniform(1.0, 1.6))

            # Step 5: Verified return from Search Results back to Home 'For You' feed
            notify("Returning from Threads search to Home For You feed...")
            on_feed = False
            if device_manager and detector:
                has_back_fn = getattr(detector, "_has_top_back_chevron", None)
                for step in range(1, 9):
                    if should_stop():
                        return False
                    screen = self._fresh_screen(device_manager)
                    if not screen:
                        time.sleep(0.4)
                        continue
                    last_captured_screen = screen
                    st, step_markers = detector.detect_screen_state(screen)
                    still_has_back = bool(callable(has_back_fn) and has_back_fn(screen))
                    if st == "feed" and not still_has_back:
                        notify("Confirmed back on Threads For You feed ✅")
                        on_feed = True
                        break
                    if st == "other_tab" and step_markers and "feed_switcher" in step_markers:
                        fy_btn = detector.find_button_coordinate(
                            screen, r"^for you$", region=(0.04, 0.20, 0.60, 0.45)
                        )
                        if fy_btn:
                            client.tap(fy_btn[0] * w, fy_btn[1] * h)
                        else:
                            client.tap(w * 0.95, h * 0.50)
                    elif st in ("comment_input", "keyboard", "more_sheet", "share"):
                        client.dismiss_keyboard()
                        client.tap(w * 0.50, h * 0.14)
                    elif st in ("comments", "search_video", "search") or still_has_back:
                        client.dismiss_keyboard()
                        if step % 3 == 0:
                            self.ensure_bottom_bar_visible(gesture, device_manager, detector)
                            self._tap_home_tab(gesture, client, w, h)
                        else:
                            gesture.tap_profile_back()
                    else:
                        self.ensure_bottom_bar_visible(gesture, device_manager, detector)
                        self._tap_home_tab(gesture, client, w, h)
                    time.sleep(0.9)

                if not on_feed and recover_to_feed_fn:
                    recovered, _ = recover_to_feed_fn()
                    on_feed = recovered
            else:
                self._tap_home_tab(gesture, client, w, h)
                on_feed = True

            if not on_feed:
                _report(
                    "step_6_return_to_feed",
                    f"Threads search seeding for '{term}' could not confirm return to Home feed.",
                    severity="warning",
                )
            return on_feed

        except Exception as e:
            logger.warning(f"Threads search seeding error: {e}")
            _report(
                "exception",
                f"Threads search seeding exception for '{term}': {type(e).__name__}: {e}",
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
        """Extracts active Threads handle near the top-left of Profile screen (y <= 0.24)."""
        from ...engine.account_switcher import normalize_handle

        for text, cx, cy, _bw, _bh in observations:
            if float(cy) > 0.24 or float(cx) > 0.55:
                continue
            cleaned = re.sub(r"[•·▾⌄v]+$", "", str(text or "").strip()).strip()
            m = re.search(r"@?([A-Za-z0-9][A-Za-z0-9_.]{1,30})", cleaned)
            if m:
                cand = normalize_handle(m.group(1))
                if cand and cand not in self._NON_HANDLE_TOKENS:
                    return cand
        return None

    def find_profile_tab(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        return self.profile.coords.profile_tab

    def find_profile_dropdown(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        """Locates handle dropdown or top-right settings on Threads Profile."""
        for text, cx, cy, _bw, _bh in observations:
            if 0.11 <= float(cy) <= 0.19 and float(cx) <= 0.45:
                if re.search(r"[A-Za-z0-9_.]{3,}", str(text or "")):
                    return float(cx), float(cy)
        return 0.20, 0.146

    def return_to_feed_after_switch(self, switcher: Any, w: int, h: int) -> None:
        if switcher.recover_to_feed_fn:
            try:
                ok, _ = switcher.recover_to_feed_fn()
                if ok:
                    return
            except Exception as e:
                logger.debug(f"recover_to_feed_fn failed during Threads switch: {e}")
        hx, hy = self.profile.coords.home_tab
        switcher._tap(hx * w, hy * h)
        time.sleep(0.8)
