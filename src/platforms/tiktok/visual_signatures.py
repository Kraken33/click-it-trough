from typing import Optional

from ...vision.device_profiles import (
    DeviceVisualProfile,
    load_calibrated_overrides,
    resolve_device_profile,
)
from ...vision.visual_verifier import (
    ColorRatioProbe,
    LayoutProbe,
    PageSignature,
    VisualVerifier,
)


def _roi(profile: DeviceVisualProfile, overrides: dict, key: str, fallback):
    reg = overrides.get("regions", {}).get(key)
    if isinstance(reg, (list, tuple)) and len(reg) == 4:
        return tuple(float(v) for v in reg)
    return profile.region_for("tiktok", key, fallback)


def build_tiktok_visual_verifier(
    device_profile: Optional[DeviceVisualProfile] = None,
    screen_width: Optional[int] = None,
    screen_height: Optional[int] = None,
    device_model: Optional[str] = None,
    device_id: Optional[str] = None,
) -> VisualVerifier:
    """
    Constructs the fast small-box multi-feature VisualVerifier for TikTok iOS pages, split by device geometry:
    - feed: Full-screen FYP video (dark 5-tab bottom bar + right action sidebar)
    - search_video: Full-screen Search video player (dark 'Add comment...' pill + right action sidebar)
    - search: Search input / loading / 2-column results (white header + top search pill / 2-col grid)
    - profile: Creator profile (white header + pink/red Follow button, optional lower 3-col video grid)
    - comment_input: Shrunken letterboxed video + comments sheet + iOS keyboard
    - sheet: Dimmed or letterboxed upper video + bottom drawer (Comments / Share / Shop)
    - keyboard: iOS virtual keyboard grid (gray/white low-chroma keyboard rows)
    - ad_page: Bright white in-app browser / Tako page (vetoed by Follow button and Search pill)
    """
    profile = device_profile or resolve_device_profile(
        screen_width=screen_width,
        screen_height=screen_height,
        device_model=device_model,
    )
    overrides = load_calibrated_overrides("tiktok", profile.profile_id, device_id=device_id)

    bottom_nav_dark = LayoutProbe(
        name="bottom_nav_5",
        kind="bottom_nav_5",
        region=_roi(profile, overrides, "bottom_nav_band", (0.0, 0.905, 1.0, 0.968)),
        params={"require_dark": True},
        weight=2.0,
    )
    comment_pill = LayoutProbe(
        name="comment_pill_bar",
        kind="comment_pill_bar",
        region=_roi(profile, overrides, "comment_pill_band", (0.04, 0.915, 0.96, 0.968)),
        weight=2.0,
    )
    sidebar_stack = LayoutProbe(
        name="right_sidebar_stack",
        kind="right_sidebar_stack",
        region=_roi(profile, overrides, "right_sidebar_band", (0.88, 0.40, 0.97, 0.86)),
        weight=2.0,
    )
    grid_2col = LayoutProbe(
        name="grid_2col",
        kind="grid_2col",
        region=(0.0, 0.20, 1.0, 0.82),
        weight=2.2,
    )
    white_top_bar = LayoutProbe(
        name="white_top_bar",
        kind="white_top_bar",
        region=_roi(profile, overrides, "white_top_bar", (0.0, 0.04, 1.0, 0.16)),
        weight=1.8,
    )
    search_pill = LayoutProbe(
        name="top_search_pill",
        kind="top_search_pill",
        region=_roi(profile, overrides, "top_search_pill", (0.11, 0.050, 0.80, 0.100)),
        params={"require_mag": False},
        weight=2.2,
    )
    pink_follow = ColorRatioProbe(
        name="pink_follow_btn",
        region=_roi(profile, overrides, "pink_follow_btn", (0.03, 0.21, 0.52, 0.34)),
        rgb_min=(205, 15, 55),
        rgb_max=(255, 105, 130),
        min_ratio=0.06,
        weight=2.6,
    )
    pink_send = ColorRatioProbe(
        name="pink_send_btn",
        region=_roi(profile, overrides, "pink_send_btn", (0.78, 0.54, 0.98, 0.68)),
        rgb_min=(210, 20, 60),
        rgb_max=(255, 130, 155),
        min_ratio=0.05,
        weight=1.6,
    )
    dimmed_sheet = LayoutProbe(
        name="upper_dimmed_sheet",
        kind="upper_dimmed_sheet",
        region=(0.0, 0.06, 1.0, 0.88),
        params={
            "upper_region": _roi(profile, overrides, "sheet_upper_band", (0.05, 0.06, 0.95, 0.26)),
            "left_margin_region": _roi(profile, overrides, "sheet_upper_left_margin", (0.01, 0.06, 0.20, 0.29)),
            "right_margin_region": _roi(profile, overrides, "sheet_upper_right_margin", (0.80, 0.06, 0.99, 0.29)),
            "sheet_body_region": _roi(profile, overrides, "sheet_lower_body", (0.04, 0.38, 0.96, 0.88)),
        },
        weight=2.6,
    )
    kb_grid = LayoutProbe(
        name="keyboard_grid",
        kind="keyboard_grid",
        region=_roi(profile, overrides, "keyboard_band", (0.0, 0.635, 1.0, 0.955)),
        weight=2.6,
    )
    white_webview = LayoutProbe(
        name="white_webview",
        kind="white_webview",
        region=(0.0, 0.04, 1.0, 0.968),
        weight=2.5,
    )

    signatures = [
        PageSignature(
            state="feed",
            probes=[bottom_nav_dark, sidebar_stack],
            veto_probes=[grid_2col, white_top_bar, comment_pill, dimmed_sheet, pink_follow],
            min_score=0.60,
        ),
        PageSignature(
            state="search_video",
            probes=[comment_pill, sidebar_stack],
            veto_probes=[grid_2col, white_top_bar, bottom_nav_dark, dimmed_sheet, pink_follow],
            min_score=0.60,
        ),
        PageSignature(
            state="profile",
            probes=[pink_follow, white_top_bar],
            veto_probes=[bottom_nav_dark, comment_pill, grid_2col, search_pill],
            min_score=0.68,
        ),
        PageSignature(
            state="search",
            probes=[white_top_bar, grid_2col],
            veto_probes=[comment_pill, bottom_nav_dark, pink_follow],
            min_score=0.65,
        ),
        PageSignature(
            state="search",
            probes=[white_top_bar, search_pill],
            veto_probes=[comment_pill, bottom_nav_dark, pink_follow, dimmed_sheet],
            min_score=0.68,
        ),
        PageSignature(
            state="comment_input",
            probes=[kb_grid, dimmed_sheet],
            veto_probes=[bottom_nav_dark, comment_pill, grid_2col, white_top_bar],
            min_score=0.72,
        ),
        PageSignature(
            state="sheet",
            probes=[dimmed_sheet],
            veto_probes=[bottom_nav_dark, grid_2col, kb_grid, white_top_bar],
            min_score=0.70,
        ),
        PageSignature(
            state="ad_page",
            probes=[white_webview],
            veto_probes=[sidebar_stack, bottom_nav_dark, comment_pill, grid_2col, kb_grid, pink_follow, search_pill],
            min_score=0.68,
            escalate_to_ocr=True,
        ),
    ]
    verifier = VisualVerifier(signatures=signatures)
    verifier.device_profile_id = profile.profile_id
    return verifier
