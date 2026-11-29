from dataclasses import dataclass, field
import json
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np
from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)

CANONICAL_WIDTH = 280


@dataclass
class ProbeResult:
    name: str
    kind: str
    region: Tuple[float, float, float, float]
    passed: bool
    score: float
    weight: float
    details: Dict[str, Any] = field(default_factory=dict)
    best_coord: Optional[Tuple[float, float]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "region": [round(float(v), 4) for v in self.region],
            "passed": bool(self.passed),
            "score": round(float(self.score), 4),
            "weight": round(float(self.weight), 3),
            "details": self.details,
            "best_coord": [round(float(self.best_coord[0]), 4), round(float(self.best_coord[1]), 4)]
            if self.best_coord is not None
            else None,
        }


@dataclass
class VisualMatchResult:
    state: str
    confidence: float
    margin: float
    latency_ms: float
    probes: List[ProbeResult] = field(default_factory=list)
    detected_coords: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    all_scores: Dict[str, float] = field(default_factory=dict)
    escalate_to_ocr: bool = False
    escalate_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "state": self.state,
            "confidence": round(float(self.confidence), 4),
            "margin": round(float(self.margin), 4),
            "latency_ms": round(float(self.latency_ms), 2),
            "escalate_to_ocr": bool(self.escalate_to_ocr),
            "escalate_reason": self.escalate_reason,
            "all_scores": {k: round(float(v), 4) for k, v in self.all_scores.items()},
            "detected_coords": {
                k: [round(float(v[0]), 4), round(float(v[1]), 4)]
                for k, v in self.detected_coords.items()
            },
            "probes": [p.to_dict() for p in self.probes],
        }


@dataclass
class ActionVerificationResult:
    action: str
    passed: bool
    score: float
    latency_ms: float
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "passed": bool(self.passed),
            "score": round(float(self.score), 4),
            "latency_ms": round(float(self.latency_ms), 2),
            "details": self.details,
        }


class FrameView:
    """Normalized downscaled RGB/gray/edge representation shared by all ROI probes."""

    def __init__(self, image: Image.Image, canonical_width: int = CANONICAL_WIDTH):
        self.orig_width, self.orig_height = image.size
        aspect = self.orig_height / float(max(1, self.orig_width))
        self.width = max(64, int(canonical_width))
        self.height = max(64, int(round(self.width * aspect)))

        resized = image
        if resized.size != (self.width, self.height):
            resized = resized.resize((self.width, self.height), Image.Resampling.BILINEAR, reducing_gap=1.0)
        if resized.mode != "RGB":
            resized = resized.convert("RGB")

        self.rgb = np.asarray(resized, dtype=np.float32)
        self.gray = self.rgb.mean(axis=2)

        dx = np.zeros_like(self.gray)
        dy = np.zeros_like(self.gray)
        dx[:, :-1] = np.abs(self.gray[:, 1:] - self.gray[:, :-1])
        dy[:-1, :] = np.abs(self.gray[1:, :] - self.gray[:-1, :])
        self.edges = dx + dy

    def bounds(self, region: Tuple[float, float, float, float]) -> Tuple[int, int, int, int]:
        rx0, ry0, rx1, ry1 = region
        x0 = max(0, min(self.width - 1, int(round(rx0 * self.width))))
        y0 = max(0, min(self.height - 1, int(round(ry0 * self.height))))
        x1 = max(x0 + 1, min(self.width, int(round(rx1 * self.width))))
        y1 = max(y0 + 1, min(self.height, int(round(ry1 * self.height))))
        return x0, y0, x1, y1

    def crop(self, arr: np.ndarray, region: Tuple[float, float, float, float]) -> np.ndarray:
        x0, y0, x1, y1 = self.bounds(region)
        return arr[y0:y1, x0:x1]


class ColorRatioProbe:
    """Checks pixel ratio matching an RGB band + optional channel difference predicate."""

    def __init__(
        self,
        name: str,
        region: Tuple[float, float, float, float],
        rgb_min: Tuple[int, int, int],
        rgb_max: Tuple[int, int, int],
        min_ratio: float = 0.05,
        max_ratio: float = 1.0,
        weight: float = 1.0,
        extra_filter: Optional[Callable[[np.ndarray], np.ndarray]] = None,
    ):
        self.name = name
        self.region = region
        self.rgb_min = rgb_min
        self.rgb_max = rgb_max
        self.min_ratio = float(min_ratio)
        self.max_ratio = float(max_ratio)
        self.weight = float(weight)
        self.extra_filter = extra_filter

    def evaluate(self, frame: FrameView) -> ProbeResult:
        patch = frame.crop(frame.rgb, self.region)
        if patch.size == 0:
            return ProbeResult(self.name, "color_ratio", self.region, False, 0.0, self.weight, {"empty": True})

        mask = (
            (patch[:, :, 0] >= self.rgb_min[0]) & (patch[:, :, 0] <= self.rgb_max[0])
            & (patch[:, :, 1] >= self.rgb_min[1]) & (patch[:, :, 1] <= self.rgb_max[1])
            & (patch[:, :, 2] >= self.rgb_min[2]) & (patch[:, :, 2] <= self.rgb_max[2])
        )
        if self.extra_filter is not None:
            mask = mask & self.extra_filter(patch)

        ratio = float(np.mean(mask))
        passed = self.min_ratio <= ratio <= self.max_ratio
        if ratio < self.min_ratio:
            score = max(0.0, min(1.0, ratio / max(1e-5, self.min_ratio)))
        elif ratio > self.max_ratio:
            score = max(0.0, 1.0 - (ratio - self.max_ratio) / max(1e-5, 1.0 - self.max_ratio))
        else:
            score = 1.0

        best_coord: Optional[Tuple[float, float]] = None
        if passed and np.any(mask):
            ys, xs = np.where(mask)
            x0, y0, x1, y1 = frame.bounds(self.region)
            cx = (x0 + float(np.mean(xs))) / float(frame.width)
            cy = (y0 + float(np.mean(ys))) / float(frame.height)
            best_coord = (cx, cy)

        return ProbeResult(
            name=self.name,
            kind="color_ratio",
            region=self.region,
            passed=passed,
            score=score,
            weight=self.weight,
            details={"ratio": round(ratio, 4)},
            best_coord=best_coord,
        )


