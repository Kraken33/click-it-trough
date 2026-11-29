import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageOps, ImageStat

from .ocr import VisionOCR

logger = logging.getLogger(__name__)


class ScreenDetector:
    """
    Analyzes screen images and extracted text to identify video types (organic vs ad vs live)
    and screen interruptions (popups, security challenges, captchas).
    """

    # Indicators for sponsored / promotional content in TikTok
    AD_PATTERNS = [
        r"\bsponsored\b",
        r"\bpaid partnership\b",
        r"\bpromoted\b",
        r"\bshop now\b",
        r"\binstall now\b",
        r"\bdownload\b",
        r"\blearn more\b",
        r"\border now\b",
        r"\bclaim discount\b",
    ]

    # Indicators for opened external ad pages (in-app browser, App Store sheet, white landing pages)
    AD_PAGE_BROWSER_PATTERNS = [
        r"\bopen in safari\b",
        r"\bin safari öffnen\b",
        r"\bview in safari\b",
        r"\bоткрыть в safari\b",
        r"\bвідкрити в safari\b",
    ]

    AD_PAGE_APPSTORE_PATTERNS = [
        r"\bin-app purchases\b",
        r"\bin-app-käufe\b",
        r"\bвстроенные покупки\b",
        r"\bapp store\b",
        r"\bversion history\b",
        r"\bversionsverlauf\b",
        r"\bdeveloper\b",
        r"\bentwickler\b",
        r"\bage\s+\d+\+",
        r"\bratings?\b",
        r"\bbewertungen\b",
    ]

    AD_PAGE_APPSTORE_ACTION_PATTERNS = [
        r"\bget\b",
        r"\bladen\b",
        r"\bзагрузить\b",
        r"\bотримати\b",
        r"\binstall\b",
        r"\binstallieren\b",
        r"\bopen\b",
        r"\böffnen\b",
    ]

    AD_PAGE_WEB_PATTERNS = [
        r"\baccept all\b",
        r"\balle akzeptieren\b",
        r"\baccept cookies\b",
        r"\breject all\b",
        r"\balle ablehnen\b",
        r"\bmanage preferences\b",
        r"\bcookie(s|\s+policy|\s+settings)?\b",
        r"\bprivacy policy\b",
        r"\bdatenschutz\b",
        r"\bimpressum\b",
        r"\bterms of (use|service)\b",
        r"\bagb\b",
        r"\badd to cart\b",
        r"\bin den warenkorb\b",
        r"\bcheckout\b",
        r"\bzur kasse\b",
        r"\bbuy now\b",
        r"\bjetzt kaufen\b",
        r"\bfree trial\b",
        r"\bkostenlos testen\b",
        r"\bget started\b",
        r"\bclaim offer\b",
        r"\border now\b",
        r"\bvisit website\b",
        r"\bpowered by\b",
        r"\bshipping\b",
        r"\bversand\b",
        r"\b\d+[.,]\d{2}\s*[€$£]\b",
        r"[€$£]\s*\d+[.,]\d{2}\b",
    ]

    AD_PAGE_URL_REGEX = re.compile(
        r"(?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]{1,40}\."
        r"(?:com|net|org|io|co|de|uk|eu|fr|es|it|nl|ch|at|app|shop|store|ai|gg|tv|me|info|biz|online|site|xyz|us|ca|au)"
        r"(?:/|\b)",
        re.IGNORECASE,
    )

    # Indicators for interactive security verification / captchas
    CAPTCHA_PATTERNS = [
        r"verify to continue",
        r"drag the slider",
        r"verification code",
        r"security verification",
        r"select 2 objects",
        r"select the objects",
        r"slide to complete",
        r"puzzle piece",
        r"suspicious activity",
        r"unusual traffic",
    ]

    # Common modal popups
    POPUP_PATTERNS = {
        "notifications": [r"turn on notifications", r"don't miss notifications", r"enable notifications", r"would like to send you"],
        "tracking": [r"ask app not to track", r"allow tracking"],
        "rating": [r"enjoying tiktok\?", r"rate tiktok", r"rate us"],
        "update": [r"update tiktok", r"new version available"],
        "generic_modal": [r"not now", r"maybe later", r"dismiss"],
    }

    # Indicators that TikTok app feed/UI is active
    TIKTOK_PATTERNS = [
        r"\bfor you\b",
        r"\bfollowing\b",
        r"\bfriends\b",
        r"\bcommunity\b",
        r"\blive\b",
        r"\bshop\b",
        r"für dich",
        r"fuer dich",
        r"folge ich",
        r"startseite",
        r"freunde",
        r"posteingang",
        r"profil",
        r"для вас",
        r"підписки",
        r"подписки",
        r"главная",
        r"головна",
        r"друзья",
        r"друзі",
        r"входящие",
        r"вхідні",
        r"профиль",
        r"профіль",
        r"\badd comment\b",
        r"\bshare to\b",
        r"\bhome\b",
        r"\binbox\b",
        r"\bprofile\b",
        r"\bprof ile\b",
    ]

    # Indicators that iOS SpringBoard / Homescreen is active
    HOMESCREEN_PATTERNS = [
        r"app library",
        r"siri suggestions",
        r"recently added",
        r"productivity\s*&\s*finance",
        r"utilities",
        r"бібліотека програм",
        r"библиотека приложений",
        r"соцсети",
        r"соціальні",
        r"недавно добавленные",
        r"нещодавно додані",
        r"\bwebdriveragen",
        r"\btestflight\b",
    ]

    # Indicators that iOS virtual keyboard / "Add comment" input field is active
    KEYBOARD_PATTERNS = [
        r"\bspace\b",
        r"\bпробел\b",
        r"\bпробіл\b",
        r"\bnpo6e\b",
        r"\b123\b",
        r"\bотправить\b",
        r"\botnpab\b",
        r"\bнадіслати\b",
        r"\breturn\b",
        r"\bdone\b",
        r"\bsend(?!\s+(to|gift))\b",
        r"replying to",
        r"відповісти користувачу",
    ]

    # Indicators that TikTok comments drawer is open
    # NOTE: Do NOT include standalone "add comment" here because Search Video Player
    # permanently displays "Add comment..." at the bottom bar even when closed.
    COMMENT_PATTERNS = [
        r"\b[\d,.]+[km]?\s+comments?\b",
        r"\bcomments?\s*\(\d+\)",
        r"\bcomments?\b",
        r"\bno comments\b",
        r"\breply\b",
        r"\breplies\b",
        r"коментар",
        r"комментар",
        r"відповісти",
        r"ответить",
    ]

    # Indicators that TikTok share drawer / send to sheet is open
    SHARE_PATTERNS = [
        r"\bshare to\b",
        r"\bsend to\b",
        r"\brepost\b",
        r"\bcopy link\b",
        r"\binvite friends\b",
        r"\bwhatsapp\b",
        r"\bsnapchat\b",
        r"\bmessenger\b",
        r"\badd to story\b",
        r"\bduet\b",
        r"\bstitch\b",
        r"поділитися",
        r"поделиться",
        r"скопировать ссылку",
    ]

    # Indicators that an author or user profile page is open
    PROFILE_PATTERNS = [
        r"\bfollowers\b",
        r"\bfollowing\b",
        r"\bedit profile\b",
        r"\bfollow\b",
        r"підписники",
        r"читачі",
        r"підписатися",
        r"подписчики",
        r"подписаться",
    ]

    # Indicators that search / explore is open
    SEARCH_PATTERNS = [
        r"recent searches",
        r"you may like",
        r"trending searches",
        r"\btrending\b",
        r"search accounts",
        r"\bask ai\b",
        r"\bclear all\b",
        r"пошук",
        r"поиск",
    ]

    # Indicators that search results page (with tabs like Ask / Top / Videos / Users) is open
    SEARCH_RESULTS_TABS = [
        r"\bask\b",
        r"\btop\b",
        r"\bvideos\b",
        r"\busers\b",
        r"\bsounds\b",
        r"\blive\b",
        r"\bplaces\b",
        r"\bлучшее\b",
        r"\bвидео\b",
        r"\bпользователи\b",
        r"\bзвуки\b",
        r"\bместа\b",
    ]

    # Indicators that QR scan screen is open
    SCAN_PATTERNS = [
        r"scan your friend's qr code",
        r"my qr code",
        r"tap to turn light on",
    ]

    # Indicators that story viewer is open
    STORY_PATTERNS = [
        r"\bmessage\.\.\.\b",
        r"\d+h ago\b",
        r"\d+d ago\b",
        r"\d+m ago\b",
    ]

    # Indicators that TikTok "Likes" / "Liked by" drawer is open
    LIKES_LIST_PATTERNS = [
        r"\bliked by\b",
        r"\bfollow back\b",
        r"\bwho liked\b",
        r"\bpost activity\b",
    ]

    # Indicators that TikTok Shop or Product drawer/showcase is open
    SHOP_PATTERNS = [
        r"\btiktok shop\b",
        r"\bproduct details\b",
        r"\badd to cart\b",
        r"\bbuy now\b",
        r"\bview product\b",
        r"\bfree shipping\b",
        r"\bcoupons?\b",
        r"\bitems? sold\b",
        r"\b\d+k?\s+sold\b",
        r"\bshipped from\b",
        r"\bmach dein shopping\b",
        r"\borders\b.*\bfavorites\b",
    ]

    # Indicators that Sound / Audio page is open
    SOUND_PATTERNS = [
        r"\buse\s+(this\s+)?sound\b",
        r"\buse sound\b",
        r"\bвикористати\s+(цей\s+)?звук\b",
        r"\bиспользовать\s+(этот\s+)?звук\b",
        r"\bsound\s+verwenden\b",
        r"\busar\s+(este\s+)?sonido\b",
        r"\butiliser\s+(ce\s+)?son\b",
    ]

    # Indicators that Camera / Creation screen ('+' tab) is open
    CAMERA_PATTERNS = [
        r"\bupload\b",
        r"\beffects\b",
        r"\btemplates\b",
        r"\b15s\b",
        r"\b60s\b",
        r"\b10m\b",
        r"\bflip\b",
        r"\bfilters\b",
    ]

    # Indicators that an active LIVE stream room is being watched
    LIVE_ROOM_PATTERNS = [
        r"\btap to join\b",
        r"\bmulti-guest\b",
        r"\bsend gift\b",
        r"\brose\b",
        r"\bshare(d)?\s+(the\s+)?live\b",
        r"\bjoined(\s+the\s+live)?\b",
        r"\bsend a rose\b",
        r"\bpopular live\b",
        r"\bdaily ranking\b",
        r"\bhost\b",
        r"\bexplore more lives\b",
        r"\bwatch live\b",
        # Russian / Ukrainian TikTok LIVE room indicators
        r"ежедневный рейтинг",
        r"щоденний рейтинг",
        r"теперь с нами",
        r"тепер з нами",
        r"введите сообщен",
        r"введіть повідомлен",
        r"отправить подарок",
        r"надіслати подарунок",
        r"популярные трансляции",
        r"смотреть live",
        r"нажмите,?\s+чтобы войти",
        r"\bзапросить\b",
    ]

    ocr: Optional[VisionOCR] = None

    def __init__(self, ocr: Optional[VisionOCR] = None):
        self.ocr = ocr or VisionOCR()
        self._visual_mode: str = "ocr_only"
        self._visual_threshold: float = 0.75
        self.visual_verifier: Optional[Any] = None
        self.action_verifier: Optional[Any] = None
        self.visual_tracker: Optional[Any] = None

    def configure_visual_verification(self, cfg: Optional[Dict[str, Any]]) -> None:
        """Enables shadow or hybrid small-box visual verification for TikTok when configured."""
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

        from .device_profiles import resolve_device_profile
        from .visual_verifier import ActionVerifier, VisualShadowTracker
        from ..platforms.tiktok.visual_signatures import build_tiktok_visual_verifier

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
            self.visual_verifier = build_tiktok_visual_verifier(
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
            logger.debug(f"TikTok fast visual check error: {e}")
            return None

    def get_visual_verification_stats(self) -> Dict[str, Any]:
        if self.visual_tracker is not None:
            stats = self.visual_tracker.get_summary()
            stats["platform"] = "tiktok"
            return stats
        return {
            "enabled": False,
            "mode": self._visual_mode,
            "platform": "tiktok",
            "total_checks": 0,
        }

    def check_for_captcha(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        """
        Inspects full screen to detect bot verification / slider challenges.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        for pattern in self.CAPTCHA_PATTERNS:
            if re.search(pattern, raw_text):
                return True
        return False

    def is_sponsored(self, caption_text: str) -> bool:
        """
        Returns True if the caption or overlay indicates an advertisement.
        """
        lowered = caption_text.lower()
        for pattern in self.AD_PATTERNS:
            if re.search(pattern, lowered):
                return True
        return False

    def is_live_stream(self, header_text: str, full_text: str) -> bool:
        """
        Returns True if the screen is currently locked into a LIVE broadcast.
        """
        h_lowered = header_text.lower()
        f_lowered = full_text.lower()
        if "live" in h_lowered and ("watch live" in f_lowered or "tap to join" in f_lowered or "host" in f_lowered):
            return True
        if any(
            m in f_lowered
            for m in (
                "swipe up to explore more lives",
                "ежедневный рейтинг",
                "теперь с нами",
                "введите сообщен",
                "щоденний рейтинг",
                "тепер з нами",
            )
        ):
            return True
        return False

    def detect_popup(self, screen_image: Image.Image, text: Optional[str] = None) -> Optional[str]:
        """
        Returns the popup category if an interrupting dialogue is present, else None.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        for category, patterns in self.POPUP_PATTERNS.items():
            for pat in patterns:
                if re.search(pat, raw_text):
                    return category
        return None

    def get_dismiss_coordinate(self, popup_type: str, width: int, height: int) -> Tuple[int, int]:
        """
        Returns best approximate coordinates to dismiss known modal dialogues.
        """
        if popup_type in ("notifications", "generic_modal", "rating"):
            # "Not Now" / "Cancel" is almost always in the lower half of the modal
            return (int(width * 0.5), int(height * 0.62))
        elif popup_type == "tracking":
            # "Ask App not to Track" is the bottom option
            return (int(width * 0.5), int(height * 0.58))
        return (int(width * 0.5), int(height * 0.65))

    def is_transition_frame(self, screen_image: Optional[Image.Image], text: Optional[str] = None) -> bool:
        """
        Detects if screen is in mid-swipe transition, buffering, or blank/black state.
        """
        if screen_image is None:
            return True
        # If text is already extracted and non-empty, it's not a blank transition frame
        if text and len(text.strip()) > 3:
            return False
        try:
            stat = ImageStat.Stat(screen_image)
            mean_val = sum(stat.mean) / len(stat.mean)
            std_val = sum(stat.stddev) / len(stat.stddev)
            # Pitch black / very dark transition frame during video load or swipe
            if mean_val < 14.0:
                return True
            # Solid uniform color (whiteout or single color transition)
            if std_val < 5.0:
                return True
        except Exception:
            pass
        return False

    def is_app_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Platform-uniform alias for checking whether the target app is open."""
        return self.is_tiktok_open(screen_image, text=text)

    def has_unfollowed_button(self, screen_image: Image.Image) -> Tuple[bool, Optional[Tuple[float, float]]]:
        """Platform-uniform alias for detecting the unfollowed Follow button."""
        return self.has_pink_follow_button(screen_image)

    def is_more_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """Platform-uniform check for '...' More options sheet (used by Instagram Reels)."""
        return False, []

    def is_tiktok_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether TikTok UI is currently active on screen.
        Returns (is_open, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if self.is_homescreen_open(screen_image, text=raw_text)[0]:
            return False, []
        if any(p in raw_text for p in ["icloud required", "enable icloud"]):
            return False, []
        matched = [p for p in self.TIKTOK_PATTERNS if re.search(p, raw_text)]
        if matched and matched != [r"\bhome\b"]:
            return True, matched

        # Substring / fuzzy matches in raw text
        if any(w in raw_text for w in ["foryou", "for you", "shop", "following", "ollow", "community", "für dich"]):
            return True, ["foryou_or_feed_tab"]

        is_comm, comm_m = self.is_comment_section_open(screen_image, text=raw_text)
        if is_comm:
            return True, comm_m

        # Enhanced header crop if contrast was low (e.g. white header text on bright video background)
        if screen_image:
            try:
                w, h = screen_image.size
                header = screen_image.crop((0, int(h * 0.04), w, int(h * 0.13)))
                gray = ImageOps.autocontrast(header.convert("L"), cutoff=2)
                h_text = self.ocr.extract_text(gray).lower()
                h_matched = [p for p in self.TIKTOK_PATTERNS if re.search(p, h_text)]
                if h_matched or any(w in h_text for w in ["ollow", "foryou", "for you", "shop", "live", "dich", "community"]):
                    return True, ["enhanced_header_tab"]
            except Exception:
                pass

        # If right sidebar action metrics are visible, we are on the video feed
        sidebar_metrics = self.extract_sidebar_metrics(screen_image)
        if sidebar_metrics:
            return True, [f"sidebar_{k}" for k in sidebar_metrics.keys()]

        return False, []

    def is_homescreen_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether iOS SpringBoard / Homescreen is currently active.
        Returns (is_homescreen, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if any(
            tok in raw_text
            for tok in ("add to story", "original audio", "improve suggestions and ads", "copy link")
        ):
            return False, []
        matched = [p for p in self.HOMESCREEN_PATTERNS if re.search(p, raw_text)]
        if matched:
            return True, matched

        # SpringBoard icon grid without App Library headers: >=2 non-TikTok iOS apps & no TikTok feed tabs
        has_tiktok_tabs = any(
            t in raw_text for t in ["for you", "foryou", "following", "inbox", "profile", "für dich", "для вас"]
        )
        if not has_tiktok_tabs:
            springboard_apps = [
                "whatsapp", "settings", "app store", "facetime", "calendar",
                "photos", "safari", "threads", "reddit", "netflix",
                "notion", "linkedin", "testflight", "webdriveragen",
            ]
            app_hits = [app for app in springboard_apps if app in raw_text]
            if len(app_hits) >= 2:
                return True, app_hits[:3]

        return False, []

    def is_comment_input_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the 'Add comment' input section / iOS virtual keyboard is open.
        When spatial observations are available, restricts keyboard key matching to the lower
        screen band (cy >= 0.60) so tutorial/cheat-sheet text in post content (e.g. 'Return')
        does not false-trigger.
        Returns (is_open, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        kb_text = raw_text
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            if obs:
                kb_text = " ".join(
                    str(item_txt or "").lower()
                    for item_txt, _cx, cy, _bw, _bh in obs
                    if float(cy) >= 0.60
                )

        matched = [p for p in self.KEYBOARD_PATTERNS if re.search(p, kb_text)]
        # Primary anchor keys that uniquely identify the iOS virtual keyboard
        primary_kb_keys = [
            m for m in matched
            if any(k in m for k in ["space", "пробел", "пробіл", "123", "return", "replying to", "відповісти"])
        ]
        if primary_kb_keys:
            return True, matched
        if len(matched) >= 2:
            return True, matched
        return False, []

    def is_comment_section_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the TikTok comment drawer/sheet is open.
        Filters out permanent 'Add comment...' bars and video reply stickers, and checks
        vertical sheet bounds (0.33 <= cy <= 0.91) when bounding boxes are available.
        Returns (is_open, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        # Strip non-drawer prompts ("add comment..." bar and "ответьте на комментарий" stickers)
        cleaned = re.sub(r"add comment\.{0,3}|додати коментар\.{0,3}|оставьте комментарий\.{0,3}", " ", raw_text)
        cleaned = re.sub(r"ответьт[еи]\s+на\s+комментар[а-яё.]*", " ", cleaned)
        matched = [p for p in self.COMMENT_PATTERNS if re.search(p, cleaned)]
        if not matched:
            return False, []

        # When real bounding-box observations exist, verify at least one marker sits inside
        # the actual comment drawer sheet (cy between 0.33 and 0.91) rather than top caption/bottom bar
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            if obs:
                sheet_hits = []
                for txt_item, _cx, cy, _w, _h in obs:
                    if not (0.33 <= float(cy) <= 0.91):
                        continue
                    item_clean = txt_item.lower()
                    item_clean = re.sub(r"add comment\.{0,3}|додати коментар\.{0,3}|оставьте комментарий\.{0,3}", " ", item_clean)
                    item_clean = re.sub(r"ответьт[еи]\s+на\s+комментар[а-яё.]*", " ", item_clean)
                    for p in self.COMMENT_PATTERNS:
                        if re.search(p, item_clean) and p not in sheet_hits:
                            sheet_hits.append(p)
                return len(sheet_hits) > 0, sheet_hits

        return True, matched

    def is_share_sheet_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the TikTok Share / Send to drawer is open.
        Returns (is_open, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_primary = any(
            re.search(p, raw_text)
            for p in [r"\bshare to\b", r"\bsend to\b", r"\brepost\b", r"\bcopy link\b", r"\badd to story\b", r"\bduet\b", r"\bstitch\b", r"поділитися", r"поделиться", r"скопировать ссылку"]
        )
        matched = [p for p in self.SHARE_PATTERNS if re.search(p, raw_text)]
        return (has_primary and len(matched) >= 2), matched

    def is_tako_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the TikTok Tako AI assistant drawer/modal is open.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        if any(w in raw_text for w in ["tiktok tako", "ask anything"]):
            return True, ["tako_ai_assistant"]
        return False, []

    def is_story_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether a TikTok Story is being viewed.
        Returns (is_story, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        is_feed = ("home" in raw_text and ("inbox" in raw_text or "profile" in raw_text)) or any(
            t in raw_text for t in ["for you", "foryou", "following", "для вас", "підписки", "подписки"]
        )
        # Stories show 'Message...', never a video comment bar or Search Video Player UI.
        has_comment_bar = any(
            c in raw_text
            for c in ["add comment", "добавьте комментарий", "залиште коментар", "додати коментар", "say something"]
        )
        if is_feed or has_comment_bar:
            return False, []
        if screen_image is not None and self.is_search_video_open(screen_image, text=raw_text)[0]:
            return False, []
        matched = [p for p in self.STORY_PATTERNS if re.search(p, raw_text)]
        return (len(matched) > 0), matched

    def has_pink_follow_button(self, screen_image: Image.Image) -> Tuple[bool, Optional[Tuple[float, float]]]:
        """
        Detects if the signature TikTok red/pink Follow button (#FE2C55) is present
        in the author profile action area (x: [0.04, 0.48], y: [0.20, 0.35]).
        Returns (has_pink, (center_x_px, center_y_px)).
        """
        if not screen_image:
            return False, None
        try:
            w, h = screen_image.size
            crop = screen_image.crop((int(w * 0.05), int(h * 0.22), int(w * 0.48), int(h * 0.32)))
            arr = np.array(crop)
            # TikTok brand red/pink: R > 180, G < 100, B < 130
            mask = (arr[:, :, 0] > 180) & (arr[:, :, 1] < 100) & (arr[:, :, 2] < 130)
            pink_ratio = float(np.mean(mask))
            if pink_ratio > 0.15:
                y_indices, x_indices = np.where(mask)
                if len(x_indices) > 0 and len(y_indices) > 0:
                    rel_cx = float(np.mean(x_indices)) / crop.width
                    rel_cy = float(np.mean(y_indices)) / crop.height
                    abs_cx = (0.05 + rel_cx * 0.43) * w
                    abs_cy = (0.22 + rel_cy * 0.10) * h
                    return True, (abs_cx, abs_cy)
                return True, (w * 0.24, h * 0.26)
        except Exception:
            pass
        return False, None

    def is_profile_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether an author/user profile page or own profile tab is open.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()

        if self.is_homescreen_open(screen_image, text=raw_text)[0]:
            return False, []

        # Guard: If top feed tabs ('for you' / 'foryou') are present on screen and NOT in edit profile mode,
        # this is the FYP video feed, NOT a profile page or profile tab!
        if any(re.search(r"\b" + re.escape(t) + r"\b", raw_text) for t in ["for you", "foryou", "für dich", "для вас"]) and not any(w in raw_text for w in ["edit profile", "profil bearbeiten"]):
            return False, []

        has_following = any(re.search(r"\b" + re.escape(w) + r"\b", raw_text) for w in ["following", "folge ich", "siguiendo", "abonnements", "підписки", "подписки"])
        has_followers = any(re.search(r"\b" + re.escape(w) + r"\b", raw_text) for w in ["followers", "follower", "seguidores", "abonnés", "підписники", "подписчики", "читачі"])
        has_likes = any(re.search(r"\b" + re.escape(w) + r"\b", raw_text) for w in ["likes", "gefällt mir", "me gusta", "j'aime", "вподобайки", "лайки"])
        has_bottom_bar = any(h in raw_text for h in ["home", "startseite", "головна", "главная"]) and any(
            p in raw_text for p in ["profile", "prof ile", "profil", "профіль", "профиль", "inbox", "posteingang", "discover", "freunde"]
        )

        # Own profile tab indicators (e.g. Edit profile button + bottom navigation bar)
        has_edit_profile = any(w in raw_text for w in ["edit profile", "profil bearbeiten", "редагувати профіль", "изменить профиль", "add bio", "share your daily routine"])
        if (has_edit_profile or (has_following and has_followers)) and has_bottom_bar:
            return True, ["profile_tab", "edit_or_stats"]

        if has_following and has_followers and has_likes:
            if has_bottom_bar:
                return True, ["profile_tab", "following_followers_likes"]
            return True, ["author_profile", "following_followers_likes"]

        if (has_following and has_followers) or (has_following and has_bottom_bar and (has_likes or "bio" in raw_text or "add friends" in raw_text)):
            if has_bottom_bar:
                return True, ["profile_tab", "following_followers"]
            return True, ["author_profile", "following_followers"]

        # Author profile without bottom bar:
        has_follow_btn = any(re.search(r"\b" + re.escape(w) + r"\b", raw_text) for w in ["follow", "following", "folgen", "folge ich", "підписатися", "подписаться", "seguir"])
        has_msg_btn = any(re.search(r"\b" + re.escape(w) + r"\b", raw_text) for w in ["message", "nachricht", "повідомлення", "сообщение", "mensaje"])
        has_stats_row = bool(re.search(r"\b\d+[,.\d]*\s+\d+[,.\d]*\s+\d+[,.\d]*\b", raw_text))
        has_profile_extra = any(w in raw_text for w in ["just watched", "suggested accounts", "link.bio"])

        # Check for signature pink follow button alongside profile text cues so red wallpapers don't false-trigger
        has_pink, _ = self.has_pink_follow_button(screen_image)
        has_profile_cue = (
            has_follow_btn or has_msg_btn or has_following or has_followers
            or has_likes or has_stats_row or ("@" in raw_text)
        )
        if has_pink and not has_bottom_bar and has_profile_cue:
            return True, ["author_profile", "pink_follow_btn"]

        if not has_bottom_bar:
            if (has_follow_btn and has_msg_btn) or (has_msg_btn and (has_stats_row or has_profile_extra or "video" in raw_text)) or (has_follow_btn and (has_stats_row or has_profile_extra)):
                return True, ["author_profile", "follow_or_message"]
            if has_msg_btn and len(raw_text) > 10:
                return True, ["author_profile", "message_btn"]
            if has_follow_btn and (has_stats_row or "@" in raw_text):
                return True, ["author_profile", "follow_and_handle"]

        return False, []

    def is_already_following_author(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        """
        Detects if the currently viewed author profile is already followed.
        """
        # 1. Pink button indicates unfollowed state definitively
        has_pink, _ = self.has_pink_follow_button(screen_image)
        if has_pink:
            return False

        # 2. Check if an explicit unfollowed button is visible via OCR
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        unfollowed_terms = ["follow", "folgen", "підписатися", "подписаться", "seguir", "s'abonner"]
        has_unfollowed_btn = any(
            re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", raw_text)
            for w in unfollowed_terms
        )
        if has_unfollowed_btn:
            has_explicit_following_btn = bool(re.search(r"\b(following|friends|requested|folge ich|freunde|angefragt)\s+(message|nachricht)\b", raw_text))
            if not has_explicit_following_btn:
                return False

        # 3. Check for explicit followed indicators in the action button region
        obs = self.ocr.extract_observations(screen_image) if screen_image else []
        for o_text, cx, cy, bw, bh in obs:
            if 0.18 <= cy <= 0.40 and cx < 0.65:
                clean = o_text.strip().lower()
                if clean in ["following", "folge ich", "friends", "freunde", "requested", "angefragt", "підписки", "читаєте", "подписки", "друзья"]:
                    return True

        already_following_patterns = [
            r"\b(following|friends|requested|folge ich|freunde|angefragt)\s+(message|nachricht)\b",
            r"\b(message|nachricht)\s+(following|friends|freunde)\b",
            r"\b(друзі|читаєте)\s+(повідомлення|сообщение)\b",
        ]
        if any(re.search(p, raw_text) for p in already_following_patterns):
            return True

        return False

    def is_private_account(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        """Detects if the currently viewed account is private."""
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        private_terms = [
            "this account is private",
            "private account",
            "dieses konto ist privat",
            "privates konto",
            "це приватний акаунт",
            "это приватный аккаунт",
        ]
        return any(term in raw_text for term in private_terms)

    def find_follow_button_coords(self, screen_image: Image.Image) -> Optional[Tuple[float, float]]:
        """
        Locates the Follow button on the author's profile page.
        Uses OCR observations, cropped button enhancement, and pink button color detection.
        Returns (center_x_px, center_y_px) or None if not found.
        """
        if not screen_image:
            return None
        w, h = screen_image.size

        # 1. Check OCR observations
        observations = self.ocr.extract_observations(screen_image)
        for text, cx, cy, bw, bh in observations:
            clean = text.strip().lower()
            clean_noprepr = re.sub(r"^[+\s]+", "", clean)
            if clean_noprepr in ["follow", "folgen", "follow back", "zurückfolgen", "підписатися", "подписаться", "seguir", "s'abonner"]:
                if 0.18 <= cy <= 0.48 and cx < 0.65:
                    return cx * w, cy * h

        # 2. Check action button crop with autocontrast
        try:
            btn_crop = screen_image.crop((int(w * 0.04), int(h * 0.22), int(w * 0.48), int(h * 0.31)))
            crop_text = self.ocr.extract_text(btn_crop).strip().lower()
            clean_crop = re.sub(r"^[+\s]+", "", crop_text)
            if any(w_btn in clean_crop for w_btn in ["follow", "folgen", "підписатися", "подписаться", "seguir"]):
                return (w * 0.24, h * 0.265)
        except Exception:
            pass

        # 3. Check for signature TikTok pink/red button color
        has_pink, pink_coords = self.has_pink_follow_button(screen_image)
        if has_pink and pink_coords:
            return pink_coords

        return None

    def find_author_handle_coords(self, screen_image: Image.Image) -> Optional[Tuple[float, float]]:
        """
        Locates the creator username (@...) on the FYP video screen.
        Returns (center_x_px, center_y_px) or None.
        """
        if not screen_image:
            return None
        w, h = screen_image.size
        observations = self.ocr.extract_observations(screen_image)
        # Priority 1: Text containing '@'
        for text, cx, cy, bw, bh in observations:
            clean = text.strip()
            if ("@" in clean or clean.startswith("@")) and len(clean) > 2 and 0.60 <= cy <= 0.92 and cx < 0.65:
                return (cx * w, cy * h)

        # Priority 2: Leading handle / author display name located just above caption
        ignored = {"repost", "template", "original", "search", "followers", "audio", "sound", "filter"}
        for text, cx, cy, bw, bh in observations:
            clean = text.strip()
            lower = clean.lower()
            if 0.68 <= cy <= 0.86 and cx < 0.45 and 3 <= len(clean) <= 28:
                if not any(ign in lower for ign in ignored) and not clean.startswith("#"):
                    return (cx * w, cy * h)
        return None

    def find_author_avatar_coords(self, screen_image: Image.Image) -> Optional[Tuple[float, float]]:
        """
        Locates the creator avatar on the right action bar of the FYP video screen.
        Checks OCR observations inside the avatar badge or derives position from sidebar metrics.
        Returns (center_x_px, center_y_px) or default sidebar avatar center.
        """
        if not screen_image:
            return None
        w, h = screen_image.size
        observations = self.ocr.extract_observations(screen_image)

        # Priority 1: OCR text directly inside avatar badge (e.g. initials, badge)
        for text, cx, cy, bw, bh in observations:
            if cx > 0.88 and 0.42 <= cy <= 0.52:
                return (cx * w, cy * h)

        # Priority 2: Derive avatar center from like button position (avatar is ~0.10 above likes)
        for text, cx, cy, bw, bh in observations:
            if cx > 0.88 and 0.53 <= cy <= 0.62:
                return (cx * w, (cy - 0.10) * h)

        return (0.925 * w, 0.465 * h)


    def is_inbox_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR on the top header region (Y < 0.18) to detect whether the Inbox tab is open.
        Ignores 'inbox' in the bottom navigation bar.
        Returns (is_inbox, list_of_matched_indicators).
        """
        header_text = self.ocr.extract_header_text(screen_image).lower()
        # If top feed tabs are visible, this is the FYP feed, NOT the inbox tab!
        if any(t in header_text for t in ["for you", "foryou", "following", "shop", "для вас", "підписки"]):
            return False, []

        inbox_terms = [
            r"\binbox\b",
            r"\bactivity\b",
            r"\bdirect messages\b",
            r"\bвхідні\b",
            r"\bвходящие\b",
            r"\bповідомлення\b",
            r"\bchats\b",
            r"\bчати\b",
            r"\bчаты\b",
        ]
        matched = [p for p in inbox_terms if re.search(p, header_text)]
        return len(matched) > 0, matched

    def is_search_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the TikTok search / explore page is open.
        Returns (is_search, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_bottom_bar = any(h in raw_text for h in ["home", "головна", "главная"]) and any(
            p in raw_text for p in ["profile", "prof ile", "inbox", "discover"]
        )
        # Dedicated search page patterns that indicate search even if bottom bar appears
        explicit_search = [p for p in [r"recent searches", r"you may like", r"trending searches", r"search accounts", r"clear all"] if re.search(p, raw_text)]
        if explicit_search:
            return True, explicit_search

        # Search Video Player shows a permanent 'Add comment...' bar without search suggestions/keyboard
        has_comment_bar = any(c in raw_text for c in ["add comment", "добавьте комментарий", "залиште коментар", "додати коментар"])
        has_keyboard = any(k in raw_text for k in ["123", "return", "space", "пробел", "пробіл"])
        if has_comment_bar and not has_keyboard:
            return False, []

        # Check for Discover overlay/drawer (multi-guest / live matching / discover header)
        header_text = self.ocr.extract_header_text(screen_image).lower()
        if "discover" in header_text and not has_bottom_bar:
            return True, ["discover_sheet"]

        if not has_bottom_bar:
            matched = [p for p in self.SEARCH_PATTERNS if re.search(p, raw_text)]
            if matched:
                return True, matched
            has_search_term = any(w in raw_text for w in ["search", "пошук", "поиск"])
            if has_search_term:
                if any(w in raw_text for w in ["cancel", "see more", "ask ai", "refresh"]) or any(
                    k in raw_text for k in ["123", "return", "space", "пробел"]
                ):
                    return True, ["search_page_active"]
        return False, []

    def is_search_results_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the search results page (with tabs like Top/Users/Videos) is open.
        Returns (is_results, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        # Check for search results tab indicators in header or raw text
        matched_tabs = [t for t in self.SEARCH_RESULTS_TABS if re.search(t, header_text) or re.search(t, raw_text)]
        has_filter = bool(re.search(r"\bfilters?\b|\bфильтр(ы)?\b", raw_text))

        # Check for bottom bar (search results usually do NOT show bottom bar)
        has_bottom_bar = any(h in raw_text for h in ["home", "головна", "главная"]) and any(
            p in raw_text for p in ["profile", "prof ile", "inbox"]
        )

        if len(matched_tabs) >= 2 and not has_bottom_bar:
            return True, matched_tabs
        if has_filter and len(matched_tabs) >= 1:
            return True, matched_tabs + ["filters"]
        if re.search(r"see more results|results for|результаты для", raw_text):
            return True, ["explicit_results_marker"]

        if len(matched_tabs) >= 1 and not has_bottom_bar and screen_image is not None:
            try:
                from .visual_verifier import FrameView, LayoutProbe

                frame = FrameView(screen_image)
                g2 = LayoutProbe("grid_2col", "grid_2col", (0.0, 0.20, 1.0, 0.82)).evaluate(frame)
                wtb = LayoutProbe("white_top_bar", "white_top_bar", (0.0, 0.04, 1.0, 0.16)).evaluate(frame)
                if g2.passed and wtb.passed:
                    return True, matched_tabs + ["visual_2col_grid"]
            except Exception:
                pass

        return False, []

    def is_search_video_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether a full-screen video player opened from search results is active.
        Returns (is_search_video, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        # FYP has feed tabs ('Following' / 'For You') - search videos do not
        has_fyp_tabs = any(
            re.search(r"\b" + re.escape(t) + r"\b", header_text)
            for t in ["for you", "foryou", "following", "для вас", "подписки"]
        )
        if has_fyp_tabs:
            return False, []

        # If on search results page or search input/keyboard page, not full-screen video
        is_results, _ = self.is_search_results_open(screen_image, text=raw_text)
        if is_results:
            return False, []
        if any(p in raw_text for p in ["recent searches", "you may like", "trending searches", "search accounts", "clear all"]):
            return False, []
        is_kb, _ = self.is_comment_input_open(screen_image, text=raw_text)
        if is_kb:
            return False, []

        # Video player indicators: action buttons, sidebar counts, or permanent comment prompt
        has_right_sidebar = bool(re.search(r"\b(share to|repost)\b", raw_text))
        sidebar_metrics = self.extract_sidebar_metrics(screen_image) if screen_image is not None else {}
        has_comment_bar = any(c in raw_text for c in ["add comment", "добавьте комментарий", "залиште коментар", "додати коментар", "say something"])
        has_search_header = any(
            re.search(r"\b" + re.escape(p) + r"\b", header_text)
            for p in ["search", "поиск", "пошук", "find more"]
        )

        if has_search_header and (has_comment_bar or has_right_sidebar or len(sidebar_metrics) >= 2):
            return True, ["search_video_active", "search_header"]

        if has_comment_bar and (has_right_sidebar or len(sidebar_metrics) >= 1):
            return True, ["search_video_active", "video_controls"]

        return False, []

    def is_scan_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the QR code scanner screen is open.
        Returns (is_scan, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        matched = [p for p in self.SCAN_PATTERNS if re.search(p, raw_text)]
        return len(matched) >= 1, matched

    def is_likes_list_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the TikTok "Likes" / "Liked by" drawer/sheet is open.
        Returns (is_likes_list, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        matched = [p for p in self.LIKES_LIST_PATTERNS if re.search(p, raw_text)]
        if matched:
            return True, matched

        # Check for "likes" with user interaction buttons (Follow / Follow back / Friends)
        # while excluding profile pages and comment drawers
        has_likes_kw = bool(re.search(r"\blikes\b", raw_text))
        has_follow_btn = any(w in raw_text for w in ["follow", "follow back", "friends"])
        has_comm = any(w in raw_text for w in ["add comment", "reply", "replies", "comments"])
        is_prof, _ = self.is_profile_page_open(screen_image, text=raw_text)
        if has_likes_kw and has_follow_btn and not has_comm and not is_prof:
            return True, ["likes_drawer_with_users"]
        return False, []

    def is_shop_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether a TikTok Shop drawer or product showcase is open.
        Returns (is_shop, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        matched = [p for p in self.SHOP_PATTERNS if re.search(p, raw_text)]
        return len(matched) >= 1, matched

    def is_feed_navigation_visible(self, screen_image: Image.Image, text: Optional[str] = None) -> bool:
        """
        Quick OCR check to determine if primary TikTok feed navigation elements
        (header tabs or bottom navigation bar) are visibly rendered on screen.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_bottom_bar = any(h in raw_text for h in ["home", "startseite", "головна", "главная"]) and any(
            p in raw_text for p in ["profile", "prof ile", "profil", "профіль", "профиль", "inbox", "posteingang", "входящие", "discover", "freunde", "friends"]
        )
        has_feed_tabs = any(
            re.search(r"\b" + re.escape(t) + r"\b", raw_text)
            for t in ["for you", "foryou", "für dich", "fuer dich", "для вас", "following", "folge ich"]
        )
        return has_bottom_bar or has_feed_tabs

    def is_sound_page_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the audio / sound detail page is open.
        Guarded against FYP feeds displaying audio marquee tickers or video captions.
        Returns (is_sound, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()

        # Guard 1: Sound page NEVER has the bottom navigation bar (Home + Inbox/Profile/Discover)
        has_bottom_bar = any(h in raw_text for h in ["home", "startseite", "головна", "главная"]) and any(
            p in raw_text for p in ["profile", "prof ile", "profil", "профіль", "профиль", "inbox", "posteingang", "входящие", "discover", "freunde", "friends"]
        )
        if has_bottom_bar:
            return False, []

        # Guard 2: Sound page NEVER has FYP feed header tabs
        has_feed_tabs = any(
            re.search(r"\b" + re.escape(t) + r"\b", raw_text)
            for t in ["for you", "foryou", "für dich", "fuer dich", "для вас", "following", "folge ich", "підписки", "подписки"]
        )
        if has_feed_tabs:
            return False, []

        # 1. Direct high-confidence CTA on sound page
        matched = [p for p in self.SOUND_PATTERNS if re.search(p, raw_text)]
        if matched:
            return True, matched

        # 2. Audio detail metadata accompanied by sound page actions (e.g. Save, Template, post counts)
        has_audio_meta = any(w in raw_text for w in ["original sound by", "sound by", "contains:", "original sound -", "original sound"])
        has_sound_actions = any(w in raw_text for w in [
            "add to favorites", "add to music app", "add to music", "add to apple music",
            "save original", "posts", "videos", "template"
        ])
        if has_audio_meta and has_sound_actions:
            if any(w in raw_text for w in ["posts", "videos", "save", "template", "favorites"]):
                return True, ["audio_meta_with_sound_action"]

        if "apple music" in raw_text and ("save" in raw_text or "posts" in raw_text):
            return True, ["apple_music_sound_page"]

        return False, []

    def is_camera_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the camera / creation screen ('+' icon) is open.
        Returns (is_camera, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_bottom_bar = any(h in raw_text for h in ["home", "головна", "главная", "startseite"]) and any(
            p in raw_text for p in ["profile", "prof ile", "inbox", "discover", "friends", "freunde"]
        )
        has_feed_tabs = any(
            re.search(r"\b" + re.escape(t) + r"\b", raw_text)
            for t in ["for you", "foryou", "für dich", "fuer dich", "для вас"]
        )
        if has_bottom_bar or has_feed_tabs:
            return False, []

        matched = [p for p in self.CAMERA_PATTERNS if re.search(p, raw_text)]
        if len(matched) >= 2 or ("upload" in raw_text and ("effects" in raw_text or "15s" in raw_text or "photo" in raw_text)):
            return True, matched
        return False, []

    def is_live_room_open(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Uses OCR to detect whether the user is inside an active LIVE broadcast stream room.
        Returns (is_live_room, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        has_bottom_bar = any(h in raw_text for h in ["home", "головна", "главная", "startseite"]) and any(
            p in raw_text for p in ["profile", "prof ile", "inbox", "discover", "friends", "freunde", "профиль", "профіль", "входящие", "вхідні", "друзья", "друзі"]
        )
        has_feed_tabs = any(
            re.search(r"\b" + re.escape(t) + r"\b", raw_text)
            for t in ["for you", "foryou", "für dich", "fuer dich", "для вас"]
        )
        if has_bottom_bar or has_feed_tabs:
            return False, []

        matched = [p for p in self.LIVE_ROOM_PATTERNS if re.search(p, raw_text)]
        if len(matched) >= 2:
            return True, matched
        if any(
            g in raw_text
            for g in [
                "send gift",
                "rose",
                "tap to join",
                "multi-guest",
                "share live",
                "shared the live",
                "host",
                "joined",
                "popular live",
                "daily ranking",
                "sag hallo",
                "herzgeste",
                "commission paid",
                "ежедневный рейтинг",
                "щоденний рейтинг",
                "теперь с нами",
                "тепер з нами",
                "введите сообщен",
                "введіть повідомлен",
                "отправить подарок",
                "популярные трансляции",
            ]
        ):
            return True, matched or ["live_room"]
        return False, []

    def is_wrong_feed_tab(self, screen_image: Image.Image, text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Checks if Following, Friends, Shop, or STEM tab is active without clean FYP For You.
        Returns (is_wrong_tab, list_of_matched_indicators).
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()
        header_text = self.ocr.extract_header_text(screen_image).lower()

        # Check for empty following feed placeholder
        if "trending creators" in raw_text or "follow an account to see their latest videos" in raw_text:
            return True, ["following_empty_feed"]

        has_foryou = any(t in header_text or t in raw_text for t in ["for you", "foryou", "для вас"])
        has_following = any(t in header_text for t in ["following", "підписки", "подписки"])
        has_friends = any(t in header_text for t in ["friends", "друзі", "друзья"])
        has_shop = "shop" in header_text
        has_stem = "stem" in header_text

        if (has_following or has_friends or has_shop or has_stem) and not has_foryou:
            markers = [t for t in ["following", "friends", "shop", "stem"] if t in header_text]
            return True, markers

        # Or if Shop page indicators are active on the feed
        if any(w in raw_text for w in ["orders", "mach dein shopping", "super brand day", "shipped from"]):
            return True, ["shop_tab_active"]

        return False, []

    def find_button_coordinate(
        self,
        screen_image: Image.Image,
        target_pattern: str,
        region: Optional[Tuple[float, float, float, float]] = None,
        normalized: bool = True,
    ) -> Optional[Tuple[float, float]]:
        """
        Finds the center coordinates (x, y) of text matching target_pattern.
        If normalized=True (default), returns (cx, cy) as floats in [0.0, 1.0].
        If normalized=False, returns pixel coordinates (int(cx * w), int(cy * h)).
        """
        obs = self.ocr.extract_observations(screen_image)
        w, h = screen_image.size
        for text, cx, cy, bw, bh in obs:
            if region:
                rx0, ry0, rx1, ry1 = region
                if not (rx0 <= cx <= rx1 and ry0 <= cy <= ry1):
                    continue
            m = re.search(target_pattern, text.lower())
            if m:
                # If matched text is a substring of a wider multi-word observation (e.g. 'wing Shop For\'You'),
                # calculate the relative horizontal center of the matched substring to avoid tapping adjacent words.
                if len(text) > 0 and bw > 0:
                    sub_rel_x = (m.start() + m.end()) / (2.0 * len(text))
                    matched_cx = (cx - bw / 2.0) + bw * sub_rel_x
                else:
                    matched_cx = cx

                if normalized:
                    return (float(matched_cx), float(cy))
                return (int(matched_cx * w), int(cy * h))
        return None

    def looks_like_white_ad_page(self, screen_image: Optional[Image.Image]) -> Tuple[bool, Dict[str, float]]:
        """
        Zero-OCR ~1ms pixel heuristic for opened white-background ad landing pages / in-app browsers.
        Requires both high white body/header ratio, absence of dark bottom nav, and non-blank variance.
        """
        if screen_image is None:
            return False, {}
        try:
            w, h = screen_image.size
            if w < 16 or h < 32:
                return False, {}
            target_w = min(w, 160)
            target_h = max(32, int(round(h * (target_w / float(w)))))
            small = screen_image.resize((target_w, target_h), Image.Resampling.BOX)
            if small.mode != "RGB":
                small = small.convert("RGB")
            rgb = np.asarray(small, dtype=np.uint8)
            gray = (
                0.299 * rgb[:, :, 0].astype(np.float32)
                + 0.587 * rgb[:, :, 1].astype(np.float32)
                + 0.114 * rgb[:, :, 2].astype(np.float32)
            )
            sh = rgb.shape[0]
            body_rgb = rgb[int(sh * 0.10):int(sh * 0.90), :, :]
            body_gray = gray[int(sh * 0.10):int(sh * 0.90), :]
            hdr_gray = gray[int(sh * 0.04):int(sh * 0.115), :]
            bot_gray = gray[int(sh * 0.905):int(sh * 0.968), :]

            white_ratio = float(
                np.mean((body_rgb[:, :, 0] >= 220) & (body_rgb[:, :, 1] >= 220) & (body_rgb[:, :, 2] >= 220))
            )
            header_white_ratio = float(np.mean(hdr_gray >= 210.0)) if hdr_gray.size else 0.0
            bottom_dark_ratio = float(np.mean(bot_gray < 50.0)) if bot_gray.size else 0.0
            body_std = float(body_gray.std()) if body_gray.size else 0.0

            is_white_web = (
                white_ratio >= 0.45
                and header_white_ratio >= 0.60
                and bottom_dark_ratio < 0.45
                and body_std >= 5.0
            )
            return is_white_web, {
                "white_ratio": round(white_ratio, 3),
                "header_white_ratio": round(header_white_ratio, 3),
                "bottom_dark_ratio": round(bottom_dark_ratio, 3),
                "body_std": round(body_std, 1),
            }
        except Exception:
            return False, {}

    def is_ad_page_open(self, screen_image: Optional[Image.Image], text: Optional[str] = None) -> Tuple[bool, List[str]]:
        """
        Detects whether an ad tap opened an in-app browser, App Store install sheet,
        or white-background external landing page instead of native video playback.
        """
        raw_text = text.lower() if text is not None else self.ocr.extract_text(screen_image).lower()

        if screen_image is not None and self.extract_sidebar_metrics(screen_image):
            return False, []

        native_ui_markers = [
            r"\breels\b",
            r"\bfor you\b",
            r"\bfollowing\b",
            r"\badd\s+(?:a\s+)?comment\b",
            r"\boriginal audio\b",
            r"\boriginalton\b",
            r"\byour story\b",
            r"\bask meta ai\b",
            r"\bedit profile\b",
            r"\bfollowers\b",
            r"für dich",
        ]
        has_native_app_ui = any(re.search(p, raw_text) for p in native_ui_markers)

        # Signal A: In-app browser chrome / domain URL in top header
        if screen_image is not None and hasattr(self.ocr, "extract_observations"):
            try:
                obs = self.ocr.extract_observations(screen_image) or []
            except Exception:
                obs = []
            top_tokens: List[str] = []
            for item_txt, _cx, cy, _bw, _bh in obs:
                if 0.03 <= float(cy) <= 0.135:
                    clean_tok = item_txt.strip()
                    low_tok = clean_tok.lower()
                    top_tokens.append(low_tok)
                    if not low_tok.startswith("@") and "meta ai" not in low_tok and "search" not in low_tok:
                        if self.AD_PAGE_URL_REGEX.search(clean_tok):
                            return True, ["in_app_browser_url"]
            if top_tokens:
                top_joined = " ".join(top_tokens)
                has_dismiss = any(
                    re.search(r"\b(done|fertig|готово|close|schließen|закрыть|cancel|abbrechen)\b", t)
                    for t in top_tokens
                )
                has_chrome = (
                    any(t == "aa" or "https" in t or self.AD_PAGE_URL_REGEX.search(t) for t in top_tokens)
                    or ("aa" in top_joined.split())
                )
                if has_dismiss and has_chrome:
                    return True, ["in_app_browser_chrome"]

        if any(re.search(p, raw_text) for p in self.AD_PAGE_BROWSER_PATTERNS):
            return True, ["in_app_browser_chrome"]

        # Signal B: iOS App Store install modal / product sheet
        store_hits = [p for p in self.AD_PAGE_APPSTORE_PATTERNS if re.search(p, raw_text)]
        action_hits = [p for p in self.AD_PAGE_APPSTORE_ACTION_PATTERNS if re.search(p, raw_text)]
        if len(store_hits) >= 2 or (len(store_hits) >= 1 and len(action_hits) >= 1 and not has_native_app_ui):
            return True, ["app_store_sheet"] + store_hits[:2]

        # Signal C: White-background landing webpage (with web/cookie/price cues or non-blank white canvas)
        if screen_image is not None and not has_native_app_ui:
            is_white_web, metrics = self.looks_like_white_ad_page(screen_image)
            web_hits = [p for p in self.AD_PAGE_WEB_PATTERNS if re.search(p, raw_text)]
            if metrics.get("white_ratio", 0.0) >= 0.45 and metrics.get("bottom_dark_ratio", 1.0) < 0.50 and web_hits:
                return True, ["white_ad_webview"] + web_hits[:2]
            if is_white_web and metrics.get("white_ratio", 0.0) >= 0.55 and len(raw_text.strip()) >= 8:
                return True, ["white_ad_webview"]

        return False, []

    def detect_screen_state(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """Classifies the current TikTok iOS screen state (with optional shadow/hybrid visual verification)."""
        if self._visual_mode == "hybrid" and self.visual_verifier is not None and screen_image is not None:
            visual_res = self.detect_screen_state_fast(screen_image)
            if (
                visual_res is not None
                and not visual_res.escalate_to_ocr
                and visual_res.confidence >= self._visual_threshold
                and visual_res.state in ("search_video", "feed", "search", "profile")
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
                        f"[VisualShadow:tiktok] mismatch ocr={ocr_state} vs visual={visual_res.state} "
                        f"(conf={visual_res.confidence:.2f}, vis={visual_res.latency_ms:.1f}ms, ocr={ocr_ms:.1f}ms)"
                    )
            return ocr_state, ocr_markers

        return self._detect_screen_state_ocr(screen_image)

    def _detect_screen_state_ocr(self, screen_image: Image.Image) -> Tuple[str, List[str]]:
        """
        Identifies the current screen state:
        - 'feed': Clean FYP video feed.
        - 'search': Search / Discover page is open.
        - 'scan': QR code scanner is open.
        - 'comment_input': "Add comment" field / iOS virtual keyboard is open.
        - 'likes_list': "Liked by" / Likes modal drawer is open.
        - 'comments': Comments sheet drawer is open.
        - 'share': Share sheet / Send to drawer is open.
        - 'shop': TikTok Shop or product showcase drawer is open.
        - 'camera': Camera / Creation mode ('+' tab) is open.
        - 'sound': Sound / Audio detail page is open.
        - 'live': Active LIVE broadcast stream room is open.
        - 'story': Story player is open.
        - 'profile': Author profile page or own profile tab is open.
        - 'feed_wrong_tab': On Following/Friends/Shop tab instead of For You.
        - 'popup': Modal alert or captcha.
        - 'homescreen': iOS SpringBoard / App Library.
        - 'other_tab': On an alternative tab (e.g. Inbox).
        - 'unknown': Ambiguous state.
        """
        # Extract screen text once to evaluate all state detectors efficiently (0.3-0.5s total)
        text = self.ocr.extract_text(screen_image).lower()

        # 0. Mid-swipe / blank / buffering transition frame check
        if self.is_transition_frame(screen_image, text=text):
            return "transition", ["blank_or_black_frame"]

        # 1. Homescreen check
        is_home, h_markers = self.is_homescreen_open(screen_image, text=text)
        if is_home:
            return "homescreen", h_markers

        # 2. Captcha / security verification check
        if self.check_for_captcha(screen_image, text=text):
            return "popup", ["captcha_or_verification"]

        # 3. Interrupting modal popup check
        popup = self.detect_popup(screen_image, text=text)
        if popup:
            return "popup", [popup]

        # 4. Search page & search results check
        is_results, res_markers = self.is_search_results_open(screen_image, text=text)
        if is_results:
            return "search", res_markers + ["search_results"]

        is_srch, sr_markers = self.is_search_page_open(screen_image, text=text)
        if is_srch:
            return "search", sr_markers

        # 5. Scan / QR code screen check
        is_scn, scn_markers = self.is_scan_open(screen_image, text=text)
        if is_scn:
            return "scan", scn_markers

        # 6. "Add comment" section / virtual keyboard check (prioritized before comment sheet)
        is_kb, kb_markers = self.is_comment_input_open(screen_image, text=text)
        if is_kb:
            return "comment_input", kb_markers

        # 7. Likes list / "Liked by" drawer check
        is_likes, lk_markers = self.is_likes_list_open(screen_image, text=text)
        if is_likes:
            return "likes_list", lk_markers

        # 8. Comments drawer check
        is_comm, c_markers = self.is_comment_section_open(screen_image, text=text)
        if is_comm:
            return "comments", c_markers

        # 9. Share sheet check
        is_share, s_markers = self.is_share_sheet_open(screen_image, text=text)
        if is_share:
            return "share", s_markers

        # 9b. TikTok Tako AI assistant drawer check
        is_tako, tako_markers = self.is_tako_open(screen_image, text=text)
        if is_tako:
            return "tako", tako_markers

        # 10. TikTok Shop / Product sheet check
        is_shp, shp_markers = self.is_shop_open(screen_image, text=text)
        if is_shp:
            return "shop", shp_markers

        # 11. Camera / creation screen check
        is_cam, cam_markers = self.is_camera_open(screen_image, text=text)
        if is_cam:
            return "camera", cam_markers

        # 12. Sound / Audio page check
        is_snd, snd_markers = self.is_sound_page_open(screen_image, text=text)
        if is_snd:
            return "sound", snd_markers

        # 13. LIVE room check
        is_lv, lv_markers = self.is_live_room_open(screen_image, text=text)
        if is_lv:
            return "live", lv_markers

        # 14. Story player check
        is_story, st_markers = self.is_story_open(screen_image, text=text)
        if is_story:
            return "story", st_markers

        # 15. Profile page check (author profile or own profile tab)
        is_prof, p_markers = self.is_profile_page_open(screen_image, text=text)
        if is_prof:
            return "profile", p_markers

        # 15a. Opened external ad page / in-app browser / App Store sheet
        is_ad_pg, ad_markers = self.is_ad_page_open(screen_image, text=text)
        if is_ad_pg:
            return "ad_page", ad_markers

        # 15b. Search video player check (before wrong_feed_tab / is_tiktok_open so 'Add comment...' never misclassifies as 'feed')
        is_sv, sv_markers = self.is_search_video_open(screen_image, text=text)
        if is_sv:
            return "search_video", sv_markers

        # 16. Wrong feed tab check (e.g. on Following / Friends / STEM / Shop header tab)
        is_wrong_tab, wt_markers = self.is_wrong_feed_tab(screen_image)
        if is_wrong_tab:
            return "feed_wrong_tab", wt_markers

        # 17. Inbox tab check (header zone only, ignoring bottom navigation bar)
        is_inbox, in_markers = self.is_inbox_open(screen_image, text=text)
        if is_inbox:
            return "other_tab", in_markers

        # 17. Clean video feed check
        is_tt, tt_markers = self.is_tiktok_open(screen_image, text=text)
        if is_tt:
            return "feed", tt_markers

        return "unknown", []

    # Vertical normalized Y-zones for TikTok right-hand sidebar action counters
    # Calibrated from live TikTok captures: likes ~0.531, comments ~0.605, saves ~0.678, shares ~0.753
    METRIC_SLOTS = {
        "likes": (0.460, 0.565, 0.531),
        "comments": (0.565, 0.640, 0.605),
        "saves": (0.640, 0.715, 0.678),
        "shares": (0.715, 0.820, 0.753),
    }

    def extract_sidebar_metrics(self, screen_image: Image.Image) -> Dict[str, str]:
        """
        Extracts all numeric counts available on the right-hand action column:
        likes, comments, saves/bookmarks, and shares.
        Maps detected text to specific metric slots based on vertical coordinate bands.
        If few or no metrics are recognized (e.g. bright/white background),
        applies contrast enhancement and inversion on the sidebar crop.
        Returns a dict mapping slot name to cleaned count string, e.g.:
        {'likes': '12.4K', 'comments': '543', 'saves': '2,100', 'shares': '150'}
        """
        obs = self.ocr.extract_observations(screen_image)
        metrics: Dict[str, Tuple[float, str]] = {}  # slot: (distance_to_center, value)

        def _process_observations(observations, is_cropped: bool = False):
            for item in observations:
                text = item[0]
                cx, cy, w, h = item[1], item[2], item[3], item[4]
                if is_cropped:
                    # Crop covers x: [0.75, 1.0], y: [0.44, 0.94]
                    cx = 0.75 + cx * 0.25
                    cy = 0.44 + cy * 0.50

                if cx < 0.76 or w > 0.24:
                    continue

                cleaned = text.replace(" ", "").replace("·", "").replace("•", "").upper()
                if not re.match(r"^\d[0-9.,]*[KMB]?$", cleaned):
                    continue

                for slot, (min_cy, max_cy, center_cy) in self.METRIC_SLOTS.items():
                    if min_cy <= cy < max_cy:
                        dist = abs(cy - center_cy)
                        if slot not in metrics or dist < metrics[slot][0]:
                            metrics[slot] = (dist, cleaned)
                        break

        if obs:
            _process_observations(obs, is_cropped=False)

        # If 0 or only 1 metric detected, attempt enhanced OCR on right sidebar crop
        if len(metrics) < 2 and screen_image:
            try:
                w, h = screen_image.size
                box = (int(w * 0.75), int(h * 0.44), w, int(h * 0.94))
                crop = screen_image.crop(box)
                gray = crop.convert("L")
                enhanced = ImageOps.autocontrast(gray, cutoff=2)
                stat = ImageStat.Stat(enhanced)
                if stat.mean[0] > 150:
                    enhanced = ImageOps.invert(enhanced)
                crop_obs = self.ocr.extract_observations(enhanced)
                if crop_obs:
                    _process_observations(crop_obs, is_cropped=True)
            except Exception:
                pass

        return {k: v[1] for k, v in metrics.items()}

    def extract_likes_amount(self, screen_image: Image.Image) -> Optional[str]:
        """
        Extracts the likes count from the dedicated zone on the right action sidebar.
        Returns the parsed like count string (e.g. '1,454', '43.2K', '1.2M') or None if not present.
        """
        metrics = self.extract_sidebar_metrics(screen_image)
        return metrics.get("likes")

    def extract_content_signature(self, screen_image: Image.Image) -> str:
        """
        Extracts author handle (@...), hashtags, and caption text from the video overlay.
        """
        if not screen_image:
            return ""
        obs = self.ocr.extract_observations(screen_image)
        body_texts = [
            text.strip() for text, cx, cy, w, h in obs
            if 0.20 <= cy <= 0.88 and cx < 0.80 and len(text.strip()) > 2
        ]
        return " ".join(body_texts[:6]).strip()

    def extract_likes_and_signature(self, screen_image: Image.Image) -> Tuple[Optional[str], str]:
        """
        Extracts the likes count from the dedicated zone and content signature (body text).
        Returns (likes_count_str, content_signature_str).
        """
        like_count = self.extract_likes_amount(screen_image)
        content_sig = self.extract_content_signature(screen_image)
        return like_count, content_sig

    def compute_visual_difference(
        self,
        before_image: Image.Image,
        after_image: Image.Image,
        min_diff: float = 0.18,
    ) -> Tuple[float, bool]:
        """
        Computes visual perceptual difference between two screenshots focusing on the central video viewport.
        Avoids top status bar / header tabs and bottom navigation bar.
        Returns (difference_score, is_changed) where score is in [0.0, 1.0].
        A score >= min_diff (default 0.18) indicates significant visual scene change (new video).
        """
        if not before_image or not after_image:
            return 1.0, True

        w1, h1 = before_image.size
        w2, h2 = after_image.size
        if (w1, h1) != (w2, h2):
            return 1.0, True

        # Crop central video area: x: [0.08, 0.82], y: [0.16, 0.84]
        box = (int(w1 * 0.08), int(h1 * 0.16), int(w1 * 0.82), int(h1 * 0.84))
        c1 = before_image.crop(box)
        c2 = after_image.crop(box)

        # Grayscale normalized difference (resized to 64x64)
        g1 = np.asarray(c1.convert("L").resize((64, 64), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        g2 = np.asarray(c2.convert("L").resize((64, 64), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        g_diff = float(np.mean(np.abs(g1 - g2)))

        # Color normalized difference (resized to 32x32)
        rgb1 = np.asarray(c1.resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        rgb2 = np.asarray(c2.resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        rgb_diff = float(np.mean(np.abs(rgb1 - rgb2)))

        score = float(0.5 * g_diff + 0.5 * rgb_diff)
        is_changed = score >= min_diff
        return score, is_changed

    def did_video_change(
        self,
        before_image: Image.Image,
        after_image: Image.Image,
        before_metrics: Optional[Dict[str, str]] = None,
        after_metrics: Optional[Dict[str, str]] = None,
        before_likes: Optional[str] = None,
        before_sig: Optional[str] = None,
        min_diff: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """
        Multi-modal video change verification:
        1. Checks transition guard on after_image (black/blank frame).
        2. Checks sidebar metrics (likes, comments, saves, shares).
        3. Checks content signature (author handle and caption text).
        4. Checks visual perceptual difference (central viewport image diff).
        """
        # Transition guard: if after_image is nearly black or blank, signal transition
        if self.is_transition_frame(after_image):
            return False, "TRANSITION: Screen is in blank/buffering state"

        # 1. Multi-metric sidebar check
        if before_metrics is None:
            if before_likes is not None:
                before_metrics = {"likes": before_likes}
            elif before_image:
                before_metrics = self.extract_sidebar_metrics(before_image)
            else:
                before_metrics = {}

        if after_metrics is None:
            after_metrics = self.extract_sidebar_metrics(after_image) if after_image else {}

        common_keys = set(before_metrics.keys()) & set(after_metrics.keys())
        if common_keys:
            changed_keys = [k for k in common_keys if before_metrics[k] != after_metrics[k]]
            if changed_keys:
                changes = ", ".join(f"{k} {before_metrics[k]} -> {after_metrics[k]}" for k in sorted(changed_keys))
                return True, f"Metrics changed: {changes}"

        # 2. Content signature check
        if before_sig is None and before_image:
            before_sig = self.extract_content_signature(before_image)
        after_sig = self.extract_content_signature(after_image) if after_image else ""

        if before_sig and after_sig and len(before_sig) >= 4 and len(after_sig) >= 4:
            words_before = set(before_sig.lower().split())
            words_after = set(after_sig.lower().split())
            overlap = len(words_before & words_after) / max(len(words_before), len(words_after))
            if overlap < 0.40:
                return True, f"Signature changed: '{before_sig[:25]}' -> '{after_sig[:25]}'"

        # 3. Visual perceptual difference
        if before_image and after_image:
            threshold = min_diff if (min_diff is not None and 0.0 < min_diff < 1.0) else 0.18
            diff_score, is_vis_changed = self.compute_visual_difference(
                before_image, after_image, min_diff=threshold
            )
            if is_vis_changed:
                return True, f"Visual changed (diff={diff_score:.2f})"
            else:
                if common_keys:
                    same = ", ".join(f"{k}={before_metrics[k]}" for k in sorted(common_keys))
                    return False, f"Metrics unchanged ({same}) & visual diff low ({diff_score:.2f}) - same video"
                return False, f"Visual unchanged (diff={diff_score:.2f}) - same video"

        # Fallback when visual comparison was not possible
        if common_keys:
            same = ", ".join(f"{k}={before_metrics[k]}" for k in sorted(common_keys))
            return False, f"Metrics unchanged ({same}) - still on same video"

        return False, "NO_METRICS: Unable to confirm video change"


def create_screen_detector(platform: Optional[str] = None, ocr: Optional[VisionOCR] = None) -> ScreenDetector:
    """Factory returning the ScreenDetector implementation for the target platform."""
    from ..platforms.registry import get_driver

    driver = get_driver(platform)
    return driver.create_detector(ocr or VisionOCR())

