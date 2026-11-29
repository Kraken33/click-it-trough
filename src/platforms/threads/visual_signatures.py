import os
from typing import Optional

from ...vision.device_profiles import (
    DeviceVisualProfile,
    load_calibrated_overrides,
    resolve_device_profile,
)
from ...vision.visual_verifier import (
    LayoutProbe,
    PageSignature,
    TemplateProbe,
    VisualVerifier,
)

DEFAULT_THREADS_TEMPLATES_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "templates", "threads")
)


def _roi(profile: DeviceVisualProfile, overrides: dict, key: str, fallback):
    reg = overrides.get("regions", {}).get(key)
    if isinstance(reg, (list, tuple)) and len(reg) == 4:
        return tuple(float(v) for v in reg)
    return profile.region_for("threads", key, fallback)


def build_threads_visual_verifier(
    templates_dir: Optional[str] = None,
    device_profile: Optional[DeviceVisualProfile] = None,
    screen_width: Optional[int] = None,
    screen_height: Optional[int] = None,
    device_model: Optional[str] = None,
    device_id: Optional[str] = None,
) -> VisualVerifier:
    """
    Constructs the fast small-box VisualVerifier for Meta Threads iOS pages, split by device geometry:
    - feed: Home For You / Following post stream (works with both visible 5-tab bar and auto-hidden bar)
    - search_video: Search results post stream (top '<' + search pill + post cards)
    - search: Search landing / focused input page ('< Search' / search pill without post stream)
    - comments: Full-screen Thread detail view ('< Back' + 'Thread', no search pill)
    - sheet: Dimmed upper backdrop + bottom action sheet
    - ad_page: Bright white in-app browser / App Store sheet (escalates to OCR)
    """
    tdir = templates_dir or DEFAULT_THREADS_TEMPLATES_DIR
    profile = device_profile or resolve_device_profile(
        screen_width=screen_width,
        screen_height=screen_height,
        device_model=device_model,
    )
    overrides = load_calibrated_overrides("threads", profile.profile_id, device_id=device_id)

    def _tmpl(filename: str) -> str:
        return os.path.join(tdir, filename)

    threads_logo_top = TemplateProbe(
        name="threads_logo_top",
        template_path=_tmpl("threads_logo_top.png"),
        search_region=(0.32, 0.042, 0.56, 0.102),
        expected_norm_size=(0.067, 0.038),
        min_score=0.52,
        weight=2.0,
    )
    search_icon_top = TemplateProbe(
        name="search_icon_top",
        template_path=_tmpl("search_icon_top.png"),
        search_region=(0.86, 0.044, 0.98, 0.104),
        expected_norm_size=(0.072, 0.040),
        min_score=0.50,
        weight=1.4,
    )
    heart_outline = TemplateProbe(
        name="heart_outline",
        template_path=_tmpl("heart_outline.png"),
        search_region=(0.12, 0.16, 0.22, 0.87),
        expected_norm_size=(0.048, 0.028),
        min_score=0.52,
        weight=1.6,
    )
    back_chevron = TemplateProbe(
        name="back_chevron",
        template_path=_tmpl("back_chevron.png"),
        search_region=(0.02, 0.048, 0.11, 0.102),
        expected_norm_size=(0.050, 0.032),
        min_score=0.52,
        weight=1.8,
    )
    floating_fab = TemplateProbe(
        name="floating_compose_fab",
        template_path=_tmpl("floating_compose_fab.png"),
        search_region=(0.78, 0.86, 0.98, 0.97),
        expected_norm_size=(0.146, 0.078),
        min_score=0.55,
        weight=1.2,
    )
    tab_home_active = TemplateProbe(
        name="tab_home_active",
        template_path=_tmpl("tab_home_active.png"),
        search_region=(0.08, 0.90, 0.20, 0.97),
        expected_norm_size=(0.068, 0.038),
        min_score=0.58,
        weight=1.3,
    )

    search_pill = LayoutProbe(
        name="top_search_pill",
        kind="top_search_pill",
        region=_roi(profile, overrides, "top_search_pill", (0.11, 0.050, 0.80, 0.102)),
        weight=1.8,
    )
    dimmed_sheet = LayoutProbe(
        name="upper_dimmed_sheet",
        kind="upper_dimmed_sheet",
        region=(0.0, 0.06, 1.0, 0.86),
        params={
            "upper_region": _roi(profile, overrides, "sheet_upper_band", (0.05, 0.06, 0.95, 0.26)),
            "left_margin_region": _roi(profile, overrides, "sheet_upper_left_margin", (0.01, 0.06, 0.20, 0.29)),
            "right_margin_region": _roi(profile, overrides, "sheet_upper_right_margin", (0.80, 0.06, 0.99, 0.29)),
            "sheet_body_region": _roi(profile, overrides, "sheet_lower_body", (0.04, 0.38, 0.96, 0.88)),
        },
        weight=2.4,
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
            probes=[threads_logo_top, search_icon_top, heart_outline, tab_home_active, floating_fab],
            veto_probes=[back_chevron, white_webview],
            min_score=0.45,
        ),
        PageSignature(
            state="search_video",
            probes=[back_chevron, search_pill, heart_outline],
            veto_probes=[threads_logo_top, white_webview],
            min_score=0.58,
        ),
        PageSignature(
            state="search",
            probes=[back_chevron, search_pill],
            veto_probes=[threads_logo_top, heart_outline, white_webview],
            min_score=0.55,
        ),
        PageSignature(
            state="comments",
            probes=[back_chevron],
            veto_probes=[threads_logo_top, search_pill, tab_home_active, white_webview],
            min_score=0.60,
            escalate_to_ocr=True,
        ),
        PageSignature(
            state="sheet",
            probes=[dimmed_sheet],
            veto_probes=[threads_logo_top, heart_outline],
            min_score=0.68,
        ),
        PageSignature(
            state="ad_page",
            probes=[white_webview],
            veto_probes=[threads_logo_top, heart_outline, tab_home_active],
            min_score=0.65,
            escalate_to_ocr=True,
        ),
    ]
    verifier = VisualVerifier(signatures=signatures)
    verifier.device_profile_id = profile.profile_id
    return verifier