class TemplateProbe:
    """Fast vectorized ZNCC template matcher inside a bounded normalized search ROI."""

    _template_cache: Dict[Tuple[str, Tuple[int, int], bool], np.ndarray] = {}
    _cache_lock = threading.Lock()

    def __init__(
        self,
        name: str,
        template_path: str,
        search_region: Tuple[float, float, float, float],
        expected_norm_size: Tuple[float, float] = (0.056, 0.028),
        min_score: float = 0.45,
        weight: float = 1.0,
        use_edges: bool = True,
    ):
        self.name = name
        self.template_path = template_path
        self.region = search_region
        self.expected_norm_size = expected_norm_size
        self.min_score = float(min_score)
        self.weight = float(weight)
        self.use_edges = bool(use_edges)
        if self.template_path and os.path.isfile(self.template_path):
            self._load_template(
                max(4, int(round(self.expected_norm_size[0] * CANONICAL_WIDTH))),
                max(4, int(round(self.expected_norm_size[1] * int(round(CANONICAL_WIDTH * (852.0 / 393.0)))))),
            )

    def _load_template(self, target_w: int, target_h: int) -> Optional[np.ndarray]:
        if not self.template_path or not os.path.isfile(self.template_path):
            return None
        key = (os.path.abspath(self.template_path), (target_w, target_h), self.use_edges)
        with self._cache_lock:
            cached = self._template_cache.get(key)
            if cached is not None:
                return cached

        try:
            with Image.open(self.template_path) as im:
                gray_im = im.convert("L").resize((target_w, target_h), Image.Resampling.BILINEAR)
                arr = np.asarray(gray_im, dtype=np.float32)
        except Exception as e:
            logger.debug(f"Failed loading visual template {self.template_path}: {e}")
            return None

        if self.use_edges:
            dx = np.zeros_like(arr)
            dy = np.zeros_like(arr)
            dx[:, :-1] = np.abs(arr[:, 1:] - arr[:, :-1])
            dy[:-1, :] = np.abs(arr[1:, :] - arr[:-1, :])
            arr = dx + dy

        arr_zm = arr - float(arr.mean())
        norm = float(np.sqrt(np.sum(arr_zm * arr_zm)))
        if norm < 1e-4:
            return None
        tmpl = arr_zm / norm

        with self._cache_lock:
            self._template_cache[key] = tmpl
        return tmpl

    def evaluate(self, frame: FrameView) -> ProbeResult:
        tw = max(8, int(round(self.expected_norm_size[0] * frame.width)))
        th = max(8, int(round(self.expected_norm_size[1] * frame.height)))
        tmpl = self._load_template(tw, th)
        if tmpl is None:
            return ProbeResult(
                name=self.name,
                kind="template",
                region=self.region,
                passed=False,
                score=0.0,
                weight=0.0,
                details={"missing_template": self.template_path},
            )

        x0, y0, x1, y1 = frame.bounds(self.region)
        src = frame.edges if self.use_edges else frame.gray
        patch = src[y0:y1, x0:x1]
        ph, pw = patch.shape
        if ph < th or pw < tw:
            return ProbeResult(
                name=self.name,
                kind="template",
                region=self.region,
                passed=False,
                score=0.0,
                weight=self.weight,
                details={"roi_too_small": [pw, ph], "tmpl": [tw, th]},
            )

        windows = np.lib.stride_tricks.sliding_window_view(patch, (th, tw))
        win_means = windows.mean(axis=(2, 3), keepdims=True)
        win_zm = windows - win_means
        win_norms = np.sqrt(np.sum(win_zm * win_zm, axis=(2, 3)))
        dots = np.sum(win_zm * tmpl[None, None, :, :], axis=(2, 3))

        valid = win_norms > 1e-3
        corr_map = np.zeros_like(dots)
        corr_map[valid] = dots[valid] / win_norms[valid]

        best_idx = int(np.argmax(corr_map))
        by, bx = np.unravel_index(best_idx, corr_map.shape)
        best_corr = float(corr_map[by, bx])
        norm_score = max(0.0, min(1.0, best_corr / max(1e-5, self.min_score)))
        passed = best_corr >= self.min_score

        center_x = (x0 + bx + tw / 2.0) / float(frame.width)
        center_y = (y0 + by + th / 2.0) / float(frame.height)
        return ProbeResult(
            name=self.name,
            kind="template",
            region=self.region,
            passed=passed,
            score=min(1.0, norm_score) if passed else max(0.0, best_corr),
            weight=self.weight,
            details={"zncc": round(best_corr, 4), "min_score": self.min_score},
            best_coord=(center_x, center_y),
        )


