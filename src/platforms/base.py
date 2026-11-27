from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

PLATFORM_TIKTOK = "tiktok"
PLATFORM_INSTAGRAM = "instagram"
PLATFORM_YOUTUBE = "youtube"
PLATFORM_THREADS = "threads"
SUPPORTED_PLATFORMS: Tuple[str, ...] = (
    PLATFORM_TIKTOK,
    PLATFORM_INSTAGRAM,
    PLATFORM_YOUTUBE,
    PLATFORM_THREADS,
)


def normalize_platform(value: Optional[str]) -> str:
    """Normalizes platform identifiers, defaulting to 'tiktok' for legacy/unknown values."""
    cleaned = (value or "").strip().lower()
    if cleaned in ("instagram", "ig"):
        return PLATFORM_INSTAGRAM
    if cleaned in ("youtube", "yt", "shorts", "youtube_shorts", "youtube-shorts"):
        return PLATFORM_YOUTUBE
    if cleaned in ("threads", "th", "barcelona", "meta_threads", "meta-threads"):
        return PLATFORM_THREADS
    return PLATFORM_TIKTOK


@dataclass(frozen=True)
class PlatformCoords:
    """Normalized UI coordinate ranges and points for a platform."""

    heart_x_range: Tuple[float, float] = (0.905, 0.942)
    heart_y_range: Tuple[float, float] = (0.492, 0.510)
    comments_x_range: Tuple[float, float] = (0.905, 0.942)
    comments_y_range: Tuple[float, float] = (0.568, 0.585)
    bookmark_x_range: Tuple[float, float] = (0.905, 0.942)
    bookmark_y_range: Tuple[float, float] = (0.640, 0.656)
    more_x_range: Tuple[float, float] = (0.905, 0.942)
    more_y_range: Tuple[float, float] = (0.640, 0.656)

    home_tab: Tuple[float, float] = (0.10, 0.94)
    explore_tab: Tuple[float, float] = (0.30, 0.94)
    reels_tab: Tuple[float, float] = (0.70, 0.94)
    profile_tab: Tuple[float, float] = (0.90, 0.94)

    author_handle_x_range: Tuple[float, float] = (0.14, 0.28)
    author_handle_y_range: Tuple[float, float] = (0.83, 0.86)
    profile_first_video_x_range: Tuple[float, float] = (0.15, 0.22)
    profile_first_video_y_range: Tuple[float, float] = (0.50, 0.55)
    follow_btn_x_range: Tuple[float, float] = (0.20, 0.28)
    follow_btn_y_range: Tuple[float, float] = (0.255, 0.275)

    comment_backdrop_x_range: Tuple[float, float] = (0.40, 0.60)
    comment_backdrop_y_range: Tuple[float, float] = (0.14, 0.22)
    comment_close_x_range: Tuple[float, float] = (0.932, 0.948)
    comment_close_y_range: Tuple[float, float] = (0.341, 0.353)
    back_chevron_x_range: Tuple[float, float] = (0.050, 0.072)
    back_chevron_y_range: Tuple[float, float] = (0.068, 0.080)
    search_icon_x_range: Tuple[float, float] = (0.800, 0.835)
    search_icon_y_range: Tuple[float, float] = (0.066, 0.084)

    def with_overrides(self, overrides: Optional[Dict[str, Any]]) -> "PlatformCoords":
        """Returns a copy of PlatformCoords with optional scalar/tuple config overrides applied."""
        if not overrides or not isinstance(overrides, dict):
            return self

        data = asdict(self)

        def _range_around(val: Any, half_span: float = 0.012) -> Tuple[float, float]:
            f = float(val)
            return (max(0.0, round(f - half_span, 4)), min(1.0, round(f + half_span, 4)))

        scalar_map = {
            "heart_icon_x": ("heart_x_range", 0.020),
            "heart_icon_y": ("heart_y_range", 0.011),
            "comments_icon_x": ("comments_x_range", 0.020),
            "comments_icon_y": ("comments_y_range", 0.011),
            "bookmark_icon_x": ("bookmark_x_range", 0.020),
            "bookmark_icon_y": ("bookmark_y_range", 0.010),
            "more_icon_x": ("more_x_range", 0.020),
            "more_icon_y": ("more_y_range", 0.010),
            "search_icon_x": ("search_icon_x_range", 0.018),
            "search_icon_y": ("search_icon_y_range", 0.010),
        }
        for key, (field_name, span) in scalar_map.items():
            if key in overrides and overrides[key] is not None:
                data[field_name] = _range_around(overrides[key], span)

        tab_updates = {
            "home_tab": ("home_tab_x", "home_tab_y"),
            "explore_tab": ("explore_tab_x", "explore_tab_y"),
            "reels_tab": ("reels_tab_x", "reels_tab_y"),
            "profile_tab": ("profile_tab_x", "profile_tab_y"),
        }
        for field_name, (kx, ky) in tab_updates.items():
            cur_x, cur_y = data[field_name]
            nx = float(overrides[kx]) if kx in overrides and overrides[kx] is not None else cur_x
            ny = float(overrides[ky]) if ky in overrides and overrides[ky] is not None else cur_y
            data[field_name] = (nx, ny)

        # Alias shorts_tab_x / shorts_tab_y -> reels_tab (canonical short-form feed tab)
        if "shorts_tab_x" in overrides or "shorts_tab_y" in overrides:
            cur_x, cur_y = data["reels_tab"]
            nx = float(overrides["shorts_tab_x"]) if overrides.get("shorts_tab_x") is not None else cur_x
            ny = float(overrides["shorts_tab_y"]) if overrides.get("shorts_tab_y") is not None else cur_y
            data["reels_tab"] = (nx, ny)

        for field_name in list(data.keys()):
            if field_name in overrides and isinstance(overrides[field_name], (list, tuple)) and len(overrides[field_name]) == 2:
                data[field_name] = (float(overrides[field_name][0]), float(overrides[field_name][1]))

        return PlatformCoords(**data)


