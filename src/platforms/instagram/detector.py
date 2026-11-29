import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageOps, ImageStat

from ...vision.detector import ScreenDetector

logger = logging.getLogger(__name__)


class InstagramScreenDetector(ScreenDetector):
    """
    Instagram-specific iOS screen state detector for Reels, Explore/Search,
    More ('...') sheet, Comments, Share, Profiles (blue Follow button), and security halts.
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
        from .visual_signatures import build_instagram_visual_verifier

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
            self.visual_verifier = build_instagram_visual_verifier(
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
            logger.debug(f"Instagram fast visual check error: {e}")
            return None

    def get_visual_verification_stats(self) -> Dict[str, Any]:
        if self.visual_tracker is not None:
            stats = self.visual_tracker.get_summary()
            stats["platform"] = "instagram"
            return stats
        return {
            "enabled": False,
            "mode": self._visual_mode,
            "platform": "instagram",
            "total_checks": 0,
        }

    AD_PATTERNS = ScreenDetector.AD_PATTERNS + [
        r"\bpaid partnership with\b",
        r"\bvisit instagram profile\b",
        r"\bshop on website\b",
        r"\bwatch more\b",
        r"\bbook now\b",
        r"\bsign up\b",
        r"\bsend message\b",
    ]

    CAPTCHA_PATTERNS = ScreenDetector.CAPTCHA_PATTERNS + [
        r"we suspect automated behavior",
        r"confirm it['’]?s you",
        r"confirm you['’]?re human",
        r"try again later",
        r"we limit how often",
        r"action blocked",
        r"temporarily locked",
        r"help us confirm you own this account",
        r"your account has been suspended",
        r"enter the code",
        r"confirm your info",
    ]

    POPUP_PATTERNS = {
        "save_login": [r"save your login info", r"save login info"],
        "notifications": [
            r"turn on notifications",
            r"don't miss notifications",
            r"enable notifications",
            r"would like to send you",
        ],
        "tracking": [r"ask app not to track", r"allow tracking"],
        "rating": [r"enjoying instagram\?", r"rate instagram", r"rate us"],
        "update": [r"update instagram", r"new version available"],
        "contacts": [r"sync contacts", r"find contacts", r"connect to facebook"],
        "generic_modal": [r"not now", r"maybe later", r"dismiss", r"\bskip\b"],
    }

    INLINE_COMMENT_BAR_PATTERN = (
        r"(?:\badd\s+(?:a\s+)?comment(?!\s+for\b)\b"
        r"|добавьте\s+комментарий"
        r"|додайте\s+коментар"
        r"|\bkommentar\s+hinzufügen\b"
        r"|\b(?:añade|agrega)\s+un\s+comentario\b"
        r"|\bajouter\s+un\s+commentaire\b)"
    )

    INSTAGRAM_PATTERNS = [
        r"\breels\b",
        r"\bрилс\b",
        r"\binstagram\b",
        r"\boriginal audio\b",
        r"оригинальное аудио",
        r"оригінальне аудіо",
        r"\boriginalton\b",
        r"\badd\s+(?:a\s+)?comment\b",
        r"добавьте\s+комментарий",
        r"додайте\s+коментар",
        r"\bask meta ai\b",
        r"\bfor you\b",
        r"\bfollowing\b",
        r"\bposts\b",
        r"\bfollowers\b",
        r"\bedit profile\b",
        r"\bshare profile\b",
        r"\byour story\b",
    ]

    MORE_SHEET_PATTERNS = [
        r"\bsave\b",
        r"\bsaved\b",
        r"\bremix\b",
        r"\bsequence\b",
        r"\binterested\b",
        r"\bnot interested\b",
        r"\bmanage captions\b",
        r"why you['’]?re seeing this",
        r"\bmanage content preferences\b",
        r"\bspeichern\b",
        r"\bсохранить\b",
        r"\bзберегти\b",
        r"\badd to collection\b",
        r"\bnew collection\b",
        r"zur sammlung",
        r"новая подборка",
        r"добавить в подборку",
        r"додати до добірки",
        r"\bguardar\b",
        r"\benregistrer\b",
    ]

    COMMENT_PATTERNS = [
        r"\bcomments\b",
        r"\bkommentare\b",
        r"\bkommentar hinzufügen\b",
        r"\bno comments yet\b",
        r"\bnoch keine kommentare\b",
        r"\bstart the conversation\b",
        r"\bjoin the conversation\b",
        r"\bwhat do you think\b",
        r"\badd\s+(?:a\s+)?comment\s+for\b",
        r"\bview(\s+all)?\s+\d*\s*repl(y|ies)\b",
        r"\breply\b",
        r"\breplies\b",
        r"\bantworten\b",
        r"коментар",
        r"комментар",
        r"відповісти",
        r"ответить",
    ]

    SHARE_PATTERNS = [
        r"\bsend to\b",
        r"\badd to story\b",
        r"\bcopy link\b",
        r"\bshare\b",
        r"\bdownload\b",
        r"\brepost\b",
        r"\bwhatsapp\b",
        r"\bthreads\b",
        r"\bsnapchat\b",
        r"\bmessenger\b",
        r"поділитися",
        r"поделиться",
        r"скопировать ссылку",
    ]

    SEARCH_PATTERNS = [
        r"ask meta ai",
        r"\brecent\b",
        r"\bsee all\b",
        r"\bclear all\b",
        r"recent searches",
        r"\bпоиск\b",
        r"\bпошук\b",
        r"\bsuchen\b",
    ]

    SEARCH_RESULTS_TABS = [
        r"\bfor you\b",
        r"\btop\b",
        r"\baccounts\b",
        r"\bprofiles\b",
        r"\bnot personalis(?:ed|z)\b",
        r"\bnot personalized\b",
        r"\breels\b",
        r"\baudio\b",
        r"\btags\b",
        r"\bplaces\b",
        r"\bаккаунты\b",
        r"\bрилс\b",
        r"\bаудио\b",
        r"\bметки\b",
        r"\bместа\b",
        r"\bkonten\b",
        r"\borte\b",
    ]

    SEARCH_ACCOUNTS_SECTION_PATTERN = r"^(accounts?|profiles?|аккаунты|акаунти|konten|cuentas|comptes)$"
    SEARCH_POSTS_SECTION_PATTERN = r"^(top\s+posts?|posts?|reels?|публикации|дописи|beiträge|publicaciones|publications|рилс)$"
    SEARCH_INLINE_FOLLOW_PATTERN = r"^(follow|following|requested|follow back|подписаться|підписатися|подписки|folgen|seguir|suivre)$"
    SEARCH_ACCOUNT_SUBTITLE_PATTERN = r"\b(followers?|followed by|подписчик\w*|підписник\w*|seguidores|abonnés)\b"
    SEARCH_SEE_ALL_PATTERN = r"^(see all|смотреть все|переглянути все|alle ansehen|ver todo|voir tout)$"

    METRIC_SLOTS: Dict[str, Tuple[float, float, float]] = {
        "likes": (0.490, 0.560, 0.528),
        "comments": (0.565, 0.638, 0.604),
        "reposts": (0.640, 0.720, 0.685),
        "shares": (0.725, 0.805, 0.771),
    }

    def is_app_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        return self.is_instagram_open(screen_image, text=text)

    def is_instagram_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects whether Instagram UI (Reels/Home/Explore/Profile/Modals) is active on screen."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_homescreen_open(screen_image, text=raw_text)[0]:
            return False, []
        if any(p in raw_text for p in ["icloud required", "enable icloud"]):
            return False, []

        matched = [p for p in self.INSTAGRAM_PATTERNS if re.search(p, raw_text)]
        if matched:
            return True, matched

        if self.is_more_sheet_open(screen_image, text=raw_text)[0]:
            return True, ["more_sheet"]
        if self.is_comment_section_open(screen_image, text=raw_text)[0]:
            return True, ["comments_sheet"]
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return True, ["profile_page"]
        if self.is_search_page_open(screen_image, text=raw_text)[0]:
            return True, ["search_page"]
        if self.is_wrong_feed_tab(screen_image, text=raw_text)[0]:
            return True, ["wrong_feed_tab"]

        if screen_image is not None:
            try:
                w, h = screen_image.size
                header = screen_image.crop((0, int(h * 0.03), w, int(h * 0.13)))
                gray = ImageOps.autocontrast(header.convert("L"), cutoff=2)
                h_text = self.ocr.extract_text(gray).lower()
                if any(w_hdr in h_text for w_hdr in ["reels", "рилс", "instagram", "following"]):
                    return True, ["enhanced_reels_header"]
            except Exception:
                pass

            metrics = self.extract_sidebar_metrics(screen_image)
            if metrics:
                return True, [f"reels_sidebar_{k}" for k in metrics.keys()]

        return False, []

    def is_more_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Instagram Reels '...' More options bottom sheet (contains Save, Remix, Interested, etc.)."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        matched = [p for p in self.MORE_SHEET_PATTERNS if re.search(p, raw_text)]
        if not matched:
            return False, []

        has_save = any(re.search(p, raw_text) for p in [r"\bsave\b", r"\bsaved\b", r"\bspeichern\b", r"\bсохранить\b", r"\bзберегти\b", r"\bguardar\b", r"\benregistrer\b"])
        has_secondary = any(re.search(p, raw_text) for p in [r"\binterested\b", r"\bnot interested\b", r"\bremix\b", r"\bsequence\b", r"\breport\b", r"\bmanage captions\b", r"why you['’]?re seeing this"])
        has_sheet_only = any(
            re.search(p, raw_text)
            for p in [r"\bremix\b", r"\bsequence\b", r"\breport\b", r"\bmanage captions\b", r"why you['’]?re seeing this"]
        )
        has_collection = any(
            re.search(p, raw_text) for p in [r"\badd to collection\b", r"zur sammlung", r"добавить в подборку", r"додати до добірки"]
        ) and any(
            re.search(p, raw_text) for p in [r"\bnew collection\b", r"\bsaved\b", r"\bview all\b", r"новая подборка"]
        )
        # Ignore the inline 'Not interested | Interested' pills shown at the bottom of a playing Reel
        if re.search(self.INLINE_COMMENT_BAR_PATTERN, raw_text) and not (has_save or has_collection or has_sheet_only):
            return False, []
        if not (has_save or has_collection or has_sheet_only):
            return False, []
        if not (len(matched) >= 2 or (has_save and has_secondary) or has_collection):
            return False, []

        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            if obs:
                sheet_hits: List[str] = []
                for item_txt, _cx, cy, _bw, _bh in obs:
                    if float(cy) < 0.35:
                        continue
                    item_low = item_txt.lower()
                    for p in self.MORE_SHEET_PATTERNS:
                        if re.search(p, item_low) and p not in sheet_hits:
                            sheet_hits.append(p)
                inline_only_patterns = {r"\binterested\b", r"\bnot interested\b"}
                has_non_inline = any(hit not in inline_only_patterns for hit in sheet_hits)
                if len(sheet_hits) >= 2 and has_non_inline:
                    return True, sheet_hits
                return False, []

        return True, matched

    def is_comment_section_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects whether the Instagram Reels comments sheet is open."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        cleaned = re.sub(self.INLINE_COMMENT_BAR_PATTERN + r"\.{0,3}", " ", raw_text)
        matched = [p for p in self.COMMENT_PATTERNS if re.search(p, cleaned)]
        if not matched:
            return False, []

        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            if obs:
                sheet_hits: List[str] = []
                for item_txt, cx, cy, _bw, _bh in obs:
                    cy_f = float(cy)
                    cx_f = float(cx)
                    item_low = item_txt.strip().lower()
                    if (
                        0.06 <= cy_f <= 0.42
                        and 0.30 <= cx_f <= 0.70
                        and re.match(r"^(comments|kommentare|комментарии|коментарі)$", item_low)
                    ):
                        if "comments_header" not in sheet_hits:
                            sheet_hits.append("comments_header")
                        continue
                    if not (0.15 <= cy_f <= 0.94):
                        continue
                    item_clean = re.sub(self.INLINE_COMMENT_BAR_PATTERN + r"\.{0,3}", " ", item_low)
                    for p in self.COMMENT_PATTERNS:
                        if re.search(p, item_clean) and p not in sheet_hits:
                            sheet_hits.append(p)
                return len(sheet_hits) > 0, sheet_hits

        return True, matched

    def is_share_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Instagram Reels Share / Send to sheet."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_primary = any(
            re.search(p, raw_text)
            for p in [r"\bsend to\b", r"\badd to story\b", r"\bcopy link\b", r"\bdownload\b", r"\brepost\b", r"\bwhatsapp\b", r"поделиться", r"поділитися"]
        )
        matched = [p for p in self.SHARE_PATTERNS if re.search(p, raw_text)]
        return (has_primary and len(matched) >= 2), matched

    def is_search_results_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Instagram Search results page with tabs (For you / Accounts / Reels / Audio / Tags / Places)."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        # Check top ~24% region where IG search tabs sit; only fall back to raw_text (excluding 'original audio') when no observations exist.
        search_band = header_text
        has_obs = False
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
                if obs:
                    has_obs = True
                    search_band = " ".join(t.lower() for t, _cx, cy, _bw, _bh in obs if float(cy) <= 0.24)
            except Exception:
                pass

        cleaned_raw = re.sub(r"\boriginal\s+audio\b", " ", raw_text)
        tab_source = search_band if has_obs else f"{search_band} {cleaned_raw}".strip()

        matched_tabs = [t for t in self.SEARCH_RESULTS_TABS if re.search(t, tab_source)]
        # Avoid false-triggering on Reels feed ("Reels" + "For you")
        has_reels_tab = any(re.search(r"\breels\b|\bрилс\b", t) for t in matched_tabs)
        has_ig_search_tabs = any(
            re.search(p, tab_source)
            for p in [
                r"\baccounts\b",
                r"\bprofiles\b",
                r"\bnot personalis(?:ed|z)\b",
                r"\bnot personalized\b",
                r"\baudio\b",
                r"\btags\b",
                r"\bplaces\b",
                r"\btop\b",
                r"\bаккаунты\b",
                r"\bаудио\b",
                r"\bметки\b",
                r"\bместа\b",
            ]
        )
        if len(matched_tabs) >= 2 and (has_ig_search_tabs or not has_reels_tab):
            return True, matched_tabs
        if re.search(r"see all results|no results found|результаты поиска", raw_text):
            return True, ["explicit_results_marker"]
        return False, []

    def analyze_search_results_layout(self, screen_image: Image.Image) -> Dict[str, Any]:
        """
        Inspects the Instagram search results body (below the top tab bar y>=0.155 and
        above bottom nav y<=0.89) to detect whether an 'Accounts' section sits above 'Posts'
        and locate a safe tile tap y-range inside the 'Posts'/'Reels' grid.
        """
        observations = []
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                observations = self.ocr.extract_observations(screen_image) or []
            except Exception:
                observations = []

        accounts_header_y: Optional[float] = None
        posts_header_y: Optional[float] = None
        account_row_ys: List[float] = []
        see_all_y: Optional[float] = None
        body_obs_count = 0

        for text, cx, cy, _bw, _bh in observations:
            fx = float(cx)
            fy = float(cy)
            if not (0.155 <= fy <= 0.89):
                continue
            clean = str(text or "").strip().lower()
            if not clean:
                continue
            body_obs_count += 1
            clean_no_punct = re.sub(r"[^\w\s]+", "", clean).strip()
            has_digits = bool(re.search(r"\d", clean))

            if fx <= 0.58 and not has_digits:
                if re.match(self.SEARCH_POSTS_SECTION_PATTERN, clean_no_punct):
                    if posts_header_y is None or fy < posts_header_y:
                        posts_header_y = fy
                    continue
                if re.match(self.SEARCH_ACCOUNTS_SECTION_PATTERN, clean_no_punct):
                    if accounts_header_y is None or fy < accounts_header_y:
                        accounts_header_y = fy
                    continue

            if fx >= 0.65 and re.match(self.SEARCH_INLINE_FOLLOW_PATTERN, clean_no_punct):
                account_row_ys.append(fy)
                continue

            if re.search(self.SEARCH_ACCOUNT_SUBTITLE_PATTERN, clean):
                account_row_ys.append(fy)
                continue

            if fx >= 0.62 and fy <= 0.65 and re.match(self.SEARCH_SEE_ALL_PATTERN, clean_no_punct):
                if see_all_y is None or fy < see_all_y:
                    see_all_y = fy

        if posts_header_y is not None:
            account_row_ys = [y for y in account_row_ys if y < posts_header_y]

        has_accounts_section = (
            (accounts_header_y is not None)
            or (len(account_row_ys) > 0)
            or (see_all_y is not None and posts_header_y is None)
        )

        if posts_header_y is not None:
            if posts_header_y <= 0.72:
                tap_min = min(0.80, posts_header_y + 0.08)
                tap_max = max(tap_min + 0.02, min(0.84, posts_header_y + 0.17))
                return {
                    "has_accounts_section": has_accounts_section,
                    "accounts_header_y": accounts_header_y,
                    "posts_header_y": posts_header_y,
                    "account_row_count": len(account_row_ys),
                    "body_obs_count": body_obs_count,
                    "ready_to_tap": True,
                    "needs_scroll": False,
                    "tap_y_range": (round(tap_min, 3), round(tap_max, 3)),
                    "reason": f"posts_section_visible_y={posts_header_y:.2f}",
                }
            return {
                "has_accounts_section": has_accounts_section,
                "accounts_header_y": accounts_header_y,
                "posts_header_y": posts_header_y,
                "account_row_count": len(account_row_ys),
                "body_obs_count": body_obs_count,
                "ready_to_tap": False,
                "needs_scroll": True,
                "tap_y_range": (0.28, 0.36),
                "reason": f"posts_header_too_low_y={posts_header_y:.2f}",
            }

        if has_accounts_section:
            return {
                "has_accounts_section": True,
                "accounts_header_y": accounts_header_y,
                "posts_header_y": None,
                "account_row_count": len(account_row_ys),
                "body_obs_count": body_obs_count,
                "ready_to_tap": False,
                "needs_scroll": True,
                "tap_y_range": (0.28, 0.36),
                "reason": "accounts_section_above_posts",
            }

        return {
            "has_accounts_section": False,
            "accounts_header_y": None,
            "posts_header_y": None,
            "account_row_count": 0,
            "body_obs_count": body_obs_count,
            "ready_to_tap": True,
            "needs_scroll": False,
            "tap_y_range": (0.28, 0.36),
            "reason": "direct_media_grid",
        }

    def is_search_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Instagram Explore or Search input screen."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        if any(re.search(p, raw_text) for p in [r"ask meta ai", r"recent searches", r"\bclear all\b"]):
            return True, ["ig_search_input"]

        # Explore page shows top search bar ("Search" / "Ask Meta AI or Search") without Reels header
        has_search_in_header = bool(re.search(r"\b(search|поиск|пошук|suchen)\b", header_text))
        has_reels_header = bool(re.search(r"\b(reels|рилс)\b", header_text))
        if has_search_in_header and not has_reels_header:
            if any(re.search(p, raw_text) for p in [r"\brecent\b", r"\bsee all\b", r"\bcancel\b", r"\bотмена\b", r"\bвідміна\b"]):
                return True, ["ig_search_header_and_controls"]
            has_reel_player_cues = bool(
                re.search(self.INLINE_COMMENT_BAR_PATTERN, raw_text)
                or re.search(r"\boriginal\s+audio\b|оригинальное\s+аудио|оригінальне\s+аудіо|\boriginalton\b", raw_text)
            )
            if re.search(r"\bfor you\b", header_text) and not has_reel_player_cues:
                return True, ["ig_explore_grid"]
            # Pure Explore grid has search bar in header and lacks Reels sidebar metrics (ignore stray grid thumbnail counts)
            metrics = self.extract_sidebar_metrics(screen_image) if screen_image is not None else {}
            if not metrics or (len(metrics) < 3 and not has_reel_player_cues):
                return True, ["ig_explore_grid"]

        return False, []

    def _has_reels_bottom_nav(self, screen_image: Optional[Image.Image]) -> bool:
        """
        Fast pixel check (~1ms) for Instagram's 5-tab bottom navigation bar with the Reels tab active.
        Distinguishes a Reels-tab video/Ad (where 'Reels | Friends' header may be hidden) from an
        Explore/Search full-screen Reel ('search_video'), which hides the 5-tab bar.
        """
        if screen_image is None:
            return False
        try:
            from ...vision.visual_verifier import FrameView, LayoutProbe

            probe = getattr(self, "_reels_bottom_nav_probe", None)
            if probe is None:
                probe = LayoutProbe(
                    name="bottom_nav_5_reels",
                    kind="bottom_nav_5",
                    region=(0.0, 0.905, 1.0, 0.968),
                    params={"expected_active_tab": 1},
                )
                self._reels_bottom_nav_probe = probe
            res = probe.evaluate(FrameView(screen_image))
            return bool(res.passed)
        except Exception:
            return False

    def is_search_video_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects a full-screen Reel opened from Explore or Search results."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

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

        # Main Reels tab displays 'Reels' + 'Following'/'Friends'/'For you'; Home feed displays 'Instagram' / 'Your story'
        if re.search(r"\b(your story|suggested for you)\b", raw_text) or re.search(r"\binstagram\b", header_text):
            return False, []
        if re.search(r"\b(reels|рилс)\b", header_text) and re.search(
            r"\b(following|friends|for you|подписки|підписки|друзья|друзі)\b", header_text
        ):
            return False, []

        metrics = self.extract_sidebar_metrics(screen_image) if screen_image is not None else {}
        has_reel_overlay = bool(
            re.search(
                r"\b(original audio|follow|following|reels|рилс|оригинальное аудио|оригінальне аудіо|originalton|подписаться|подписки|підписатися|підписки|folgen)\b",
                raw_text,
            )
        )
        has_post_overlay = bool(
            re.search(r"\b(likes?|liked by|view all\s+\d*\s*comments?|add\s+(?:a\s+)?comment)\b", raw_text)
            or re.search(self.INLINE_COMMENT_BAR_PATTERN, raw_text)
        )
        has_comment_bar = bool(re.search(self.INLINE_COMMENT_BAR_PATTERN, raw_text))
        has_explore_header = bool(
            re.search(r"\b(explore|search|posts?|публикации|дописи|beiträge|поиск|пошук|suchen)\b", header_text)
        )
        if not has_comment_bar and not metrics and self.is_wrong_feed_tab(screen_image, text=raw_text)[0]:
            return False, []
        is_fullscreen_reel = (
            (has_comment_bar and (bool(metrics) or has_reel_overlay or has_post_overlay))
            or (bool(metrics) and (has_explore_header or has_reel_overlay))
        )
        if is_fullscreen_reel:
            if not has_comment_bar and not has_explore_header and self._has_reels_bottom_nav(screen_image):
                return False, []
            return True, ["search_reel_active"]

        return False, []

    def is_wrong_feed_tab(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Instagram Home Feed or DM Inbox instead of Reels tab."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        # Home feed cues
        if any(
            re.search(p, raw_text)
            for p in [r"\byour story\b", r"\bsuggested for you\b", r"\bview all\s+\d*\s*comments?\b", r"\bliked by\b.*\band\b"]
        ):
            return True, ["ig_home_feed"]
        if re.search(r"\binstagram\b", header_text) and not re.search(r"\breels\b", header_text):
            return True, ["ig_home_header"]
        if (
            re.search(r"\bfor you\b", header_text)
            and not re.search(r"\b(reels|рилс|search|поиск|пошук|suchen)\b", header_text)
            and not self.is_search_results_open(screen_image, text=raw_text)[0]
        ):
            return True, ["ig_home_for_you_header"]

        # DM Inbox cues
        if any(re.search(p, header_text) for p in [r"\bmessages\b", r"\brequests\b", r"\bnotes\b"]) or (
            re.search(r"\bprimary\b", raw_text) and re.search(r"\bgeneral\b", raw_text)
        ):
            return True, ["ig_dm_inbox"]

        # Scrolled Home Feed post preview (horizontal action counts at y=0.84..0.91, no right-edge Reels sidebar, no 'Add comment...')
        if (
            not re.search(r"\b(reels|рилс|search|поиск|пошук|suchen)\b", header_text)
            and not re.search(self.INLINE_COMMENT_BAR_PATTERN, raw_text)
            and screen_image is not None
        ):
            sidebar = self.extract_sidebar_metrics(screen_image)
            if not sidebar and not self.is_profile_page_open(screen_image, text=raw_text)[0]:
                obs = self.ocr.extract_observations(screen_image) if hasattr(self.ocr, "extract_observations") else []
                horiz_counts = 0
                has_top_audio = False
                for o_txt, ox, oy, _bw, _bh in (obs or []):
                    fx, fy = float(ox), float(oy)
                    clean_o = str(o_txt or "").strip().lower()
                    if 0.84 <= fy <= 0.91 and 0.06 <= fx <= 0.68:
                        if any(re.match(r"^\d+(?:[.,]\d+)?[km]?$", tok) for tok in clean_o.split()):
                            horiz_counts += 1
                    if fy <= 0.17 and ("original audio" in clean_o or "translate with ai" in clean_o):
                        has_top_audio = True
                if horiz_counts >= 2 or has_top_audio or "translate with ai" in raw_text:
                    return True, ["ig_home_post_preview"]

        return False, []

    def has_blue_follow_button(self, screen_image: Image.Image) -> Tuple[bool, Optional[Tuple[float, float]]]:
        """
        Detects Instagram's signature blue/indigo Follow button (#0095F6 / #445DFF)
        in the profile action row (x: [0.04, 0.58], y: [0.28, 0.43]).
        """
        if not screen_image:
            return False, None
        try:
            w, h = screen_image.size
            crop = screen_image.crop((int(w * 0.04), int(h * 0.28), int(w * 0.58), int(h * 0.43)))
            arr = np.array(crop)
            # Instagram blue/indigo: low R, moderate G, high B
            mask = (arr[:, :, 0] < 115) & (arr[:, :, 1] >= 70) & (arr[:, :, 1] <= 190) & (arr[:, :, 2] > 190)
            blue_ratio = float(np.mean(mask))
            if blue_ratio > 0.10:
                y_indices, x_indices = np.where(mask)
                if len(x_indices) > 0 and len(y_indices) > 0:
                    rel_cx = float(np.mean(x_indices)) / crop.width
                    rel_cy = float(np.mean(y_indices)) / crop.height
                    abs_cx = (0.04 + rel_cx * 0.54) * w
                    abs_cy = (0.28 + rel_cy * 0.15) * h
                    return True, (abs_cx, abs_cy)
                return True, (w * 0.24, h * 0.36)
        except Exception:
            pass
        return False, None

    def has_unfollowed_button(self, screen_image: Image.Image) -> Tuple[bool, Optional[Tuple[float, float]]]:
        return self.has_blue_follow_button(screen_image)

    def is_profile_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Instagram own profile tab or creator profile page."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_homescreen_open(screen_image, text=raw_text)[0]:
            return False, []

        # Own profile indicators
        has_own = any(
            w in raw_text
            for w in ["edit profile", "share profile", "professional dashboard", "profil bearbeiten", "редактировать профиль", "редагувати профіль"]
        )
        has_posts = bool(re.search(r"\b(posts?|публикац|допис|beiträge)\b", raw_text))
        has_followers = bool(re.search(r"\b(followers?|follower|подписчик|підписник|читач)\b", raw_text))
        has_following = bool(re.search(r"\b(following|подписк|підписк|abonniert|folge ich)\b", raw_text))

        if has_own and (has_posts or has_followers or has_following):
            return True, ["profile_tab", "edit_profile"]

        if has_posts and has_followers and has_following:
            return True, ["author_profile", "posts_followers_following"]

        has_follow_btn = bool(re.search(r"\b(follow|following|requested|follow back|подписаться|підписатися|folgen)\b", raw_text))
        has_msg_btn = bool(re.search(r"\b(message|nachricht|сообщение|повідомлення)\b", raw_text))
        has_blue, _ = self.has_blue_follow_button(screen_image)

        if has_blue and (has_follow_btn or has_msg_btn or has_followers or has_posts):
            return True, ["author_profile", "blue_follow_btn"]

        if has_follow_btn and has_msg_btn and (has_followers or has_following or has_posts):
            return True, ["author_profile", "follow_and_message"]

        return False, []

    def is_already_following_author(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        """Returns True if the viewed Instagram creator profile is already followed / requested."""
        has_blue, _ = self.has_blue_follow_button(screen_image)
        if has_blue:
            return False

        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        obs = self.ocr.extract_observations(screen_image) if screen_image else []
        for o_text, cx, cy, _bw, _bh in obs:
            if 0.20 <= float(cy) <= 0.48 and float(cx) < 0.70:
                clean = o_text.strip().lower()
                if clean in ("following", "requested", "abonniert", "angefragt", "подписки", "вы подписаны", "ви підписані", "siguiendo"):
                    return True
                if clean in ("follow", "follow back", "folgen", "подписаться", "підписатися", "seguir"):
                    return False

        if re.search(r"\b(following|requested)\s+(message|email|contact)\b", raw_text):
            return True
        return False

    def find_follow_button_coords(self, screen_image: Image.Image) -> Optional[Tuple[float, float]]:
        """Locates Instagram Follow button via OCR observations or blue button centroid."""
        if not screen_image:
            return None
        w, h = screen_image.size
        observations = self.ocr.extract_observations(screen_image)
        for text, cx, cy, _bw, _bh in observations:
            clean = re.sub(r"^[+\s]+", "", text.strip().lower())
            if clean in ("follow", "follow back", "folgen", "подписаться", "підписатися", "seguir", "suivre"):
                if 0.20 <= float(cy) <= 0.48 and float(cx) < 0.70:
                    return float(cx) * w, float(cy) * h

        has_blue, blue_coords = self.has_blue_follow_button(screen_image)
        if has_blue and blue_coords:
            return blue_coords
        return None

    def find_comment_icon_coords(self, screen_image: Optional[Image.Image]) -> Optional[Tuple[float, float]]:
        """
        Locates the Instagram Reels comment speech-bubble icon on the right sidebar.
        Accounts for dynamic ~5.4% vertical shifts when inline preference pills appear.
        Uses fast edge-ZNCC template matching first, then OCR numeric counter offsets.
        """
        if screen_image is None:
            return None
        w, h = screen_image.size

        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_IG_TEMPLATES_DIR

            if self._comment_icon_probe is None:
                self._comment_icon_probe = TemplateProbe(
                    name="comment_outline",
                    template_path=os.path.join(DEFAULT_IG_TEMPLATES_DIR, "comment_outline.png"),
                    search_region=(0.86, 0.46, 0.98, 0.64),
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
                clean = txt.strip()
                if float(cx) > 0.85 and 0.42 <= float(cy) <= 0.65:
                    if re.match(r"^\d+(?:[.,]\d+)?\s*[kmbt]?$", clean, re.IGNORECASE):
                        counters.append((clean, float(cy)))
            counters.sort(key=lambda item: item[1])
            if len(counters) >= 2 and 0.055 <= (counters[1][1] - counters[0][1]) <= 0.11:
                cy_comm = counters[1][1]
                return 0.922 * w, max(0.45, cy_comm - 0.033) * h

        return None

    def find_author_handle_coords(self, screen_image: Image.Image) -> Optional[Tuple[float, float]]:
        """Locates creator username in bottom-left overlay of Instagram Reels."""
        if not screen_image:
            return None
        w, h = screen_image.size
        observations = self.ocr.extract_observations(screen_image)
        ignored = {"follow", "following", "original", "audio", "reels", "sponsored", "more", "subscribe"}

        for text, cx, cy, _bw, _bh in observations:
            clean = text.strip()
            if 0.68 <= float(cy) <= 0.85 and float(cx) < 0.62 and 2 <= len(clean) <= 34:
                low = clean.lower().lstrip("@")
                if clean.startswith("#"):
                    continue
                if any(ign == low or low.startswith(ign + " ") for ign in ignored):
                    continue
                if re.match(r"^@?[A-Za-z0-9_.]{2,30}$", clean.split()[0]):
                    return float(cx) * w, float(cy) * h
        return None

    def is_sound_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if any(p in raw_text for p in ["your story", "watch more reels", "watch again"]):
            return False, []
        if self.extract_sidebar_metrics(screen_image) if screen_image is not None else {}:
            return False, []
        if re.search(r"\b(use audio|save audio|использовать аудио|використати аудіо|audio verwenden)\b", raw_text):
            return True, ["ig_audio_page"]
        if "original audio" in raw_text and "trending" in raw_text and "for you" not in raw_text:
            return True, ["ig_original_audio_page"]
        return False, []

    def is_camera_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.extract_sidebar_metrics(screen_image) if screen_image is not None else {}:
            return False, []
        cam_hits = [p for p in [r"\bpost\b", r"\bstory\b", r"\breel\b", r"\blive\b", r"\beffects\b", r"\blength\b", r"\bspeed\b", r"\btimer\b"] if re.search(p, raw_text)]
        if len(cam_hits) >= 2 and not re.search(r"\b(followers|following|posts)\b", raw_text):
            return True, cam_hits
        return False, []

    def is_live_room_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if re.search(r"\blive\b", raw_text) and any(
            re.search(p, raw_text) for p in [r"\bjoin live\b", r"\brequest to join\b", r"\bviewers\b", r"\blive video has ended\b"]
        ):
            return True, ["ig_live_room"]
        return False, []

    def is_story_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if re.search(r"\bsend message\b", raw_text) and not re.search(r"\breels\b", raw_text):
            if re.search(r"\b\d+[hm]\b", raw_text):
                return True, ["ig_story_viewer"]
            # Sponsored / Ad stories omit the '2h'/'5m' age token and show 'Ad'/'Sponsored' next to 'Send message...'
            if re.search(r"\b(ad|sponsored|learn more|shop now|install)\b", raw_text) and not re.search(
                r"\b(messages|primary|general|requests|inbox)\b", raw_text
            ):
                return True, ["ig_story_ad_viewer"]
        return False, []

    def is_feed_navigation_visible(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()
        if self.is_wrong_feed_tab(screen_image, text=raw_text)[0]:
            return False
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return False
        if self.is_search_page_open(screen_image, text=raw_text)[0] or self.is_search_results_open(screen_image, text=raw_text)[0]:
            return False
        if re.search(r"\b(reels|рилс)\b", header_text):
            return True
        metrics = self.extract_sidebar_metrics(screen_image) if screen_image is not None else {}
        return len(metrics) >= 1 and not re.search(r"\binstagram\b", header_text)

    def detect_screen_state(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """Classifies the current Instagram iOS screen state (with optional shadow/hybrid visual verification)."""
        if self._visual_mode == "hybrid" and self.visual_verifier is not None and screen_image is not None:
            visual_res = self.detect_screen_state_fast(screen_image)
            if (
                visual_res is not None
                and not visual_res.escalate_to_ocr
                and visual_res.confidence >= self._visual_threshold
                and visual_res.state in ("search_video", "feed", "search", "feed_wrong_tab", "profile")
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
                        f"[VisualShadow] mismatch ocr={ocr_state} vs visual={visual_res.state} "
                        f"(conf={visual_res.confidence:.2f}, vis={visual_res.latency_ms:.1f}ms, ocr={ocr_ms:.1f}ms)"
                    )
            return ocr_state, ocr_markers

        return self._detect_screen_state_ocr(screen_image)

    def _detect_screen_state_ocr(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """OCR-backed classification for Instagram iOS screen states."""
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

        is_likes, lk_markers = self.is_likes_list_open(screen_image, text=text)
        if is_likes:
            return "likes_list", lk_markers

        is_cam, cam_markers = self.is_camera_open(screen_image, text=text)
        if is_cam:
            return "camera", cam_markers

        is_snd, snd_markers = self.is_sound_page_open(screen_image, text=text)
        if is_snd:
            return "sound", snd_markers

        is_lv, lv_markers = self.is_live_room_open(screen_image, text=text)
        if is_lv:
            return "live", lv_markers

        is_story, st_markers = self.is_story_open(screen_image, text=text)
        if is_story:
            return "story", st_markers

        is_results, res_markers = self.is_search_results_open(screen_image, text=text)
        if is_results:
            return "search", res_markers + ["search_results"]

        is_srch, sr_markers = self.is_search_page_open(screen_image, text=text)
        if is_srch:
            return "search", sr_markers

        is_prof, p_markers = self.is_profile_page_open(screen_image, text=text)
        if is_prof:
            return "profile", p_markers

        is_ad_pg, ad_markers = self.is_ad_page_open(screen_image, text=text)
        if is_ad_pg:
            return "ad_page", ad_markers

        is_sv, sv_markers = self.is_search_video_open(screen_image, text=text)
        if is_sv:
            return "search_video", sv_markers

        is_wrong_tab, wt_markers = self.is_wrong_feed_tab(screen_image, text=text)
        if is_wrong_tab:
            return "feed_wrong_tab", wt_markers

        is_ig, ig_markers = self.is_instagram_open(screen_image, text=text)
        if is_ig:
            if self.is_feed_navigation_visible(screen_image, text=text):
                return "feed", ig_markers
            return "feed_wrong_tab", ["ig_non_fullscreen_feed"]

        return "unknown", []
