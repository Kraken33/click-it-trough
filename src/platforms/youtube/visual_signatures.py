import os
from typing import Optional

from ...vision.visual_verifier import (
    LayoutProbe,
    PageSignature,
    TemplateProbe,
    VisualVerifier,
)

DEFAULT_YT_TEMPLATES_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "templates", "youtube")
)


def build_youtube_visual_verifier(templates_dir: Optional[str] = None) -> VisualVerifier:
    """
    Constructs the fast small-box VisualVerifier for YouTube iOS pages:
    - search_video: Full-screen Short opened from Search (top search pill + right sidebar + 5-tab bottom bar)
    - feed: Shorts tab full-screen player (bottom 5-tab bar with Shorts active + right sidebar)
    - search: Search results 2-column Shorts grid (top search pill + 2-col vertical grid)
    - feed_wrong_tab: Home / Subscriptions tab (bottom 5-tab bar with Home active, no right sidebar stack)
    - sheet: Dimmed upper backdrop + bottom drawer (Comments / Share / More)
    - keyboard: iOS virtual keyboard grid
    - ad_page: Bright white in-app browser / App Store sheet (escalates to OCR)
    """
    tdir = templates_dir or DEFAULT_YT_TEMPLATES_DIR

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
        weight=2.0,
    )
    bottom_nav_shorts = LayoutProbe(
        name="bottom_nav_5_shorts",
        kind="bottom_nav_5",
        region=(0.0, 0.905, 1.0, 0.968),
        params={"expected_active_tab": 1},
        weight=2.0,
    )
    sidebar_stack = LayoutProbe(
        name="right_sidebar_stack",
        kind="right_sidebar_stack",
        region=(0.88, 0.48, 0.97, 0.86),
        weight=2.0,
    )
    grid_2col = LayoutProbe(
        name="grid_2col",
        kind="grid_2col",
        region=(0.0, 0.21, 1.0, 0.88),
        weight=2.0,
    )
    search_pill = LayoutProbe(
        name="top_search_pill",
        kind="top_search_pill",
        region=(0.11, 0.052, 0.86, 0.104),
        weight=1.8,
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

    # Icon templates (gracefully ignored with weight=0.0 if file does not exist)
    heart_tmpl = TemplateProbe(
        name="heart_outline",
        template_path=_tmpl("heart_outline.png"),
        search_region=(0.87, 0.48, 0.97, 0.56),
        expected_norm_size=(0.056, 0.028),
        min_score=0.42,
        weight=1.1,
    )
    comment_tmpl = TemplateProbe(
        name="comment_outline",
        template_path=_tmpl("comment_outline.png"),
        search_region=(0.87, 0.55, 0.97, 0.64),
        expected_norm_size=(0.056, 0.027),
        min_score=0.42,
        weight=1.0,
    )
    share_tmpl = TemplateProbe(
        name="share_outline",
        template_path=_tmpl("share_outline.png"),
        search_region=(0.87, 0.69, 0.97, 0.77),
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
        weight=1.0,
    )
    tab_shorts_tmpl = TemplateProbe(
        name="tab_shorts_active",
        template_path=_tmpl("tab_shorts_active.png"),
        search_region=(0.24, 0.90, 0.36, 0.97),
        expected_norm_size=(0.068, 0.032),
        min_score=0.65,
        weight=1.1,
    )
    tab_home_tmpl = TemplateProbe(
        name="tab_home_active",
        template_path=_tmpl("tab_home_active.png"),
        search_region=(0.04, 0.90, 0.16, 0.97),
        expected_norm_size=(0.068, 0.032),
        min_score=0.65,
        weight=1.1,
    )

    signatures = [
        PageSignature(
            state="search_video",
            probes=[sidebar_stack, search_pill, back_tmpl, heart_tmpl, comment_tmpl, share_tmpl],
            veto_probes=[grid_2col],
            min_score=0.60,
        ),
        PageSignature(
            state="feed",
            probes=[bottom_nav_shorts, sidebar_stack, heart_tmpl, comment_tmpl, share_tmpl, tab_shorts_tmpl],
            veto_probes=[grid_2col, back_tmpl],
            min_score=0.60,
        ),
        PageSignature(
            state="search",
            probes=[search_pill, grid_2col],
            veto_probes=[sidebar_stack, heart_tmpl],
            min_score=0.62,
        ),
        PageSignature(
            state="feed_wrong_tab",
            probes=[bottom_nav_home, tab_home_tmpl],
            veto_probes=[sidebar_stack, heart_tmpl, comment_tmpl, grid_2col],
            min_score=0.62,
        ),
        PageSignature(
            state="sheet",
            probes=[dimmed_sheet],
            veto_probes=[heart_tmpl, grid_2col],
            min_score=0.70,
        ),
        PageSignature(
            state="keyboard",
            probes=[kb_grid],
            veto_probes=[bottom_nav_any, heart_tmpl, sidebar_stack],
            min_score=0.70,
        ),
        PageSignature(
            state="ad_page",
            probes=[white_webview],
            veto_probes=[heart_tmpl, comment_tmpl, bottom_nav_any, grid_2col],
            min_score=0.65,
            escalate_to_ocr=True,
        ),
    ]
    return VisualVerifier(signatures=signatures)
