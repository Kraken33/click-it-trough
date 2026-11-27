from ...vision.visual_verifier import (
    ColorRatioProbe,
    LayoutProbe,
    PageSignature,
    VisualVerifier,
)


def build_tiktok_visual_verifier() -> VisualVerifier:
    """
    Constructs the fast small-box VisualVerifier for TikTok iOS pages:
    - feed: Full-screen FYP video (dark 5-tab bottom bar + right action sidebar)
    - search_video: Full-screen Search video player (dark 'Add comment...' pill + right action sidebar)
    - search: 2-column white Search Results list ('Ask | Top | Videos | Users | Shop | Sounds | LIVE')
    - profile: Creator profile (pink Follow button + lower 3-column video grid)
    - sheet: Dimmed upper backdrop + bottom drawer (Comments / Share / Shop)
    - keyboard: iOS virtual keyboard grid
    - ad_page: Bright white-background in-app browser / ad landing page (escalates to OCR)
    """
    bottom_nav_dark = LayoutProbe(
        name="bottom_nav_5",
        kind="bottom_nav_5",
        region=(0.0, 0.905, 1.0, 0.968),
        weight=2.0,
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
        region=(0.88, 0.40, 0.97, 0.86),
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
        region=(0.0, 0.04, 1.0, 0.16),
        weight=1.8,
    )
    grid_profile = LayoutProbe(
        name="grid_3col_lower",
        kind="grid_3col",
        region=(0.0, 0.48, 1.0, 0.88),
        weight=1.4,
    )
    pink_follow = ColorRatioProbe(
        name="pink_follow_btn",
        region=(0.12, 0.30, 0.88, 0.56),
        rgb_min=(205, 15, 55),
        rgb_max=(255, 105, 130),
        min_ratio=0.04,
        weight=2.0,
    )
    dimmed_sheet = LayoutProbe(
        name="upper_dimmed_sheet",
        kind="upper_dimmed_sheet",
        region=(0.0, 0.06, 1.0, 0.88),
        weight=2.5,
    )
    kb_grid = LayoutProbe(
        name="keyboard_grid",
        kind="keyboard_grid",
        region=(0.0, 0.64, 1.0, 0.95),
        weight=2.5,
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
            veto_probes=[grid_2col, white_top_bar, comment_pill],
            min_score=0.60,
        ),
        PageSignature(
            state="search_video",
            probes=[comment_pill, sidebar_stack],
            veto_probes=[grid_2col, white_top_bar, bottom_nav_dark],
            min_score=0.60,
        ),
        PageSignature(
            state="search",
            probes=[grid_2col, white_top_bar],
            veto_probes=[comment_pill, bottom_nav_dark],
            min_score=0.65,
        ),
        PageSignature(
            state="profile",
            probes=[pink_follow, grid_profile],
            veto_probes=[sidebar_stack, comment_pill, grid_2col],
            min_score=0.60,
        ),
        PageSignature(
            state="sheet",
            probes=[dimmed_sheet],
            veto_probes=[sidebar_stack, grid_2col],
            min_score=0.70,
        ),
        PageSignature(
            state="keyboard",
            probes=[kb_grid],
            veto_probes=[bottom_nav_dark, comment_pill, sidebar_stack],
            min_score=0.70,
        ),
        PageSignature(
            state="ad_page",
            probes=[white_webview],
            veto_probes=[sidebar_stack, bottom_nav_dark, comment_pill, grid_2col],
            min_score=0.65,
            escalate_to_ocr=True,
        ),
    ]
    return VisualVerifier(signatures=signatures)
