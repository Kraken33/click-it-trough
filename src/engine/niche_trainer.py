from difflib import SequenceMatcher
import logging
import random
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from ..bridge.wda_client import WDAClient
from ..physics.gesture import BiometricGestureEngine
from ..platforms.base import normalize_platform
from ..platforms.registry import get_driver

logger = logging.getLogger(__name__)


def _fresh_screen(device_manager: Any):
    """Fetches a fresh device screenshot, bypassing the 1.0s mirror cache when supported."""
    try:
        return device_manager.get_screen(force_fresh=True)
    except TypeError:
        return device_manager.get_screen()


def _matches_query_in_text(term: str, ocr_text: str) -> bool:
    """
    Verifies whether typed search query appears in OCR text, supporting Unicode/Cyrillic
    tokens and minor OCR/keyboard autocorrect character deviations.
    """
    term_clean = (term or "").lower().strip()
    text_lower = (ocr_text or "").lower()
    if not term_clean or not text_lower:
        return False

    if term_clean in text_lower:
        return True

    tokens = [t for t in re.findall(r"[^\W_]+", term_clean, flags=re.UNICODE) if len(t) >= 3]
    if any(token in text_lower for token in tokens):
        return True

    words = re.findall(r"[^\W_]+", text_lower, flags=re.UNICODE)
    for token in tokens:
        if len(token) < 4:
            continue
        for word in words:
            if SequenceMatcher(None, token, word).ratio() >= 0.78:
                return True
    return False


_SEARCH_BAR_CHROME_TOKENS = {
    "search",
    "suchen",
    "поиск",
    "пошук",
    "cancel",
    "abbrechen",
    "отмена",
    "відміна",
    "ask",
}


def _extract_search_bar_text(detector: Any, image: Any) -> Optional[str]:
    """
    Extracts OCR text strictly inside TikTok's top search input pill
    (x in [0.10, 0.78], y in [0.04, 0.125]), excluding surrounding buttons.
    Returns None if structured OCR observations are unavailable.
    """
    ocr = getattr(detector, "ocr", None)
    if ocr is None or not hasattr(ocr, "extract_observations"):
        return None
    try:
        obs = ocr.extract_observations(image)
    except Exception:
        return None
    if not isinstance(obs, (list, tuple)) or not obs:
        return None

    bar_items: List[Tuple[float, str]] = []
    for item in obs:
        if not isinstance(item, (list, tuple)) or len(item) < 5:
            continue
        txt, cx, cy = str(item[0] or "").strip(), float(item[1]), float(item[2])
        if not txt:
            continue
        if 0.10 <= cx <= 0.78 and 0.04 <= cy <= 0.125:
            if txt.lower() in _SEARCH_BAR_CHROME_TOKENS:
                continue
            bar_items.append((cx, txt))

    bar_items.sort(key=lambda pair: pair[0])
    return " ".join(txt for _, txt in bar_items).strip()


def _is_search_bar_polluted(term: str, bar_text: str) -> bool:
    """
    Returns True if the search bar contains unexpected foreign text alongside `term`
    (for example, a pre-filled TikTok trending suggestion like 'Antropic Rekord-IPO'
    concatenated with the intended seed term).
    """
    term_clean = (term or "").lower().strip()
    bar_clean = (bar_text or "").lower().strip()
    if not term_clean or not bar_clean:
        return False

    # Remove direct occurrence of the full query first (catches glued prefixes like "IPOвнж")
    remainder = bar_clean.replace(term_clean, " ")
    term_tokens = [
        t for t in re.findall(r"[^\W_]+", term_clean, flags=re.UNICODE) if len(t) >= 2
    ]
    rem_tokens = [
        t for t in re.findall(r"[^\W_]+", remainder, flags=re.UNICODE) if len(t) >= 2
    ]

    foreign_tokens: List[str] = []
    for tok in rem_tokens:
        if tok in _SEARCH_BAR_CHROME_TOKENS:
            continue
        matched = False
        for t_tok in term_tokens:
            if tok == t_tok:
                matched = True
                break
            if len(tok) >= 3 and len(t_tok) >= 3:
                if SequenceMatcher(None, tok, t_tok).ratio() >= 0.72:
                    matched = True
                    break
        if not matched:
            foreign_tokens.append(tok)

    if any(len(tok) >= 3 for tok in foreign_tokens):
        return True
    if sum(len(tok) for tok in foreign_tokens) >= 4:
        return True
    return False


