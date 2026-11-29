import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageOps

from ...vision.detector import ScreenDetector

logger = logging.getLogger(__name__)


class YouTubeScreenDetector(ScreenDetector):
    """
    YouTube iOS screen state detector for Shorts feed, Search/Shorts results,
    Search-opened Shorts player, Comments sheet, More/Share sheets, Long-form watch page,
    You/Channel profiles, inline Subscribe detection, and security halts.
    """

    def __init__(self, ocr=None):
        super().__init__(ocr=ocr)
        self._visual_mode: str = "ocr_only"
        self._visual_threshold: float = 0.75
        self.visual_verifier: Optional[Any] = None
        self.action_verifier: Optional[Any] = None
        self.visual_tracker: Optional[Any] = None
        self._comment_icon_probe: Optional[Any] = None

    def configure_visual_verification(self, cfg: Optional[Dict[str, Any]]) -> None:
        """Enables shadow or hybrid small-box visual verification when configured."""
        if not isinstance(cfg, dict) or not cfg.get("enabled", False):
            self._visual_mode = "ocr_only"
            return

        mode = str(cfg.get("mode", "shadow") or "shadow").strip().lower()
        if mode not in ("shadow", "hybrid", "ocr_only"):
            mode = "shadow"
        self._visual_mode = mode
        self._visual_threshold = float(cfg.get("confidence_threshold", 0.75))

        if mode == "ocr_only":
            return

        from ...vision.device_profiles import resolve_device_profile
        from ...vision.visual_verifier import ActionVerifier, VisualShadowTracker
        from .visual_signatures import build_youtube_visual_verifier

        dev_profile = resolve_device_profile(
            screen_width=cfg.get("screen_width"),
            screen_height=cfg.get("screen_height"),
            device_model=cfg.get("device_model"),
            profile_id=cfg.get("device_profile_id"),
        )
        device_id = cfg.get("device_id") or None
        if (
            self.visual_verifier is None
            or getattr(self.visual_verifier, "device_profile_id", None) != dev_profile.profile_id
        ):
            templates_dir = cfg.get("templates_dir") or None
            self.visual_verifier = build_youtube_visual_verifier(
                templates_dir=templates_dir,
                device_profile=dev_profile,
                device_id=device_id,
            )
        if self.action_verifier is None:
            self.action_verifier = ActionVerifier()

        log_dir = str(cfg.get("log_mismatches_dir", "logs/visual_shadow") or "")
        max_snaps = int(cfg.get("max_mismatch_snapshots", 50))
        if self.visual_tracker is None:
            self.visual_tracker = VisualShadowTracker(
                mode=mode,
                confidence_threshold=self._visual_threshold,
                log_mismatches_dir=log_dir,
                max_mismatch_snapshots=max_snaps,
            )
        else:
            self.visual_tracker.mode = mode
            self.visual_tracker.confidence_threshold = self._visual_threshold
            self.visual_tracker.log_mismatches_dir = log_dir
            self.visual_tracker.max_mismatch_snapshots = max_snaps

    def detect_screen_state_fast(self, screen_image: Optional[Image.Image]):
        """Runs zero-OCR small-box visual verification if configured, else returns None."""
        if self._visual_mode == "ocr_only" or self.visual_verifier is None or screen_image is None:
            return None
        try:
            return self.visual_verifier.classify(screen_image)
        except Exception as e:
            logger.debug(f"YouTube fast visual check error: {e}")
            return None

    def get_visual_verification_stats(self) -> Dict[str, Any]:
        if self.visual_tracker is not None:
            stats = self.visual_tracker.get_summary()
            stats["platform"] = "youtube"
            return stats
        return {
            "enabled": False,
            "mode": self._visual_mode,
            "platform": "youtube",
            "total_checks": 0,
        }

    AD_PATTERNS = ScreenDetector.AD_PATTERNS + [
        r"\bvisit advertiser\b",
        r"\bgoogle play\b",
        r"\bapp store\b",
        r"\binstall\b",
        r"\bshop now\b",
        r"\bget offer\b",
        r"\bsign up\b",
        r"\bdownload now\b",
    ]

    CAPTCHA_PATTERNS = ScreenDetector.CAPTCHA_PATTERNS + [
        r"verify it['’]?s you",
        r"confirm you['’]?re not a robot",
        r"unusual traffic",
        r"action isn['’]?t allowed",
        r"your account has been suspended",
        r"sign in to confirm you['’]?re not a bot",
    ]

    POPUP_PATTERNS = {
        "youtube_premium": [
            r"try youtube premium",
            r"get youtube premium",
            r"skip trial",
            r"youtube music premium",
            r"1-month free trial",
        ],
        "notifications": [
            r"turn on notifications",
            r"enable notifications",
            r"would like to send you",
        ],
        "tracking": [r"ask app not to track", r"allow tracking"],
        "rating": [r"enjoying youtube\?", r"rate youtube", r"rate us"],
        "update": [r"update youtube", r"new version available"],
        "survey": [r"tell us what you think", r"skip survey"],
        "generic_modal": [r"not now", r"no thanks", r"maybe later", r"dismiss", r"\bskip\b"],
    }

    YOUTUBE_PATTERNS = [
        r"\byoutube\b",
        r"\bshorts\b",
        r"\bsubscriptions\b",
        r"\bsubscribe\b",
        r"\bsubscribed\b",
        r"\bremix\b",
        r"\bwatch later\b",
        r"\bliked videos\b",
        r"\bsearch youtube\b",
        r"\babos\b",
        r"\babonnieren\b",
        r"\bподписки\b",
        r"\bпідписки\b",
        r"\bглавная\b",
        r"\bголовна\b",
    ]

    MORE_SHEET_PATTERNS = [
        r"\bdescription\b",
        r"\bsave to playlist\b",
        r"\bcaptions\b",
        r"\bquality\b",
        r"\bdon['’]?t recommend this channel\b",
        r"\bnot interested\b",
        r"\breport\b",
        r"\bsend feedback\b",
        r"\bplay next in queue\b",
        r"\bbeschreibung\b",
        r"\bописание\b",
        r"\bопис\b",
    ]

    COMMENT_PATTERNS = [
        r"\bcomments\b",
        r"\bkommentare\b",
        r"\bкомментарии\b",
        r"\bкоментарі\b",
        r"\badd a comment\b",
        r"\bcomment\.{2,3}",
        r"\btop comments\b",
        r"\bnewest first\b",
        r"\b\d+\s+repl(?:y|ies)\b",
        r"\bmore replies\b",
        r"\bno comments yet\b",
        r"\bantworten\b",
        r"відповісти",
        r"ответить",
    ]

    SHARE_PATTERNS = [
        r"\bcopy link\b",
        r"\bshare\b",
        r"\bcreate post\b",
        r"\bwhatsapp\b",
        r"\bmessages\b",
        r"\bairdrop\b",
        r"\btelegram\b",
        r"\bmore\b",
        r"скопировать ссылку",
        r"копіювати посилання",
    ]

    SEARCH_INPUT_PATTERNS = [
        r"\bsearch youtube\b",
        r"youtube durchsuchen",
        r"поиск на youtube",
        r"пошук на youtube",
    ]

    SEARCH_FILTER_CHIPS = [
        r"\ball\b",
        r"\bshorts\b",
        r"\bunwatched\b",
        r"\bvideos\b",
        r"\brecently up",
        r"\bwatched\b",
        r"\bchannels\b",
        r"\bplaylists\b",
        r"\balle\b",
        r"\bвсе\b",
        r"\bусі\b",
    ]

    SUBSCRIBE_WORDS = (
        "subscribe",
        "abonnieren",
        "подписаться",
        "підписатися",
        "suscribirse",
        "s'abonner",
    )

    SUBSCRIBED_WORDS = (
        "subscribed",
        "abonniert",
        "вы подписаны",
        "ви підписані",
        "suscrito",
        "abonné",
    )

    # Calibrated on live iPhone YouTube Shorts (414x896 pt / 1242x2688 px)
    METRIC_SLOTS: Dict[str, Tuple[float, float, float]] = {
        "likes": (0.525, 0.580, 0.552),
        "comments": (0.592, 0.648, 0.620),
    }

    def is_app_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        return self.is_youtube_open(screen_image, text=text)

    def is_youtube_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects whether YouTube iOS UI is active on screen."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_homescreen_open(screen_image, text=raw_text)[0]:
            return False, []
        if any(p in raw_text for p in ["icloud required", "enable icloud"]):
            return False, []

        matched = [p for p in self.YOUTUBE_PATTERNS if re.search(p, raw_text)]
        if matched:
            return True, matched

        if self.is_comment_section_open(screen_image, text=raw_text)[0]:
            return True, ["comments_sheet"]
        if self.is_more_sheet_open(screen_image, text=raw_text)[0]:
            return True, ["more_sheet"]
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return True, ["profile_page"]
        if self.is_search_results_open(screen_image, text=raw_text)[0]:
            return True, ["search_results"]
        if self.is_search_page_open(screen_image, text=raw_text)[0]:
            return True, ["search_page"]

        if screen_image is not None:
            metrics = self.extract_sidebar_metrics(screen_image)
            if metrics:
                return True, [f"shorts_sidebar_{k}" for k in metrics.keys()]

        return False, []

    def detect_active_pill_tab(self, screen_image: Optional[Image.Image]) -> Optional[int]:
        """
        Detects which tab is highlighted in YouTube iOS's modern 4-tab floating pill bottom bar:
        0 = Home (cx~0.174), 1 = Shorts (cx~0.391), 2 = Create (cx~0.609), 3 = Profile (cx~0.826).
        Returns None when no 4-tab floating pill highlight is present (e.g. 5-tab bar, watch page, blank frame).
        """
        if screen_image is None:
            return None
        try:
            rgb = screen_image.convert("RGB") if screen_image.mode != "RGB" else screen_image
            w, h = rgb.size
            if w < 100 or h < 200:
                return None
            y0, y1 = int(h * 0.925), int(h * 0.972)
            if y1 <= y0:
                return None
            band = np.asarray(rgb.crop((0, y0, w, y1)), dtype=np.float32).mean(axis=2)
            slots = [(0.08, 0.27), (0.295, 0.485), (0.515, 0.705), (0.73, 0.92)]
            medians = [float(np.median(band[:, int(w * a) : int(w * b)])) for a, b in slots]
            best_idx = int(np.argmax(medians))
            others = [m for i, m in enumerate(medians) if i != best_idx]
            other_med = float(np.median(others))
            other_spread = max(others) - min(others)
            best_med = medians[best_idx]
            if (
                (best_med - other_med) >= 20.0
                and other_spread <= 18.0
                and other_med <= 75.0
                and best_med <= 155.0
            ):
                return best_idx
        except Exception:
            pass
        return None

    def find_bottom_tab_coord(
        self, screen_image: Optional[Image.Image], tab: str
    ) -> Optional[Tuple[float, float]]:
        """
        Finds exact normalized (cx, cy) coordinate of a bottom-bar tab via OCR when YouTube
        uses the labeled 5-tab bar (Home / Shorts / Subscriptions / You). Returns None on
        icon-only 4-tab floating pill layouts so callers use calibrated 4-tab defaults.
        """
        if screen_image is None or not hasattr(self.ocr, "extract_observations"):
            return None
        tab_tokens = {
            "home": {"home", "startseite", "главная", "головна"},
            "shorts": {"shorts"},
            "profile": {"you", "mein youtube", "вы", "ви", "tú", "vous"},
        }.get(tab.lower(), set())
        if not tab_tokens:
            return None
        try:
            obs = self.ocr.extract_observations(screen_image) or []
        except Exception:
            return None
        for txt, cx, cy, _bw, _bh in obs:
            fy = float(cy)
            if fy < 0.90:
                continue
            cleaned = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ\s]", "", str(txt or "")).strip().lower()
            if cleaned in tab_tokens:
                return float(cx), fy
        return None

    def _has_bottom_nav_labels(self, screen_image: Optional[Image.Image], raw_text: str) -> bool:
        """Checks whether YouTube's 5-tab bottom bar labels (Home/Shorts/Subscriptions/You) are present."""
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            if obs:
                hits = 0
                for txt, _cx, cy, _bw, _bh in obs:
                    if float(cy) < 0.90:
                        continue
                    low = str(txt or "").strip().lower()
                    if any(
                        tok in low
                        for tok in ("home", "shorts", "subscriptions", "you", "startseite", "abos", "главная", "подписки", "головна", "підписки")
                    ):
                        hits += 1
                if hits >= 2:
                    return True
        return bool(
            re.search(r"\bhome\b", raw_text)
            and re.search(r"\bshorts\b", raw_text)
            and re.search(r"\b(subscriptions|abos|подписки|підписки)\b", raw_text)
        )

    def _has_shorts_sidebar_cues(self, screen_image: Optional[Image.Image], raw_text: str) -> Tuple[bool, List[str]]:
        """Checks for YouTube Shorts right-hand vertical action stack (Heart/Comments/Save/Share/Remix)."""
        cues: List[str] = []
        has_inline_shorts_sub = False
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            for txt, cx, cy, _bw, _bh in obs:
                fx, fy = float(cx), float(cy)
                low = str(txt or "").strip().lower()
                if fx >= 0.84 and 0.50 <= fy <= 0.86:
                    if low in ("save", "share", "remix", "dislike", "speichern", "teilen", "сохранить", "поделиться", "зберегти", "поділитися"):
                        cues.append(f"sidebar_{low}")
                    elif re.match(r"^\d+(?:[.,]\d+)?\s*[kmbt]?$", low):
                        cues.append("sidebar_count")
                if 0.76 <= fy <= 0.905 and 0.10 <= fx <= 0.86:
                    clean_sub = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ'’\s]", "", low).strip()
                    if clean_sub in self.SUBSCRIBE_WORDS or clean_sub in self.SUBSCRIBED_WORDS:
                        has_inline_shorts_sub = True

        if not cues and screen_image is not None:
            metrics = self.extract_sidebar_metrics(screen_image)
            for k in metrics.keys():
                cues.append(f"metric_{k}")

        if len(cues) == 1 and has_inline_shorts_sub:
            cues.append("inline_shorts_subscribe")

        if not cues:
            # Pure-text fallback for unit tests without pixel/observation data
            has_action_labels = sum(
                1 for p in [r"\bsave\b", r"\bshare\b", r"\bremix\b"] if re.search(p, raw_text)
            )
            has_sub = bool(re.search(r"\b(subscribe|subscribed)\b", raw_text))
            if has_action_labels >= 2 and has_sub:
                cues.extend(["sidebar_save", "sidebar_share"])

        return len(cues) >= 2, cues

    def is_more_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects YouTube Shorts top-right '...' More options sheet."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        matched = [p for p in self.MORE_SHEET_PATTERNS if re.search(p, raw_text)]
        if len(matched) < 2:
            return False, []
        has_primary = any(
            re.search(p, raw_text)
            for p in [
                r"\bdescription\b",
                r"\bsave to playlist\b",
                r"\bcaptions\b",
                r"\bdon['’]?t recommend this channel\b",
                r"\bquality\b",
            ]
        )
        return bool(has_primary), matched

    def is_comment_section_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects whether the YouTube Shorts comments bottom sheet is open."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        matched = [p for p in self.COMMENT_PATTERNS if re.search(p, raw_text)]
        if not matched:
            return False, []

        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            if obs:
                sheet_hits: List[str] = []
                has_watch_page_sub = False
                has_watch_page_views = False
                for item_txt, cx, cy, _bw, _bh in obs:
                    fx, fy = float(cx), float(cy)
                    low = str(item_txt or "").strip().lower()
                    clean_tok = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ'’\s]", "", low).strip()
                    if 0.30 <= fy <= 0.52 and clean_tok in (self.SUBSCRIBE_WORDS + self.SUBSCRIBED_WORDS):
                        has_watch_page_sub = True
                    if 0.28 <= fy <= 0.48 and re.search(r"\b\d+(?:[.,]\d+)?[km]?\s+views?\b", low):
                        has_watch_page_views = True
                    # Header like "Comments 4.2k" around y=0.35..0.44
                    if 0.25 <= fy <= 0.46 and fx <= 0.55 and re.match(r"^(comments|kommentare|комментарии|коментарі)\b", low):
                        sheet_hits.append("comments_header")
                        continue
                    # Bottom input pill "Comment..." / "Add a comment..." around y=0.88..0.96
                    if 0.85 <= fy <= 0.96 and fx <= 0.65 and re.search(r"^(add a )?comment\.{0,3}$", low):
                        sheet_hits.append("comment_input_bar")
                        continue
                    if 0.36 <= fy <= 0.92:
                        if re.search(r"\b(\d+\s+repl(?:y|ies)|more replies|antworten|відповісти|ответить)\b", low):
                            sheet_hits.append("comment_replies")
                # Guard: long-form 16:9 watch page has Subscribe + views above an inline Comments preview card
                if has_watch_page_sub and has_watch_page_views and "comment_input_bar" not in sheet_hits:
                    return False, []
                return len(sheet_hits) > 0, sheet_hits

        return True, matched

    def is_share_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects YouTube Share bottom sheet."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_primary = any(
            re.search(p, raw_text)
            for p in [r"\bcopy link\b", r"\bcreate post\b", r"\bwhatsapp\b", r"\bairdrop\b", r"скопировать ссылку"]
        )
        matched = [p for p in self.SHARE_PATTERNS if re.search(p, raw_text)]
        return (has_primary and len(matched) >= 2), matched

    def is_search_results_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects YouTube Search results page with filter chips (All | Shorts | Unwatched | Videos ...)."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        chip_band = header_text
        has_obs = False
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
                if obs:
                    has_obs = True
                    chip_band = " ".join(
                        str(t).lower() for t, _cx, cy, _bw, _bh in obs if 0.08 <= float(cy) <= 0.22
                    )
            except Exception:
                pass

        source = chip_band if has_obs else f"{header_text} {raw_text}"
        matched_chips = [p for p in self.SEARCH_FILTER_CHIPS if re.search(p, source)]
        has_about = bool(re.search(r"about these results", raw_text))
        if len(matched_chips) >= 2 or (has_about and len(matched_chips) >= 1):
            return True, matched_chips + (["about_these_results"] if has_about else [])
        return False, []

    def is_search_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects YouTube Search input screen ('Search YouTube' top bar + recent/suggested queries)."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        if any(re.search(p, f"{header_text} {raw_text}") for p in self.SEARCH_INPUT_PATTERNS):
            return True, ["yt_search_input"]

        # Fallback: top header shows 'Search' placeholder with iOS keyboard visible (e.g. OCR clipped 'YouTube')
        if re.search(r"\b(search|suche|поиск|пошук)\b", header_text) and not self._has_shorts_sidebar_cues(screen_image, raw_text)[0]:
            if re.search(r"\b(123|space|return|search|пробел|найти|пошук)\b", raw_text) and (
                re.search(r"\b123\b", raw_text) or re.search(r"\b(space|пробел)\b", raw_text)
            ):
                return True, ["yt_search_input_kb"]

        if self.is_search_results_open(screen_image, text=raw_text)[0]:
            return True, ["yt_search_results"]

        return False, []

    def analyze_search_results_layout(self, screen_image: Image.Image) -> Dict[str, Any]:
        """
        Inspects YouTube search results to locate the 'Shorts' filter chip and verify
        a safe 2-column Shorts tile tap region.
        """
        observations = []
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                observations = self.ocr.extract_observations(screen_image) or []
            except Exception:
                observations = []

        shorts_chip_coord: Optional[Tuple[float, float]] = None
        shorts_shelf_y: Optional[float] = None
        body_obs_count = 0

        for txt, cx, cy, _bw, _bh in observations:
            fx, fy = float(cx), float(cy)
            clean = str(txt or "").strip().lower()
            if not clean:
                continue
            if 0.09 <= fy <= 0.17 and clean == "shorts":
                shorts_chip_coord = (fx, fy)
                continue
            if 0.18 <= fy <= 0.89:
                body_obs_count += 1
                if fx <= 0.35 and clean == "shorts" and shorts_shelf_y is None:
                    shorts_shelf_y = fy

        tap_y_range = (0.30, 0.44)
        if shorts_shelf_y is not None and shorts_shelf_y <= 0.65:
            tap_min = min(0.76, shorts_shelf_y + 0.08)
            tap_max = max(tap_min + 0.04, min(0.82, shorts_shelf_y + 0.22))
            tap_y_range = (round(tap_min, 3), round(tap_max, 3))

        return {
            "shorts_chip_coord": shorts_chip_coord,
            "shorts_shelf_y": shorts_shelf_y,
            "body_obs_count": body_obs_count,
            "ready_to_tap": body_obs_count > 0 or shorts_chip_coord is not None,
            "tap_y_range": tap_y_range,
        }

    def is_long_video_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Detects YouTube's standard 16:9 landscape watch page (NOT Shorts) so we never
        try to swipe-paginate a long-form video's recommendations.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_sidebar, _ = self._has_shorts_sidebar_cues(screen_image, raw_text)
        if has_sidebar:
            return False, []
        if self.is_search_results_open(screen_image, text=raw_text)[0]:
            return False, []
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return False, []

        long_cues = [
            p
            for p in [
                r"\bup next\b",
                r"\bdownload\b",
                r"\bclip\b",
                r"\bthanks\b",
                r"\bask\b",
                r"\bautoplay\b",
            ]
            if re.search(p, raw_text)
        ]
        has_views_line = bool(re.search(r"\b\d+(?:[.,]\d+)?[km]?\s+views?\b", raw_text))
        has_sub = bool(re.search(r"\b(subscribe|subscribed|abonnieren|подписаться|підписатися)\b", raw_text))
        if (len(long_cues) >= 2 and (has_views_line or has_sub)) or (
            re.search(r"\bup next\b", raw_text) and has_views_line
        ):
            return True, long_cues or ["yt_long_video"]

        # Modern YouTube iOS 16:9 watch page uses icon-only action buttons (no Download/Clip text)
        # with title/views/likes at y~0.32..0.40, Subscribe pill at y~0.38..0.46, and inline Comments card at y~0.44..0.56.
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            if obs:
                has_upper_sub = False
                has_upper_views = False
                has_upper_meta = False
                has_inline_comments = False
                has_rec_duration = False
                for txt, cx, cy, _bw, _bh in obs:
                    fx, fy = float(cx), float(cy)
                    low = str(txt or "").strip().lower()
                    clean_tok = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ'’\s]", "", low).strip()
                    if 0.30 <= fy <= 0.56 and clean_tok in (self.SUBSCRIBE_WORDS + self.SUBSCRIBED_WORDS):
                        has_upper_sub = True
                    if 0.28 <= fy <= 0.48 and re.search(r"\b\d+(?:[.,]\d+)?[km]?\s+views?\b", low):
                        has_upper_views = True
                    if 0.28 <= fy <= 0.48 and (
                        re.search(r"\b\d+\s*(?:sec|min|hr|hour|day|wk|week|mo|month|yr|year)s?\s+ago\b", low)
                        or re.search(r"\b\d+(?:[.,]\d+)?[km]?\s+likes?\b", low)
                    ):
                        has_upper_meta = True
                    if 0.40 <= fy <= 0.62 and (
                        re.match(r"^(comments|kommentare|комментарии|коментарі)\s+\d+", low)
                        or re.match(r"^(add a )?comment\.{2,3}$", low)
                    ):
                        has_inline_comments = True
                    if 0.52 <= fy <= 0.92 and fx >= 0.72 and re.search(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", low):
                        has_rec_duration = True

                if has_upper_sub and (has_upper_views or has_inline_comments or has_upper_meta):
                    return True, ["yt_long_video_watch_page"]
                if has_upper_views and (has_inline_comments or has_rec_duration):
                    return True, ["yt_long_video_watch_page"]

        if has_views_line and has_sub and re.search(r"\bcomments?\s+\d+", raw_text):
            return True, ["yt_long_video_comments_card"]
        return False, []

    def is_search_video_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Detects a full-screen Short opened from Search results.
        On YouTube iOS, search-opened Shorts display the right-side action stack AND a
        top search/suggestion pill bar (y ≈ 0.06..0.10) with a top-left '<' back chevron.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_search_results_open(screen_image, text=raw_text)[0]:
            return False, []
        if self.is_search_page_open(screen_image, text=raw_text)[0]:
            return False, []
        if self.is_comment_section_open(screen_image, text=raw_text)[0]:
            return False, []
        if self.is_comment_input_open(screen_image, text=raw_text)[0]:
            return False, []
        if self.is_more_sheet_open(screen_image, text=raw_text)[0]:
            return False, []
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return False, []
        if self.is_long_video_open(screen_image, text=raw_text)[0]:
            return False, []

        has_sidebar, sidebar_cues = self._has_shorts_sidebar_cues(screen_image, raw_text)
        if not has_sidebar:
            return False, []

        # Distinguish search-opened Short from main Shorts tab by checking for top search pill text (y=0.055..0.105, x=0.14..0.78)
        has_top_query = False
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            for txt, cx, cy, _bw, _bh in obs:
                fx, fy = float(cx), float(cy)
                clean = str(txt or "").strip().lower()
                if 0.055 <= fy <= 0.105 and 0.14 <= fx <= 0.78 and len(clean) >= 3:
                    if clean not in (
                        "shorts",
                        "premium",
                        "youtube",
                        "live",
                        "following",
                        "subscriptions",
                        "search related content",
                        "search youtube",
                    ):
                        has_top_query = True
                        break

        if has_top_query:
            return True, ["search_short_active"] + sidebar_cues[:2]
        return False, []

    def is_profile_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects YouTube 'You' tab (own profile/library) or a creator Channel page."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_homescreen_open(screen_image, text=raw_text)[0]:
            return False, []

        # Own 'You' tab indicators (verified on live iPhone: 'Accounts v', 'View channel', 'History >', 'Library', 'Watch later', 'Liked videos')
        you_tab_hits = [
            w
            for w in ["view channel", "watch later", "liked videos", "premium benefits", "accounts", "history", "library"]
            if w in raw_text
        ]
        if ("view channel" in raw_text) or (
            ("watch later" in raw_text or "liked videos" in raw_text) and ("history" in raw_text or "library" in raw_text)
        ):
            return True, ["profile_tab", "yt_you_tab"] + you_tab_hits[:2]

        # Accounts switcher modal sheet ('Accounts', 'Other accounts', 'Add account', 'Turn on Incognito')
        if "other accounts" in raw_text or ("add account" in raw_text and "turn on incognito" in raw_text):
            return True, ["profile_tab", "yt_accounts_sheet"]

        # Creator Channel page ('subscribers' + channel tabs Home/Videos/Shorts + no Shorts sidebar)
        has_sidebar, _ = self._has_shorts_sidebar_cues(screen_image, raw_text)
        if not has_sidebar:
            has_subs = bool(re.search(r"\b\d+(?:[.,]\d+)?[km]?\s+subscribers?\b", raw_text))
            has_channel_tabs = bool(
                re.search(r"\bvideos\b", raw_text) and re.search(r"\bshorts\b", raw_text)
            )
            if has_subs and (has_channel_tabs or re.search(r"\b(subscribe|subscribed)\b", raw_text)):
                return True, ["author_profile", "yt_channel_page"]

        return False, []

    def is_wrong_feed_tab(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects YouTube Home or Subscriptions feed when not on the Shorts player."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        has_sidebar, _ = self._has_shorts_sidebar_cues(screen_image, raw_text)
        if has_sidebar:
            return False, []

        if re.search(r"\b(premium|youtube)\b", header_text) and not self.is_search_page_open(screen_image, text=raw_text)[0]:
            return True, ["yt_home_header"]

        # Modern 4-tab YouTube Home tab chip bar (Home | Subs | Music | Live | More) or active Home pill (slot 0)
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            home_chip_hits = sum(
                1
                for txt, _cx, cy, _bw, _bh in obs
                if 0.10 <= float(cy) <= 0.17
                and str(txt or "").strip().lower() in ("home", "subs", "music", "live", "more", "all", "podcasts")
            )
            if home_chip_hits >= 2 and not self.is_search_results_open(screen_image, text=raw_text)[0]:
                return True, ["yt_home_chips"]

        active_pill = self.detect_active_pill_tab(screen_image)
        if active_pill == 0 and not self.is_profile_page_open(screen_image, text=raw_text)[0] and not self.is_search_results_open(screen_image, text=raw_text)[0]:
            return True, ["yt_home_pill_active"]

        if self._has_bottom_nav_labels(screen_image, raw_text):
            if not self.is_profile_page_open(screen_image, text=raw_text)[0] and not self.is_search_results_open(screen_image, text=raw_text)[0]:
                return True, ["yt_non_shorts_tab"]

        return False, []

    def is_live_room_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if re.search(r"\blive\b", raw_text) and any(
            re.search(p, raw_text)
            for p in [r"\btop chat\b", r"\blive chat\b", r"\bwatch live\b", r"\bwatching now\b", r"\bchat\.\.\.\b"]
        ):
            return True, ["yt_live_stream"]
        return False, []

    def find_inline_subscribe_coords(self, screen_image: Optional[Image.Image]) -> Optional[Tuple[float, float]]:
        """
        Locates the inline 'Subscribe' pill button at the bottom of a YouTube Short
        (y in [0.76, 0.90]), explicitly excluding 'Subscriptions' in the bottom nav bar (y >= 0.91).
        Returns pixel coordinates (px_x, px_y).
        """
        if screen_image is None or not hasattr(self.ocr, "extract_observations"):
            return None
        w, h = screen_image.size
        try:
            obs = self.ocr.extract_observations(screen_image) or []
        except Exception:
            obs = []
        for txt, cx, cy, _bw, _bh in obs:
            fx, fy = float(cx), float(cy)
            if not (0.76 <= fy <= 0.905 and 0.12 <= fx <= 0.86):
                continue
            clean = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ'’\s]", "", str(txt or "")).strip().lower()
            if clean in self.SUBSCRIBE_WORDS:
                return fx * w, fy * h
        return None

    def is_already_subscribed_inline(self, screen_image: Optional[Image.Image], text: Optional[str] = None) -> bool:
        """Returns True if the inline pill on the current Short already reads 'Subscribed'."""
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            for txt, cx, cy, _bw, _bh in obs:
                fx, fy = float(cx), float(cy)
                if not (0.76 <= fy <= 0.905 and 0.12 <= fx <= 0.86):
                    continue
                clean = re.sub(r"[^a-zA-Zа-яА-ЯіїєІЇЄ'’\s]", "", str(txt or "")).strip().lower()
                if clean in self.SUBSCRIBED_WORDS:
                    return True
                if clean in self.SUBSCRIBE_WORDS:
                    return False
        raw_text = (text or "").lower()
        return any(w in raw_text for w in self.SUBSCRIBED_WORDS) and not any(
            re.search(rf"\b{re.escape(w)}\b", raw_text) for w in self.SUBSCRIBE_WORDS
        )

    def is_already_following_author(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        return self.is_already_subscribed_inline(screen_image, text=text)

    def find_follow_button_coords(self, screen_image: Image.Image) -> Optional[Tuple[float, float]]:
        return self.find_inline_subscribe_coords(screen_image)

    def has_unfollowed_button(self, screen_image: Image.Image) -> Tuple[bool, Optional[Tuple[float, float]]]:
        coords = self.find_inline_subscribe_coords(screen_image)
        return (coords is not None), coords

    def find_comment_icon_coords(self, screen_image: Optional[Image.Image]) -> Optional[Tuple[float, float]]:
        """
        Locates the YouTube Shorts comment icon on the right sidebar.
        Uses edge-ZNCC template matching first, then OCR counter positions.
        """
        if screen_image is None:
            return None
        w, h = screen_image.size

        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_YT_TEMPLATES_DIR

            if self._comment_icon_probe is None:
                self._comment_icon_probe = TemplateProbe(
                    name="comment_outline",
                    template_path=os.path.join(DEFAULT_YT_TEMPLATES_DIR, "comment_outline.png"),
                    search_region=(0.86, 0.54, 0.98, 0.65),
                    expected_norm_size=(0.056, 0.027),
                    min_score=0.45,
                    use_edges=True,
                )
            frame = FrameView(screen_image)
            res = self._comment_icon_probe.evaluate(frame)
            if res.passed and res.best_coord is not None:
                return float(res.best_coord[0]) * w, float(res.best_coord[1]) * h
        except Exception:
            pass

        if hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            counters: List[Tuple[str, float]] = []
            for txt, cx, cy, _bw, _bh in obs:
                clean = str(txt or "").strip()
                if float(cx) > 0.85 and 0.50 <= float(cy) <= 0.66:
                    if re.match(r"^\d+(?:[.,]\d+)?\s*[kmbt]?$", clean, re.IGNORECASE):
                        counters.append((clean, float(cy)))
            counters.sort(key=lambda item: item[1])
            if len(counters) >= 2 and 0.045 <= (counters[1][1] - counters[0][1]) <= 0.10:
                cy_comm = counters[1][1]
                return 0.920 * w, max(0.54, cy_comm - 0.028) * h

        return None

    def find_author_handle_coords(self, screen_image: Image.Image) -> Optional[Tuple[float, float]]:
        """Locates bottom-left '@handle' on a YouTube Short."""
        if not screen_image or not hasattr(self.ocr, "extract_observations"):
            return None
        w, h = screen_image.size
        obs = self.ocr.extract_observations(screen_image) or []
        for txt, cx, cy, _bw, _bh in obs:
            fx, fy = float(cx), float(cy)
            clean = str(txt or "").strip()
            if 0.78 <= fy <= 0.89 and fx <= 0.55 and clean.startswith("@") and len(clean) >= 3:
                return fx * w, fy * h
        return None

    def is_feed_navigation_visible(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_wrong_feed_tab(screen_image, text=raw_text)[0]:
            return False
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return False
        if self.is_search_page_open(screen_image, text=raw_text)[0] or self.is_search_results_open(screen_image, text=raw_text)[0]:
            return False
        if self.is_long_video_open(screen_image, text=raw_text)[0]:
            return False
        has_sidebar, _ = self._has_shorts_sidebar_cues(screen_image, raw_text)
        return has_sidebar

    def detect_screen_state(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """Classifies the current YouTube iOS screen state (with optional shadow/hybrid visual verification)."""
        if self._visual_mode == "hybrid" and self.visual_verifier is not None and screen_image is not None:
            visual_res = self.detect_screen_state_fast(screen_image)
            if (
                visual_res is not None
                and not visual_res.escalate_to_ocr
                and visual_res.confidence >= self._visual_threshold
                and visual_res.state in ("search_video", "feed", "search", "feed_wrong_tab")
            ):
                if self.visual_tracker is not None:
                    self.visual_tracker.record_page_check(
                        visual_res, ocr_state=None, ocr_ms=None, used_fast_path=True
                    )
                markers = [f"visual:{p.name}" for p in visual_res.probes if p.passed]
                return visual_res.state, markers

            t_ocr0 = time.perf_counter()
            ocr_state, ocr_markers = self._detect_screen_state_ocr(screen_image)
            ocr_ms = (time.perf_counter() - t_ocr0) * 1000.0
            if visual_res is not None and self.visual_tracker is not None:
                self.visual_tracker.record_page_check(
                    visual_res,
                    ocr_state=ocr_state,
                    ocr_ms=ocr_ms,
                    used_fast_path=False,
                    screen_image=screen_image,
                )
            return ocr_state, ocr_markers

        if self._visual_mode == "shadow" and self.visual_verifier is not None and screen_image is not None:
            visual_res = self.detect_screen_state_fast(screen_image)
            t_ocr0 = time.perf_counter()
            ocr_state, ocr_markers = self._detect_screen_state_ocr(screen_image)
            ocr_ms = (time.perf_counter() - t_ocr0) * 1000.0
            if visual_res is not None and self.visual_tracker is not None:
                self.visual_tracker.record_page_check(
                    visual_res,
                    ocr_state=ocr_state,
                    ocr_ms=ocr_ms,
                    used_fast_path=False,
                    screen_image=screen_image,
                )
                if not self.visual_tracker.states_equivalent(visual_res.state, ocr_state):
                    logger.info(
                        f"[VisualShadow:youtube] mismatch ocr={ocr_state} vs visual={visual_res.state} "
                        f"(conf={visual_res.confidence:.2f}, vis={visual_res.latency_ms:.1f}ms, ocr={ocr_ms:.1f}ms)"
                    )
            return ocr_state, ocr_markers

        return self._detect_screen_state_ocr(screen_image)

    def _detect_screen_state_ocr(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """OCR-backed classification for YouTube iOS screen states."""
        text = self.ocr.extract_text(screen_image).lower()

        if self.is_transition_frame(screen_image, text=text):
            return "transition", ["blank_or_black_frame"]

        is_home, h_markers = self.is_homescreen_open(screen_image, text=text)
        if is_home:
            return "homescreen", h_markers

        if self.check_for_captcha(screen_image, text=text):
            return "popup", ["captcha_or_verification"]

        popup = self.detect_popup(screen_image, text=text)
        if popup:
            return "popup", [popup]

        is_results, res_markers = self.is_search_results_open(screen_image, text=text)
        if is_results:
            return "search", res_markers + ["search_results"]

        is_srch, sr_markers = self.is_search_page_open(screen_image, text=text)
        if is_srch:
            return "search", sr_markers

        is_kb, kb_markers = self.is_comment_input_open(screen_image, text=text)
        if is_kb:
            return "comment_input", kb_markers

        is_more, more_markers = self.is_more_sheet_open(screen_image, text=text)
        if is_more:
            return "more_sheet", more_markers

        is_comm, c_markers = self.is_comment_section_open(screen_image, text=text)
        if is_comm:
            return "comments", c_markers

        is_share, s_markers = self.is_share_sheet_open(screen_image, text=text)
        if is_share:
            return "share", s_markers

        is_lv, lv_markers = self.is_live_room_open(screen_image, text=text)
        if is_lv:
            return "live", lv_markers

        is_prof, p_markers = self.is_profile_page_open(screen_image, text=text)
        if is_prof:
            return "profile", p_markers

        is_long, lg_markers = self.is_long_video_open(screen_image, text=text)
        if is_long:
            return "long_video", lg_markers

        is_ad_pg, ad_markers = self.is_ad_page_open(screen_image, text=text)
        if is_ad_pg:
            return "ad_page", ad_markers

        is_sv, sv_markers = self.is_search_video_open(screen_image, text=text)
        if is_sv:
            return "search_video", sv_markers

        is_wrong_tab, wt_markers = self.is_wrong_feed_tab(screen_image, text=text)
        if is_wrong_tab:
            return "feed_wrong_tab", wt_markers

        is_yt, yt_markers = self.is_youtube_open(screen_image, text=text)
        if is_yt:
            if self.is_feed_navigation_visible(screen_image, text=text):
                return "feed", yt_markers
            return "feed_wrong_tab", ["yt_non_shorts_feed"]

        return "unknown", []
