import logging
import random
import re
import time
from typing import Any, List, Optional, Tuple

from ..base import PlatformDriver
from .profile import TIKTOK_PROFILE

logger = logging.getLogger(__name__)


class TikTokDriver(PlatformDriver):
    """TikTok iOS driver preserving existing TikTok warming, OCR, and switching behavior."""

    profile = TIKTOK_PROFILE

    def create_detector(self, ocr: Any) -> Any:
        from ...vision.detector import ScreenDetector

        return ScreenDetector(ocr)

    def is_app_open(
        self, detector: Any, screen_image: Any, text: Optional[str] = None
    ) -> Tuple[bool, List[str]]:
        if text is not None:
            try:
                return detector.is_tiktok_open(screen_image, text=text)
            except TypeError:
                return detector.is_tiktok_open(screen_image)
        return detector.is_tiktok_open(screen_image)

    def perform_save(self, runner: Any) -> bool:
        runner.gesture.tap_bookmark_icon()
        return True

    def navigate_to_author_profile(self, runner: Any) -> Tuple[bool, Optional[Any]]:
        init_screen = runner.device_manager.get_screen()
        if not init_screen:
            return False, None

        st, _ = runner.detector.detect_screen_state(init_screen)
        if st == "profile":
            return True, init_screen

        runner._broadcast_status("Swiping left to open author profile...")
        runner.gesture.swipe_to_profile()
        time.sleep(random.uniform(1.2, 1.4))

        screen1 = runner._fresh_screen_img()
        if screen1:
            st1, _ = runner.detector.detect_screen_state(screen1)
            if st1 == "profile":
                return True, screen1

        runner._broadcast_status(
            "Swipe remained on feed (carousel/photo mode detected). Tapping author avatar fallback..."
        )
        logger.info("Swipe did not open profile (screen remained on feed). Tapping author avatar icon fallback...")
        time.sleep(1.0)

        curr_screen = screen1 or init_screen
        avatar_coords = runner.detector.find_author_avatar_coords(curr_screen) if curr_screen else None
        if avatar_coords and curr_screen:
            scale_x, scale_y = runner._get_screen_scale(curr_screen)
            runner.gesture.tap_author_avatar(x=avatar_coords[0] / scale_x, y=avatar_coords[1] / scale_y)
        else:
            runner.gesture.tap_author_avatar()
        time.sleep(1.4)

        screen2 = runner._fresh_screen_img()
        if screen2:
            st2, _ = runner.detector.detect_screen_state(screen2)
            if st2 == "profile":
                return True, screen2

        return False, screen2

    def recover_step_action(
        self, runner: Any, state: str, markers: List[str], screen: Any, step: int
    ) -> Optional[str]:
        # TikTok uses the standard ScreenDetector + SessionRunner recovery paths directly.
        return None

    def post_restart_to_feed(self, runner: Any) -> None:
        w, h = runner.gesture.screen_width, runner.gesture.screen_height
        time.sleep(2.0)
        runner.wda.tap(w * 0.10, h * 0.955)
        time.sleep(1.0)
        runner._tap_for_you_tab()
        time.sleep(1.2)

    def perform_search_seeding(self, trainer: Any, **kwargs) -> bool:
        return trainer._perform_tiktok_search_seeding(**kwargs)

    def detect_profile_handle(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Optional[str]:
        from ...engine.account_switcher import normalize_handle

        for text, _cx, cy, _bw, _bh in observations:
            if cy > 0.48:
                continue
            m = re.search(r"@([A-Za-z0-9_.]{2,32})", text)
            if m:
                return normalize_handle(m.group(1))
        return None

    def find_profile_tab(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        for text, cx, cy, _bw, _bh in observations:
            if cy >= 0.86 and cx >= 0.72:
                cleaned = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ]", "", text).lower()
                if cleaned in switcher.PROFILE_LABELS:
                    return float(cx), float(cy)
        return self.profile.coords.profile_tab

    def find_profile_dropdown(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        for text, cx, cy, _bw, _bh in observations:
            if 0.04 <= cy <= 0.12 and 0.25 <= cx <= 0.75:
                if len(text.strip()) >= 2:
                    return float(cx), float(cy)
        return 0.50, 0.075

    def return_to_feed_after_switch(self, switcher: Any, w: int, h: int) -> None:
        if switcher.recover_to_feed_fn:
            try:
                ok, _state = switcher.recover_to_feed_fn()
                if ok:
                    return
            except Exception as e:
                logger.debug(f"recover_to_feed_fn failed during account switch: {e}")
        switcher._tap(0.10 * w, 0.94 * h)
        time.sleep(0.8)
