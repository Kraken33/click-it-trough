#!/usr/bin/env python3
"""
Bootstrap and verify Instagram small-box visual templates from real iPhone screenshots
or a live connected WebDriverAgent session.
"""

import argparse
import json
import os
import sys
from typing import Dict, Tuple
from PIL import Image

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.platforms.instagram.visual_signatures import (
    DEFAULT_IG_TEMPLATES_DIR,
    build_instagram_visual_verifier,
)
from src.platforms.threads.visual_signatures import (
    DEFAULT_THREADS_TEMPLATES_DIR,
    build_threads_visual_verifier,
)
from src.platforms.youtube.visual_signatures import (
    DEFAULT_YT_TEMPLATES_DIR,
    build_youtube_visual_verifier,
)
from src.vision.visual_verifier import draw_visual_probes_overlay

TEMPLATE_SIZE = (28, 28)

THREADS_SCREEN_CAPTURE_SPECS: Dict[str, Dict[str, Tuple[float, float, float, float]]] = {
    "feed": {
        "threads_logo_top.png": (0.345, 0.052, 0.412, 0.092),
        "search_icon_top.png": (0.896, 0.054, 0.968, 0.094),
        "heart_outline.png": (0.145, 0.440, 0.193, 0.468),
        "comment_outline.png": (0.282, 0.440, 0.330, 0.468),
        "avatar_plus.png": (0.082, 0.232, 0.130, 0.260),
        "tab_home_active.png": (0.104, 0.916, 0.172, 0.954),
    },
    "feed_scrolled": {
        "floating_compose_fab.png": (0.822, 0.878, 0.968, 0.956),
    },
    "thread_detail": {
        "back_chevron.png": (0.038, 0.058, 0.088, 0.090),
    },
    "search": {
        "tab_search_active.png": (0.042, 0.056, 0.088, 0.092),
    },
}

YT_SCREEN_CAPTURE_SPECS: Dict[str, Dict[str, Tuple[float, float, float, float]]] = {
    "shorts_feed": {
        "heart_outline.png": (0.892, 0.511, 0.948, 0.539),
        "comment_outline.png": (0.892, 0.578, 0.948, 0.606),
        "share_outline.png": (0.892, 0.712, 0.948, 0.740),
        "tab_shorts_active.png": (0.266, 0.912, 0.334, 0.946),
    },
    "search_short": {
        "heart_outline.png": (0.892, 0.511, 0.948, 0.539),
        "comment_outline.png": (0.892, 0.578, 0.948, 0.606),
        "share_outline.png": (0.892, 0.712, 0.948, 0.740),
        "back_chevron.png": (0.042, 0.062, 0.088, 0.090),
    },
    "home": {
        "tab_home_active.png": (0.070, 0.912, 0.138, 0.946),
    },
}

BOOTSTRAP_SPECS: Dict[str, Tuple[str, Tuple[float, float, float, float]]] = {
    "heart_outline.png": (
        "logs/captchas/captcha_alert_20261127_121339.png",
        (0.896, 0.480, 0.952, 0.508),
    ),
    "comment_outline.png": (
        "logs/captchas/captcha_alert_20261127_121339.png",
        (0.896, 0.559, 0.952, 0.586),
    ),
    "share_outline.png": (
        "logs/captchas/captcha_alert_20261127_121339.png",
        (0.896, 0.724, 0.952, 0.751),
    ),
    "bookmark_outline.png": (
        "logs/captchas/captcha_alert_20261127_121339.png",
        (0.885, 0.927, 0.945, 0.956),
    ),
    "back_chevron.png": (
        "logs/captchas/captcha_alert_20261127_121339.png",
        (0.050, 0.062, 0.095, 0.090),
    ),
    "tab_home_active.png": (
        "logs/unrecognized_screens/unrecognized_20261127_120505.png",
        (0.070, 0.918, 0.138, 0.950),
    ),
    "tab_search_inactive.png": (
        "logs/unrecognized_screens/unrecognized_20261127_120505.png",
        (0.665, 0.918, 0.735, 0.950),
    ),
    "tab_reels_active.png": (
        "logs/captchas/captcha_alert_20261127_131730.png",
        (0.268, 0.918, 0.335, 0.950),
    ),
}

SCREEN_CAPTURE_SPECS: Dict[str, Dict[str, Tuple[float, float, float, float]]] = {
    "explore_reel": {
        "heart_outline.png": (0.896, 0.480, 0.952, 0.508),
        "comment_outline.png": (0.896, 0.559, 0.952, 0.586),
        "share_outline.png": (0.896, 0.724, 0.952, 0.751),
        "bookmark_outline.png": (0.885, 0.927, 0.945, 0.956),
        "back_chevron.png": (0.050, 0.062, 0.095, 0.090),
    },
    "home": {
        "tab_home_active.png": (0.070, 0.918, 0.138, 0.950),
        "tab_search_inactive.png": (0.665, 0.918, 0.735, 0.950),
    },
    "reels": {
        "tab_reels_active.png": (0.268, 0.918, 0.335, 0.950),
    },
    "explore": {
        "tab_search_active.png": (0.665, 0.918, 0.735, 0.950),
    },
    "profile": {
        "tab_profile_active.png": (0.865, 0.918, 0.935, 0.950),
    },
}


