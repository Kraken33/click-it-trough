"""Device-specific visual ROI profiles for fast pixel-level page verification.

Different iPhone form factors (e.g. iPhone 16 393x852 Dynamic Island vs iPhone XS Max 414x896 Notch)
have different safe-area insets, header offsets, bottom nav heights, and keyboard geometry.
This module resolves a screen resolution / device model / device_id into a DeviceVisualProfile
and supports loading per-device calibrated signature overrides from assets/device_signatures/.
"""

from dataclasses import dataclass, field
import json
import os
from typing import Any, Dict, Optional, Tuple

Region = Tuple[float, float, float, float]

DEFAULT_DEVICE_SIGNATURES_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "assets", "device_signatures")
)


@dataclass(frozen=True)
class DeviceVisualProfile:
    """Normalized ROI layout geometry for a specific iPhone screen class."""

    profile_id: str
    display_name: str
    logical_width: int
    logical_height: int
    has_dynamic_island: bool

    # Common normalized regions (x0, y0, x1, y1)
    top_header_band: Region
    top_search_pill: Region
    back_chevron: Region
    bottom_nav_band: Region
    comment_pill_band: Region
    right_sidebar_band: Region
    sheet_upper_band: Region
    sheet_upper_left_margin: Region
    sheet_upper_right_margin: Region
    sheet_lower_body: Region
    keyboard_band: Region

    # Platform-specific ROI overrides: platform -> probe_name -> Region
    platform_overrides: Dict[str, Dict[str, Region]] = field(default_factory=dict)

    def region_for(self, platform: str, key: str, fallback: Optional[Region] = None) -> Region:
        plat_map = self.platform_overrides.get(platform.lower(), {})
        if key in plat_map:
            return plat_map[key]
        if hasattr(self, key):
            val = getattr(self, key)
            if isinstance(val, tuple) and len(val) == 4:
                return val
        if fallback is not None:
            return fallback
        raise KeyError(f"Unknown ROI key '{key}' for profile '{self.profile_id}'")


# ---------------------------------------------------------------------------
# Built-in iPhone screen geometry profiles
# ---------------------------------------------------------------------------

# iPhone 16 / 16e / 15 / 15 Pro / 14 Pro — 393x852 logical (1179x2556 / 1178x2556 physical)
# Top safe area: 59pt (6.92% of 852pt), Bottom home indicator: 34pt (3.99% of 852pt)
PROFILE_IPHONE_393x852 = DeviceVisualProfile(
    profile_id="iphone_393x852",
    display_name="iPhone 16 / 15 / 14 Pro (393x852 Dynamic Island)",
    logical_width=393,
    logical_height=852,
    has_dynamic_island=True,
    top_header_band=(0.0, 0.055, 1.0, 0.165),
    top_search_pill=(0.05, 0.062, 0.95, 0.120),
    back_chevron=(0.03, 0.058, 0.12, 0.118),
    bottom_nav_band=(0.0, 0.902, 1.0, 0.968),
    comment_pill_band=(0.04, 0.912, 0.96, 0.968),
    right_sidebar_band=(0.88, 0.40, 0.97, 0.85),
    sheet_upper_band=(0.05, 0.065, 0.95, 0.28),
    sheet_upper_left_margin=(0.01, 0.065, 0.20, 0.29),
    sheet_upper_right_margin=(0.80, 0.065, 0.99, 0.29),
    sheet_lower_body=(0.04, 0.38, 0.96, 0.88),
    keyboard_band=(0.0, 0.635, 1.0, 0.955),
    platform_overrides={
        "tiktok": {
            "white_top_bar": (0.0, 0.052, 1.0, 0.165),
            "top_search_pill": (0.10, 0.056, 0.88, 0.108),
            "right_sidebar_band": (0.875, 0.40, 0.975, 0.86),
            "pink_follow_btn": (0.03, 0.215, 0.52, 0.345),
            "pink_send_btn": (0.78, 0.54, 0.98, 0.68),
        },
        "instagram": {
            "top_search_pill": (0.05, 0.060, 0.95, 0.118),
            "back_chevron": (0.03, 0.055, 0.12, 0.115),
            "blue_follow_btn": (0.04, 0.28, 0.58, 0.43),
            "heart_outline": (0.87, 0.41, 0.97, 0.54),
            "comment_outline": (0.87, 0.49, 0.97, 0.62),
            "share_outline": (0.87, 0.65, 0.97, 0.78),
        },
        "youtube": {
            "top_search_pill": (0.11, 0.058, 0.86, 0.110),
            "right_sidebar_band": (0.88, 0.48, 0.97, 0.86),
            "red_subscribe_btn": (0.28, 0.72, 0.76, 0.88),
        },
        "threads": {
            "top_search_pill": (0.11, 0.056, 0.80, 0.108),
            "back_chevron": (0.02, 0.054, 0.11, 0.108),
        },
    },
)

