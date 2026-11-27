import json
import logging
import os
import shutil
import threading
import time
import traceback as tb_module
import uuid
from collections import deque
from datetime import datetime
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple
from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)


def _is_valid_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _safe_json_value(val: Any, depth: int = 0) -> Any:
    if depth > 4:
        return str(val)[:300]
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, (list, tuple)):
        return [_safe_json_value(v, depth + 1) for v in val[:100]]
    if isinstance(val, dict):
        out: Dict[str, Any] = {}
        for k, v in list(val.items())[:100]:
            out[str(k)] = _safe_json_value(v, depth + 1)
        return out
    return str(val)[:500]


def _generate_hints(
    category: str,
    detected_state: str,
    platform: str,
    step: str,
    ocr_observations: List[Dict[str, Any]],
    context: Dict[str, Any],
    exception_type: str,
) -> List[str]:
    hints: List[str] = []
    detector_file = (
        "src/platforms/instagram/detector.py"
        if platform == "instagram"
        else "src/platforms/youtube/detector.py"
        if platform == "youtube"
        else "src/platforms/threads/detector.py"
        if platform == "threads"
        else "src/vision/detector.py"
    )
    obs_count = len(ocr_observations)

    if category == "unrecognized_screen":
        hints.append(
            f"Inspect ocr_observations ({obs_count} item(s)) and add matching screen markers in {detector_file} for this UI state."
        )
        hints.append(
            "Compare screenshot.png with annotated.png to see which text elements VisionOCR detected and where they sit."
        )
    elif category in ("recovery_failed", "recovery_restart_fallback"):
        hints.append(
            f"Check recover_to_feed() in src/engine/session_runner.py and recover_step_action() in {platform} driver for state='{detected_state or 'unknown'}'."
        )
        hints.append(
            "Verify tap/dismiss coordinates on annotated.png; modal backdrops or back chevrons may have shifted."
        )
    elif category == "captcha_detected":
        hints.append(
            "Solve the verification/CAPTCHA challenge manually on the physical iPhone before resuming automation."
        )
        hints.append(
            "Review safety daily limits (max_daily_videos/likes/follows) and gesture pacing in config/default_config.yaml."
        )
    elif category == "swipe_failed":
        reason = context.get("last_reason") or context.get("reason") or ""
        hints.append(
            f"Inspect detected_state='{detected_state or 'n/a'}' and context ({reason}) to check if a blocking overlay prevented scrolling."
        )
        hints.append(
            "Check did_video_change() thresholds and sidebar metric OCR regions in src/vision/detector.py."
        )
    elif category == "search_seeding_failed":
        step_l = (step or "").lower()
        if "step_1" in step_l or "open_search" in step_l:
            hints.append(
                f"Step 1 (Open Search/Explore) failed on {platform}. Check search icon/Explore tab coordinates on annotated.png."
            )
        elif "step_2" in step_l or "query" in step_l:
            hints.append(
                "Step 2 (Query Entry) failed: verify search input focus coordinates and _matches_query_in_text() OCR matching."
            )
        elif "step_3_5" in step_l or "posts" in step_l:
            hints.append(
                "Step 3.5 (Instagram Accounts vs Posts scroll) failed: check analyze_search_results_layout() in src/platforms/instagram/detector.py."
            )
        elif "step_3" in step_l or "results" in step_l:
            hints.append(
                "Step 3 (Search Results) failed: verify submit button coordinates and is_search_results_open() markers."
            )
        elif "step_4" in step_l or "open_video" in step_l:
            hints.append(
                "Step 4 (Open Top Video/Reel) failed: check video tile tap y-range on annotated.png and is_search_video_open()."
            )
        elif "step_6" in step_l or "return" in step_l:
            hints.append(
                "Step 6 (Return to Feed) failed: inspect detected_state on screenshot.png and add/adjust back-navigation handling."
            )
        else:
            hints.append(
                f"Check search seeding step '{step or 'unknown'}' for term='{context.get('term', '')}' in annotated.png."
            )
    elif category == "account_switch_failed":
        hints.append(
            f"Verify handle '@{context.get('target_handle', '')}' appears in switcher sheet ocr_observations (watch for OCR typos)."
        )
        hints.append(
            f"Check profile dropdown and switcher sheet coordinates for {platform} in src/engine/account_switcher.py."
        )
    elif category in ("profile_open_failed", "follow_failed"):
        hints.append(
            "Inspect annotated.png to verify author avatar/handle coordinates or follow button OCR detection."
        )
    elif category in ("app_launch_failed", "app_close_failed"):
        hints.append(
            f"Check device.bundle_id ('{context.get('bundle_id', '')}'), WDA foreground state, and app-open OCR markers in {detector_file}."
        )
    elif category == "wda_connection_failed":
        hints.append(
            "Verify the iPhone USB connection, run ./scripts/start_tunnel.sh, and confirm WebDriverAgentRunner is running in Xcode."
        )
    elif category in ("session_exception", "manual_action_failed", "guard_error"):
        hints.append(
            f"Inspect the exception ({exception_type or 'Error'}) stack trace and recent action breadcrumbs to pinpoint the crash site."
        )
    else:
        hints.append(
            "Review screenshot.png, annotated.png, OCR observations, and recent breadcrumbs to diagnose the issue."
        )

    return hints