class LayoutProbe:
    """Fast structural layout verifier using small normalized ROI bands."""

    def __init__(
        self,
        name: str,
        kind: str,
        region: Tuple[float, float, float, float],
        params: Optional[Dict[str, Any]] = None,
        weight: float = 1.0,
    ):
        self.name = name
        self.kind = kind
        self.region = region
        self.params = dict(params or {})
        self.weight = float(weight)

    def evaluate(self, frame: FrameView) -> ProbeResult:
        fn = getattr(self, f"_eval_{self.kind}", None)
        if not callable(fn):
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight, {"unknown_kind": self.kind})
        return fn(frame)

    def _eval_bottom_nav_5(self, frame: FrameView) -> ProbeResult:
        bar_gray = frame.crop(frame.gray, self.region)
        bar_edge = frame.crop(frame.edges, self.region)
        if bar_gray.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        dark_ratio = float(np.mean(bar_gray < 42.0))
        light_ratio = float(np.mean(bar_gray > 215.0))
        is_dark_bar = dark_ratio >= 0.70
        is_light_bar = light_ratio >= 0.70 and not bool(self.params.get("require_dark", False))
        if not (is_dark_bar or is_light_bar):
            return ProbeResult(
                self.name,
                self.kind,
                self.region,
                False,
                0.0,
                self.weight,
                {"dark_ratio": round(dark_ratio, 3), "light_ratio": round(light_ratio, 3)},
            )

        bw = bar_gray.shape[1]
        slot_centers = [0.10, 0.30, 0.50, 0.70, 0.90]
        slot_edges: List[float] = []
        slot_inks: List[float] = []
        for cx in slot_centers:
            sx0 = max(0, int(round((cx - 0.05) * bw)))
            sx1 = min(bw, int(round((cx + 0.05) * bw)))
            sub_g = bar_gray[:, sx0:sx1]
            sub_e = bar_edge[:, sx0:sx1]
            slot_edges.append(float(sub_e.mean()))
            ink = float(np.mean(sub_g > 165.0)) if is_dark_bar else float(np.mean(sub_g < 95.0))
            slot_inks.append(ink)

        present_count = sum(1 for e, ink in zip(slot_edges, slot_inks) if e >= 3.5 and ink >= 0.030)
        if present_count < 5:
            return ProbeResult(
                self.name,
                self.kind,
                self.region,
                False,
                present_count / 6.0,
                self.weight,
                {
                    "present_slots": present_count,
                    "slot_edges": [round(v, 2) for v in slot_edges],
                    "slot_inks": [round(v, 4) for v in slot_inks],
                },
            )

        # Determine active tab among tabs 0..3 (Home=0, Reels=1, DM=2, Search=3); slot 4 is avatar
        first4 = slot_inks[:4]
        max_idx = int(np.argmax(first4))
        others = sorted(v for i, v in enumerate(first4) if i != max_idx)
        median_other = others[1] if len(others) >= 2 else (others[0] if others else 0.01)
        dominance = first4[max_idx] / max(0.01, median_other)
        active_tab: Optional[int] = max_idx if (first4[max_idx] >= 0.095 and dominance >= 1.32) else None

        expected_tab = self.params.get("expected_active_tab")
        if expected_tab is not None:
            exp = int(expected_tab)
            if active_tab == exp:
                passed = True
                score = 1.0
            elif active_tab is None:
                # 5-icon bar confirmed, active tab inconclusive
                passed = False
                score = 0.45
            else:
                passed = False
                score = 0.15
        else:
            passed = True
            score = 1.0

        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {
                "theme": "dark" if is_dark_bar else "light",
                "active_tab": active_tab,
                "dominance": round(dominance, 2),
                "slot_inks": [round(v, 4) for v in slot_inks],
            },
        )

    def _eval_comment_pill_bar(self, frame: FrameView) -> ProbeResult:
        pill = frame.crop(frame.gray, (0.05, self.region[1], 0.80, self.region[3]))
        right_bk = frame.crop(frame.gray, (0.86, self.region[1], 0.96, self.region[3]))
        mid_edge = frame.crop(frame.edges, (0.45, self.region[1], 0.76, self.region[3]))
        if pill.size == 0 or right_bk.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        dark_pill_ratio = float(np.mean((pill >= 16.0) & (pill <= 58.0)))
        light_pill_ratio = float(np.mean((pill >= 220.0) & (pill <= 247.0)))
        is_dark = dark_pill_ratio >= 0.52
        is_light = light_pill_ratio >= 0.52

        bk_ink = float(np.mean(right_bk > 165.0)) if is_dark else float(np.mean(right_bk < 95.0))
        mid_e = float(mid_edge.mean()) if mid_edge.size > 0 else 99.0

        passed = (is_dark or is_light) and bk_ink >= 0.025 and mid_e < 4.5
        pill_score = max(dark_pill_ratio, light_pill_ratio)
        score = min(1.0, pill_score) if passed else max(0.0, pill_score * 0.4)
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {
                "dark_pill": round(dark_pill_ratio, 3),
                "light_pill": round(light_pill_ratio, 3),
                "bk_ink": round(bk_ink, 4),
                "mid_edge": round(mid_e, 2),
            },
        )

    def _eval_right_sidebar_stack(self, frame: FrameView) -> ProbeResult:
        col_g = frame.crop(frame.gray, self.region)
        col_e = frame.crop(frame.edges, self.region)
        if col_g.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        row_bright = (col_g > 205.0).mean(axis=1)
        clusters, span_norm = self._count_vertical_clusters(row_bright > 0.08, frame.height)
        mean_bright = float(row_bright.mean())

        # Bright-background fallback using strong stroke edges
        if clusters < 3:
            row_edge = (col_e > 35.0).mean(axis=1)
            e_clusters, e_span = self._count_vertical_clusters(row_edge > 0.14, frame.height)
            if e_clusters > clusters:
                clusters = e_clusters
                span_norm = e_span
                mean_bright = max(mean_bright, float(row_edge.mean()))

        passed = clusters >= 3 and span_norm >= 0.14 and mean_bright >= 0.025
        score = min(1.0, clusters / 4.0) if passed else min(0.6, clusters / 5.0)
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {
                "clusters": clusters,
                "span_norm": round(span_norm, 3),
                "mean_activity": round(mean_bright, 4),
            },
        )

    @staticmethod
    def _count_vertical_clusters(active_rows: np.ndarray, full_h: int) -> Tuple[int, float]:
        min_gap = max(2, int(round(full_h * 0.012)))
        clusters = 0
        in_cluster = False
        gap = 0
        first_y: Optional[int] = None
        last_y = 0
        for y, val in enumerate(active_rows):
            if bool(val):
                if first_y is None:
                    first_y = y
                last_y = y
                if not in_cluster:
                    clusters += 1
                    in_cluster = True
                gap = 0
            else:
                gap += 1
                if gap > min_gap:
                    in_cluster = False
        span = ((last_y - first_y) / float(max(1, full_h))) if first_y is not None else 0.0
        return clusters, span

    def _eval_grid_3col(self, frame: FrameView) -> ProbeResult:
        y0 = max(0, int(round(self.region[1] * frame.height)))
        y1 = min(frame.height, int(round(self.region[3] * frame.height)))
        if y1 - y0 < 20:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        seam_hits = 0
        seam_details: List[Dict[str, Any]] = []
        for target_x in (1.0 / 3.0, 2.0 / 3.0):
            cx = int(round(target_x * frame.width))
            win = max(4, int(round(frame.width * 0.025)))
            best_score = 0.0
            for col_x in range(max(4, cx - win), min(frame.width - 4, cx + win + 1)):
                strip = frame.gray[y0:y1, col_x]
                left_adj = frame.gray[y0:y1, max(0, col_x - 6):max(1, col_x - 2)]
                right_adj = frame.gray[y0:y1, min(frame.width - 1, col_x + 3):min(frame.width, col_x + 7)]
                if left_adj.size == 0 or right_adj.size == 0:
                    continue
                is_dark_seam = float(np.mean(strip < 28.0))
                is_light_seam = float(np.mean(strip > 235.0))
                seam_uniform = max(is_dark_seam, is_light_seam)
                adj_var = min(float(left_adj.std()), float(right_adj.std()))
                adj_mean_diff = abs(float(left_adj.mean()) - float(strip.mean())) + abs(
                    float(right_adj.mean()) - float(strip.mean())
                )
                if seam_uniform >= 0.72 and adj_var >= 14.0 and adj_mean_diff >= 20.0:
                    best_score = max(best_score, seam_uniform)
            seam_details.append({"x": round(target_x, 3), "score": round(best_score, 3)})
            if best_score > 0.0:
                seam_hits += 1

        passed = seam_hits == 2
        score = seam_hits / 2.0
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {"seam_hits": seam_hits, "seams": seam_details},
        )

    def _eval_horiz_action_bar(self, frame: FrameView) -> ProbeResult:
        y_start = max(0.50, self.region[1])
        y_end = min(0.91, self.region[3])
        band_h = 0.050
        best_score = 0.0
        best_y = y_start

        cur_y = y_start
        while cur_y + band_h <= y_end + 1e-4:
            band_g = frame.crop(frame.gray, (0.0, cur_y, 1.0, cur_y + band_h))
            band_e = frame.crop(frame.edges, (0.0, cur_y, 1.0, cur_y + band_h))
            if band_g.size > 0:
                dark_bg = float(np.mean(band_g < 40.0))
                light_bg = float(np.mean(band_g > 218.0))
                is_dark = dark_bg >= 0.72
                is_light = light_bg >= 0.72
                if is_dark or is_light:
                    bw = band_g.shape[1]
                    left_g = band_g[:, int(bw * 0.02):int(bw * 0.45)]
                    left_e = band_e[:, int(bw * 0.02):int(bw * 0.45)]
                    right_g = band_g[:, int(bw * 0.88):int(bw * 0.97)]
                    left_ink = float(np.mean(left_g > 165.0)) if is_dark else float(np.mean(left_g < 95.0))
                    right_ink = float(np.mean(right_g > 165.0)) if is_dark else float(np.mean(right_g < 95.0))
                    if left_ink >= 0.032 and float(left_e.mean()) >= 3.5 and right_ink >= 0.025:
                        cand = max(dark_bg, light_bg)
                        if cand > best_score:
                            best_score = cand
                            best_y = cur_y
            cur_y += 0.015

        passed = best_score >= 0.72
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            best_score if passed else 0.0,
            self.weight,
            {"best_y": round(best_y, 3), "bg_ratio": round(best_score, 3)},
        )

    def _eval_top_search_pill(self, frame: FrameView) -> ProbeResult:
        x0 = max(0.06, self.region[0])
        x1 = min(0.92, self.region[2])
        pill = frame.crop(frame.gray, (x0, self.region[1], x1, self.region[3]))
        mag = frame.crop(frame.gray, (max(0.04, x0 - 0.03), self.region[1], min(1.0, x0 + 0.09), self.region[3]))
        if pill.size == 0 or mag.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        dark_pill = float(np.mean((pill >= 20.0) & (pill <= 68.0)))
        light_pill = float(np.mean((pill >= 220.0) & (pill <= 248.0)))
        is_dark = dark_pill >= 0.50
        is_light = light_pill >= 0.50
        if bool(self.params.get("require_mag", True)):
            mag_ink = float(np.mean(mag > 140.0)) if is_dark else float(np.mean(mag < 110.0))
            passed = (is_dark or is_light) and mag_ink >= 0.03
        else:
            mag_ink = 0.0
            passed = is_dark or is_light
        score = max(dark_pill, light_pill) if passed else 0.0
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {"dark_pill": round(dark_pill, 3), "light_pill": round(light_pill, 3), "mag_ink": round(mag_ink, 3)},
        )

    def _eval_upper_dimmed_sheet(self, frame: FrameView) -> ProbeResult:
        upper_reg = tuple(self.params.get("upper_region", (0.05, 0.06, 0.95, 0.26)))
        lower_reg = tuple(self.params.get("lower_region", (0.05, 0.54, 0.95, 0.88)))
        left_reg = tuple(self.params.get("left_margin_region", (0.01, 0.06, 0.20, 0.29)))
        right_reg = tuple(self.params.get("right_margin_region", (0.80, 0.06, 0.99, 0.29)))
        sheet_reg = tuple(self.params.get("sheet_body_region", (0.04, 0.38, 0.96, 0.88)))

        upper = frame.crop(frame.gray, upper_reg)
        lower = frame.crop(frame.gray, lower_reg)
        if upper.size == 0 or lower.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        u_mean = float(upper.mean())
        u_std = float(upper.std())
        l_mean = float(lower.mean())
        l_dark = float(np.mean((lower >= 16.0) & (lower <= 62.0)))
        l_light = float(np.mean(lower > 210.0))
        l_chrome = max(l_dark, l_light)

        dimmed_passed = u_mean < 65.0 and u_std < 38.0 and l_chrome >= 0.62 and (l_light >= 0.62 or abs(l_mean - u_mean) >= 10.0)

        # Also detect shrunken letterboxed video above a Comments sheet (TikTok & Instagram iOS):
        # pure-black left & right pillarbox margins flanking the centered preview video + distinct lower sheet.
        letterbox_passed = False
        lb_score = 0.0
        if not dimmed_passed:
            left_m = frame.crop(frame.gray, left_reg)
            if left_m.size > 0:
                lm_mean = float(left_m.mean())
                if lm_mean < 24.0 and float(left_m.std()) < 18.0:
                    right_m = frame.crop(frame.gray, right_reg)
                    if right_m.size > 0:
                        rm_mean = float(right_m.mean())
                        if rm_mean < 24.0 and float(right_m.std()) < 18.0:
                            sheet_body = frame.crop(frame.gray, sheet_reg)
                            if sheet_body.size > 0:
                                margin_mean = 0.5 * (lm_mean + rm_mean)
                                sb_mean = float(sheet_body.mean())
                                sb_dark = float(np.mean((sheet_body >= 16.0) & (sheet_body <= 62.0)))
                                sb_light = float(np.mean(sheet_body > 205.0))
                                sb_chrome = max(sb_dark, sb_light)
                                if sb_chrome >= 0.56 and (sb_light >= 0.56 or (sb_mean - margin_mean) >= 12.0):
                                    letterbox_passed = True
                                    lb_score = min(1.0, max(0.75, sb_chrome))

        passed = dimmed_passed or letterbox_passed
        score = max(l_chrome if dimmed_passed else 0.0, lb_score)
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {
                "upper_mean": round(u_mean, 1),
                "upper_std": round(u_std, 1),
                "lower_chrome": round(l_chrome, 3),
                "letterbox": letterbox_passed,
            },
        )

    def _eval_keyboard_grid(self, frame: FrameView) -> ProbeResult:
        kb = frame.crop(frame.gray, (0.04, max(0.62, self.region[1]), 0.96, min(0.95, self.region[3])))
        if kb.size == 0 or kb.shape[0] < 20:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)
        row_stds = kb.std(axis=1)
        # iOS keyboard has uniform horizontal gutters between key rows (row_std < 12)
        is_gutter = row_stds < 12.0
        gutter_runs = 0
        in_run = False
        for g in is_gutter:
            if bool(g):
                if not in_run:
                    gutter_runs += 1
                    in_run = True
            else:
                in_run = False
        mid_std = float(kb.std())
        pure_white_ratio = float(np.mean(kb >= 245.0))
        # Dark iOS keyboard has uniform dark-gray key backdrop (20..70) + medium-gray keys (72..145)
        # and very few saturated/bright pixels; reject dark videos with bright captions or colorful scenes.
        kb_rgb = frame.crop(frame.rgb, (0.04, max(0.62, self.region[1]), 0.96, min(0.95, self.region[3])))
        chroma = (
            float(np.mean(np.max(kb_rgb, axis=2) - np.min(kb_rgb, axis=2)))
            if kb_rgb.size > 0
            else 0.0
        )
        # Every iOS keyboard has a flat uniform backdrop strip between the globe (left) and mic (right)
        # at y=0.915..0.960, x=0.22..0.78 (std < 18); full-screen videos & nav bars have std > 35.
        gap = frame.crop(frame.gray, (0.22, 0.915, 0.78, 0.960))
        gap_mean = float(gap.mean()) if gap.size > 0 else 0.0
        gap_std = float(gap.std()) if gap.size > 0 else 99.0
        dark_gap_ok = gap_std < 18.0 and (18.0 <= gap_mean <= 75.0)
        light_gap_ok = gap_std < 18.0 and (175.0 <= gap_mean <= 238.0)

        dark_kb = (
            float(np.mean(kb < 95.0)) >= 0.45
            and float(np.mean((kb >= 60.0) & (kb <= 135.0))) >= 0.20
            and pure_white_ratio < 0.12
            and chroma < 14.0
            and dark_gap_ok
        )
        # Light iOS keyboard has gray backdrop/gutters (170..235) + white keys (>240), unlike solid-white webpages
        light_gutter_gray = float(np.mean((kb >= 170.0) & (kb <= 235.0)))
        light_kb = (
            float(np.mean(kb > 165.0)) >= 0.55
            and light_gutter_gray >= 0.14
            and pure_white_ratio < 0.72
            and chroma < 24.0
            and light_gap_ok
        )
        passed = (
            4 <= gutter_runs <= 7
            and mid_std >= 16.0
            and (dark_kb or light_kb)
        )
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            min(1.0, gutter_runs / 4.0) if passed else 0.0,
            self.weight,
            {
                "gutter_runs": gutter_runs,
                "std": round(mid_std, 1),
                "pure_white": round(pure_white_ratio, 3),
                "light_gray": round(light_gutter_gray, 3),
            },
        )

    def _eval_modal_dialog_suspect(self, frame: FrameView) -> ProbeResult:
        center = frame.crop(frame.gray, (0.18, 0.34, 0.82, 0.66))
        left_m = frame.crop(frame.gray, (0.01, 0.30, 0.07, 0.70))
        right_m = frame.crop(frame.gray, (0.93, 0.30, 0.99, 0.70))
        if center.size == 0 or left_m.size == 0 or right_m.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        margin_mean = 0.5 * (float(left_m.mean()) + float(right_m.mean()))
        margin_std = max(float(left_m.std()), float(right_m.std()))
        c_mean = float(center.mean())
        c_uniform = max(float(np.mean(center > 220.0)), float(np.mean((center >= 22.0) & (center <= 60.0))))

        is_modal = margin_mean < 65.0 and margin_std < 30.0 and c_uniform >= 0.65 and abs(c_mean - margin_mean) >= 25.0
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            is_modal,
            1.0 if is_modal else 0.0,
            self.weight,
            {
                "margin_mean": round(margin_mean, 1),
                "margin_std": round(margin_std, 1),
                "center_uniform": round(c_uniform, 3),
            },
        )

    def _eval_white_webview(self, frame: FrameView) -> ProbeResult:
        body_rgb = frame.crop(frame.rgb, (0.0, 0.10, 1.0, 0.90))
        body_gray = frame.crop(frame.gray, (0.0, 0.10, 1.0, 0.90))
        header_gray = frame.crop(frame.gray, (0.0, 0.04, 1.0, 0.115))
        bottom_gray = frame.crop(frame.gray, (0.0, 0.905, 1.0, 0.968))
        if body_rgb.size == 0 or header_gray.size == 0 or bottom_gray.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        white_ratio = float(
            np.mean((body_rgb[:, :, 0] >= 220) & (body_rgb[:, :, 1] >= 220) & (body_rgb[:, :, 2] >= 220))
        )
        header_white = float(np.mean(header_gray >= 210.0))
        bottom_dark = float(np.mean(bottom_gray < 50.0))
        body_std = float(body_gray.std())

        passed = (
            (white_ratio >= 0.48 or (white_ratio >= 0.40 and header_white >= 0.85))
            and header_white >= 0.60
            and bottom_dark < 0.45
            and body_std >= 5.0
        )
        score = min(1.0, white_ratio / 0.65) if passed else 0.0
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {
                "white_ratio": round(white_ratio, 3),
                "header_white": round(header_white, 3),
                "bottom_dark": round(bottom_dark, 3),
                "body_std": round(body_std, 1),
            },
        )

    def _eval_grid_2col(self, frame: FrameView) -> ProbeResult:
        """Detects a 2-column vertical center gutter seam (e.g. TikTok 2-col Search Results grid)."""
        y0 = max(0, int(round(self.region[1] * frame.height)))
        y1 = min(frame.height, int(round(self.region[3] * frame.height)))
        if y1 - y0 < 20:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)

        cx = int(round(0.50 * frame.width))
        win = max(4, int(round(frame.width * 0.025)))
        best_score = 0.0
        best_x = 0.50
        for col_x in range(max(8, cx - win), min(frame.width - 8, cx + win + 1)):
            strip = frame.gray[y0:y1, col_x]
            left_adj = frame.gray[y0:y1, max(0, col_x - 7):max(1, col_x - 3)]
            right_adj = frame.gray[y0:y1, min(frame.width - 1, col_x + 3):min(frame.width, col_x + 7)]
            if left_adj.size == 0 or right_adj.size == 0:
                continue
            is_light_seam = float(np.mean(strip > 225.0))
            is_dark_seam = float(np.mean(strip < 30.0))
            seam_uniform = max(is_light_seam, is_dark_seam)
            adj_var = min(float(left_adj.std()), float(right_adj.std()))
            adj_mean_diff = abs(float(left_adj.mean()) - float(strip.mean())) + abs(
                float(right_adj.mean()) - float(strip.mean())
            )
            if seam_uniform >= 0.68 and adj_var >= 12.0 and adj_mean_diff >= 18.0:
                if seam_uniform > best_score:
                    best_score = seam_uniform
                    best_x = col_x / float(frame.width)

        passed = best_score > 0.0
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            best_score if passed else 0.0,
            self.weight,
            {"seam_score": round(best_score, 3), "seam_x": round(best_x, 3)},
        )

    def _eval_white_top_bar(self, frame: FrameView) -> ProbeResult:
        """Detects a bright white top search/tabs header bar (e.g. TikTok Search Results)."""
        top_gray = frame.crop(frame.gray, self.region)
        if top_gray.size == 0:
            return ProbeResult(self.name, self.kind, self.region, False, 0.0, self.weight)
        light_ratio = float(np.mean(top_gray >= 210.0))
        mean_luma = float(top_gray.mean())
        passed = light_ratio >= 0.62 and mean_luma >= 195.0
        score = min(1.0, light_ratio / 0.78) if passed else 0.0
        return ProbeResult(
            self.name,
            self.kind,
            self.region,
            passed,
            score,
            self.weight,
            {"light_ratio": round(light_ratio, 3), "mean_luma": round(mean_luma, 1)},
        )


