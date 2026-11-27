from typing import Any, Dict, List, Optional

from .base import (
    PLATFORM_INSTAGRAM,
    PLATFORM_THREADS,
    PLATFORM_TIKTOK,
    PLATFORM_YOUTUBE,
    SUPPORTED_PLATFORMS,
    PlatformCoords,
    PlatformDriver,
    PlatformProfile,
    normalize_platform,
)
from .instagram import InstagramDriver
from .threads import ThreadsDriver
from .tiktok import TikTokDriver
from .youtube import YouTubeDriver

_DRIVERS: Dict[str, PlatformDriver] = {
    PLATFORM_TIKTOK: TikTokDriver(),
    PLATFORM_INSTAGRAM: InstagramDriver(),
    PLATFORM_YOUTUBE: YouTubeDriver(),
    PLATFORM_THREADS: ThreadsDriver(),
}


def get_driver(platform: Optional[str] = None) -> PlatformDriver:
    """Returns the singleton PlatformDriver for the given platform identifier."""
    norm = normalize_platform(platform)
    return _DRIVERS[norm]


def get_platform_profile(platform: Optional[str] = None) -> PlatformProfile:
    """Returns the declarative PlatformProfile for the given platform."""
    return get_driver(platform).profile


def get_default_bundle_id(platform: Optional[str] = None) -> str:
    """Returns the default iOS bundleId for the given platform."""
    return get_driver(platform).profile.bundle_id


def resolve_platform_coords(
    platform: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> PlatformCoords:
    """Resolves PlatformCoords with optional config overrides applied."""
    base = get_driver(platform).profile.coords
    return base.with_overrides(overrides)


def list_platforms() -> List[Dict[str, Any]]:
    """Returns metadata for all supported platforms in canonical order."""
    return [_DRIVERS[pid].to_metadata() for pid in SUPPORTED_PLATFORMS]