def _save_crop(img: Image.Image, region: Tuple[float, float, float, float], out_path: str) -> None:
    w, h = img.size
    box = (
        max(0, int(round(region[0] * w))),
        max(0, int(round(region[1] * h))),
        min(w, int(round(region[2] * w))),
        min(h, int(round(region[3] * h))),
    )
    crop = img.convert("L").crop(box).resize(TEMPLATE_SIZE, Image.Resampling.BILINEAR)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    crop.save(out_path, format="PNG")


def bootstrap_templates(templates_dir: str = DEFAULT_IG_TEMPLATES_DIR) -> int:
    os.makedirs(templates_dir, exist_ok=True)
    saved = 0
    for tmpl_name, (rel_src, region) in BOOTSTRAP_SPECS.items():
        src_path = os.path.join(REPO_ROOT, rel_src)
        if not os.path.isfile(src_path):
            print(f"[SKIP] Missing source screenshot: {src_path}")
            continue
        with Image.open(src_path) as im:
            out_path = os.path.join(templates_dir, tmpl_name)
            _save_crop(im, region, out_path)
            saved += 1
            print(f"[OK] {tmpl_name} <- {rel_src} {region}")
    return saved


def capture_from_device(wda_url: str, screen_kind: str, templates_dir: str, platform: str = "instagram") -> int:
    specs_map = (
        YT_SCREEN_CAPTURE_SPECS
        if platform == "youtube"
        else THREADS_SCREEN_CAPTURE_SPECS
        if platform == "threads"
        else SCREEN_CAPTURE_SPECS
    )
    if screen_kind not in specs_map:
        raise ValueError(f"Unsupported screen '{screen_kind}' for {platform}. Choose from: {', '.join(specs_map)}")
    from src.bridge.wda_client import WDAClient

    client = WDAClient(base_url=wda_url)
    img = client.screenshot()
    saved = 0
    for tmpl_name, region in specs_map[screen_kind].items():
        out_path = os.path.join(templates_dir, tmpl_name)
        _save_crop(img, region, out_path)
        saved += 1
        print(f"[OK] Captured {tmpl_name} from live device ({wda_url}) {region}")
    return saved


def verify_image(image_path: str, templates_dir: str, debug_out: str = "", platform: str = "instagram") -> int:
    if not os.path.isfile(image_path):
        print(f"[ERROR] Image not found: {image_path}")
        return 1
    verifier = (
        build_youtube_visual_verifier(templates_dir=templates_dir)
        if platform == "youtube"
        else build_threads_visual_verifier(templates_dir=templates_dir)
        if platform == "threads"
        else build_instagram_visual_verifier(templates_dir=templates_dir)
    )
    with Image.open(image_path) as im:
        res = verifier.classify(im)
        print(json.dumps(res.to_dict(), indent=2))
        if debug_out:
            banner = f"visual={res.state} ({res.confidence:.2f}, margin={res.margin:.2f}, {res.latency_ms:.1f}ms)"
            overlay = draw_visual_probes_overlay(im, [p.to_dict() for p in res.probes], banner=banner)
            os.makedirs(os.path.dirname(os.path.abspath(debug_out)), exist_ok=True)
            overlay.save(debug_out, format="PNG")
            print(f"Saved debug overlay to {debug_out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap and verify Instagram/YouTube/Threads visual ROI templates.")
    parser.add_argument("--platform", default="instagram", choices=["instagram", "youtube", "threads"])
    parser.add_argument("--templates-dir", default="")
    parser.add_argument("--bootstrap", action="store_true", help="Bootstrap templates from logs/ screenshots.")
    parser.add_argument("--from-device", default="", help="WDA base URL to capture live templates from.")
    parser.add_argument("--screen", default="", help="Screen type for --from-device.")
    parser.add_argument("--verify", default="", help="Verify visual classifier against a screenshot path.")
    parser.add_argument("--debug-out", default="", help="Optional path to save annotated ROI overlay PNG during --verify.")
    args = parser.parse_args()

    templates_dir = args.templates_dir or (
        DEFAULT_YT_TEMPLATES_DIR
        if args.platform == "youtube"
        else DEFAULT_THREADS_TEMPLATES_DIR
        if args.platform == "threads"
        else DEFAULT_IG_TEMPLATES_DIR
    )

    if args.bootstrap:
        count = bootstrap_templates(templates_dir)
        print(f"Bootstrapped {count} template(s) into {templates_dir}")
    if args.from_device:
        if not args.screen:
            print("[ERROR] --screen is required with --from-device")
            return 1
        capture_from_device(args.from_device, args.screen, templates_dir, platform=args.platform)
    if args.verify:
        return verify_image(args.verify, templates_dir, args.debug_out, platform=args.platform)
    if not (args.bootstrap or args.from_device or args.verify):
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