@dataclass
class PageSignature:
    state: str
    probes: Sequence[Any]
    veto_probes: Sequence[Any] = ()
    min_score: float = 0.60
    escalate_to_ocr: bool = False


class VisualVerifier:
    """Evaluates declarative small-box visual signatures on a shared FrameView."""

    def __init__(self, signatures: Sequence[PageSignature], modal_probe: Optional[LayoutProbe] = None):
        self.signatures = list(signatures)
        self.modal_probe = modal_probe or LayoutProbe(
            name="modal_dialog_suspect",
            kind="modal_dialog_suspect",
            region=(0.14, 0.30, 0.86, 0.70),
            weight=1.0,
        )

    def evaluate_probe(self, frame: FrameView, probe: Any, cache: Dict[int, ProbeResult]) -> ProbeResult:
        pid = id(probe)
        if pid not in cache:
            cache[pid] = probe.evaluate(frame)
        return cache[pid]

    def classify(self, image: Optional[Image.Image]) -> VisualMatchResult:
        t0 = time.perf_counter()
        if image is None:
            return VisualMatchResult("unknown", 0.0, 0.0, 0.0, escalate_to_ocr=True, escalate_reason="no_image")

        frame = FrameView(image)
        probe_cache: Dict[int, ProbeResult] = {}

        # Blank/transition check
        if float(frame.gray.mean()) < 14.0 or float(frame.gray.std()) < 5.0:
            ms = (time.perf_counter() - t0) * 1000.0
            return VisualMatchResult("transition", 0.95, 0.95, ms)

        modal_res = self.modal_probe.evaluate(frame)
        all_scores: Dict[str, float] = {}
        sig_results: Dict[str, List[ProbeResult]] = {}

        for sig in self.signatures:
            total_w = 0.0
            weighted_sum = 0.0
            p_results: List[ProbeResult] = []
            for probe in sig.probes:
                res = self.evaluate_probe(frame, probe, probe_cache)
                p_results.append(res)
                if res.weight > 0.0:
                    total_w += res.weight
                    weighted_sum += res.score * res.weight
            raw_score = (weighted_sum / total_w) if total_w > 0.0 else 0.0

            veto_penalty = 0.0
            for vprobe in sig.veto_probes:
                vres = self.evaluate_probe(frame, vprobe, probe_cache)
                p_results.append(
                    ProbeResult(
                        name=f"veto:{vres.name}",
                        kind=vres.kind,
                        region=vres.region,
                        passed=not vres.passed,
                        score=0.0 if vres.passed else 1.0,
                        weight=vres.weight,
                        details=vres.details,
                    )
                )
                if vres.passed:
                    veto_penalty += 0.45

            final_score = max(0.0, min(1.0, raw_score - veto_penalty))
            if sig.state not in all_scores or final_score > all_scores[sig.state]:
                all_scores[sig.state] = final_score
                sig_results[sig.state] = p_results

        ranked = sorted(all_scores.items(), key=lambda kv: kv[1], reverse=True)
        best_state, best_score = ranked[0] if ranked else ("unknown", 0.0)
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        margin = max(0.0, best_score - second_score)

        best_sig = next((s for s in self.signatures if s.state == best_state), None)
        min_req = best_sig.min_score if best_sig else 0.60
        if best_score < min_req:
            chosen_state = "unknown"
            escalate = True
            reason = f"low_confidence({best_state}:{best_score:.2f}<{min_req:.2f})"
        else:
            chosen_state = best_state
            sig_escalate = bool(getattr(best_sig, "escalate_to_ocr", False))
            escalate = bool(modal_res.passed or sig_escalate)
            reason = "modal_dialog_suspect" if modal_res.passed else ("signature_escalate" if sig_escalate else "")

        chosen_probes = list(sig_results.get(best_state, []))
        detected_coords: Dict[str, Tuple[float, float]] = {}
        for pr in chosen_probes:
            if pr.passed and pr.best_coord is not None and not pr.name.startswith("veto:"):
                detected_coords[pr.name] = pr.best_coord

        latency_ms = (time.perf_counter() - t0) * 1000.0
        return VisualMatchResult(
            state=chosen_state,
            confidence=best_score,
            margin=margin,
            latency_ms=latency_ms,
            probes=chosen_probes,
            detected_coords=detected_coords,
            all_scores=all_scores,
            escalate_to_ocr=escalate,
            escalate_reason=reason,
        )


