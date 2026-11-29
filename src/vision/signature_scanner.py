"""Fast pixel-level page signature scanner & calibrator (zero OCR).

Scans labeled screenshots for a given (platform, device_profile) using FrameView / NumPy,
extracts per-page visual feature statistics (color ratios, brightness bands, letterbox margins,
keyboard gutters, sidebar activity), evaluates the VisualVerifier against them, and persists
device-specific calibrated signature profiles to assets/device_signatures/<profile>/<platform>.json.
"""

from datetime import datetime
import glob
import json
import os
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from PIL import Image

from .device_profiles import (
    DeviceVisualProfile,
    resolve_device_profile,
    save_calibrated_overrides,
)
from .visual_verifier import FrameView, VisualVerifier


def scan_frame_features(image: Image.Image, profile: DeviceVisualProfile) -> Dict[str, Any]:
    """Extracts fast pixel/color/layout measurements from a single screenshot for a device profile."""
    frame = FrameView(image)

    def _stats(region: Tuple[float, float, float, float]) -> Dict[str, float]:
        g = frame.crop(frame.gray, region)
        rgb = frame.crop(frame.rgb, region)
        e = frame.crop(frame.edges, region)
        if g.size == 0:
            return {"mean": 0.0, "std": 0.0, "dark": 0.0, "light": 0.0, "edge": 0.0, "rgb": [0.0, 0.0, 0.0]}
        return {
            "mean": round(float(g.mean()), 2),
            "std": round(float(g.std()), 2),
            "dark": round(float(np.mean(g < 45.0)), 4),
            "light": round(float(np.mean(g > 210.0)), 4),
            "edge": round(float(e.mean()), 2),
            "rgb": [round(float(rgb[:, :, c].mean()), 1) for c in range(3)],
        }

    # Accent color ratios (TikTok pink/red, Instagram blue, YouTube red)
    def _color_ratio(region: Tuple[float, float, float, float], rmin, rmax) -> float:
        patch = frame.crop(frame.rgb, region)
        if patch.size == 0:
            return 0.0
        lo = np.array(rmin, dtype=np.float32)
        hi = np.array(rmax, dtype=np.float32)
        mask = np.all((patch >= lo) & (patch <= hi), axis=2)
        return round(float(np.mean(mask)), 4)

    return {
        "orig_size": [int(image.width), int(image.height)],
        "profile_id": profile.profile_id,
        "top_header": _stats(profile.top_header_band),
        "bottom_nav": _stats(profile.bottom_nav_band),
        "comment_pill": _stats(profile.comment_pill_band),
        "right_sidebar": _stats(profile.right_sidebar_band),
        "sheet_left_margin": _stats(profile.sheet_upper_left_margin),
        "sheet_right_margin": _stats(profile.sheet_upper_right_margin),
        "sheet_lower_body": _stats(profile.sheet_lower_body),
        "keyboard_band": _stats(profile.keyboard_band),
        "tiktok_pink_send_ratio": _color_ratio((0.78, 0.54, 0.98, 0.68), (210, 20, 60), (255, 130, 155)),
        "tiktok_pink_follow_ratio": _color_ratio((0.12, 0.30, 0.88, 0.56), (205, 15, 55), (255, 105, 130)),
        "ig_blue_follow_ratio": _color_ratio((0.04, 0.27, 0.58, 0.43), (0, 70, 190), (115, 190, 255)),
        "yt_red_sub_ratio": _color_ratio((0.28, 0.72, 0.76, 0.88), (190, 0, 0), (255, 65, 65)),
    }


