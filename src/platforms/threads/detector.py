import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image

from ...vision.detector import ScreenDetector

logger = logging.getLogger(__name__)


class ThreadsScreenDetector(ScreenDetector):
    """
    Meta Threads (com.burbn.barcelona) iOS screen state detector for:
    - Home 'For You' / 'Following' scrolling post feed (with visible or auto-hidden bottom bar)
    - Full-screen Thread Detail ('comments') view (< Back | Thread | Add your reply...)
    - Search Landing/Input ('search') and Search Results post stream ('search_video')
    - Own & Creator Profiles ('profile')
    - Messages / Activity / New thread composer / Feed switcher ('other_tab')
    - Action sheets ('more_sheet', 'share'), popups/CAPTCHA, and in-app ad pages
    """

    def __init__(self, ocr=None):
        super().__init__(ocr=ocr)
        self._visual_mode: str = "ocr_only"
        self._visual_threshold: float = 0.75
        self.visual_verifier: Optional[Any] = None
        self.action_verifier: Optional[Any] = None
        self.visual_tracker: Optional[Any] = None
        self._heart_probe: Optional[Any] = None
        self._comment_probe: Optional[Any] = None
        self._plus_probe: Optional[Any] = None
        self._fab_probe: Optional[Any] = None
        self._logo_probe: Optional[Any] = None
        self._back_probe: Optional[Any] = None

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
        from .visual_signatures import build_threads_visual_verifier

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
            self.visual_verifier = build_threads_visual_verifier(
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
            logger.debug(f"Threads fast visual check error: {e}")
            return None

    def get_visual_verification_stats(self) -> Dict[str, Any]:
        if self.visual_tracker is not None:
            stats = self.visual_tracker.get_summary()
            stats["platform"] = "threads"
            return stats
        return {
            "enabled": False,
            "mode": self._visual_mode,
            "platform": "threads",
            "total_checks": 0,
        }

    AD_PATTERNS = ScreenDetector.AD_PATTERNS + [
        r"\bsponsored\b",
        r"\blearn more\b",
        r"\bshop now\b",
        r"\binstall\b",
        r"\bget app\b",
        r"\bdownload now\b",
    ]

    CAPTCHA_PATTERNS = ScreenDetector.CAPTCHA_PATTERNS + [
        r"confirm you['’]?re human",
        r"we suspect automated behavior",
        r"help us confirm it['’]?s you",
        r"try again later",
        r"we restrict certain activity",
        r"your account has been suspended",
        r"enter the code",
    ]

    POPUP_PATTERNS = {
        "notifications": [
            r"turn on notifications",
            r"enable notifications",
            r"allow threads to send",
            r"notifications keep you",
        ],
        "login": [
            r"log in with instagram",
            r"continue as\b",
            r"switch account",
            r"log into threads",
        ],
        "tracking": [
            r"allow .* to track",
            r"ask app not to track",
        ],
        "rating": [
            r"enjoying threads\?",
            r"rate threads",
        ],
        "update": [
            r"update threads",
            r"new version available",
        ],
    }

    THREADS_PATTERNS = [
        r"\bthreads\b",
        r"\bfor you\b",
        r"\bwhat['’]?s new\?",
        r"\badd your reply\b",
        r"\bview activity\b",
        r"\bshow replies\b",
        r"\btop posts\b",
        r"\brelated profiles\b",
        r"\bfollow suggestions\b",
        r"\bnew thread\b",
        r"\bsuggested for you\b",
    ]

    MORE_SHEET_PATTERNS = [
        r"\bunfollow\b",
        r"\bnot interested\b",
        r"\bhide\b",
        r"\bmute\b",
        r"\brestrict\b",
        r"\bblock\b",
        r"\breport\b",
        r"\bcopy link\b",
        r"\bshare via\b",
        r"\bvisit profile\b",
    ]

    SHARE_PATTERNS = [
        r"\bcopy link\b",
        r"\bshare via\b",
        r"\badd to story\b",
        r"\bpost to feed\b",
        r"\bsend on instagram\b",
        r"\bmessages\b",
        r"\bairdrop\b",
        r"скопировать ссылку",
        r"копіювати посилання",
    ]

    # Pre-compiled relative-age pattern (5m, 8h, 1d, 2w, or DD/MM/YY)
    _POST_AGE_RE = re.compile(r"(?:\b\d{1,2}[smhdw]\b|\b\d{2}/\d{2}/\d{2}\b)")

    def _get_observations(self, screen_image: Optional[Image.Image]) -> List[Tuple[str, float, float, float, float]]:
        if screen_image is None or not hasattr(self.ocr, "extract_observations"):
            return []
        try:
            return self.ocr.extract_observations(screen_image) or []
        except Exception:
            return []

    def is_homescreen_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Detects iOS SpringBoard / Homescreen without false-triggering on Threads UI
        ('Follow suggestions', '@threads', or posts mentioning other iOS app names).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        threads_exclusions = (
            "follow suggestions",
            "add your reply",
            "view activity",
            "show replies",
            "top posts",
            "related profiles",
            "edit profile",
            "view insights",
            "new thread",
            "what's new?",
            "suggested for you",
        )
        if any(tok in raw_text for tok in threads_exclusions):
            return False, []

        springboard_patterns = (
            r"\bapp library\b",
            r"\bsiri suggestions\b",
            r"\bslide to unlock\b",
            r"\bpress home to unlock\b",
            r"\bedit home screen\b",
            r"\bwidgets\b",
            r"\bspotlight\b",
        )
        matched = [p for p in springboard_patterns if re.search(p, raw_text)]
        if matched:
            return True, matched

        obs = self._get_observations(screen_image)
        if self._count_post_card_signals(obs, raw_text) > 0:
            return False, []

        springboard_apps = (
            "whatsapp",
            "settings",
            "app store",
            "facetime",
            "calendar",
            "photos",
            "safari",
            "reddit",
            "netflix",
            "notion",
            "linkedin",
            "testflight",
            "webdriveragent",
        )
        app_hits = [app for app in springboard_apps if app in raw_text]
        if len(app_hits) >= 3:
            return True, app_hits[:3]
        return False, []

    def is_app_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        return self.is_threads_open(screen_image, text=text)

    def _has_top_threads_logo(self, screen_image: Optional[Image.Image]) -> bool:
        if screen_image is None:
            return False
        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_THREADS_TEMPLATES_DIR

            if self._logo_probe is None:
                self._logo_probe = TemplateProbe(
                    name="threads_logo_top",
                    template_path=os.path.join(DEFAULT_THREADS_TEMPLATES_DIR, "threads_logo_top.png"),
                    search_region=(0.32, 0.042, 0.56, 0.102),
                    expected_norm_size=(0.067, 0.038),
                    min_score=0.52,
                    use_edges=True,
                )
            res = self._logo_probe.evaluate(FrameView(screen_image))
            return bool(res.passed)
        except Exception:
            return False

    def _count_post_card_signals(
        self, obs: List[Tuple[str, float, float, float, float]], raw_text: str
    ) -> int:
        """Counts distinct post-card cues (relative timestamps like '8h'/'1d'/'13/09/24' or '@threads' watermark)."""
        hits = 0
        for txt, cx, cy, _bw, _bh in obs:
            fy = float(cy)
            if not (0.12 <= fy <= 0.985):
                continue
            low = str(txt or "").strip().lower()
            if self._POST_AGE_RE.search(low):
                hits += 1
            elif float(cx) >= 0.84 and "threads" in low:
                hits += 1
        if hits == 0 and self._POST_AGE_RE.search(raw_text):
            hits = 1
        return hits

    def is_threads_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects whether Meta Threads iOS UI is active on screen."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_homescreen_open(screen_image, text=raw_text)[0]:
            return False, []
        if any(p in raw_text for p in ["icloud required", "enable icloud"]):
            return False, []

        matched = [p for p in self.THREADS_PATTERNS if re.search(p, raw_text)]
        if matched:
            return True, matched

        if self.is_comment_section_open(screen_image, text=raw_text)[0]:
            return True, ["thread_detail"]
        if self.is_more_sheet_open(screen_image, text=raw_text)[0]:
            return True, ["more_sheet"]
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return True, ["profile_page"]
        if self.is_search_results_open(screen_image, text=raw_text)[0]:
            return True, ["search_results"]
        if self.is_search_page_open(screen_image, text=raw_text)[0]:
            return True, ["search_page"]

        obs = self._get_observations(screen_image)
        post_hits = self._count_post_card_signals(obs, raw_text)
        if post_hits >= 2:
            return True, ["post_cards"]
        if post_hits >= 1 and len(obs) >= 2:
            return True, ["post_card_feed"]

        if self._has_top_threads_logo(screen_image):
            return True, ["threads_logo_top"]

        return False, []

    def is_comment_input_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        True ONLY when the virtual iOS keyboard is visibly open for reply/post composition.
        Idle 'Add your reply...' bar at the bottom of a Thread detail view does NOT count as comment_input.
        """
        obs = self._get_observations(screen_image)
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()

        has_kb_keys = False
        kb_hits = 0
        for txt, _cx, cy, _bw, _bh in obs:
            if float(cy) >= 0.68:
                low = str(txt or "").strip().lower()
                if low in ("123", "return", "search", "space", "done", "go", "send", "emoji"):
                    kb_hits += 1
        if kb_hits >= 2 or (re.search(r"\b123\b", raw_text) and re.search(r"\b(return|search|send)\b", raw_text)):
            has_kb_keys = True

        if not has_kb_keys:
            return False, []

        if any(p in raw_text for p in ("reply to", "add your reply", "add to thread", "what's new", "new thread")):
            return True, ["threads_reply_keyboard"]
        return False, []

    def is_comment_section_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects full-screen Thread Detail view (< Back | Thread | X views | Add your reply...)."""
        return self.is_thread_detail_open(screen_image, text=text)

    def is_thread_detail_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Threads' full-screen Thread Detail view cleanly ahead of feed fallbacks."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        obs = self._get_observations(screen_image)
        markers: List[str] = []

        has_top_thread = False
        has_top_back = False
        has_footer_reply = False
        has_view_activity = False
        has_show_replies = False

        for txt, cx, cy, _bw, _bh in obs:
            fx, fy = float(cx), float(cy)
            low = str(txt or "").strip().lower()
            if fy <= 0.12:
                if re.search(r"\bthread\b", low) or re.search(r"\bviews\b", low):
                    has_top_thread = True
                if fx <= 0.25 and ("back" in low or "<" in low):
                    has_top_back = True
            if fy >= 0.83 and ("add your reply" in low or "reply to" in low or "limiting who can reply" in low):
                has_footer_reply = True
            if fx >= 0.62 and "view activity" in low:
                has_view_activity = True
            if "show replies" in low:
                has_show_replies = True

        if has_top_thread and has_top_back:
            markers.append("thread_header_back")
        if has_footer_reply:
            markers.append("add_your_reply_footer")
        if has_view_activity:
            markers.append("view_activity")
        if has_show_replies:
            markers.append("show_replies")

        if not markers:
            if re.search(r"\badd your reply\b", raw_text) or (
                re.search(r"\bback\b", raw_text)
                and re.search(r"\bthread\b", raw_text)
                and re.search(r"\bviews\b", raw_text)
            ):
                markers.append("thread_detail_text")
            elif re.search(r"\bview activity\b", raw_text) and re.search(r"\bshow replies\b", raw_text):
                markers.append("thread_activity_replies")

        return (len(markers) > 0), markers

    def is_search_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Threads Search landing or focused Search input screen (before results load)."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        obs = self._get_observations(screen_image)
        markers: List[str] = []

        if "follow suggestions" in raw_text:
            markers.append("follow_suggestions")

        has_top_search_hdr = False
        has_recent_hdr = False
        for txt, cx, cy, _bw, _bh in obs:
            fx, fy = float(cx), float(cy)
            low = str(txt or "").strip().lower()
            if fy <= 0.14 and fx <= 0.35 and "search" in low and "messages" not in raw_text:
                has_top_search_hdr = True
            if fy <= 0.16 and fx <= 0.25 and low == "recent":
                has_recent_hdr = True

        if has_top_search_hdr and ("follow suggestions" in raw_text or has_recent_hdr or "edit" in raw_text):
            markers.append("search_header")

        if "messages" in raw_text and "live chats" in raw_text:
            return False, []

        if self.is_search_results_open(screen_image, text=raw_text)[0]:
            return False, []

        if len(markers) > 0:
            return True, markers
        if has_top_search_hdr and not self._count_post_card_signals(obs, raw_text):
            return True, ["search_input"]

        # Search Results skeleton loading screen: '<' back chevron + compact query pill at y~0.078, 0 loaded posts yet
        if self._has_top_back_chevron(screen_image) and self._count_post_card_signals(obs, raw_text) == 0:
            has_compact_query = any(
                0.055 <= float(cy) <= 0.095
                and 0.14 <= float(cx) <= 0.65
                and float(bw) <= 0.50
                and len(str(txt or "").strip()) >= 2
                and "threads" not in str(txt or "").lower()
                and "back" not in str(txt or "").lower()
                for txt, cx, cy, bw, _bh in obs
            )
            if has_compact_query and not self.is_thread_detail_open(screen_image, text=raw_text)[0]:
                return True, ["search_results_loading"]
        return False, []

    def _has_top_back_chevron(self, screen_image: Optional[Image.Image]) -> bool:
        """Detects Threads' top-left '<' back chevron via template matching (used when OCR misses '<')."""
        if screen_image is None:
            return False
        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_THREADS_TEMPLATES_DIR

            if self._back_probe is None:
                self._back_probe = TemplateProbe(
                    name="back_chevron",
                    template_path=os.path.join(DEFAULT_THREADS_TEMPLATES_DIR, "back_chevron.png"),
                    search_region=(0.02, 0.048, 0.11, 0.102),
                    expected_norm_size=(0.050, 0.032),
                    min_score=0.52,
                    use_edges=True,
                )
            res = self._back_probe.evaluate(FrameView(screen_image))
            return bool(res.passed)
        except Exception:
            return False

    def is_search_results_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Detects Threads Search Results stream (Top posts / Recent / Related profiles + scrolled '< | query' posts)."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if "threads" in raw_text and ("what's new" in raw_text or self._has_top_threads_logo(screen_image)):
            return False, []

        obs = self._get_observations(screen_image)
        markers: List[str] = []

        has_top_posts = False
        has_related_profiles = False
        has_query_bar = False
        has_back = self._has_top_back_chevron(screen_image)
        for txt, cx, cy, bw, _bh in obs:
            fx, fy, fw = float(cx), float(cy), float(bw)
            low = str(txt or "").strip().lower()
            if 0.04 <= fy <= 0.11 and fx <= 0.12 and "<" in low:
                has_back = True
            if 0.10 <= fy <= 0.18:
                if "top posts" in low or low in ("top", "recent", "profiles"):
                    has_top_posts = True
                if "related profiles" in low:
                    has_related_profiles = True
            if (
                0.055 <= fy <= 0.095
                and 0.14 <= fx <= 0.65
                and fw <= 0.48
                and len(low) >= 2
                and "threads" not in low
                and "back" not in low
                and "search" != low
            ):
                has_query_bar = True

        if has_top_posts or has_related_profiles:
            markers.append("search_results_tabs")
        if (
            has_query_bar
            and (has_back or has_top_posts or has_related_profiles)
            and self._count_post_card_signals(obs, raw_text) >= 1
            and not self.is_thread_detail_open(screen_image, text=raw_text)[0]
        ):
            if "follow suggestions" not in raw_text and "messages" not in raw_text:
                markers.append("search_query_posts")
        elif (
            has_back
            and self._count_post_card_signals(obs, raw_text) >= 1
            and not self.is_thread_detail_open(screen_image, text=raw_text)[0]
            and not self.is_profile_page_open(screen_image, text=raw_text)[0]
            and "follow suggestions" not in raw_text
            and "messages" not in raw_text
        ):
            markers.append("search_back_chevron_posts")

        if re.search(r"\btop posts\b", raw_text) or re.search(r"\brelated profiles\b", raw_text):
            if "top_posts_text" not in markers:
                markers.append("top_posts_text")

        return (len(markers) > 0), markers

    def is_search_video_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        return self.is_search_results_open(screen_image, text=text)

    def is_profile_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        obs = self._get_observations(screen_image)
        markers: List[str] = []

        if "edit profile" in raw_text or "view insights" in raw_text or "share profile" in raw_text:
            markers.append("own_profile_actions")

        tab_hits = sum(
            1
            for t in ("threads", "replies", "media", "reposts")
            if re.search(rf"\b{t}\b", raw_text)
        )
        if tab_hits >= 3 and ("followers" in raw_text or "follow" in raw_text):
            markers.append("profile_tabs_4")

        for txt, _cx, cy, _bw, _bh in obs:
            if 0.22 <= float(cy) <= 0.40 and "followers" in str(txt or "").lower():
                if tab_hits >= 2:
                    markers.append("followers_count")
                    break

        return (len(markers) > 0), markers

    def is_more_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        obs = self._get_observations(screen_image)

        # Inline avatar '+' Follow popover ('Follow' + 'Visit profile')
        has_follow = False
        has_visit_prof = False
        for txt, cx, cy, _bw, _bh in obs:
            low = str(txt or "").strip().lower()
            if float(cx) <= 0.45 and 0.14 <= float(cy) <= 0.88:
                if low == "follow":
                    has_follow = True
                elif "visit profile" in low:
                    has_visit_prof = True
        if has_follow and has_visit_prof:
            return True, ["avatar_follow_popover"]

        matched = [p for p in self.MORE_SHEET_PATTERNS if re.search(p, raw_text)]
        if len(matched) >= 2:
            return True, matched
        return False, []

    def is_share_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        matched = [p for p in self.SHARE_PATTERNS if re.search(p, raw_text)]
        if len(matched) >= 2:
            return True, matched
        return False, []

    def _is_other_threads_tab(self, screen_image: Image.Image, raw_text: str, obs: List[Tuple[str, float, float, float, float]]) -> Tuple[bool, List[str]]:
        # Messages tab
        if "messages" in raw_text and ("live chats" in raw_text or "inbox" in raw_text or "never miss a message" in raw_text):
            return True, ["messages_tab"]
        # Activity tab
        if re.search(r"\bactivity\b", raw_text) and (
            re.search(r"\bfollows\b", raw_text) and re.search(r"\breplies\b", raw_text) and re.search(r"\bmentions\b", raw_text)
        ):
            return True, ["activity_tab"]
        # New thread composer
        if "new thread" in raw_text and ("cancel" in raw_text or "post" in raw_text or "add to thread" in raw_text):
            return True, ["new_thread_composer"]
        # Feed switcher sheet ('For You' + 'Following' + 'Ghost posts' / 'Create new feed')
        if "for you" in raw_text and "following" in raw_text and ("ghost posts" in raw_text or "create new feed" in raw_text):
            return True, ["feed_switcher"]
        return False, []

    def is_bottom_bar_visible(self, screen_image: Optional[Image.Image]) -> bool:
        """
        Determines whether Threads' auto-hiding 5-tab bottom bar is currently visible.
        Returns False when scrolled down (floating '+' compose FAB visible or post content fills y > 0.90).
        """
        if screen_image is None:
            return True
        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_THREADS_TEMPLATES_DIR

            if self._fab_probe is None:
                self._fab_probe = TemplateProbe(
                    name="floating_compose_fab",
                    template_path=os.path.join(DEFAULT_THREADS_TEMPLATES_DIR, "floating_compose_fab.png"),
                    search_region=(0.78, 0.86, 0.98, 0.97),
                    expected_norm_size=(0.146, 0.078),
                    min_score=0.58,
                    use_edges=True,
                )
            res = self._fab_probe.evaluate(FrameView(screen_image))
            if res.passed:
                return False
        except Exception:
            pass

        # Pixel heuristic: bottom-right FAB box (0.83..0.95, 0.885..0.945) is noticeably brighter gray (~40-65)
        # than the dark bottom tab bar (~15-26) when FAB is floating.
        arr = np.asarray(screen_image.convert("RGB"), dtype=np.float32)
        h, w = arr.shape[:2]
        fab_patch = arr[int(0.89 * h):int(0.94 * h), int(0.84 * w):int(0.94 * w)]
        bar_left_patch = arr[int(0.915 * h):int(0.955 * h), int(0.02 * w):int(0.10 * w)]
        if fab_patch.size > 0 and bar_left_patch.size > 0:
            # Also check OCR text inside the bottom bar strip (posts bleeding into y=0.90..0.96 mean bar is hidden)
            obs = self._get_observations(screen_image)
            for txt, cx, cy, _bw, _bh in obs:
                if 0.900 <= float(cy) <= 0.975 and 0.18 <= float(cx) <= 0.82 and len(str(txt or "").strip()) >= 4:
                    return False

            # Check if Home tab icon (filled white house) or Profile icon is bright at y=0.92..0.95
            home_icon = arr[int(0.918 * h):int(0.952 * h), int(0.105 * w):int(0.168 * w)]
            bright_home = float(np.mean(home_icon.mean(axis=2) > 90.0)) if home_icon.size > 0 else 0.0
            if bright_home >= 0.04:
                return True
        return True

    def is_feed_navigation_visible(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_thread_detail_open(screen_image, text=raw_text)[0]:
            return False
        if self.is_search_page_open(screen_image, text=raw_text)[0]:
            return False
        if self.is_search_results_open(screen_image, text=raw_text)[0]:
            return False
        if self.is_profile_page_open(screen_image, text=raw_text)[0]:
            return False
        obs = self._get_observations(screen_image)
        if self._is_other_threads_tab(screen_image, raw_text, obs)[0]:
            return False
        return self._has_top_threads_logo(screen_image) or self._count_post_card_signals(obs, raw_text) >= 1

    def find_inline_heart_coords(self, screen_image: Optional[Image.Image]) -> Optional[Tuple[float, float]]:
        """
        Locates a visible unliked inline heart icon on a Threads feed/search post in pixel coordinates (x, y).
        """
        if screen_image is None:
            return None
        w, h = screen_image.size
        arr = np.asarray(screen_image.convert("RGB"), dtype=np.float32)

        def _is_already_red(nx: float, ny: float) -> bool:
            x0 = max(0, int((nx - 0.03) * w))
            x1 = min(w, int((nx + 0.03) * w))
            y0 = max(0, int((ny - 0.02) * h))
            y1 = min(h, int((ny + 0.02) * h))
            patch = arr[y0:y1, x0:x1]
            if patch.size == 0:
                return False
            red = (patch[:, :, 0] > 175) & (patch[:, :, 1] < 90) & ((patch[:, :, 0] - patch[:, :, 1]) > 85)
            return float(np.mean(red)) >= 0.025

        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_THREADS_TEMPLATES_DIR

            if self._heart_probe is None:
                self._heart_probe = TemplateProbe(
                    name="heart_outline",
                    template_path=os.path.join(DEFAULT_THREADS_TEMPLATES_DIR, "heart_outline.png"),
                    search_region=(0.12, 0.22, 0.22, 0.82),
                    expected_norm_size=(0.048, 0.028),
                    min_score=0.52,
                    use_edges=True,
                )
            res = self._heart_probe.evaluate(FrameView(screen_image))
            if res.passed and res.best_coord is not None:
                bx, by = float(res.best_coord[0]), float(res.best_coord[1])
                if not _is_already_red(bx, by):
                    return bx * w, by * h
        except Exception:
            pass

        # OCR fallback: look for engagement counter rows (e.g. '74', '596', '4,6K') in left-center gutter
        obs = self._get_observations(screen_image)
        for txt, cx, cy, _bw, _bh in obs:
            fx, fy = float(cx), float(cy)
            if not (0.22 <= fy <= 0.82 and 0.14 <= fx <= 0.42):
                continue
            clean = str(txt or "").strip()
            if re.search(r"\b\d+(?:[.,]\d+)?\s*[kKmM]?\b", clean) and not self._POST_AGE_RE.search(clean):
                hx = 0.167
                if not _is_already_red(hx, fy):
                    return hx * w, fy * h
        return None

    def find_inline_comment_coords(self, screen_image: Optional[Image.Image]) -> Optional[Tuple[float, float]]:
        """
        Locates an inline reply/comment icon on a Threads post in pixel coordinates (x, y).
        """
        if screen_image is None:
            return None
        w, h = screen_image.size

        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_THREADS_TEMPLATES_DIR

            if self._comment_probe is None:
                self._comment_probe = TemplateProbe(
                    name="comment_outline",
                    template_path=os.path.join(DEFAULT_THREADS_TEMPLATES_DIR, "comment_outline.png"),
                    search_region=(0.25, 0.22, 0.38, 0.82),
                    expected_norm_size=(0.048, 0.028),
                    min_score=0.50,
                    use_edges=True,
                )
            res = self._comment_probe.evaluate(FrameView(screen_image))
            if res.passed and res.best_coord is not None:
                return float(res.best_coord[0]) * w, float(res.best_coord[1]) * h
        except Exception:
            pass

        heart_px = self.find_inline_heart_coords(screen_image)
        if heart_px is not None:
            return 0.305 * w, heart_px[1]

        obs = self._get_observations(screen_image)
        for txt, cx, cy, _bw, _bh in obs:
            fx, fy = float(cx), float(cy)
            if 0.24 <= fy <= 0.72 and 0.20 <= fx <= 0.75 and len(str(txt or "").strip()) >= 12:
                return fx * w, fy * h
        return None

    def find_inline_avatar_plus_coords(self, screen_image: Optional[Image.Image]) -> Optional[Tuple[float, float]]:
        """
        Locates an unfollowed creator's white '+' avatar badge in the main left avatar gutter
        (x in [0.075, 0.145], y in [0.21, 0.82]). Excludes top 'What's new?' composer & nested quote-posts.
        """
        if screen_image is None:
            return None
        w, h = screen_image.size

        try:
            from ...vision.visual_verifier import FrameView, TemplateProbe
            from .visual_signatures import DEFAULT_THREADS_TEMPLATES_DIR

            if self._plus_probe is None:
                self._plus_probe = TemplateProbe(
                    name="avatar_plus",
                    template_path=os.path.join(DEFAULT_THREADS_TEMPLATES_DIR, "avatar_plus.png"),
                    search_region=(0.075, 0.21, 0.145, 0.82),
                    expected_norm_size=(0.048, 0.028),
                    min_score=0.55,
                    use_edges=True,
                )
            res = self._plus_probe.evaluate(FrameView(screen_image))
            if res.passed and res.best_coord is not None:
                bx, by = float(res.best_coord[0]), float(res.best_coord[1])
                arr = np.asarray(screen_image.convert("RGB"), dtype=np.float32)
                x0, x1 = max(0, int((bx - 0.02) * w)), min(w, int((bx + 0.02) * w))
                y0, y1 = max(0, int((by - 0.015) * h)), min(h, int((by + 0.015) * h))
                patch = arr[y0:y1, x0:x1]
                if patch.size > 0 and float(np.mean((patch[:, :, 0] > 215) & (patch[:, :, 1] > 215) & (patch[:, :, 2] > 215))) >= 0.08:
                    return bx * w, by * h
        except Exception:
            pass

        # Fallback bright-circle badge scan restricted strictly to main left avatar gutter (x <= 0.140, y >= 0.21)
        arr = np.asarray(screen_image.convert("RGB"), dtype=np.float32)
        x0, x1 = int(0.082 * w), int(0.135 * w)
        y0, y1 = int(0.215 * h), int(0.80 * h)
        patch = arr[y0:y1, x0:x1]
        if patch.size == 0:
            return None
        white = (patch[:, :, 0] > 228) & (patch[:, :, 1] > 228) & (patch[:, :, 2] > 228)
        row_sums = white.sum(axis=1)
        min_px_per_row = max(4, int(0.010 * w))
        if int(row_sums.max()) < min_px_per_row:
            return None
        best_ry = int(np.argmax(row_sums))
        win_y0 = max(0, best_ry - int(0.015 * h))
        win_y1 = min(white.shape[0], best_ry + int(0.015 * h))
        ys, xs = np.where(white[win_y0:win_y1, :])
        if len(ys) < max(12, int(0.00001 * w * h)):
            return None
        cy_px = y0 + win_y0 + float(np.mean(ys))
        cx_px = x0 + float(np.mean(xs))
        return cx_px, cy_px

    def verify_inline_like_red(
        self,
        before_img: Optional[Image.Image],
        after_img: Optional[Image.Image],
        tap_norm_xy: Tuple[float, float],
    ):
        """Localized ROI red-heart verification around the tapped inline heart coordinate."""
        from ...vision.visual_verifier import ActionVerificationResult, ColorRatioProbe, FrameView

        t0 = time.perf_counter()
        if after_img is None:
            return ActionVerificationResult("like", False, 0.0, 0.0, {"reason": "missing_after_image"})

        tx, ty = float(tap_norm_xy[0]), float(tap_norm_xy[1])
        roi = (
            max(0.0, tx - 0.04),
            max(0.0, ty - 0.025),
            min(1.0, tx + 0.04),
            min(1.0, ty + 0.025),
        )
        probe = ColorRatioProbe(
            name="inline_red_heart",
            region=roi,
            rgb_min=(180, 0, 0),
            rgb_max=(255, 95, 110),
            min_ratio=0.020,
            extra_filter=lambda rgb: (rgb[:, :, 0] - rgb[:, :, 1]) >= 80.0,
        )
        after_ratio = probe.evaluate(FrameView(after_img)).details.get("ratio", 0.0)
        before_ratio = probe.evaluate(FrameView(before_img)).details.get("ratio", 0.0) if before_img is not None else 0.0
        delta = after_ratio - before_ratio
        passed = after_ratio >= 0.020 or delta >= 0.012
        ms = (time.perf_counter() - t0) * 1000.0
        return ActionVerificationResult(
            "like",
            passed,
            min(1.0, after_ratio / 0.025),
            ms,
            {"before_red": round(before_ratio, 4), "after_red": round(after_ratio, 4), "delta": round(delta, 4)},
        )

    def did_video_change(
        self,
        before_img: Optional[Image.Image],
        after_img: Optional[Image.Image],
        before_metrics: Optional[Dict[str, Any]] = None,
        before_likes: Optional[int] = None,
        before_sig: str = "",
    ) -> Tuple[bool, str]:
        """Adapted for continuous multi-post scrolling feeds via central body visual diff + OCR content shift."""
        if before_img is None or after_img is None:
            return False, "Missing screenshot for scroll comparison"

        try:
            b_arr = np.asarray(before_img.convert("L").resize((180, 390)), dtype=np.float32)
            a_arr = np.asarray(after_img.convert("L").resize((180, 390)), dtype=np.float32)
            y0, y1 = int(0.14 * 390), int(0.86 * 390)
            x0, x1 = int(0.05 * 180), int(0.95 * 180)
            diff = float(np.mean(np.abs(b_arr[y0:y1, x0:x1] - a_arr[y0:y1, x0:x1])) / 255.0)
            if diff >= 0.045:
                return True, f"Threads feed scrolled (visual_diff={diff:.3f})"
        except Exception:
            pass

        after_sig = self.extract_content_signature(after_img)
        if before_sig and after_sig and before_sig != after_sig:
            return True, "Threads feed content signature changed"

        return False, "Threads feed unchanged after scroll"

    def detect_screen_state(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """Classifies the current Threads iOS screen state (with optional shadow/hybrid visual verification)."""
        if self._visual_mode == "hybrid" and self.visual_verifier is not None and screen_image is not None:
            visual_res = self.detect_screen_state_fast(screen_image)
            if (
                visual_res is not None
                and not visual_res.escalate_to_ocr
                and visual_res.confidence >= self._visual_threshold
                and visual_res.state in ("feed", "search_video", "search")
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
                        f"[VisualShadow:threads] mismatch ocr={ocr_state} vs visual={visual_res.state} "
                        f"(conf={visual_res.confidence:.2f}, vis={visual_res.latency_ms:.1f}ms, ocr={ocr_ms:.1f}ms)"
                    )
            return ocr_state, ocr_markers

        return self._detect_screen_state_ocr(screen_image)

    def _detect_screen_state_ocr(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """
        Strict-order OCR classification for Threads iOS:
        transition -> homescreen -> popup/captcha -> ad_page -> comment_input/keyboard
        -> more_sheet/share -> comments (Thread Detail) -> search_video (Search Results)
        -> search -> profile -> other_tab -> feed.
        """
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

        is_ad_pg, ad_markers = self.is_ad_page_open(screen_image, text=text)
        if is_ad_pg:
            return "ad_page", ad_markers

        is_kb, kb_markers = self.is_comment_input_open(screen_image, text=text)
        if is_kb:
            return "comment_input", kb_markers

        is_more, more_markers = self.is_more_sheet_open(screen_image, text=text)
        if is_more:
            return "more_sheet", more_markers

        is_share, s_markers = self.is_share_sheet_open(screen_image, text=text)
        if is_share:
            return "share", s_markers

        # Thread Detail ('comments') MUST be checked BEFORE feed post-card fallbacks
        is_comm, c_markers = self.is_thread_detail_open(screen_image, text=text)
        if is_comm:
            return "comments", c_markers

        is_sv, sv_markers = self.is_search_results_open(screen_image, text=text)
        if is_sv:
            return "search_video", sv_markers

        is_srch, sr_markers = self.is_search_page_open(screen_image, text=text)
        if is_srch:
            return "search", sr_markers

        is_prof, p_markers = self.is_profile_page_open(screen_image, text=text)
        if is_prof:
            return "profile", p_markers

        obs = self._get_observations(screen_image)
        is_other, other_markers = self._is_other_threads_tab(screen_image, text, obs)
        if is_other:
            return "other_tab", other_markers

        is_th, th_markers = self.is_threads_open(screen_image, text=text)
        if is_th:
            return "feed", th_markers

        return "unknown", []