# iPhone XS Max / 11 / 11 Pro Max / XR — 414x896 logical (1242x2688 / 828x1792 physical)
# Top safe area: 44pt (4.91% of 896pt), Bottom home indicator: 34pt (3.79% of 896pt)
PROFILE_IPHONE_414x896 = DeviceVisualProfile(
    profile_id="iphone_414x896",
    display_name="iPhone XS Max / 11 Pro Max (414x896 Notch)",
    logical_width=414,
    logical_height=896,
    has_dynamic_island=False,
    top_header_band=(0.0, 0.040, 1.0, 0.155),
    top_search_pill=(0.05, 0.050, 0.95, 0.110),
    back_chevron=(0.03, 0.046, 0.12, 0.106),
    bottom_nav_band=(0.0, 0.905, 1.0, 0.968),
    comment_pill_band=(0.04, 0.915, 0.96, 0.968),
    right_sidebar_band=(0.88, 0.40, 0.97, 0.85),
    sheet_upper_band=(0.05, 0.050, 0.95, 0.27),
    sheet_upper_left_margin=(0.01, 0.050, 0.22, 0.29),
    sheet_upper_right_margin=(0.78, 0.050, 0.99, 0.29),
    sheet_lower_body=(0.04, 0.36, 0.96, 0.88),
    keyboard_band=(0.0, 0.630, 1.0, 0.950),
    platform_overrides={
        "tiktok": {
            "white_top_bar": (0.0, 0.040, 1.0, 0.155),
            "top_search_pill": (0.10, 0.048, 0.88, 0.102),
            "right_sidebar_band": (0.875, 0.40, 0.975, 0.86),
            "pink_follow_btn": (0.03, 0.210, 0.52, 0.340),
            "pink_send_btn": (0.78, 0.54, 0.98, 0.68),
        },
        "instagram": {
            "top_search_pill": (0.05, 0.050, 0.95, 0.110),
            "back_chevron": (0.03, 0.046, 0.12, 0.106),
            "blue_follow_btn": (0.04, 0.27, 0.58, 0.42),
            "heart_outline": (0.87, 0.41, 0.97, 0.54),
            "comment_outline": (0.87, 0.49, 0.97, 0.62),
            "share_outline": (0.87, 0.65, 0.97, 0.78),
        },
        "youtube": {
            "top_search_pill": (0.11, 0.050, 0.86, 0.102),
            "right_sidebar_band": (0.88, 0.48, 0.97, 0.86),
            "red_subscribe_btn": (0.28, 0.72, 0.76, 0.88),
        },
        "threads": {
            "top_search_pill": (0.11, 0.048, 0.80, 0.100),
            "back_chevron": (0.02, 0.046, 0.11, 0.100),
        },
    },
)

# iPhone 14 Pro Max / 15 Pro Max / 16 Plus — 430x932 logical (1290x2796 physical)
PROFILE_IPHONE_430x932 = DeviceVisualProfile(
    profile_id="iphone_430x932",
    display_name="iPhone 16 Plus / 15 Pro Max (430x932 Dynamic Island)",
    logical_width=430,
    logical_height=932,
    has_dynamic_island=True,
    top_header_band=(0.0, 0.052, 1.0, 0.160),
    top_search_pill=(0.05, 0.058, 0.95, 0.114),
    back_chevron=(0.03, 0.054, 0.12, 0.112),
    bottom_nav_band=(0.0, 0.906, 1.0, 0.970),
    comment_pill_band=(0.04, 0.916, 0.96, 0.970),
    right_sidebar_band=(0.88, 0.40, 0.97, 0.85),
    sheet_upper_band=(0.05, 0.060, 0.95, 0.27),
    sheet_upper_left_margin=(0.01, 0.060, 0.21, 0.29),
    sheet_upper_right_margin=(0.79, 0.060, 0.99, 0.29),
    sheet_lower_body=(0.04, 0.37, 0.96, 0.88),
    keyboard_band=(0.0, 0.640, 1.0, 0.955),
    platform_overrides=PROFILE_IPHONE_393x852.platform_overrides,
)

# iPhone 12 / 13 / 14 — 390x844 logical (1170x2532 physical)
PROFILE_IPHONE_390x844 = DeviceVisualProfile(
    profile_id="iphone_390x844",
    display_name="iPhone 12 / 13 / 14 (390x844 Notch)",
    logical_width=390,
    logical_height=844,
    has_dynamic_island=False,
    top_header_band=(0.0, 0.046, 1.0, 0.160),
    top_search_pill=(0.05, 0.054, 0.95, 0.114),
    back_chevron=(0.03, 0.050, 0.12, 0.110),
    bottom_nav_band=(0.0, 0.903, 1.0, 0.968),
    comment_pill_band=(0.04, 0.913, 0.96, 0.968),
    right_sidebar_band=(0.88, 0.40, 0.97, 0.85),
    sheet_upper_band=(0.05, 0.055, 0.95, 0.27),
    sheet_upper_left_margin=(0.01, 0.055, 0.21, 0.29),
    sheet_upper_right_margin=(0.79, 0.055, 0.99, 0.29),
    sheet_lower_body=(0.04, 0.37, 0.96, 0.88),
    keyboard_band=(0.0, 0.635, 1.0, 0.952),
    platform_overrides=PROFILE_IPHONE_414x896.platform_overrides,
)