def evaluate_verifier_on_samples(
    verifier: VisualVerifier,
    samples: List[Tuple[str, str]],
    profile: DeviceVisualProfile,
) -> Dict[str, Any]:
    """Evaluates a VisualVerifier on [(expected_state, image_path), ...] and returns metrics + per-page feature summaries."""
    per_state: Dict[str, Dict[str, Any]] = {}
    confusion: Dict[str, Dict[str, int]] = {}
    total = 0
    correct = 0

    for expected_state, img_path in samples:
        if not os.path.isfile(img_path):
            continue
        with Image.open(img_path) as im:
            im.load()
            res = verifier.classify(im)
            feats = scan_frame_features(im, profile)

        total += 1
        pred = res.state
        # Treat comments/sheet and comment_input/keyboard as compatible families when measuring
        matched = (
            pred == expected_state
            or (expected_state in ("comments", "more_sheet", "share") and pred in ("comments", "sheet"))
            or (expected_state in ("comment_input", "keyboard") and pred in ("comment_input", "keyboard"))
        )
        if matched:
            correct += 1

        confusion.setdefault(expected_state, {})
        confusion[expected_state][pred] = confusion[expected_state].get(pred, 0) + 1

        bucket = per_state.setdefault(
            expected_state,
            {"count": 0, "matched": 0, "avg_confidence": 0.0, "samples": []},
        )
        bucket["count"] += 1
        if matched:
            bucket["matched"] += 1
        bucket["avg_confidence"] += float(res.confidence)
        if len(bucket["samples"]) < 5:
            bucket["samples"].append(
                {
                    "file": os.path.basename(img_path),
                    "predicted": pred,
                    "confidence": round(float(res.confidence), 4),
                    "features": feats,
                }
            )

    for st, bucket in per_state.items():
        if bucket["count"] > 0:
            bucket["avg_confidence"] = round(bucket["avg_confidence"] / bucket["count"], 4)
            bucket["accuracy"] = round(bucket["matched"] / bucket["count"], 4)

    return {
        "profile_id": profile.profile_id,
        "total": total,
        "correct": correct,
        "accuracy": round(correct / float(max(1, total)), 4),
        "confusion": confusion,
        "per_state": per_state,
    }


def calibrate_and_save_profile(
    platform: str,
    verifier: VisualVerifier,
    samples: List[Tuple[str, str]],
    profile: DeviceVisualProfile,
    device_id: Optional[str] = None,
    base_dir: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Scans labeled screenshots, builds device-specific signature summary, and saves JSON profile."""
    report = evaluate_verifier_on_samples(verifier, samples, profile)
    payload = {
        "schema_version": 1,
        "generated_at": datetime.now().isoformat(),
        "platform": platform,
        "profile_id": profile.profile_id,
        "device_id": device_id or "",
        "logical_size": [profile.logical_width, profile.logical_height],
        "has_dynamic_island": profile.has_dynamic_island,
        "regions": {
            "top_header_band": list(profile.top_header_band),
            "top_search_pill": list(profile.top_search_pill),
            "back_chevron": list(profile.back_chevron),
            "bottom_nav_band": list(profile.bottom_nav_band),
            "comment_pill_band": list(profile.comment_pill_band),
            "right_sidebar_band": list(profile.right_sidebar_band),
            "sheet_upper_left_margin": list(profile.sheet_upper_left_margin),
            "sheet_upper_right_margin": list(profile.sheet_upper_right_margin),
            "sheet_lower_body": list(profile.sheet_lower_body),
            "keyboard_band": list(profile.keyboard_band),
            **{k: list(v) for k, v in profile.platform_overrides.get(platform.lower(), {}).items()},
        },
        "validation": {
            "total": report["total"],
            "correct": report["correct"],
            "accuracy": report["accuracy"],
            "confusion": report["confusion"],
        },
    }
    saved_path = save_calibrated_overrides(
        platform=platform,
        profile_id=profile.profile_id,
        payload=payload,
        device_id=device_id,
        base_dir=base_dir,
    )
    return saved_path, report


def collect_labeled_samples_from_logs(
    platform: str,
    profile_id: Optional[str] = None,
    failures_dir: str = "logs/failures",
) -> List[Tuple[str, str]]:
    """Collects (detected_state, screenshot_path) pairs from failure reports for a platform & device profile."""
    out: List[Tuple[str, str]] = []
    for rep_path in sorted(glob.glob(os.path.join(failures_dir, "fail_*", "report.json"))):
        try:
            with open(rep_path, "r", encoding="utf-8") as fh:
                rep = json.load(fh)
        except Exception:
            continue
        if str(rep.get("platform", "")).lower() != platform.lower():
            continue
        state = str(rep.get("detected_state", "")).strip().lower()
        if not state or state in ("unknown", "transition"):
            continue
        png_path = os.path.join(os.path.dirname(rep_path), "screenshot.png")
        if not os.path.isfile(png_path):
            continue
        if profile_id:
            try:
                with Image.open(png_path) as im:
                    resolved = resolve_device_profile(im.width, im.height)
                if resolved.profile_id != profile_id:
                    continue
            except Exception:
                continue
        out.append((state, png_path))
    return out