def render_markdown_report(report: Dict[str, Any]) -> str:
    """Renders a structured failure report dictionary into readable Markdown."""
    fid = report.get("failure_id", "")
    ts = report.get("timestamp", "")
    severity = str(report.get("severity", "error")).upper()
    category = report.get("category", "")
    component = report.get("component", "")
    step = report.get("step", "")
    platform = report.get("platform", "tiktok")
    device_id = report.get("device_id", "default")
    account_id = report.get("account_id", "default")
    account_handle = report.get("account_handle", "")
    session_id = report.get("session_id", "")
    detected_state = report.get("detected_state", "")
    markers = report.get("detected_markers") or []
    summary = report.get("summary", "")
    hints = report.get("suggested_hints") or []
    ocr_obs = report.get("ocr_observations") or []
    ocr_text = report.get("ocr_text", "")
    context = report.get("context") or {}
    breadcrumbs = report.get("breadcrumbs") or []
    exc_type = report.get("exception_type", "")
    exc_msg = report.get("exception_message", "")
    tb_str = report.get("traceback", "")
    raw_path = report.get("screenshot_path", "")
    ann_path = report.get("annotated_screenshot_path", "")

    lines: List[str] = [
        f"# Failure Report: `{fid}`",
        "",
        "## Overview",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| **Failure ID** | `{fid}` |",
        f"| **Timestamp** | `{ts}` |",
        f"| **Severity** | `{severity}` |",
        f"| **Category** | `{category}` |",
        f"| **Component** | `{component or '—'}` |",
        f"| **Step** | `{step or '—'}` |",
        f"| **Platform** | `{platform}` |",
        f"| **Device ID** | `{device_id}` |",
        f"| **Account** | `{('@' + account_handle) if account_handle else account_id}` (`{account_id}`) |",
        f"| **Session ID** | `{session_id or '—'}` |",
        f"| **Detected State** | `{detected_state or '—'}` |",
        f"| **Detected Markers** | `{', '.join(str(m) for m in markers) if markers else '—'}` |",
        "",
        "## Summary",
        "",
        summary or "_No summary provided._",
        "",
    ]

    if hints:
        lines.extend(["## Suggested Next Steps", ""])
        for h in hints:
            lines.append(f"- {h}")
        lines.append("")

    lines.extend([
        "## Screenshots",
        "",
        f"- **Raw Screenshot**: `{raw_path or 'Not captured'}`",
        f"- **Annotated Screenshot**: `{ann_path or 'Not generated'}`",
        "",
    ])

    lines.extend(["## OCR Observations", ""])
    if ocr_obs:
        lines.extend([
            "| # | Text | cx | cy | w | h |",
            "|---:|---|---:|---:|---:|---:|",
        ])
        for idx, ob in enumerate(ocr_obs[:60], start=1):
            txt = str(ob.get("text", "")).replace("|", "\\|").replace("\n", " ")
            lines.append(
                f"| {idx} | {txt} | {ob.get('cx', 0)} | {ob.get('cy', 0)} | {ob.get('w', 0)} | {ob.get('h', 0)} |"
            )
        lines.append("")
    else:
        lines.extend(["_No OCR bounding-box observations captured._", ""])

    if ocr_text:
        lines.extend([
            "### Raw OCR Text",
            "",
            "```text",
            ocr_text[:4000],
            "```",
            "",
        ])

    lines.extend([
        "## Context",
        "",
        "```json",
        json.dumps(context, indent=2, default=str, ensure_ascii=False),
        "```",
        "",
        "## Recent Action Breadcrumbs",
        "",
    ])
    if breadcrumbs:
        for bc in breadcrumbs[-25:]:
            t = bc.get("time", "")
            cat = bc.get("category", "action")
            msg = bc.get("message", "")
            lines.append(f"- `[{t}]` (`{cat}`) {msg}")
    else:
        lines.append("_No breadcrumbs recorded._")
    lines.append("")

    if exc_type or exc_msg or tb_str:
        lines.extend([
            "## Exception & Traceback",
            "",
            f"**{exc_type or 'Exception'}**: {exc_msg}",
            "",
        ])
        if tb_str:
            lines.extend(["```python", tb_str.rstrip(), "```", ""])

    return "\n".join(lines)