@dataclass(frozen=True)
class PlatformProfile:
    """Declarative metadata, capabilities, coordinates, and defaults for a social platform."""

    platform_id: str
    display_name: str
    feed_label: str
    bundle_id: str
    save_via_more_sheet: bool
    swipe_left_opens_profile: bool
    search_from_bottom_bar: bool
    follow_button_color: str
    coords: PlatformCoords
    default_config_overrides: Dict[str, Any] = field(default_factory=dict)
    save_action_label: str = "Favorite"
    follow_action_label: str = "Follow"


class PlatformDriver(ABC):
    """Pluggable driver interface isolating platform-specific UI automation behavior."""

    profile: PlatformProfile
    account_sheet_min_y: float = 0.25

    @abstractmethod
    def create_detector(self, ocr: Any) -> Any:
        """Creates the platform-specific ScreenDetector instance."""

    @abstractmethod
    def is_app_open(
        self, detector: Any, screen_image: Any, text: Optional[str] = None
    ) -> Tuple[bool, List[str]]:
        """Checks whether the target app UI is active on screen."""

    def is_feed_state(self, state: str) -> bool:
        """Returns True if the detected screen state is a scrollable single-video feed."""
        return state == "feed"

    def prepare_session_feed(self, runner: Any) -> bool:
        """
        Ensures the target app is on a verified full-screen scrollable single-video feed
        before the main watching/swiping loop starts.
        """
        return True

    def perform_follow_sequence(
        self, runner: Any, matched_kws: List[str], return_to_fyp: bool = True
    ) -> Optional[bool]:
        """
        Optional platform-specific follow/subscribe override.
        Return True/False if handled directly (e.g. YouTube inline Subscribe),
        or None to fall back to SessionRunner's profile-visit follow flow.
        """
        return None

    def perform_like(self, runner: Any) -> Optional[bool]:
        """Optional platform-specific like override (e.g. Threads inline heart tap)."""
        return None

    def open_comments(self, runner: Any) -> Optional[bool]:
        """Optional platform-specific comment/thread-detail open override."""
        return None

    def close_comments(self, runner: Any) -> Optional[bool]:
        """Optional platform-specific comment/thread-detail close override."""
        return None

    @abstractmethod
    def perform_save(self, runner: Any) -> bool:
        """Executes platform-specific Save / Bookmark interaction."""

    @abstractmethod
    def navigate_to_author_profile(self, runner: Any) -> Tuple[bool, Optional[Any]]:
        """Navigates from the feed/stream video to the creator's profile page."""

    @abstractmethod
    def recover_step_action(
        self, runner: Any, state: str, markers: List[str], screen: Any, step: int
    ) -> Optional[str]:
        """Executes platform-specific recovery action or returns None to fall back to shared recovery."""

    @abstractmethod
    def post_restart_to_feed(self, runner: Any) -> None:
        """Navigates to the primary warming feed after a cold app restart."""

    @abstractmethod
    def perform_search_seeding(self, trainer: Any, **kwargs) -> bool:
        """Executes closed-loop OCR-verified search seeding for this platform."""

    @abstractmethod
    def detect_profile_handle(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Optional[str]:
        """Extracts active handle from Profile screen OCR observations."""

    @abstractmethod
    def find_profile_tab(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        """Locates normalized (x, y) coordinates of the Profile tab."""

    @abstractmethod
    def find_profile_dropdown(
        self, switcher: Any, observations: List[Tuple[str, float, float, float, float]]
    ) -> Tuple[float, float]:
        """Locates normalized (x, y) coordinates of the Profile username switcher trigger."""

    @abstractmethod
    def return_to_feed_after_switch(self, switcher: Any, w: int, h: int) -> None:
        """Navigates back to the primary feed after switching accounts."""

    def to_metadata(self) -> Dict[str, Any]:
        """Serializes platform metadata and defaults for Web API consumers."""
        safety = self.profile.default_config_overrides.get("safety", {})
        return {
            "id": self.profile.platform_id,
            "label": self.profile.display_name,
            "feed_label": self.profile.feed_label,
            "bundle_id": self.profile.bundle_id,
            "default_limits": {
                "max_daily_videos": safety.get("max_daily_videos", 150),
                "max_daily_likes": safety.get("max_daily_likes", 35),
                "max_daily_favorites": safety.get("max_daily_favorites", 15),
                "max_daily_follows": safety.get("max_daily_follows", 15),
            },
            "capabilities": {
                "save_via_more_sheet": self.profile.save_via_more_sheet,
                "swipe_left_opens_profile": self.profile.swipe_left_opens_profile,
                "search_from_bottom_bar": self.profile.search_from_bottom_bar,
                "follow_button_color": self.profile.follow_button_color,
            },
        }
