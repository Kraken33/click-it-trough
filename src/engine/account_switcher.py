from difflib import SequenceMatcher
import logging
import re
import time
from typing import Any, Callable, List, Optional, Tuple
from PIL import Image

from ..platforms.base import normalize_platform
from ..platforms.registry import get_driver

logger = logging.getLogger(__name__)


def normalize_handle(handle: str) -> str:
    """Normalizes a social @handle for case-insensitive OCR comparison."""
    return re.sub(r"\s+", "", (handle or "").strip().lstrip("@")).lower()


class AccountSwitcher:
    """
    Automates built-in Account Switchers (TikTok or Instagram) on a physical iPhone
    using Apple Vision OCR observations and biometric taps.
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
        platform: str = "tiktok",
        failure_reporter: Optional[Callable[..., Any]] = None,
    ):
        self.device_manager = device_manager
        self.gesture = gesture
        self.ocr = ocr
        self.detector = detector
        self.ensure_app_open_fn = ensure_app_open_fn
        self.recover_to_feed_fn = recover_to_feed_fn
        self.platform = normalize_platform(platform)
        self.driver = get_driver(self.platform)
        self.failure_reporter = failure_reporter

    def set_platform(self, platform: str) -> None:
        """Switches active platform profile for account detection and navigation."""
        self.platform = normalize_platform(platform)
        self.driver = get_driver(self.platform)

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
            if w > h > 0:
                w, h = h, w
            self.gesture.screen_width = w
            self.gesture.screen_height = h
            return int(w), int(h)
        except Exception:
            return int(getattr(self.gesture, "screen_width", 393)), int(getattr(self.gesture, "screen_height", 852))

    def detect_current_handle_from_observations(
        self, observations: List[Tuple[str, float, float, float, float]]
    ) -> Optional[str]:
        """Extracts the active @handle from pre-computed OCR observations of a Profile screen."""
        return self.driver.detect_profile_handle(self, observations)

    def detect_current_handle(self, img: Image.Image) -> Optional[str]:
        """Extracts the active @handle from a Profile screen screenshot."""
        observations = self.ocr.extract_observations(img) or []
        return self.detect_current_handle_from_observations(observations)

    def find_profile_tab(self, observations: List[Tuple[str, float, float, float, float]]) -> Tuple[float, float]:
        """Finds normalized (x, y) coordinates of the bottom-right Profile tab."""
        return self.driver.find_profile_tab(self, observations)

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

        min_y = float(getattr(self.driver, "account_sheet_min_y", 0.25))
        for text, cx, cy, _bw, _bh in observations:
            if cy <= min_y:
                continue
            raw_tokens = re.findall(r"@?[A-Za-z0-9_.]{2,36}", text)
            # Also consider whitespace-collapsed full line when OCR inserts a space
            # inside a handle (e.g. "edmos 3d" -> "edmos3d").
            stripped = (text or "").strip()
            candidates = list(raw_tokens)
            if stripped and re.fullmatch(r"@?[A-Za-z0-9_.\s]{2,40}", stripped):
                collapsed = normalize_handle(stripped)
                if collapsed and collapsed not in [normalize_handle(t) for t in candidates]:
                    candidates.append(collapsed)

            for tok in candidates:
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
        """Finds the username dropdown button on the Profile screen."""
        return self.driver.find_profile_dropdown(self, observations)

    def _return_to_fyp(self, w: int, h: int):
        self.driver.return_to_feed_after_switch(self, w, h)

    def switch_to_account(self, target_handle: str, max_attempts: int = 2) -> Tuple[bool, str]:
        """
        Switches account via Profile -> username dropdown -> switcher sheet.
        Returns (success, message).
        """
        target = normalize_handle(target_handle)
        platform_name = self.driver.profile.display_name
        if not target:
            return False, "Target account handle is empty"

        last_screen = None
        app_open_failures = 0
        for attempt in range(1, max_attempts + 1):
            if self.ensure_app_open_fn:
                opened = self.ensure_app_open_fn()
                if opened is False:
                    app_open_failures += 1
                    logger.warning(
                        f"[Attempt {attempt}/{max_attempts}] {platform_name} could not be verified open before switching to @{target}; skipping blind taps."
                    )
                    time.sleep(1.0)
                    continue

            w, h = self._sync_screen_size()
            screen = self._capture_fresh_screen()
            if screen is not None:
                last_screen = screen
            if not screen:
                time.sleep(1.0)
                continue

            obs = self.ocr.extract_observations(screen) or []

            # Step 0: If app is stuck on a sub-screen without the bottom tab bar
            # (e.g. Search Reel with "Add comment...", comments drawer, modal, LIVE),
            # recover to the main feed first so the Profile tab is actually reachable.
            current = self.detect_current_handle_from_observations(obs)
            if not current and self.detector is not None and self.recover_to_feed_fn is not None:
                try:
                    raw_text = " ".join(o[0] for o in obs if o and o[0])
                    state, _markers = self.detector.classify_screen_state(raw_text, obs)
                    if state in ("search_video", "comments", "comment_input", "live", "ad_page", "popup", "keyboard"):
                        logger.info(
                            f"AccountSwitcher detected '{state}' before Profile tap; recovering to feed first..."
                        )
                        self.recover_to_feed_fn()
                        time.sleep(0.8)
                        recovered_screen = self._capture_fresh_screen()
                        if recovered_screen is not None:
                            last_screen = recovered_screen
                            obs = self.ocr.extract_observations(recovered_screen) or []
                            current = self.detect_current_handle_from_observations(obs)
                except Exception as e:
                    logger.debug(f"Pre-switch screen state check skipped: {e}")

            # Step 1: Check if already on Profile of target account, otherwise tap Profile tab
            if not current:
                px, py = self.find_profile_tab(obs)
                self._tap(px * w, py * h)
                time.sleep(1.4)
                profile_screen = self._capture_fresh_screen()
                if profile_screen is not None:
                    last_screen = profile_screen
                if not profile_screen:
                    continue
                profile_obs = self.ocr.extract_observations(profile_screen) or []
                current = self.detect_current_handle_from_observations(profile_obs)
                # Fallback: if Profile tap didn't land on a Profile screen, recover to feed and retry once
                if not current and self.recover_to_feed_fn is not None:
                    logger.info("Profile handle not detected after Profile tab tap; recovering to feed and retrying Profile tap...")
                    self.recover_to_feed_fn()
                    time.sleep(0.8)
                    feed_screen = self._capture_fresh_screen()
                    if feed_screen is not None:
                        last_screen = feed_screen
                        feed_obs = self.ocr.extract_observations(feed_screen) or []
                        px2, py2 = self.find_profile_tab(feed_obs)
                        self._tap(px2 * w, py2 * h)
                        time.sleep(1.4)
                        profile_screen = self._capture_fresh_screen()
                        if profile_screen is not None:
                            last_screen = profile_screen
                            profile_obs = self.ocr.extract_observations(profile_screen) or []
                            current = self.detect_current_handle_from_observations(profile_obs)
            else:
                profile_obs = obs

            if current and current == target:
                logger.info(f"Already signed into {platform_name} account @{target}")
                self._return_to_fyp(w, h)
                return True, f"Already on @{target}"

            # Step 2: Open Switch Account bottom sheet via username dropdown
            dx, dy = self._find_profile_dropdown_coords(profile_obs)
            self._tap(dx * w, dy * h)
            time.sleep(1.2)

            # Step 3: Search sheet (up to 2 upward scrolls if needed)
            found_coords: Optional[Tuple[float, float]] = None
            for scroll_idx in range(3):
                sheet_screen = self._capture_fresh_screen()
                if sheet_screen is not None:
                    last_screen = sheet_screen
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
                logger.info(f"Successfully switched {platform_name} account to @{target}")
                return True, f"Switched to @{target}"

            # Dismiss switcher sheet safely before retrying or aborting
            self._tap(0.50 * w, 0.18 * h)
            time.sleep(0.6)
            logger.warning(f"[Attempt {attempt}/{max_attempts}] Account @{target} not found in switcher sheet")

        if app_open_failures >= max_attempts:
            return False, f"Could not open {platform_name} before switching to @{target}"

        if self.failure_reporter:
            try:
                self.failure_reporter(
                    category="account_switch_failed",
                    summary=f"Account @{target} not found in {platform_name} switcher after {max_attempts} attempt(s).",
                    severity="error",
                    component="account_switcher",
                    step="find_account_in_sheet",
                    screen_image=last_screen,
                    context={
                        "target_handle": target,
                        "platform": self.platform,
                        "max_attempts": max_attempts,
                    },
                )
            except Exception as e:
                logger.debug(f"AccountSwitcher failure report error: {e}")

        return False, f"Account @{target} not found in {platform_name} switcher"
