import os
from typing import Optional

from ...vision.visual_verifier import (
    ColorRatioProbe,
    LayoutProbe,
    PageSignature,
    TemplateProbe,
    VisualVerifier,
)

DEFAULT_IG_TEMPLATES_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "templates", "instagram")
)


def build_instagram_visual_verifier(templates_dir: Optional[str] = None) -> VisualVerifier:
    """
    Constructs the fast small-box VisualVerifier for Instagram iOS pages:
    - search_video: Explore/Search full-screen Reel (bottom comment pill + right sidebar, no bottom 5-tab bar)
    - feed: Reels tab full-screen player (bottom 5-tab bar with Reels active + right sidebar)
    - search: Explore grid (bottom 5-tab bar with 4th Search icon active + 3-col grid + top search pill)
    - feed_wrong_tab: Home 'For you' feed (bottom 5-tab bar with Home active + horizontal action row)
    - profile: Creator/own profile (blue Follow button + lower 3-col grid)
    - sheet: Dimmed upper backdrop + bottom drawer (Comments / More '...' / Share)
    - keyboard: iOS virtual keyboard grid
    """
    tdir = templates_dir or DEFAULT_IG_TEMPLATES_DIR

    def _tmpl(filename: str) -> str:
        return os.path.join(tdir, filename)

    bottom_nav_any = LayoutProbe(
        name="bottom_nav_5",
        kind="bottom_nav_5",
        region=(0.0, 0.905, 1.0, 0.968),
        weight=1.0,
    )
    bottom_nav_home = LayoutProbe(
        name="bottom_nav_5_home",
        kind="bottom_nav_5",
        region=(0.0, 0.905, 1.0, 0.968),
        params={"expected_active_tab": 0},
        weight=2.2,
    )
    bottom_nav_reels = LayoutProbe(
        name="bottom_nav_5_reels",
        kind="bottom_nav_5",
        region=(0.0, 0.905, 1.0, 0.968),
        params={"expected_active_tab": 1},
        weight=2.0,
    )
    bottom_nav_search = LayoutProbe(
        name="bottom_nav_5_search",
        kind="bottom_nav_5",
        region=(0.0, 0.905, 1.0, 0.968),
        params={"expected_active_tab": 3},
        weight=2.2,
    )

    comment_pill = LayoutProbe(
        name="comment_pill_bar",
        kind="comment_pill_bar",
        region=(0.04, 0.915, 0.96, 0.968),
        weight=2.0,
    )
    sidebar_stack = LayoutProbe(
        name="right_sidebar_stack",
        kind="right_sidebar_stack",
        region=(0.88, 0.40, 0.97, 0.84),
        weight=1.8,
    )
    grid_full = LayoutProbe(
        name="grid_3col",
        kind="grid_3col",
        region=(0.0, 0.20, 1.0, 0.84),
        weight=1.8,
    )
    grid_profile = LayoutProbe(
        name="grid_3col_lower",
        kind="grid_3col",
        region=(0.0, 0.48, 1.0, 0.88),
        weight=1.2,
    )
    horiz_action = LayoutProbe(
        name="horiz_action_bar",
        kind="horiz_action_bar",
        region=(0.0, 0.68, 1.0, 0.90),
        weight=1.5,
    )
    search_pill = LayoutProbe(
        name="top_search_pill",
        kind="top_search_pill",
        region=(0.05, 0.055, 0.95, 0.115),
        weight=1.5,
    )
    dimmed_sheet = LayoutProbe(
        name="upper_dimmed_sheet",
        kind="upper_dimmed_sheet",
        region=(0.0, 0.06, 1.0, 0.88),
        weight=2.5,
    )
    white_webview = LayoutProbe(
        name="white_webview",
        kind="white_webview",
        region=(0.0, 0.04, 1.0, 0.968),
        weight=2.5,
    )
    kb_grid = LayoutProbe(
        name="keyboard_grid",
        kind="keyboard_grid",
        region=(0.0, 0.64, 1.0, 0.95),
        weight=2.5,
    )
    blue_follow = ColorRatioProbe(
        name="blue_follow_btn",
        region=(0.04, 0.28, 0.58, 0.43),
        rgb_min=(0, 70, 190),
        rgb_max=(115, 190, 255),
        min_ratio=0.08,
        weight=2.0,
    )

    # Icon templates (gracefully ignored with weight=0.0 if file does not exist)
    heart_tmpl = TemplateProbe(
        name="heart_outline",
        template_path=_tmpl("heart_outline.png"),
        search_region=(0.87, 0.41, 0.97, 0.54),
        expected_norm_size=(0.056, 0.028),
        min_score=0.42,
        weight=1.1,
    )
    comment_tmpl = TemplateProbe(
        name="comment_outline",
        template_path=_tmpl("comment_outline.png"),
        search_region=(0.87, 0.49, 0.97, 0.62),
        expected_norm_size=(0.056, 0.027),
        min_score=0.42,
        weight=0.9,
    )
    share_tmpl = TemplateProbe(
        name="share_outline",
        template_path=_tmpl("share_outline.png"),
        search_region=(0.87, 0.65, 0.97, 0.78),
        expected_norm_size=(0.056, 0.027),
        min_score=0.40,
        weight=0.9,
    )
    back_tmpl = TemplateProbe(
        name="back_chevron",
        template_path=_tmpl("back_chevron.png"),
        search_region=(0.03, 0.05, 0.12, 0.11),
        expected_norm_size=(0.045, 0.028),
        min_score=0.40,
        weight=0.8,
    )
    tab_reels_tmpl = TemplateProbe(
        name="tab_reels_active",
        template_path=_tmpl("tab_reels_active.png"),
        search_region=(0.24, 0.90, 0.36, 0.97),
        expected_norm_size=(0.067, 0.032),
        min_score=0.68,
        weight=1.0,
    )
    tab_home_tmpl = TemplateProbe(
        name="tab_home_active",
        template_path=_tmpl("tab_home_active.png"),
        search_region=(0.04, 0.90, 0.16, 0.97),
        expected_norm_size=(0.068, 0.032),
        min_score=0.68,
        weight=1.0,
    )

    signatures = [
        PageSignature(
            state="search_video",
            probes=[comment_pill, sidebar_stack, heart_tmpl, comment_tmpl, share_tmpl, back_tmpl],
            veto_probes=[bottom_nav_any, grid_full],
            min_score=0.60,
        ),
        PageSignature(
            state="feed",
            probes=[bottom_nav_reels, sidebar_stack, heart_tmpl, comment_tmpl, share_tmpl, tab_reels_tmpl],
            veto_probes=[comment_pill, grid_full, horiz_action],
            min_score=0.60,
        ),
        PageSignature(
            state="search",
            probes=[bottom_nav_search, grid_full, search_pill],
            veto_probes=[sidebar_stack, comment_pill],
            min_score=0.60,
        ),
        PageSignature(
            state="feed_wrong_tab",
            probes=[bottom_nav_home, horiz_action, tab_home_tmpl],
            veto_probes=[heart_tmpl, comment_pill, grid_full],
            min_score=0.60,
        ),
        PageSignature(
            state="profile",
            probes=[blue_follow, grid_profile, bottom_nav_any],
            veto_probes=[heart_tmpl, comment_pill],
            min_score=0.60,
        ),
        PageSignature(
            state="sheet",
            probes=[dimmed_sheet],
            veto_probes=[heart_tmpl, grid_full],
            min_score=0.70,
        ),
        PageSignature(
            state="keyboard",
            probes=[kb_grid],
            veto_probes=[bottom_nav_any, comment_pill, heart_tmpl, horiz_action, white_webview],
            min_score=0.70,
        ),
        PageSignature(
            state="ad_page",
            probes=[white_webview],
            veto_probes=[heart_tmpl, comment_tmpl, bottom_nav_any, comment_pill, grid_full],
            min_score=0.65,
            escalate_to_ocr=True,
        ),
    ]
    return VisualVerifier(signatures=signatures)