def safe_delete_report_dir(report: Dict[str, Any], base_dir: str) -> bool:
    """Safely removes the artifact subdirectory for a failure report if strictly inside base_dir."""
    if not report or not base_dir:
        return False
    base_real = os.path.realpath(base_dir)
    candidate_file = (
        report.get("report_json_path")
        or report.get("report_md_path")
        or report.get("screenshot_path")
        or report.get("annotated_screenshot_path")
        or ""
    )
    if candidate_file:
        target_dir = os.path.dirname(os.path.realpath(candidate_file))
    elif report.get("failure_id"):
        target_dir = os.path.realpath(os.path.join(base_real, str(report["failure_id"])))
    else:
        return False

    if not target_dir or target_dir == base_real:
        return False
    if not target_dir.startswith(base_real + os.sep):
        return False
    if os.path.isdir(target_dir):
        try:
            shutil.rmtree(target_dir)
            return True
        except Exception as e:
            logger.debug(f"Failed deleting report directory {target_dir}: {e}")
    return False


class FailureReporter:
    """
    Captures screenshots, OCR annotations, breadcrumbs, context, and stack traces
    on automation failures and persists JSON, Markdown, PNG, and SQLite reports.
    """

    def __init__(
        self,
        reports_dir: str = "logs/failures",
        enabled: bool = True,
        save_annotated_screenshot: bool = True,
        max_reports_retained: int = 200,
        breadcrumb_limit: int = 40,
        dedupe_window_sec: float = 10.0,
        db: Optional[Any] = None,
        on_failure: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.reports_dir = reports_dir or "logs/failures"
        self.enabled = bool(enabled)
        self.save_annotated_screenshot = bool(save_annotated_screenshot)
        self.max_reports_retained = int(max_reports_retained)
        self.breadcrumb_limit = max(5, int(breadcrumb_limit))
        self.dedupe_window_sec = float(dedupe_window_sec)
        self.db = db
        self.on_failure = on_failure
        self._lock = threading.Lock()
        self._breadcrumbs: Deque[Dict[str, Any]] = deque(maxlen=self.breadcrumb_limit)
        self._recent_keys: Dict[str, float] = {}

    def record_breadcrumb(
        self,
        message: str,
        category: str = "action",
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not message:
            return
        entry = {
            "time": datetime.now().isoformat(),
            "category": str(category or "action")[:40],
            "message": str(message)[:300],
            "meta": _safe_json_value(meta or {}),
        }
        with self._lock:
            self._breadcrumbs.append(entry)

    def get_breadcrumbs(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._breadcrumbs)
        return items[-max(1, int(limit)):]

    def _resolve_image(
        self,
        screen_image: Optional[Any],
        device_manager: Optional[Any],
        capture_if_missing: bool,
    ) -> Optional[Image.Image]:
        if isinstance(screen_image, Image.Image):
            return screen_image
        if device_manager is None:
            return None
        last_img = getattr(device_manager, "_last_screenshot", None)
        if isinstance(last_img, Image.Image):
            return last_img
        if capture_if_missing:
            try:
                try:
                    img = device_manager.get_screen(force_fresh=True)
                except TypeError:
                    img = device_manager.get_screen()
                if isinstance(img, Image.Image):
                    return img
            except Exception as e:
                logger.debug(f"FailureReporter screen capture failed: {e}")
        return None

    def _extract_ocr_and_state(
        self,
        img: Optional[Image.Image],
        ocr: Optional[Any],
        detector: Optional[Any],
        detected_state: Optional[str],
        detected_markers: Optional[List[str]],
    ) -> Tuple[str, List[Dict[str, Any]], str, List[str]]:
        observations_out: List[Dict[str, Any]] = []
        ocr_text = ""
        state_val = detected_state if isinstance(detected_state, str) else ""
        markers_val: List[str] = [str(m) for m in (detected_markers or [])]

        if img is not None and ocr is not None:
            try:
                obs_fn = getattr(ocr, "extract_observations", None)
                if callable(obs_fn):
                    raw_obs = obs_fn(img)
                    if isinstance(raw_obs, (list, tuple)):
                        for item in raw_obs[:120]:
                            if (
                                isinstance(item, (list, tuple))
                                and len(item) >= 5
                                and _is_valid_number(item[1])
                                and _is_valid_number(item[2])
                                and _is_valid_number(item[3])
                                and _is_valid_number(item[4])
                            ):
                                observations_out.append({
                                    "text": str(item[0])[:240],
                                    "cx": round(float(item[1]), 4),
                                    "cy": round(float(item[2]), 4),
                                    "w": round(float(item[3]), 4),
                                    "h": round(float(item[4]), 4),
                                })
            except Exception as e:
                logger.debug(f"FailureReporter OCR observations error: {e}")

            if observations_out:
                ocr_text = " ".join(o["text"] for o in observations_out if o["text"])[:4000]
            else:
                try:
                    txt_fn = getattr(ocr, "extract_text", None)
                    if callable(txt_fn):
                        raw_txt = txt_fn(img)
                        if isinstance(raw_txt, str):
                            ocr_text = raw_txt[:4000]
                except Exception as e:
                    logger.debug(f"FailureReporter OCR text error: {e}")

        if img is not None and not state_val and detector is not None:
            try:
                det_fn = getattr(detector, "detect_screen_state", None)
                if callable(det_fn):
                    res = det_fn(img)
                    if isinstance(res, tuple) and len(res) >= 2:
                        if isinstance(res[0], str):
                            state_val = res[0]
                        if not markers_val and isinstance(res[1], (list, tuple)):
                            markers_val = [str(m) for m in res[1]]
            except Exception as e:
                logger.debug(f"FailureReporter detect_screen_state error: {e}")

        return ocr_text, observations_out, state_val, markers_val

    def _draw_annotated_image(
        self,
        img: Image.Image,
        save_path: str,
        severity: str,
        category: str,
        platform: str,
        detected_state: str,
        timestamp_short: str,
        ocr_observations: List[Dict[str, Any]],
        context: Dict[str, Any],
    ) -> bool:
        try:
            annotated = img.convert("RGB").copy()
            draw = ImageDraw.Draw(annotated, "RGBA")
            w, h = annotated.size

            banner_h = max(28, int(h * 0.045))
            draw.rectangle([(0, 0), (w, banner_h)], fill=(15, 18, 28, 220))
            banner_txt = (
                f"[{severity.upper()}] {category} | {platform} | "
                f"state={detected_state or 'n/a'} | {timestamp_short}"
            )
            draw.text((8, max(4, (banner_h - 12) // 2)), banner_txt[:96], fill=(248, 113, 113, 255))

            for idx, ob in enumerate(ocr_observations[:80]):
                cx = float(ob["cx"]) * w
                cy = float(ob["cy"]) * h
                bw = max(4.0, float(ob["w"]) * w)
                bh = max(4.0, float(ob["h"]) * h)
                x0 = max(0, int(cx - bw / 2))
                y0 = max(banner_h, int(cy - bh / 2))
                x1 = min(w - 1, int(cx + bw / 2))
                y1 = min(h - 1, int(cy + bh / 2))
                color = (34, 211, 238, 230) if idx % 2 == 0 else (250, 204, 21, 230)
                draw.rectangle([(x0, y0), (x1, y1)], outline=color, width=2)
                label = str(ob.get("text", ""))[:26]
                if label:
                    ty = max(banner_h + 1, y0 - 13)
                    draw.text((x0 + 2, ty), label, fill=color)

            visual_probes = context.get("visual_probes")
            if isinstance(visual_probes, list):
                for vp in visual_probes[:30]:
                    if not isinstance(vp, dict):
                        continue
                    reg = vp.get("region")
                    if not isinstance(reg, (list, tuple)) or len(reg) < 4:
                        continue
                    if not all(_is_valid_number(v) for v in reg[:4]):
                        continue
                    vx0 = max(0, int(float(reg[0]) * w))
                    vy0 = max(banner_h, int(float(reg[1]) * h))
                    vx1 = min(w - 1, int(float(reg[2]) * w))
                    vy1 = min(h - 1, int(float(reg[3]) * h))
                    v_passed = bool(vp.get("passed"))
                    v_color = (34, 197, 94, 230) if v_passed else (239, 68, 68, 230)
                    draw.rectangle([(vx0, vy0), (vx1, vy1)], outline=v_color, width=2)
                    v_score = vp.get("score", 0.0)
                    v_label = f"{vp.get('name', 'roi')}:{float(v_score):.2f}" if _is_valid_number(v_score) else str(vp.get("name", "roi"))
                    draw.text((vx0 + 3, max(banner_h + 1, vy0 + 2)), v_label[:28], fill=v_color)

            tap_px: Optional[Tuple[float, float]] = None
            tap_norm = context.get("tap_norm")
            if (
                isinstance(tap_norm, (list, tuple))
                and len(tap_norm) >= 2
                and _is_valid_number(tap_norm[0])
                and _is_valid_number(tap_norm[1])
            ):
                tap_px = (float(tap_norm[0]) * w, float(tap_norm[1]) * h)
            else:
                tap_pt = context.get("tap_point")
                sw = context.get("screen_width")
                sh = context.get("screen_height")
                if (
                    isinstance(tap_pt, (list, tuple))
                    and len(tap_pt) >= 2
                    and _is_valid_number(tap_pt[0])
                    and _is_valid_number(tap_pt[1])
                ):
                    sx = (w / float(sw)) if _is_valid_number(sw) and float(sw) > 0 else 1.0
                    sy = (h / float(sh)) if _is_valid_number(sh) and float(sh) > 0 else 1.0
                    tap_px = (float(tap_pt[0]) * sx, float(tap_pt[1]) * sy)

            if tap_px is not None:
                tx, ty = int(tap_px[0]), int(tap_px[1])
                r = max(12, int(min(w, h) * 0.03))
                draw.ellipse([(tx - r, ty - r), (tx + r, ty + r)], outline=(239, 68, 68, 255), width=4)
                draw.line([(tx - r - 6, ty), (tx + r + 6, ty)], fill=(239, 68, 68, 255), width=2)
                draw.line([(tx, ty - r - 6), (tx, ty + r + 6)], fill=(239, 68, 68, 255), width=2)

            annotated.save(save_path, format="PNG")
            return True
        except Exception as e:
            logger.debug(f"Failed drawing annotated screenshot: {e}")
            return False

    def _prune_old_reports(self) -> None:
        if self.max_reports_retained <= 0 or not os.path.isdir(self.reports_dir):
            return
        try:
            entries = sorted(
                d for d in os.listdir(self.reports_dir)
                if d.startswith("fail_") and os.path.isdir(os.path.join(self.reports_dir, d))
            )
            excess = len(entries) - self.max_reports_retained
            for folder in entries[:max(0, excess)]:
                target = os.path.join(self.reports_dir, folder)
                shutil.rmtree(target, ignore_errors=True)
        except Exception as e:
            logger.debug(f"FailureReporter prune error: {e}")

    def capture_failure(
        self,
        category: str,
        summary: str,
        severity: str = "error",
        component: str = "",
        step: str = "",
        screen_image: Optional[Any] = None,
        device_manager: Optional[Any] = None,
        capture_if_missing: bool = False,
        ocr: Optional[Any] = None,
        detector: Optional[Any] = None,
        detected_state: Optional[str] = None,
        detected_markers: Optional[List[str]] = None,
        exception: Optional[BaseException] = None,
        traceback_str: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
        device_id: str = "default",
        account_id: str = "default",
        account_handle: str = "",
        platform: str = "tiktok",
        session_id: str = "",
        stats_snapshot: Optional[Dict[str, Any]] = None,
        dedupe_key: Optional[str] = None,
        force: bool = False,
    ) -> Optional[Dict[str, Any]]:
        if not self.enabled:
            return None

        clean_severity = severity if severity in ("critical", "error", "warning") else "error"
        clean_category = str(category or "unknown_failure").strip()
        clean_step = str(step or "").strip()
        clean_device = str(device_id or "default")
        dkey = dedupe_key or f"{clean_device}|{clean_category}|{clean_step}"

        now_mono = time.monotonic()
        with self._lock:
            if not force and self.dedupe_window_sec > 0:
                last_ts = self._recent_keys.get(dkey)
                if last_ts is not None and (now_mono - last_ts) < self.dedupe_window_sec:
                    return None
            self._recent_keys[dkey] = now_mono
            if len(self._recent_keys) > 256:
                cutoff = now_mono - max(self.dedupe_window_sec, 60.0)
                self._recent_keys = {k: v for k, v in self._recent_keys.items() if v >= cutoff}
            breadcrumbs = list(self._breadcrumbs)

        now_dt = datetime.now()
        timestamp_iso = now_dt.isoformat()
        timestamp_short = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        failure_id = f"fail_{now_dt.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

        img = self._resolve_image(screen_image, device_manager, capture_if_missing=capture_if_missing)
        ocr_text, ocr_observations, state_val, markers_val = self._extract_ocr_and_state(
            img=img,
            ocr=ocr,
            detector=detector,
            detected_state=detected_state,
            detected_markers=detected_markers,
        )

        safe_context = _safe_json_value(context or {})
        if not isinstance(safe_context, dict):
            safe_context = {"value": safe_context}
        if stats_snapshot is not None:
            safe_context["stats_snapshot"] = _safe_json_value(stats_snapshot)

        if img is not None and detector is not None and "visual_probes" not in safe_context:
            fast_fn = getattr(detector, "detect_screen_state_fast", None)
            if callable(fast_fn):
                try:
                    vres = fast_fn(img)
                    if vres is not None and hasattr(vres, "to_dict"):
                        vdict = _safe_json_value(vres.to_dict())
                        if isinstance(vdict, dict):
                            safe_context["visual_verification"] = {
                                "state": vdict.get("state"),
                                "confidence": vdict.get("confidence"),
                                "margin": vdict.get("margin"),
                                "latency_ms": vdict.get("latency_ms"),
                                "escalate_to_ocr": vdict.get("escalate_to_ocr"),
                            }
                            if isinstance(vdict.get("probes"), list):
                                safe_context["visual_probes"] = vdict["probes"]
                except Exception as ve:
                    logger.debug(f"FailureReporter visual probe capture error: {ve}")

        exc_type = type(exception).__name__ if exception is not None else ""
        exc_msg = str(exception) if exception is not None else ""
        tb_val = traceback_str or ""
        if exception is not None and not tb_val:
            tb_val = "".join(tb_module.format_exception(type(exception), exception, exception.__traceback__))

        hints = _generate_hints(
            category=clean_category,
            detected_state=state_val,
            platform=str(platform or "tiktok"),
            step=clean_step,
            ocr_observations=ocr_observations,
            context=safe_context,
            exception_type=exc_type,
        )

        report_dir = os.path.join(self.reports_dir, failure_id)
        os.makedirs(report_dir, exist_ok=True)

        screenshot_path = ""
        annotated_path = ""
        if img is not None:
            raw_file = os.path.join(report_dir, "screenshot.png")
            try:
                img.save(raw_file, format="PNG")
                screenshot_path = raw_file
            except Exception as e:
                logger.debug(f"Failed saving failure screenshot: {e}")

            if self.save_annotated_screenshot:
                ann_file = os.path.join(report_dir, "annotated.png")
                if self._draw_annotated_image(
                    img=img,
                    save_path=ann_file,
                    severity=clean_severity,
                    category=clean_category,
                    platform=str(platform or "tiktok"),
                    detected_state=state_val,
                    timestamp_short=timestamp_short,
                    ocr_observations=ocr_observations,
                    context=safe_context,
                ):
                    annotated_path = ann_file

        record: Dict[str, Any] = {
            "failure_id": failure_id,
            "timestamp": timestamp_iso,
            "session_id": str(session_id or ""),
            "device_id": clean_device,
            "account_id": str(account_id or "default"),
            "account_handle": str(account_handle or ""),
            "platform": str(platform or "tiktok"),
            "severity": clean_severity,
            "category": clean_category,
            "component": str(component or ""),
            "step": clean_step,
            "summary": str(summary or ""),
            "detected_state": state_val,
            "detected_markers": markers_val,
            "ocr_text": ocr_text,
            "ocr_observations": ocr_observations,
            "exception_type": exc_type,
            "exception_message": exc_msg,
            "traceback": tb_val,
            "breadcrumbs": breadcrumbs,
            "context": safe_context,
            "suggested_hints": hints,
            "screenshot_path": screenshot_path,
            "annotated_screenshot_path": annotated_path,
            "report_json_path": os.path.join(report_dir, "report.json"),
            "report_md_path": os.path.join(report_dir, "report.md"),
            "resolved": False,
            "resolution_note": "",
            "has_screenshot": bool(screenshot_path and os.path.exists(screenshot_path)),
            "has_annotated_screenshot": bool(annotated_path and os.path.exists(annotated_path)),
        }

        try:
            with open(record["report_json_path"], "w", encoding="utf-8") as f:
                json.dump(record, f, indent=2, default=str, ensure_ascii=False)
        except Exception as e:
            logger.debug(f"Failed writing failure report.json: {e}")

        try:
            md_content = render_markdown_report(record)
            with open(record["report_md_path"], "w", encoding="utf-8") as f:
                f.write(md_content)
        except Exception as e:
            logger.debug(f"Failed writing failure report.md: {e}")

        self._prune_old_reports()

        if self.db is not None and hasattr(self.db, "create_failure_report"):
            try:
                self.db.create_failure_report(record)
            except Exception as e:
                logger.debug(f"Failed persisting failure report to SQLite: {e}")

        if self.on_failure is not None:
            try:
                self.on_failure(record)
            except Exception as e:
                logger.debug(f"FailureReporter on_failure hook error: {e}")

        return record