class ActionVerifier:
    """Fast ROI-only before/after action verification without full-screen OCR."""

    @staticmethod
    def verify_like(before_img: Optional[Image.Image], after_img: Optional[Image.Image]) -> ActionVerificationResult:
        t0 = time.perf_counter()
        if after_img is None:
            return ActionVerificationResult("like", False, 0.0, 0.0, {"reason": "missing_after_image"})

        roi = (0.87, 0.41, 0.97, 0.54)
        after_f = FrameView(after_img)
        heart_probe = ColorRatioProbe(
            name="red_heart",
            region=roi,
            rgb_min=(185, 0, 0),
            rgb_max=(255, 95, 110),
            min_ratio=0.018,
            extra_filter=lambda rgb: (rgb[:, :, 0] - rgb[:, :, 1]) >= 85.0,
        )
        after_res = heart_probe.evaluate(after_f)
        after_ratio = after_res.details.get("ratio", 0.0)
        before_ratio = 0.0
        if before_img is not None:
            before_f = FrameView(before_img)
            before_ratio = heart_probe.evaluate(before_f).details.get("ratio", 0.0)

        delta = after_ratio - before_ratio
        passed = after_ratio >= 0.018 or delta >= 0.012
        ms = (time.perf_counter() - t0) * 1000.0
        return ActionVerificationResult(
            "like",
            passed,
            min(1.0, after_ratio / 0.025),
            ms,
            {"before_red": round(before_ratio, 4), "after_red": round(after_ratio, 4), "delta": round(delta, 4)},
        )

    @staticmethod
    def verify_swipe_next(
        before_img: Optional[Image.Image],
        after_img: Optional[Image.Image],
        verifier: Optional[VisualVerifier] = None,
        min_diff: float = 0.12,
    ) -> ActionVerificationResult:
        t0 = time.perf_counter()
        if before_img is None or after_img is None:
            return ActionVerificationResult("swipe_next", False, 0.0, 0.0, {"reason": "missing_image"})

        b_f = FrameView(before_img, canonical_width=180)
        a_f = FrameView(after_img, canonical_width=180)
        c1 = b_f.crop(b_f.gray, (0.08, 0.16, 0.82, 0.84))
        c2 = a_f.crop(a_f.gray, (0.08, 0.16, 0.82, 0.84))
        if c1.shape != c2.shape:
            diff_score = 1.0
        else:
            diff_score = float(np.mean(np.abs(c1 - c2)) / 255.0)

        after_state = "unknown"
        after_conf = 0.0
        still_on_video = True
        if verifier is not None:
            res = verifier.classify(after_img)
            after_state = res.state
            after_conf = res.confidence
            still_on_video = after_state in ("search_video", "feed")

        passed = diff_score >= min_diff and still_on_video
        ms = (time.perf_counter() - t0) * 1000.0
        return ActionVerificationResult(
            "swipe_next",
            passed,
            min(1.0, diff_score / max(1e-4, min_diff)) if still_on_video else 0.0,
            ms,
            {"diff": round(diff_score, 4), "after_state": after_state, "after_conf": round(after_conf, 3)},
        )

    @staticmethod
    def verify_tab_switch(
        after_img: Optional[Image.Image],
        target_tab_idx: int,
        verifier: Optional[VisualVerifier] = None,
    ) -> ActionVerificationResult:
        t0 = time.perf_counter()
        if after_img is None:
            return ActionVerificationResult("tab_switch", False, 0.0, 0.0, {"reason": "missing_image"})

        frame = FrameView(after_img)
        probe = LayoutProbe(
            name=f"tab_{target_tab_idx}",
            kind="bottom_nav_5",
            region=(0.0, 0.905, 1.0, 0.968),
            params={"expected_active_tab": target_tab_idx},
        )
        p_res = probe.evaluate(frame)
        state = "unknown"
        if verifier is not None:
            v_res = verifier.classify(after_img)
            state = v_res.state
        expected_states = {0: "feed_wrong_tab", 1: "feed", 3: "search"}
        state_ok = state == expected_states.get(target_tab_idx, state)
        passed = p_res.passed or (target_tab_idx == 3 and state == "search")
        ms = (time.perf_counter() - t0) * 1000.0
        return ActionVerificationResult(
            "tab_switch",
            passed,
            1.0 if passed else p_res.score,
            ms,
            {"target_tab_idx": target_tab_idx, "detected_state": state, "state_ok": state_ok, **p_res.details},
        )

    @staticmethod
    def verify_fullscreen_video(
        after_img: Optional[Image.Image],
        verifier: VisualVerifier,
        min_confidence: float = 0.65,
    ) -> ActionVerificationResult:
        t0 = time.perf_counter()
        if after_img is None:
            return ActionVerificationResult("fullscreen_video", False, 0.0, 0.0, {"reason": "missing_image"})
        v_res = verifier.classify(after_img)
        passed = v_res.state in ("search_video", "feed") and v_res.confidence >= min_confidence
        ms = (time.perf_counter() - t0) * 1000.0
        return ActionVerificationResult(
            "fullscreen_video",
            passed,
            v_res.confidence,
            ms,
            {"state": v_res.state, "confidence": round(v_res.confidence, 4)},
        )

    @staticmethod
    def verify_follow(before_img: Optional[Image.Image], after_img: Optional[Image.Image]) -> ActionVerificationResult:
        t0 = time.perf_counter()
        if after_img is None:
            return ActionVerificationResult("follow", False, 0.0, 0.0, {"reason": "missing_after_image"})

        blue_probe = ColorRatioProbe(
            name="ig_blue_follow",
            region=(0.04, 0.28, 0.58, 0.43),
            rgb_min=(0, 70, 190),
            rgb_max=(115, 190, 255),
            min_ratio=0.06,
        )
        after_ratio = blue_probe.evaluate(FrameView(after_img)).details.get("ratio", 0.0)
        before_ratio = (
            blue_probe.evaluate(FrameView(before_img)).details.get("ratio", 0.0)
            if before_img is not None
            else 0.12
        )
        passed = after_ratio < 0.04 and (before_ratio >= 0.06 or before_img is None)
        ms = (time.perf_counter() - t0) * 1000.0
        return ActionVerificationResult(
            "follow",
            passed,
            1.0 if passed else 0.0,
            ms,
            {"before_blue": round(before_ratio, 4), "after_blue": round(after_ratio, 4)},
        )

    @staticmethod
    def verify_save(before_img: Optional[Image.Image], after_img: Optional[Image.Image]) -> ActionVerificationResult:
        t0 = time.perf_counter()
        if after_img is None:
            return ActionVerificationResult("save", False, 0.0, 0.0, {"reason": "missing_after_image"})
        roi = (0.86, 0.91, 0.97, 0.97)
        after_g = FrameView(after_img).crop(FrameView(after_img).gray, roi)
        after_ink = float(np.mean(after_g > 180.0)) if after_g.size > 0 else 0.0
        before_ink = 0.0
        if before_img is not None:
            b_f = FrameView(before_img)
            before_g = b_f.crop(b_f.gray, roi)
            before_ink = float(np.mean(before_g > 180.0)) if before_g.size > 0 else 0.0
        delta = after_ink - before_ink
        passed = delta >= 0.025 or after_ink >= 0.16
        ms = (time.perf_counter() - t0) * 1000.0
        return ActionVerificationResult(
            "save",
            passed,
            min(1.0, max(0.0, delta / 0.05)) if delta > 0 else (1.0 if after_ink >= 0.16 else 0.0),
            ms,
            {"before_ink": round(before_ink, 4), "after_ink": round(after_ink, 4), "delta": round(delta, 4)},
        )


