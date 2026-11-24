from difflib import SequenceMatcher
import logging
import re
import time
from typing import Any, Callable, List, Optional, Tuple
from PIL import Image

logger = logging.getLogger(__name__)


def normalize_handle(handle: str) -> str:
    """Normalizes a TikTok @handle for case-insensitive OCR comparison."""
    return re.sub(r"\s+", "", (handle or "").strip().lstrip("@")).lower()


class AccountSwitcher:
    """
    Automates TikTok's built-in Account Switcher on a physical iPhone using
    Apple Vision OCR observations and biometric taps.
    """

    PROFILE_LABELS = {"profile", "profil", "профиль", "профіль"}

    def __init__(
        self,
        device_manager: Any,
        gesture: Any,
        ocr: Any,
        detector: Any = None,
        ensure_app_open_fn: Optional[Callable[[], bool]] = None,
        recover_to_feed_fn: Optional[Callable[[], Tuple[bool, str]]] = None,
    ):
        self.device_manager = device_manager
        self.gesture = gesture
        self.ocr = ocr
        self.detector = detector
        self.ensure_app_open_fn = ensure_app_open_fn
        self.recover_to_feed_fn = recover_to_feed_fn

    def _capture_fresh_screen(self) -> Optional[Image.Image]:
        if hasattr(self.device_manager, "_last_screenshot_ts"):
            self.device_manager._last_screenshot_ts = 0.0
        return self.device_manager.get_screen()

    def _tap(self, x: float, y: float) -> bool:
        if hasattr(self.gesture, "tap_at"):
            return bool(self.gesture.tap_at(x, y))
        return bool(self.gesture.client.tap(x, y))

    def _sync_screen_size(self) -> Tuple[int, int]:
        try:
            w, h = self.device_manager.client.get_window_size()
            self.gesture.screen_width = w
            self.gesture.screen_height = h
            return int(w), int(h)
        except Exception:
            return int(getattr(self.gesture, "screen_width", 393)), int(getattr(self.gesture, "screen_height", 852))

    def detect_current_handle_from_observations(
        self, observations: List[Tuple[str, float, float, float, float]]
    ) -> Optional[str]:
        """Extracts the active @handle from pre-computed OCR observations of a Profile screen."""
        for text, _cx, cy, _bw, _bh in observations:
            if cy > 0.48:
                continue
            m = re.search(r"@([A-Za-z0-9_.]{2,32})", text)
            if m:
                return normalize_handle(m.group(1))
        return None

    def detect_current_handle(self, img: Image.Image) -> Optional[str]:
        """Extracts the active @handle from a Profile screen screenshot."""
        observations = self.ocr.extract_observations(img) or []
        return self.detect_current_handle_from_observations(observations)

    def find_profile_tab(self, observations: List[Tuple[str, float, float, float, float]]) -> Tuple[float, float]:
        """Finds normalized (x, y) coordinates of the bottom-right Profile tab."""
        for text, cx, cy, _bw, _bh in observations:
            if cy >= 0.86 and cx >= 0.72:
                cleaned = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ]", "", text).lower()
                if cleaned in self.PROFILE_LABELS:
                    return float(cx), float(cy)
        return 0.90, 0.94

    def find_account_in_sheet(
        self,
        observations: List[Tuple[str, float, float, float, float]],
        target_handle: str,
    ) -> Optional[Tuple[float, float]]:
        """
        Finds normalized (x, y) coordinates of target_handle inside TikTok's
        Switch Account bottom sheet (y > 0.25).
        """
        target = normalize_handle(target_handle)
        if not target:
            return None

        best_fuzzy: Optional[Tuple[float, float, float]] = None

        for text, cx, cy, _bw, _bh in observations:
            if cy <= 0.25:
                continue
            raw_tokens = re.findall(r"@?[A-Za-z0-9_.]{2,36}", text)
            for tok in raw_tokens:
                norm = normalize_handle(tok)
                if not norm:
                    continue
                if norm == target:
                    return float(cx), float(cy)
                if len(target) >= 4 and (tok.startswith("@") or len(norm) >= 4):
                    ratio = SequenceMatcher(None, norm, target).ratio()
                    if ratio >= 0.86:
                        if best_fuzzy is None or ratio > best_fuzzy[0]:
                            best_fuzzy = (ratio, float(cx), float(cy))

        if best_fuzzy is not None:
            return best_fuzzy[1], best_fuzzy[2]
        return None

    def _find_profile_dropdown_coords(
        self,
        observations: List[Tuple[str, float, float, float, float]],
    ) -> Tuple[float, float]:
        """Finds the top-center username dropdown button on the Profile screen."""
        for text, cx, cy, _bw, _bh in observations:
            if 0.04 <= cy <= 0.12 and 0.25 <= cx <= 0.75:
                if len(text.strip()) >= 2:
                    return float(cx), float(cy)
        return 0.50, 0.075

    def _return_to_fyp(self, w: int, h: int):
        if self.recover_to_feed_fn:
            try:
                ok, _state = self.recover_to_feed_fn()
                if ok:
                    return
            except Exception as e:
                logger.debug(f"recover_to_feed_fn failed during account switch: {e}")
        # Fallback: tap bottom-left Home tab
        self._tap(0.10 * w, 0.94 * h)
        time.sleep(0.8)

    def switch_to_account(self, target_handle: str, max_attempts: int = 2) -> Tuple[bool, str]:
        """
        Switches TikTok to target_handle via Profile -> username dropdown -> switcher sheet.
        Returns (success, message).
        """
        target = normalize_handle(target_handle)
        if not target:
            return False, "Target account handle is empty"

        for attempt in range(1, max_attempts + 1):
            if self.ensure_app_open_fn:
                self.ensure_app_open_fn()

            w, h = self._sync_screen_size()
            screen = self._capture_fresh_screen()
            if not screen:
                time.sleep(1.0)
                continue

            obs = self.ocr.extract_observations(screen) or []

            # Step 1: Check if already on Profile of target account, otherwise tap Profile tab
            current = self.detect_current_handle_from_observations(obs)
            if not current:
                px, py = self.find_profile_tab(obs)
                self._tap(px * w, py * h)
                time.sleep(1.4)
                profile_screen = self._capture_fresh_screen()
                if not profile_screen:
                    continue
                profile_obs = self.ocr.extract_observations(profile_screen) or []
                current = self.detect_current_handle_from_observations(profile_obs)
            else:
                profile_obs = obs

            if current and current == target:
                logger.info(f"Already signed into TikTok account @{target}")
                self._return_to_fyp(w, h)
                return True, f"Already on @{target}"

            # Step 2: Open Switch Account bottom sheet via top-center username dropdown
            dx, dy = self._find_profile_dropdown_coords(profile_obs)
            self._tap(dx * w, dy * h)
            time.sleep(1.2)

            # Step 3: Search sheet (up to 2 upward scrolls if needed)
            found_coords: Optional[Tuple[float, float]] = None
            for scroll_idx in range(3):
                sheet_screen = self._capture_fresh_screen()
                if not sheet_screen:
                    break
                sheet_obs = self.ocr.extract_observations(sheet_screen) or []
                found_coords = self.find_account_in_sheet(sheet_obs, target)
                if found_coords:
                    break
                if scroll_idx < 2:
                    self.gesture.client.drag_from_to(
                        0.50 * w,
                        0.82 * h,
                        0.50 * w,
                        0.55 * h,
                        duration_sec=0.35,
                    )
                    time.sleep(0.8)

            if found_coords:
                self._tap(found_coords[0] * w, found_coords[1] * h)
                time.sleep(3.5)
                self._return_to_fyp(w, h)
                logger.info(f"Successfully switched TikTok account to @{target}")
                return True, f"Switched to @{target}"

            # Dismiss switcher sheet safely before retrying or aborting
            self._tap(0.50 * w, 0.18 * h)
            time.sleep(0.6)
            logger.warning(f"[Attempt {attempt}/{max_attempts}] Account @{target} not found in switcher sheet")

        return False, f"Account @{target} not found in TikTok switcher"