class NicheTrainer:
    """
    Evaluates video relevance to the target niche and performs search seeding
    to train TikTok or Instagram recommendation algorithm vectors.
    """

    def __init__(
        self,
        target_keywords: List[str],
        seed_terms: List[str],
        platform: str = "tiktok",
    ):
        self.target_keywords = [k.lower().strip() for k in target_keywords]
        self.seed_terms = seed_terms
        self.platform = normalize_platform(platform)

    def evaluate_relevance(self, text: str) -> Tuple[float, List[str]]:
        """
        Calculates a relevance score (0.0 to 1.0) and identifies matching niche keywords.
        Checks both raw text and normalized alphanumeric text (handling dashes, hashtags, spaces).
        """
        if not text:
            return 0.0, []

        lowered = text.lower()
        normalized = re.sub(r"[\W_]+", "", lowered, flags=re.UNICODE)

        matched = []
        for kw in self.target_keywords:
            clean_kw = re.sub(r"[\W_]+", "", kw, flags=re.UNICODE)
            if kw in lowered or (clean_kw and clean_kw in normalized):
                if kw not in matched:
                    matched.append(kw)

        if not matched:
            return 0.0, []

        # Score increases with more keyword hits, up to 1.0
        score = min(1.0, 0.4 + (len(matched) * 0.2))
        return score, matched

    def perform_search_seeding(
        self,
        client: WDAClient,
        gesture: BiometricGestureEngine,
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
        platform: Optional[str] = None,
        failure_reporter: Optional[Callable[..., Any]] = None,
    ) -> bool:
        """
        Closed-Loop OCR-Verified Search Seeding routed via the active platform driver.
        """
        active_platform = normalize_platform(platform or self.platform)
        driver = get_driver(active_platform)
        return driver.perform_search_seeding(
            self,
            client=client,
            gesture=gesture,
            term=term,
            videos_to_watch=videos_to_watch,
            dwell_min_sec=dwell_min_sec,
            dwell_max_sec=dwell_max_sec,
            on_progress=on_progress,
            stop_checker=stop_checker,
            device_manager=device_manager,
            detector=detector,
            recover_to_feed_fn=recover_to_feed_fn,
            video_handler=video_handler,
            periodic_guard=periodic_guard,
            guard_every_min=guard_every_min,
            guard_every_max=guard_every_max,
            max_duration_sec=max_duration_sec,
            post_swipe_pause_range=post_swipe_pause_range,
            failure_reporter=failure_reporter,
        )

    def _perform_tiktok_search_seeding(
        self,
        client: WDAClient,
        gesture: BiometricGestureEngine,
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
        Closed-Loop OCR-Verified Search Seeding:
        Executes a niche search on TikTok to prime the recommendation algorithm.
        Every state transition is verified with OCR & visual motion checks:
        0. Pre-check: Ensure TikTok is active and on clean FYP feed (recover if needed).
        1. Locate and tap search icon -> verify search screen active.
        2. Focus search input and type query -> verify query tokens visible in search field.
        3. Tap search button -> verify search results loaded.
        4. Tap top video result -> verify full-screen video active & playing.
        5. Watch seed videos with natural dwell, likes, and verified swipes.
        6. Step-by-step verified back navigation to FYP (with recover_to_feed fallback).
        """
        w, h = gesture.screen_width, gesture.screen_height

        def _coord_str(x: Any, y: Any) -> str:
            try:
                return f"({float(x):.1f}, {float(y):.1f})"
            except Exception:
                return f"({x}, {y})"

        def _diff_str(diff: Any) -> str:
            try:
                return f"{float(diff):.1f}%"
            except Exception:
                return f"{diff}%"

        def notify(msg: str):
            logger.info(msg)
            if on_progress:
                try:
                    on_progress(msg)
                except Exception:
                    pass

        def should_stop() -> bool:
            return bool(stop_checker and stop_checker())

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
                ctx = {"term": term, "platform": "tiktok"}
                if extra_ctx:
                    ctx.update(extra_ctx)
                failure_reporter(
                    category="search_seeding_failed",
                    summary=summary,
                    severity=severity,
                    component="niche_trainer",
                    step=step,
                    screen_image=screen_image if screen_image is not None else last_captured_screen,
                    exception=exception,
                    context=ctx,
                    capture_if_missing=capture_if_missing,
                )
            except Exception as rep_err:
                logger.debug(f"Search seeding failure report error: {rep_err}")

        try:
            if should_stop():
                notify("Search seeding cancelled.")
                return False

            # ---------------------------------------------------------
            # Step 0: Initial App Readiness & FYP State Verification
            # ---------------------------------------------------------
            current_feed_screen = None
            if device_manager and detector:
                screen = device_manager.get_screen()
                if not screen:
                    time.sleep(0.6)
                    screen = _fresh_screen(device_manager)

                if not screen:
                    notify("Device screen not accessible. Aborting search seeding.")
                    _report("step_0_screen_check", "Device screen not accessible before search seeding.")
                    return False

                last_captured_screen = screen
                is_home, _ = detector.is_homescreen_open(screen)
                is_open, _ = detector.is_tiktok_open(screen)
                if is_home or not is_open:
                    notify("Device is on homescreen or TikTok not in foreground. Relaunching TikTok...")
                    if recover_to_feed_fn:
                        recovered, r_st = recover_to_feed_fn()
                        if not recovered:
                            notify(f"Could not reach TikTok FYP feed from '{r_st}'. Aborting search seeding.")
                            _report(
                                "step_0_relaunch_recover",
                                f"Could not reach TikTok FYP feed from '{r_st}'.",
                                screen_image=screen,
                                extra_ctx={"recovered_state": r_st},
                            )
                            return False
                        screen = _fresh_screen(device_manager)
                        if screen is not None:
                            last_captured_screen = screen
                    else:
                        notify("TikTok not active and no recovery function provided. Aborting.")
                        _report("step_0_app_inactive", "TikTok not active and no recovery function provided.", screen_image=screen)
                        return False

                # Ensure clean FYP before initiating search (reuses screen + cached OCR)
                if screen:
                    st, _ = detector.detect_screen_state(screen)
                    if st != "feed" and not detector.is_feed_navigation_visible(screen):
                        notify(f"Pre-seeding guard: Current screen '{st}' is not FYP feed. Recovering...")
                        if recover_to_feed_fn:
                            recovered, _ = recover_to_feed_fn()
                            if not recovered:
                                notify("Failed to recover to clean FYP feed. Aborting search seeding.")
                                _report("step_0_feed_guard", f"Failed to recover from '{st}' to clean FYP feed.", screen_image=screen)
                                return False
                            screen = _fresh_screen(device_manager)
                            if screen is not None:
                                last_captured_screen = screen
                current_feed_screen = screen

            # ---------------------------------------------------------
            # Step 1: Open Search (Up to 3 retries with OCR verification)
            # ---------------------------------------------------------
            notify(f"Opening TikTok Search for '{term}'...")
            search_opened = False
            search_page_screen = None

            for attempt in range(1, 4):
                if should_stop():
                    notify("Search seeding stopped by user.")
                    return False

                if device_manager and detector:
                    screen = current_feed_screen if (attempt == 1 and current_feed_screen is not None) else _fresh_screen(device_manager)
                    search_coord = detector.find_button_coordinate(
                        screen, r"search|пошук|поиск", region=(0.75, 0.03, 1.0, 0.15)
                    ) if screen else None

                    if search_coord:
                        s_x, s_y = search_coord[0] * w, search_coord[1] * h
                        notify(f"Tapping OCR search icon at {_coord_str(s_x, s_y)} (attempt {attempt}/3)...")
                    else:
                        s_x = w * random.uniform(0.92, 0.94)
                        s_y = h * random.uniform(0.073, 0.081)
                        notify(f"Tapping search icon area at {_coord_str(s_x, s_y)} (attempt {attempt}/3)...")

                    client.tap(s_x, s_y)

                    # Poll up to 2.8s for search screen transition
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
                        if is_srch:
                            notify(f"Search screen verified open via OCR [{', '.join(markers[:2]) if markers else 'search_active'}] ✅")
                            search_opened = True
                            search_page_screen = post_screen
                            break
                        st, _ = detector.detect_screen_state(post_screen)
                        cancel_coord = detector.find_button_coordinate(
                            post_screen, r"cancel|отмена|відміна|abbrechen", region=(0.60, 0.02, 1.0, 0.15)
                        )
                        if st == "search" or cancel_coord:
                            notify("Search screen verified open via OCR [search_active] ✅")
                            search_opened = True
                            search_page_screen = post_screen
                            break

                    if search_opened:
                        break
                    notify(f"Search screen not confirmed on attempt {attempt}. Retrying tap...")
                else:
                    s_x = w * random.uniform(0.92, 0.94)
                    s_y = h * random.uniform(0.073, 0.081)
                    client.tap(s_x, s_y)
                    time.sleep(random.uniform(1.2, 1.6))
                    search_opened = True
                    break

            if not search_opened:
                notify("Failed to open search screen after 3 attempts. Aborting search seeding...")
                _report("step_1_open_search", f"Failed to open TikTok search screen for '{term}' after 3 attempts.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # ---------------------------------------------------------
            # Step 2: Focus, Clear & Type Search Query (Up to 3 retries)
            # ---------------------------------------------------------
            query_verified = False
            confirmed_search_screen = None

            def _clear_tiktok_search_input(existing_len: int = 0, aggressive: bool = False) -> None:
                cleared_via_wda = False
                if hasattr(client, "clear_active_input"):
                    try:
                        cleared_via_wda = bool(client.clear_active_input())
                    except Exception:
                        cleared_via_wda = False

                if aggressive:
                    # Tap TikTok's inline clear (x) icon inside the right side of the search pill,
                    # then place cursor at the right end and send generous backspaces.
                    client.tap(w * 0.755, h * 0.078)
                    time.sleep(0.2)
                    client.tap(w * 0.68, h * 0.078)
                    time.sleep(0.15)
                    client.send_keys("\b" * max(40, existing_len + 10))
                    time.sleep(0.25)
                elif not cleared_via_wda:
                    # Fallback when WDA native /clear is unavailable or failed:
                    # tap near the right end of the input pill so cursor lands after any pre-filled text.
                    client.tap(w * 0.68, h * 0.078)
                    time.sleep(0.15)
                    client.send_keys("\b" * max(35, existing_len + 10))
                    time.sleep(0.2)

            for attempt in range(1, 4):
                if should_stop():
                    notify("Search seeding stopped by user.")
                    return False

                notify(f"Typing query: '{term}' (attempt {attempt}/3)...")
                if device_manager and detector:
                    screen = search_page_screen if (attempt == 1 and search_page_screen is not None) else _fresh_screen(device_manager)
                    # Focus strictly inside the search input pill (never overlapping the right-hand Search submit button)
                    input_coord = detector.find_button_coordinate(
                        screen, r"search|пошук|поиск|suchen", region=(0.14, 0.04, 0.68, 0.13)
                    ) if screen else None

                    if (
                        isinstance(input_coord, (tuple, list))
                        and len(input_coord) >= 2
                        and isinstance(input_coord[0], (int, float))
                        and isinstance(input_coord[1], (int, float))
                        and 0.14 <= input_coord[0] <= 0.68
                        and 0.04 <= input_coord[1] <= 0.13
                    ):
                        client.tap(input_coord[0] * w, input_coord[1] * h)
                    else:
                        client.tap(w * 0.40, h * 0.078)
                    time.sleep(0.25)

                    # Always clear any pre-filled trending suggestion or leftover text before typing
                    pre_bar_text = _extract_search_bar_text(detector, screen) if screen else None
                    _clear_tiktok_search_input(
                        existing_len=len(pre_bar_text or ""),
                        aggressive=False,
                    )

                    client.send_keys(term)
                    time.sleep(0.6)

                    # OCR verification of query text in search bar (rejecting foreign pre-filled text)
                    post_screen = _fresh_screen(device_manager)
                    if post_screen:
                        last_captured_screen = post_screen
                        bar_text = _extract_search_bar_text(detector, post_screen)
                        if bar_text is not None:
                            has_term = _matches_query_in_text(term, bar_text)
                            polluted = _is_search_bar_polluted(term, bar_text)
                            if has_term and not polluted:
                                notify(f"Query '{term}' confirmed in search bar via OCR ✅")
                                query_verified = True
                                confirmed_search_screen = post_screen
                                break
                            elif polluted:
                                notify(
                                    f"Search bar polluted ('{bar_text}' vs '{term}'). Clearing and retrying..."
                                )
                                _clear_tiktok_search_input(existing_len=len(bar_text), aggressive=True)
                                continue
                            else:
                                notify(f"Query '{term}' not detected in search bar. Clearing and retrying...")
                                _clear_tiktok_search_input(existing_len=max(len(bar_text), len(term)), aggressive=True)
                                continue

                        header_text = ""
                        if hasattr(detector.ocr, "extract_header_text"):
                            header_raw = detector.ocr.extract_header_text(post_screen)
                            if isinstance(header_raw, str):
                                header_text = header_raw
                        full_text = detector.ocr.extract_text(post_screen)
                        combined_text = f"{header_text} {full_text}".strip()
                        if _matches_query_in_text(term, combined_text):
                            notify(f"Query '{term}' confirmed in search bar via OCR ✅")
                            query_verified = True
                            confirmed_search_screen = post_screen
                            break
                        else:
                            notify(f"Query '{term}' not detected in search bar. Clearing and retrying...")
                            client.send_keys("\b" * (len(term) + 3))
                            time.sleep(0.3)
                else:
                    client.send_keys(term)
                    time.sleep(random.uniform(0.6, 0.9))
                    query_verified = True
                    break

            if not query_verified:
                notify(f"Query entry for '{term}' failed after 3 attempts. Aborting search seeding...")
                _report("step_2_query_entry", f"Search query '{term}' not confirmed in search bar after 3 attempts.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # ---------------------------------------------------------
            # Step 3: Execute Search (Up to 3 retries with OCR verification)
            # ---------------------------------------------------------
            results_verified = False

            for attempt in range(1, 4):
                if should_stop():
                    notify("Search seeding stopped by user.")
                    return False

                notify(f"Executing search for '{term}' (attempt {attempt}/3)...")
                if device_manager and detector:
                    screen = confirmed_search_screen if (attempt == 1 and confirmed_search_screen is not None) else _fresh_screen(device_manager)
                    search_btn_coord = detector.find_button_coordinate(
                        screen, r"search|пошук|поиск|suchen", region=(0.78, 0.04, 0.98, 0.14)
                    ) if screen else None

                    if search_btn_coord:
                        sb_x, sb_y = search_btn_coord[0] * w, search_btn_coord[1] * h
                    else:
                        sb_x = w * random.uniform(0.90, 0.93)
                        sb_y = h * random.uniform(0.078, 0.086)

                    client.tap(sb_x, sb_y)

                    # Poll up to 3.5s for search results page
                    t_end = time.time() + 3.5
                    while time.time() < t_end:
                        if should_stop():
                            return False
                        time.sleep(0.4)
                        post_screen = _fresh_screen(device_manager)
                        if not post_screen:
                            continue
                        last_captured_screen = post_screen
                        is_results, markers = detector.is_search_results_open(post_screen)
                        if is_results:
                            notify(f"Search results page verified via OCR [{', '.join(markers[:2])}] ✅")
                            results_verified = True
                            break

                    if results_verified:
                        break
                    notify(f"Search results not confirmed on attempt {attempt}. Retrying submit...")
                else:
                    sb_x = w * random.uniform(0.90, 0.93)
                    sb_y = h * random.uniform(0.078, 0.086)
                    client.tap(sb_x, sb_y)
                    time.sleep(random.uniform(2.0, 2.8))
                    results_verified = True
                    break

            if not results_verified:
                notify(f"Search results failed to load for '{term}'. Aborting search seeding...")
                _report("step_3_search_results", f"TikTok search results failed to load for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # ---------------------------------------------------------
            # Step 4: Open Top Video Result (Up to 3 retries with OCR & Motion)
            # ---------------------------------------------------------
            video_opened = False
            tile_slots = [
                (0.22, 0.30, 0.28, 0.35),  # Top-left video tile
                (0.70, 0.78, 0.28, 0.35),  # Top-right video tile
                (0.22, 0.30, 0.60, 0.68),  # Second-row left video tile
            ]

            for attempt in range(1, 4):
                if should_stop():
                    notify("Search seeding stopped by user.")
                    return False

                notify(f"Opening top video for '{term}' (attempt {attempt}/3)...")
                tx_min, tx_max, ty_min, ty_max = tile_slots[(attempt - 1) % len(tile_slots)]
                if device_manager and detector:
                    tile_x = w * random.uniform(tx_min, tx_max)
                    tile_y = h * random.uniform(ty_min, ty_max)
                    client.tap(tile_x, tile_y)

                    time.sleep(1.2)
                    post_screen = _fresh_screen(device_manager)
                    if post_screen:
                        last_captured_screen = post_screen
                        is_video, v_markers = detector.is_search_video_open(post_screen)
                        if is_video:
                            notify(f"Top video confirmed open & playing (markers: {v_markers}) ✅")
                            video_opened = True
                            break

                        # Never confirm via motion fallback if still on search results list / profile / search input
                        still_on_list = (
                            detector.is_search_results_open(post_screen)[0]
                            or detector.is_search_page_open(post_screen)[0]
                            or detector.is_profile_page_open(post_screen)[0]
                        )
                        if not still_on_list and hasattr(detector, "detect_screen_state_fast"):
                            fast_post = detector.detect_screen_state_fast(post_screen)
                            if fast_post is not None and fast_post.state in ("search", "ad_page", "profile", "keyboard"):
                                still_on_list = True

                        if still_on_list:
                            notify(f"Still on TikTok search results list after attempt {attempt}. Retrying next video tile...")
                            continue

                        # Visual motion fallback check (pure pixel diff, no extra OCR)
                        time.sleep(0.4)
                        motion_frame = _fresh_screen(device_manager)
                        if motion_frame:
                            if detector.is_search_results_open(motion_frame)[0]:
                                notify(f"Motion frame still on TikTok search results list (attempt {attempt}). Retrying...")
                                continue
                            diff, changed = detector.compute_visual_difference(
                                post_screen, motion_frame, min_diff=0.05
                            )
                            if changed:
                                notify(f"Top video confirmed open & playing (motion diff: {_diff_str(diff)}) ✅")
                                video_opened = True
                                break

                    notify(f"Top video did not confirm open on attempt {attempt}. Retrying tap...")
                else:
                    client.tap(w * random.uniform(tx_min, tx_max), h * random.uniform(ty_min, ty_max))
                    time.sleep(random.uniform(1.8, 2.4))
                    video_opened = True
                    break

            if not video_opened:
                notify(f"Failed to open video from search results for '{term}'. Aborting to FYP...")
                _report("step_4_open_video", f"Failed to open top video from TikTok search results for '{term}'.")
                if recover_to_feed_fn:
                    recover_to_feed_fn()
                return False

            # ---------------------------------------------------------
            # Step 5: Watch Seed Videos with Organic Engagement (or Legacy Fallback)
            # ---------------------------------------------------------
            halted_by_captcha = False
            if video_handler is not None:
                block_start = time.time()
                g_min = max(1, min(guard_every_min, guard_every_max))
                g_max = max(g_min, max(guard_every_min, guard_every_max))
                next_guard_at = random.randint(g_min, g_max)

                for i in range(videos_to_watch):
                    if should_stop():
                        notify("Search seeding stopped by user.")
                        return False
                    if max_duration_sec and i > 0 and (time.time() - block_start) >= max_duration_sec:
                        notify(f"Search block budget reached after {i} video(s) for '{term}'. Returning to feed...")
                        break

                    # Fast ~15ms pixel-only visual guard: catch comments/keyboard/sheet/search-list/ad-page overlays
                    if (
                        device_manager
                        and detector
                        and getattr(detector, "_visual_mode", "ocr_only") != "ocr_only"
                        and hasattr(detector, "detect_screen_state_fast")
                    ):
                        cur_screen = _fresh_screen(device_manager)
                        if cur_screen is not None:
                            last_captured_screen = cur_screen
                            fast_res = detector.detect_screen_state_fast(cur_screen)
                            if fast_res is not None and fast_res.state in (
                                "comment_input",
                                "keyboard",
                                "comments",
                                "sheet",
                            ) and fast_res.confidence >= 0.68:
                                notify(
                                    f"Detected '{fast_res.state}' overlay during TikTok search stream "
                                    f"(visual conf={fast_res.confidence:.2f}) — dismissing..."
                                )
                                if hasattr(client, "dismiss_keyboard"):
                                    client.dismiss_keyboard()
                                client.tap(w * 0.50, h * 0.16)
                                time.sleep(0.7)
                                post_dismiss = _fresh_screen(device_manager)
                                if post_dismiss is not None:
                                    post_fast = detector.detect_screen_state_fast(post_dismiss)
                                    if (
                                        post_fast is not None
                                        and post_fast.state in ("comment_input", "keyboard", "comments", "sheet")
                                        and post_fast.confidence >= 0.68
                                    ):
                                        if callable(getattr(gesture, "swipe_down_dismiss_sheet", None)):
                                            gesture.swipe_down_dismiss_sheet()
                                            time.sleep(0.6)
                                        elif recover_to_feed_fn:
                                            recover_to_feed_fn()
                                            break
                            elif fast_res is not None and fast_res.state in ("search", "ad_page"):
                                ocr_st, _ = detector.detect_screen_state(cur_screen)
                                if ocr_st == "search":
                                    notify("Detected TikTok 2-column search results list instead of full-screen video — tapping tile to open video...")
                                    reopened_video = False
                                    for reopen_x, reopen_y in ((0.26, 0.32), (0.74, 0.32)):
                                        client.tap(w * reopen_x, h * reopen_y)
                                        time.sleep(1.2)
                                        reopened = _fresh_screen(device_manager)
                                        if reopened is not None and detector.is_search_video_open(reopened)[0]:
                                            reopened_video = True
                                            break
                                    if not reopened_video:
                                        notify("Could not re-open full-screen video from search results list. Returning to FYP...")
                                        break
                                elif ocr_st == "ad_page":
                                    notify("Opened ad page detected during TikTok search stream — recovering...")
                                    if recover_to_feed_fn:
                                        recover_to_feed_fn()
                                    break

                    if periodic_guard and i > 0 and i >= next_guard_at:
                        guard_state = periodic_guard()
                        if guard_state == "captcha_halted":
                            halted_by_captcha = True
                            break
                        next_guard_at = i + random.randint(g_min, g_max)

                    notify(f"Search stream '{term}': video {i+1}/{videos_to_watch}")
                    outcome = video_handler(i, videos_to_watch, term) or {}
                    if outcome.get("captcha_halted"):
                        halted_by_captcha = True
                        break
                    if outcome.get("stop") or outcome.get("daily_limit_reached"):
                        break

                    if i < videos_to_watch - 1 and not should_stop():
                        notify("Swiping to next video in search stream...")
                        gesture.swipe_next_video()
                        p_min = min(post_swipe_pause_range[0], post_swipe_pause_range[1])
                        p_max = max(post_swipe_pause_range[0], post_swipe_pause_range[1])
                        time.sleep(random.uniform(p_min, p_max))

                if halted_by_captcha:
                    return False
            else:
                for i in range(videos_to_watch):
                    if should_stop():
                        notify("Search seeding stopped by user.")
                        return False

                    d_min = min(dwell_min_sec, dwell_max_sec)
                    d_max = max(dwell_min_sec, dwell_max_sec)
                    dwell = random.uniform(d_min, d_max)
                    dwell_val = f"{float(dwell):.1f}s" if isinstance(dwell, (int, float)) else f"{dwell}s"
                    notify(f"Watching seed video {i+1}/{videos_to_watch} for {dwell_val}...")
                    t_start = time.time()
                    last_popup_check = 0.0
                    while time.time() - t_start < dwell:
                        if should_stop():
                            notify("Search seeding stopped by user.")
                            return False
                        # Periodically guard against popups during seed watch (throttled every 2s)
                        now = time.time()
                        if device_manager and detector and (now - last_popup_check) >= 2.0:
                            last_popup_check = now
                            curr = device_manager.get_screen()
                            if curr:
                                pop = detector.detect_popup(curr)
                                if pop:
                                    notify(f"Dismissing modal '{pop}' during seed video...")
                                    btn_coord = detector.find_button_coordinate(
                                        curr, r"not now|cancel|dismiss|later|не зараз|отмена|позже"
                                    )
                                    if btn_coord:
                                        client.tap(btn_coord[0] * w, btn_coord[1] * h)
                                    else:
                                        dx, dy = detector.get_dismiss_coordinate(pop, int(w), int(h))
                                        client.tap(dx, dy)
                        time.sleep(0.4)

                    # Like the first or second seed video
                    if i == 0 or (videos_to_watch > 1 and i == 1):
                        notify(f"Liking niche video ({term}) to train FYP algorithm...")
                        gesture.double_tap_like()
                        time.sleep(random.uniform(1.0, 1.5))

                    if i < videos_to_watch - 1:
                        if should_stop():
                            notify("Search seeding stopped by user.")
                            return False
                        notify("Swiping to next video in search feed...")
                        before_swipe = device_manager.get_screen() if device_manager else None
                        gesture.swipe_next_video()
                        time.sleep(random.uniform(1.2, 1.8))
                        if device_manager and detector and before_swipe:
                            after_swipe = _fresh_screen(device_manager)
                            if after_swipe:
                                changed, detail = detector.did_video_change(before_swipe, after_swipe)
                                notify(f"Advanced to next video ({detail}) ✅" if changed else f"Swipe status: {detail}")

            # ---------------------------------------------------------
            # Step 6: Step-by-Step Verified Back Navigation to FYP
            # ---------------------------------------------------------
            notify("Returning to main For You Page...")
            on_fyp = False

            if device_manager and detector:
                for step in range(1, 8):
                    if should_stop():
                        notify("Search seeding stopped by user.")
                        return False

                    screen = _fresh_screen(device_manager)
                    if not screen:
                        time.sleep(0.5)
                        continue
                    last_captured_screen = screen

                    st, markers = detector.detect_screen_state(screen)
                    is_feed_nav = detector.is_feed_navigation_visible(screen)
                    if (st == "feed" or is_feed_nav) and st not in (
                        "comment_input", "keyboard", "comments", "share", "likes_list",
                        "tako", "search", "search_video", "profile", "popup", "unknown"
                    ):
                        notify("Confirmed back on For You Page feed ✅")
                        on_fyp = True
                        break

                    if st in ("comments", "comment_input", "keyboard", "share", "likes_list", "tako"):
                        notify(f"[Nav step {step}] Dismissing '{st}' sheet before exiting Search...")
                        client.dismiss_keyboard()
                        swipe_down = getattr(gesture, "swipe_down_dismiss_sheet", None)
                        if step % 2 == 0 and callable(swipe_down):
                            swipe_down()
                        else:
                            client.tap(w * 0.50, h * 0.16)
                        time.sleep(0.8)
                        continue

                    if st == "profile":
                        # Own profile tab has 'Home' in bottom bar; creator profile opened from Search does NOT.
                        # Never blindly tap (0.10, 0.955) on creator profile (it taps a video thumbnail!).
                        home_coord = detector.find_button_coordinate(
                            screen, r"home|головна|главная|startseite", region=(0.0, 0.88, 0.35, 1.0)
                        )
                        if home_coord:
                            notify(f"[Nav step {step}] Own profile: Tapping OCR Home tab...")
                            client.tap(home_coord[0] * w, home_coord[1] * h)
                        elif step % 2 == 0 and callable(getattr(gesture, "swipe_back_edge", None)):
                            notify(f"[Nav step {step}] Creator profile: Swiping back from left edge...")
                            gesture.swipe_back_edge()
                        else:
                            notify(f"[Nav step {step}] Creator profile: Tapping top-left '<' back chevron...")
                            client.tap(w * 0.058, h * 0.075)
                        time.sleep(1.0)
                        continue

                    is_vid, _ = detector.is_search_video_open(screen)
                    is_res, _ = detector.is_search_results_open(screen)
                    is_srch, _ = detector.is_search_page_open(screen)

                    if st == "search_video" or is_vid:
                        notify(f"[Nav step {step}] Video player: Tapping back chevron to search results...")
                        if step >= 3 and step % 3 == 0 and callable(getattr(gesture, "swipe_back_edge", None)):
                            gesture.swipe_back_edge()
                        else:
                            client.tap(w * 0.058, h * 0.075)
                    elif is_res:
                        notify(f"[Nav step {step}] Search results: Tapping back chevron to search input...")
                        if step >= 3 and step % 3 == 0 and callable(getattr(gesture, "swipe_back_edge", None)):
                            gesture.swipe_back_edge()
                        else:
                            client.tap(w * 0.058, h * 0.075)
                    elif is_srch or st == "search":
                        cancel_coord = detector.find_button_coordinate(screen, r"cancel|отмена|відміна|abbrechen")
                        home_coord = detector.find_button_coordinate(
                            screen, r"home|головна|главная|startseite", region=(0.0, 0.88, 0.35, 1.0)
                        )
                        if cancel_coord:
                            notify(f"[Nav step {step}] Search page: Tapping OCR 'Cancel'...")
                            client.tap(cancel_coord[0] * w, cancel_coord[1] * h)
                        elif home_coord:
                            notify(f"[Nav step {step}] Tapping OCR Home tab...")
                            client.tap(home_coord[0] * w, home_coord[1] * h)
                        elif step >= 2 and step % 2 == 0 and callable(getattr(gesture, "swipe_back_edge", None)):
                            notify(f"[Nav step {step}] Search page: Swiping back from left edge...")
                            gesture.swipe_back_edge()
                        else:
                            notify(f"[Nav step {step}] Search page: Tapping top-left '<' back chevron...")
                            client.tap(w * 0.055, h * 0.075)
                    else:
                        home_coord = detector.find_button_coordinate(
                            screen, r"home|головна|главная|startseite", region=(0.0, 0.88, 0.35, 1.0)
                        )
                        if home_coord:
                            notify(f"[Nav step {step}] Returning from '{st}': Tapping OCR Home tab...")
                            client.tap(home_coord[0] * w, home_coord[1] * h)
                        elif st == "popup":
                            btn_coord = detector.find_button_coordinate(
                                screen, r"not now|cancel|dismiss|later|не зараз|отмена|позже"
                            )
                            if btn_coord:
                                client.tap(btn_coord[0] * w, btn_coord[1] * h)
                            else:
                                dx, dy = detector.get_dismiss_coordinate("generic_modal", int(w), int(h))
                                client.tap(dx, dy)
                        else:
                            notify(f"[Nav step {step}] Returning from '{st}': Tapping top-left '<' back chevron...")
                            client.tap(w * 0.058, h * 0.075)

                    time.sleep(1.0)

                if not on_fyp:
                    notify("Back navigation did not confirm FYP. Invoking recover_to_feed()...")
                    if recover_to_feed_fn:
                        recovered, _ = recover_to_feed_fn()
                        if recovered:
                            notify("Successfully recovered back to FYP feed ✅")
                            on_fyp = True
            else:
                back_x = w * random.uniform(0.055, 0.075)
                back_y = h * random.uniform(0.075, 0.088)
                for _ in range(3):
                    client.tap(back_x, back_y)
                    time.sleep(random.uniform(1.0, 1.4))
                client.tap(w * 0.10, h * 0.95)
                time.sleep(1.0)
                on_fyp = True

            if on_fyp:
                notify(f"Search seeding for '{term}' completed successfully! Recommendation vector primed ✅")
                return True
            else:
                notify(f"Search seeding completed watch loop but could not confirm return to FYP.")
                _report("step_6_return_to_feed", f"Search seeding completed for '{term}' but could not confirm return to FYP.", severity="warning")
                return False

        except Exception as e:
            logger.warning(f"Search seeding encountered an issue: {e}")
            notify(f"Search seeding error: {e}")
            _report(
                "exception",
                f"TikTok search seeding exception for '{term}': {type(e).__name__}: {e}",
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