def draw_visual_probes_overlay(
    image: Image.Image,
    probes: Sequence[Dict[str, Any]],
    banner: str = "",
) -> Image.Image:
    """Draws green (passed) and red (failed) ROI probe boxes onto a copy of image."""
    annotated = image.convert("RGB").copy()
    draw = ImageDraw.Draw(annotated, "RGBA")
    w, h = annotated.size
    if banner:
        bh = max(24, int(h * 0.036))
        draw.rectangle([(0, 0), (w, bh)], fill=(15, 23, 42, 220))
        draw.text((8, max(4, (bh - 12) // 2)), banner[:110], fill=(226, 232, 240, 255))

    for p in probes:
        region = p.get("region")
        if not isinstance(region, (list, tuple)) or len(region) < 4:
            continue
        x0 = max(0, int(float(region[0]) * w))
        y0 = max(0, int(float(region[1]) * h))
        x1 = min(w - 1, int(float(region[2]) * w))
        y1 = min(h - 1, int(float(region[3]) * h))
        passed = bool(p.get("passed"))
        color = (34, 197, 94, 235) if passed else (239, 68, 68, 235)
        draw.rectangle([(x0, y0), (x1, y1)], outline=color, width=3)
        label = f"{p.get('name', 'probe')}:{float(p.get('score', 0.0)):.2f}"
        draw.text((x0 + 3, max(2, y0 - 13)), label[:36], fill=color)
    return annotated


class VisualShadowTracker:
    """Thread-safe agreement/latency tracker and mismatch snapshot logger."""

    SHEET_STATES = {"comments", "more_sheet", "share", "likes_list"}
    KEYBOARD_STATES = {"comment_input", "keyboard"}

    def __init__(
        self,
        mode: str = "shadow",
        confidence_threshold: float = 0.75,
        log_mismatches_dir: str = "",
        max_mismatch_snapshots: int = 50,
    ):
        self.mode = mode
        self.confidence_threshold = float(confidence_threshold)
        self.log_mismatches_dir = log_mismatches_dir or ""
        self.max_mismatch_snapshots = max(0, int(max_mismatch_snapshots))
        self._lock = threading.Lock()
        self.total_checks = 0
        self.agreed = 0
        self.disagreed = 0
        self.fast_path_eligible = 0
        self.fast_path_agreed = 0
        self.fast_path_disagreed = 0
        self.hybrid_fast_hits = 0
        self.hybrid_ocr_fallbacks = 0
        self.total_visual_ms = 0.0
        self.total_ocr_ms = 0.0
        self.ocr_timed_checks = 0
        self.confusion: Dict[str, int] = {}
        self.action_checks: Dict[str, Dict[str, Any]] = {}
        self.recent_mismatches: List[Dict[str, Any]] = []

    @classmethod
    def states_equivalent(cls, visual_state: str, ocr_state: str) -> bool:
        if visual_state == ocr_state:
            return True
        if visual_state == "sheet" and ocr_state in cls.SHEET_STATES:
            return True
        if visual_state == "keyboard" and ocr_state in cls.KEYBOARD_STATES:
            return True
        return False

    def record_page_check(
        self,
        visual_res: VisualMatchResult,
        ocr_state: Optional[str],
        ocr_ms: Optional[float] = None,
        used_fast_path: bool = False,
        screen_image: Optional[Image.Image] = None,
    ) -> None:
        mismatch_payload: Optional[Dict[str, Any]] = None
        with self._lock:
            self.total_checks += 1
            self.total_visual_ms += float(visual_res.latency_ms)
            if used_fast_path:
                self.hybrid_fast_hits += 1
            elif self.mode == "hybrid":
                self.hybrid_ocr_fallbacks += 1

            if ocr_ms is not None:
                self.total_ocr_ms += float(ocr_ms)
                self.ocr_timed_checks += 1

            if ocr_state is not None:
                eq = self.states_equivalent(visual_res.state, ocr_state)
                eligible = (
                    not visual_res.escalate_to_ocr
                    and visual_res.confidence >= self.confidence_threshold
                    and visual_res.state != "unknown"
                )
                if eligible:
                    self.fast_path_eligible += 1
                    if eq:
                        self.fast_path_agreed += 1
                    else:
                        self.fast_path_disagreed += 1

                if eq:
                    self.agreed += 1
                else:
                    self.disagreed += 1
                    key = f"ocr:{ocr_state} -> visual:{visual_res.state}"
                    self.confusion[key] = self.confusion.get(key, 0) + 1
                    mismatch_payload = {
                        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "ocr_state": ocr_state,
                        "visual_state": visual_res.state,
                        "confidence": round(visual_res.confidence, 4),
                        "margin": round(visual_res.margin, 4),
                        "escalate_to_ocr": visual_res.escalate_to_ocr,
                        "escalate_reason": visual_res.escalate_reason,
                        "all_scores": {k: round(v, 4) for k, v in visual_res.all_scores.items()},
                    }
                    self.recent_mismatches.append(mismatch_payload)
                    if len(self.recent_mismatches) > 30:
                        self.recent_mismatches = self.recent_mismatches[-30:]

        if mismatch_payload is not None and self.log_mismatches_dir and self.max_mismatch_snapshots > 0:
            self._save_mismatch_snapshot(mismatch_payload, visual_res, screen_image)

    def _save_mismatch_snapshot(
        self,
        payload: Dict[str, Any],
        visual_res: VisualMatchResult,
        screen_image: Optional[Image.Image],
    ) -> None:
        try:
            os.makedirs(self.log_mismatches_dir, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int((time.time() % 1) * 1000):03d}"
            stem = f"{stamp}_ocr-{payload['ocr_state']}_vis-{payload['visual_state']}"
            json_path = os.path.join(self.log_mismatches_dir, f"{stem}.json")
            full_payload = dict(payload)
            full_payload["probes"] = [p.to_dict() for p in visual_res.probes]
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(full_payload, f, indent=2)

            if screen_image is not None:
                banner = (
                    f"SHADOW MISMATCH | ocr={payload['ocr_state']} | "
                    f"vis={payload['visual_state']} ({payload['confidence']:.2f})"
                )
                ann = draw_visual_probes_overlay(
                    screen_image,
                    [p.to_dict() for p in visual_res.probes],
                    banner=banner,
                )
                ann.save(os.path.join(self.log_mismatches_dir, f"{stem}.png"), format="PNG")

            # Prune oldest snapshots
            files = sorted(
                fn for fn in os.listdir(self.log_mismatches_dir) if fn.endswith(".json")
            )
            excess = len(files) - self.max_mismatch_snapshots
            for old_json in files[:max(0, excess)]:
                base = old_json[:-5]
                for ext in (".json", ".png"):
                    p = os.path.join(self.log_mismatches_dir, base + ext)
                    if os.path.isfile(p):
                        os.remove(p)
        except Exception as e:
            logger.debug(f"VisualShadowTracker snapshot write error: {e}")

    def record_action_check(self, result: ActionVerificationResult) -> None:
        with self._lock:
            bucket = self.action_checks.setdefault(
                result.action,
                {"total": 0, "passed": 0, "failed": 0, "total_ms": 0.0, "last": None},
            )
            bucket["total"] += 1
            if result.passed:
                bucket["passed"] += 1
            else:
                bucket["failed"] += 1
            bucket["total_ms"] += float(result.latency_ms)
            bucket["last"] = result.to_dict()

    def get_summary(self) -> Dict[str, Any]:
        with self._lock:
            compared = self.agreed + self.disagreed
            avg_vis = (self.total_visual_ms / self.total_checks) if self.total_checks else 0.0
            avg_ocr = (self.total_ocr_ms / self.ocr_timed_checks) if self.ocr_timed_checks else 0.0
            speedup = (avg_ocr / avg_vis) if (avg_vis > 0 and avg_ocr > 0) else 0.0
            actions_out: Dict[str, Any] = {}
            for name, b in self.action_checks.items():
                actions_out[name] = {
                    "total": b["total"],
                    "passed": b["passed"],
                    "failed": b["failed"],
                    "pass_rate_percent": round(100.0 * b["passed"] / b["total"], 1) if b["total"] else 0.0,
                    "avg_ms": round(b["total_ms"] / b["total"], 2) if b["total"] else 0.0,
                    "last": b["last"],
                }
            return {
                "enabled": self.mode != "ocr_only",
                "mode": self.mode,
                "confidence_threshold": self.confidence_threshold,
                "total_checks": self.total_checks,
                "agreed": self.agreed,
                "disagreed": self.disagreed,
                "agreement_rate_percent": round(100.0 * self.agreed / compared, 1) if compared else 0.0,
                "fast_path_eligible": self.fast_path_eligible,
                "fast_path_agreed": self.fast_path_agreed,
                "fast_path_disagreed": self.fast_path_disagreed,
                "fast_path_accuracy_percent": (
                    round(100.0 * self.fast_path_agreed / self.fast_path_eligible, 1)
                    if self.fast_path_eligible
                    else 0.0
                ),
                "hybrid_fast_hits": self.hybrid_fast_hits,
                "hybrid_ocr_fallbacks": self.hybrid_ocr_fallbacks,
                "avg_visual_ms": round(avg_vis, 2),
                "avg_ocr_ms": round(avg_ocr, 2),
                "speedup_factor": round(speedup, 1),
                "confusion": dict(self.confusion),
                "action_checks": actions_out,
                "recent_mismatches": list(self.recent_mismatches),
            }