BUILTIN_DEVICE_PROFILES: Dict[str, DeviceVisualProfile] = {
    PROFILE_IPHONE_393x852.profile_id: PROFILE_IPHONE_393x852,
    PROFILE_IPHONE_414x896.profile_id: PROFILE_IPHONE_414x896,
    PROFILE_IPHONE_430x932.profile_id: PROFILE_IPHONE_430x932,
    PROFILE_IPHONE_390x844.profile_id: PROFILE_IPHONE_390x844,
}

# Hardware model identifiers -> profile_id
MODEL_TO_PROFILE: Dict[str, str] = {
    "iphone11,4": "iphone_414x896",
    "iphone11,6": "iphone_414x896",
    "iphone11,8": "iphone_414x896",
    "iphone12,1": "iphone_414x896",
    "iphone12,5": "iphone_414x896",
    "iphone13,2": "iphone_390x844",
    "iphone13,3": "iphone_390x844",
    "iphone14,5": "iphone_390x844",
    "iphone14,2": "iphone_390x844",
    "iphone14,7": "iphone_390x844",
    "iphone17,5": "iphone_390x844",  # iPhone 16e (390x844 / 1170x2532 Notch)
    "iphone15,2": "iphone_393x852",
    "iphone15,4": "iphone_393x852",
    "iphone16,1": "iphone_393x852",
    "iphone17,3": "iphone_393x852",  # iPhone 16
    "iphone15,3": "iphone_430x932",
    "iphone15,5": "iphone_430x932",
    "iphone16,2": "iphone_430x932",
    "iphone17,4": "iphone_430x932",  # iPhone 16 Plus
}


def _normalize_to_logical(width: int, height: int) -> Tuple[int, int]:
    """Converts physical screenshot dimensions (2x/3x retina) to logical points."""
    w, h = int(width), int(height)
    if w <= 0 or h <= 0:
        return (393, 852)
    # 3x retina screens (width >= 1000)
    if w >= 1000:
        return (int(round(w / 3.0)), int(round(h / 3.0)))
    # 2x retina screens (e.g. 828x1792 -> 414x896)
    if w >= 700:
        return (int(round(w / 2.0)), int(round(h / 2.0)))
    return (w, h)


def resolve_device_profile(
    screen_width: Optional[int] = None,
    screen_height: Optional[int] = None,
    device_model: Optional[str] = None,
    profile_id: Optional[str] = None,
) -> DeviceVisualProfile:
    """Resolves the best matching DeviceVisualProfile from profile_id, model, or screen dimensions."""
    if profile_id and profile_id in BUILTIN_DEVICE_PROFILES:
        return BUILTIN_DEVICE_PROFILES[profile_id]

    if device_model:
        key = str(device_model).strip().lower()
        mapped = MODEL_TO_PROFILE.get(key)
        if mapped and mapped in BUILTIN_DEVICE_PROFILES:
            return BUILTIN_DEVICE_PROFILES[mapped]

    if screen_width and screen_height:
        lw, lh = _normalize_to_logical(int(screen_width), int(screen_height))
        best_profile = PROFILE_IPHONE_393x852
        best_dist = float("inf")
        for prof in BUILTIN_DEVICE_PROFILES.values():
            dist = abs(prof.logical_width - lw) + abs(prof.logical_height - lh)
            if dist < best_dist:
                best_dist = dist
                best_profile = prof
        return best_profile

    return PROFILE_IPHONE_393x852


def load_calibrated_overrides(
    platform: str,
    profile_id: str,
    device_id: Optional[str] = None,
    base_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Loads optional calibrated JSON overrides for a (device_id or profile_id, platform)."""
    root = base_dir or DEFAULT_DEVICE_SIGNATURES_DIR
    plat = str(platform or "").strip().lower()
    candidates = []
    if device_id:
        safe_dev = str(device_id).strip().replace("/", "_")
        candidates.append(os.path.join(root, safe_dev, f"{plat}.json"))
    if profile_id:
        candidates.append(os.path.join(root, profile_id, f"{plat}.json"))

    for path in candidates:
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return data
            except Exception:
                continue
    return {}


def save_calibrated_overrides(
    platform: str,
    profile_id: str,
    payload: Dict[str, Any],
    device_id: Optional[str] = None,
    base_dir: Optional[str] = None,
) -> str:
    """Persists calibrated device signature JSON to assets/device_signatures/<key>/<platform>.json."""
    root = base_dir or DEFAULT_DEVICE_SIGNATURES_DIR
    plat = str(platform or "").strip().lower()
    folder_key = str(device_id).strip().replace("/", "_") if device_id else profile_id
    out_dir = os.path.join(root, folder_key)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{plat}.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    return out_path
