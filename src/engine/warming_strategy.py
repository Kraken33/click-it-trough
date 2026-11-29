import copy
from dataclasses import asdict, dataclass, field
import random
from typing import Any, Dict, List, Optional


DEFAULT_STAGES: Dict[str, Dict[str, Any]] = {
    "stage_1_seed": {
        "label": "Cold Seed",
        "min_sessions": 0,
        "search_time_ratio": 0.80,
        "search_blocks_min": 2,
        "search_blocks_max": 4,
        "videos_per_term_min": 8,
        "videos_per_term_max": 14,
        "search_dwell_min_sec": 10.0,
        "search_dwell_max_sec": 22.0,
        "follow": {
            "enabled": True,
            "follows_per_session_min": 2,
            "follows_per_session_max": 4,
            "follow_probability_min": 0.55,
            "follow_probability_max": 0.75,
        },
        "probabilities": {},
        "dwell_time": {},
    },
    "stage_2_blend": {
        "label": "Algorithm Blend",
        "min_sessions": 6,
        "search_time_ratio": 0.35,
        "search_blocks_min": 1,
        "search_blocks_max": 2,
        "videos_per_term_min": 5,
        "videos_per_term_max": 9,
        "search_dwell_min_sec": 8.0,
        "search_dwell_max_sec": 18.0,
        "follow": {
            "enabled": True,
            "follows_per_session_min": 0,
            "follows_per_session_max": 1,
            "follow_probability_min": 0.15,
            "follow_probability_max": 0.30,
        },
        "probabilities": {},
        "dwell_time": {},
    },
    "stage_3_maintain": {
        "label": "Organic Maintain",
        "min_sessions": 16,
        "search_time_ratio": 0.15,
        "search_blocks_min": 0,
        "search_blocks_max": 1,
        "videos_per_term_min": 3,
        "videos_per_term_max": 6,
        "search_dwell_min_sec": 7.0,
        "search_dwell_max_sec": 15.0,
        "follow": {
            "enabled": True,
            "follows_per_session_min": 0,
            "follows_per_session_max": 1,
            "follow_probability_min": 0.05,
            "follow_probability_max": 0.15,
        },
        "probabilities": {},
        "dwell_time": {},
    },
}

STAGE_ORDER: List[str] = ["stage_1_seed", "stage_2_blend", "stage_3_maintain"]

ALLOWED_STAGE_PROBABILITY_KEYS = (
    "like_base_min",
    "like_base_max",
    "like_base",
    "like_niche_min",
    "like_niche_max",
    "like_niche",
    "favorite_base_min",
    "favorite_base_max",
    "favorite_base",
    "favorite_niche_min",
    "favorite_niche_max",
    "favorite_niche",
    "comment_drawer_base_min",
    "comment_drawer_base_max",
    "comment_drawer_view_base",
    "comment_drawer_niche_min",
    "comment_drawer_niche_max",
    "comment_drawer_view_niche",
)

ALLOWED_STAGE_DWELL_KEYS = (
    "min_seconds",
    "max_seconds",
    "mean_seconds",
    "niche_match_multiplier_min",
    "niche_match_multiplier_max",
    "niche_match_multiplier",
)


def _clamp_float(val: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        num = default
    return round(min(high, max(low, num)), 4)


def _clamp_int(val: Any, low: int, high: int, default: int) -> int:
    try:
        num = int(round(float(val)))
    except (TypeError, ValueError):
        num = default
    return min(high, max(low, num))


def _sanitize_follow_override(raw: Any, fallback: Dict[str, Any]) -> Dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    enabled = bool(src.get("enabled", fallback.get("enabled", True)))
    f_min = _clamp_int(
        src.get("follows_per_session_min", fallback.get("follows_per_session_min", 1)),
        0,
        20,
        int(fallback.get("follows_per_session_min", 1)),
    )
    f_max = _clamp_int(
        src.get("follows_per_session_max", fallback.get("follows_per_session_max", 2)),
        0,
        20,
        int(fallback.get("follows_per_session_max", 2)),
    )
    p_min = _clamp_float(
        src.get("follow_probability_min", fallback.get("follow_probability_min", 0.5)),
        0.0,
        1.0,
        float(fallback.get("follow_probability_min", 0.5)),
    )
    p_max = _clamp_float(
        src.get("follow_probability_max", fallback.get("follow_probability_max", 0.7)),
        0.0,
        1.0,
        float(fallback.get("follow_probability_max", 0.7)),
    )
    return {
        "enabled": enabled,
        "follows_per_session_min": min(f_min, f_max),
        "follows_per_session_max": max(f_min, f_max),
        "follow_probability_min": min(p_min, p_max),
        "follow_probability_max": max(p_min, p_max),
    }


def _sanitize_probabilities_override(raw: Any) -> Dict[str, float]:
    if not isinstance(raw, dict) or not raw:
        return {}
    out: Dict[str, float] = {}
    for key in ALLOWED_STAGE_PROBABILITY_KEYS:
        if key in raw and raw[key] is not None:
            out[key] = _clamp_float(raw[key], 0.0, 1.0, 0.0)

    # Ensure min <= max for known pairs when both are present
    pairs = (
        ("like_base_min", "like_base_max", "like_base"),
        ("like_niche_min", "like_niche_max", "like_niche"),
        ("favorite_base_min", "favorite_base_max", "favorite_base"),
        ("favorite_niche_min", "favorite_niche_max", "favorite_niche"),
        ("comment_drawer_base_min", "comment_drawer_base_max", "comment_drawer_view_base"),
        ("comment_drawer_niche_min", "comment_drawer_niche_max", "comment_drawer_view_niche"),
    )
    for k_min, k_max, k_mid in pairs:
        if k_min in out and k_max in out:
            lo, hi = min(out[k_min], out[k_max]), max(out[k_min], out[k_max])
            out[k_min], out[k_max] = lo, hi
            if k_mid not in out:
                out[k_mid] = round((lo + hi) / 2.0, 4)
    return out


def _sanitize_dwell_override(raw: Any) -> Dict[str, float]:
    if not isinstance(raw, dict) or not raw:
        return {}
    out: Dict[str, float] = {}
    if "min_seconds" in raw and raw["min_seconds"] is not None:
        out["min_seconds"] = _clamp_float(raw["min_seconds"], 0.5, 120.0, 3.0)
    if "max_seconds" in raw and raw["max_seconds"] is not None:
        out["max_seconds"] = _clamp_float(raw["max_seconds"], 0.5, 120.0, 10.0)
    if "min_seconds" in out and "max_seconds" in out:
        lo, hi = min(out["min_seconds"], out["max_seconds"]), max(out["min_seconds"], out["max_seconds"])
        out["min_seconds"], out["max_seconds"] = lo, hi
    if "mean_seconds" in raw and raw["mean_seconds"] is not None:
        out["mean_seconds"] = _clamp_float(raw["mean_seconds"], 0.5, 120.0, 10.0)

    if "niche_match_multiplier_min" in raw and raw["niche_match_multiplier_min"] is not None:
        out["niche_match_multiplier_min"] = _clamp_float(raw["niche_match_multiplier_min"], 1.0, 5.0, 1.8)
    if "niche_match_multiplier_max" in raw and raw["niche_match_multiplier_max"] is not None:
        out["niche_match_multiplier_max"] = _clamp_float(raw["niche_match_multiplier_max"], 1.0, 5.0, 2.8)
    if "niche_match_multiplier_min" in out and "niche_match_multiplier_max" in out:
        lo = min(out["niche_match_multiplier_min"], out["niche_match_multiplier_max"])
        hi = max(out["niche_match_multiplier_min"], out["niche_match_multiplier_max"])
        out["niche_match_multiplier_min"], out["niche_match_multiplier_max"] = lo, hi
        if "niche_match_multiplier" not in raw or raw["niche_match_multiplier"] is None:
            out["niche_match_multiplier"] = round((lo + hi) / 2.0, 2)
    if "niche_match_multiplier" in raw and raw["niche_match_multiplier"] is not None:
        out["niche_match_multiplier"] = _clamp_float(raw["niche_match_multiplier"], 1.0, 5.0, 2.2)
    return out


def sanitize_stage_config(stage_id: str, raw: Any, fallback: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Validate and normalize a single stage configuration dictionary."""
    base = copy.deepcopy(fallback if isinstance(fallback, dict) else DEFAULT_STAGES.get(stage_id, DEFAULT_STAGES["stage_1_seed"]))
    src = raw if isinstance(raw, dict) else {}

    label = str(src.get("label") or base.get("label") or stage_id).strip() or stage_id
    min_sessions = _clamp_int(src.get("min_sessions", base.get("min_sessions", 0)), 0, 1000, int(base.get("min_sessions", 0)))
    ratio = _clamp_float(src.get("search_time_ratio", base.get("search_time_ratio", 0.5)), 0.0, 0.95, float(base.get("search_time_ratio", 0.5)))

    b_min = _clamp_int(src.get("search_blocks_min", base.get("search_blocks_min", 1)), 0, 12, int(base.get("search_blocks_min", 1)))
    b_max = _clamp_int(src.get("search_blocks_max", base.get("search_blocks_max", 2)), 0, 12, int(base.get("search_blocks_max", 2)))

    v_min = _clamp_int(src.get("videos_per_term_min", base.get("videos_per_term_min", 4)), 1, 50, int(base.get("videos_per_term_min", 4)))
    v_max = _clamp_int(src.get("videos_per_term_max", base.get("videos_per_term_max", 8)), 1, 50, int(base.get("videos_per_term_max", 8)))

    d_min = _clamp_float(src.get("search_dwell_min_sec", base.get("search_dwell_min_sec", 7.0)), 1.0, 90.0, float(base.get("search_dwell_min_sec", 7.0)))
    d_max = _clamp_float(src.get("search_dwell_max_sec", base.get("search_dwell_max_sec", 15.0)), 1.0, 90.0, float(base.get("search_dwell_max_sec", 15.0)))

    follow_fallback = base.get("follow") if isinstance(base.get("follow"), dict) else DEFAULT_STAGES[stage_id]["follow"]
    if "follow" in src and isinstance(src["follow"], dict):
        merged_follow_raw = {**follow_fallback, **src["follow"]}
        follow_clean = _sanitize_follow_override(merged_follow_raw, follow_fallback)
    else:
        follow_clean = _sanitize_follow_override(follow_fallback, follow_fallback)

    if "probabilities" in src:
        probs_clean = _sanitize_probabilities_override(src.get("probabilities"))
    else:
        probs_clean = _sanitize_probabilities_override(base.get("probabilities"))

    if "dwell_time" in src:
        dwell_clean = _sanitize_dwell_override(src.get("dwell_time"))
    else:
        dwell_clean = _sanitize_dwell_override(base.get("dwell_time"))

    return {
        "label": label,
        "min_sessions": min_sessions,
        "search_time_ratio": ratio,
        "search_blocks_min": min(b_min, b_max),
        "search_blocks_max": max(b_min, b_max),
        "videos_per_term_min": min(v_min, v_max),
        "videos_per_term_max": max(v_min, v_max),
        "search_dwell_min_sec": min(d_min, d_max),
        "search_dwell_max_sec": max(d_min, d_max),
        "follow": follow_clean,
        "probabilities": probs_clean,
        "dwell_time": dwell_clean,
    }


def normalize_stages_payload(raw_stages: Any, base_stages: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """Normalize a full warming.stages payload across all known stage IDs."""
    src = raw_stages if isinstance(raw_stages, dict) else {}
    normalized: Dict[str, Dict[str, Any]] = {}
    for stage_id in STAGE_ORDER:
        fallback = (
            base_stages.get(stage_id)
            if isinstance(base_stages, dict) and isinstance(base_stages.get(stage_id), dict)
            else DEFAULT_STAGES[stage_id]
        )
        normalized[stage_id] = sanitize_stage_config(stage_id, src.get(stage_id), fallback=fallback)
    return normalized


@dataclass
class WarmingStagePlan:
    """Resolved Search-First warming stage parameters for a single account/session."""

    stage_id: str
    label: str
    completed_sessions: int
    search_time_ratio: float
    search_blocks_min: int
    search_blocks_max: int
    videos_per_term_min: int
    videos_per_term_max: int
    search_dwell_min_sec: float
    search_dwell_max_sec: float
    min_sessions: int = 0
    follow: Dict[str, Any] = field(default_factory=dict)
    probabilities_overrides: Dict[str, Any] = field(default_factory=dict)
    dwell_time_overrides: Dict[str, Any] = field(default_factory=dict)
    all_stages: List[Dict[str, Any]] = field(default_factory=list)
    stage_override: str = "auto"
    is_override: bool = False
    next_stage_id: Optional[str] = None
    next_stage_sessions_required: Optional[int] = None
    sessions_until_next_stage: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Serialize stage details with rounded Search/FYP split percentages for API/UI."""
        data = asdict(self)
        search_pct = round(self.search_time_ratio * 100)
        data["search_ratio_percent"] = search_pct
        data["fyp_ratio_percent"] = max(0, 100 - search_pct)
        return data


class WarmingStrategyResolver:
    """Resolves account warming stages and computes Search vs FYP session budgets."""

    @staticmethod
    def default_stages() -> Dict[str, Dict[str, Any]]:
        return copy.deepcopy(DEFAULT_STAGES)

    @staticmethod
    def _merged_stages(config: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        warming_cfg = config.get("warming") or {}
        custom_stages = warming_cfg.get("stages") or {}
        return normalize_stages_payload(custom_stages, base_stages=DEFAULT_STAGES)

    @classmethod
    def get_effective_runtime_sections(
        cls,
        config: Dict[str, Any],
        stage: Optional[WarmingStagePlan],
    ) -> Dict[str, Dict[str, Any]]:
        """
        Return effective runtime dicts for `follow`, `probabilities`, and `dwell_time`
        by layering the active stage's overrides on top of the account's base config.
        Daily safety limits always remain at the account level.
        """
        base_follow = dict(config.get("follow") or {})
        base_probs = dict(config.get("probabilities") or {})
        base_dwell = dict(config.get("dwell_time") or {})

        if stage is None:
            return {
                "follow": base_follow,
                "probabilities": base_probs,
                "dwell_time": base_dwell,
            }

        eff_follow = dict(base_follow)
        if isinstance(stage.follow, dict):
            eff_follow.update(stage.follow)

        eff_probs = dict(base_probs)
        if isinstance(stage.probabilities_overrides, dict) and stage.probabilities_overrides:
            eff_probs.update(stage.probabilities_overrides)

        eff_dwell = dict(base_dwell)
        if isinstance(stage.dwell_time_overrides, dict) and stage.dwell_time_overrides:
            eff_dwell.update(stage.dwell_time_overrides)

        return {
            "follow": eff_follow,
            "probabilities": eff_probs,
            "dwell_time": eff_dwell,
        }

    @classmethod
    def resolve(cls, config: Dict[str, Any], completed_sessions: int) -> WarmingStagePlan:
        """Determine active warming stage from completed sessions unless manually overridden."""
        completed = max(0, int(completed_sessions or 0))
        warming_cfg = config.get("warming") or {}
        override = str(warming_cfg.get("stage_override") or "auto").strip()
        stages = cls._merged_stages(config)

        # Sort by min_sessions ascending so progression follows configured thresholds
        ordered_ids = sorted(STAGE_ORDER, key=lambda sid: int(stages[sid].get("min_sessions", 0)))

        is_override = override in stages
        if is_override:
            selected_id = override
        else:
            selected_id = ordered_ids[0]
            for sid in ordered_ids:
                if completed >= int(stages[sid].get("min_sessions", 0)):
                    selected_id = sid

        selected_cfg = stages[selected_id]
        label = str(selected_cfg.get("label") or selected_id)
        if not label.lower().startswith("stage"):
            stage_num = STAGE_ORDER.index(selected_id) + 1 if selected_id in STAGE_ORDER else 1
            label = f"Stage {stage_num}: {label}"

        idx = ordered_ids.index(selected_id)
        if idx + 1 < len(ordered_ids):
            next_id = ordered_ids[idx + 1]
            next_req = int(stages[next_id].get("min_sessions", 0))
            until_next = max(0, next_req - completed)
        else:
            next_id = None
            next_req = None
            until_next = 0

        ratio = min(0.95, max(0.0, float(selected_cfg.get("search_time_ratio", 0.8))))
        b_min = int(selected_cfg.get("search_blocks_min", 2))
        b_max = int(selected_cfg.get("search_blocks_max", 4))
        v_min = int(selected_cfg.get("videos_per_term_min", 8))
        v_max = int(selected_cfg.get("videos_per_term_max", 14))
        d_min = float(selected_cfg.get("search_dwell_min_sec", 10.0))
        d_max = float(selected_cfg.get("search_dwell_max_sec", 22.0))

        # Build lightweight summary of all stages for UI badges & milestone cards
        all_stages_summary: List[Dict[str, Any]] = []
        for pos, sid in enumerate(ordered_ids):
            st = stages[sid]
            st_ratio = round(float(st.get("search_time_ratio", 0.0)) * 100)
            st_min_sess = int(st.get("min_sessions", 0))
            st_max_sess = (
                int(stages[ordered_ids[pos + 1]].get("min_sessions", 0)) - 1
                if pos + 1 < len(ordered_ids)
                else None
            )
            st_follow = st.get("follow") or {}
            all_stages_summary.append(
                {
                    "stage_id": sid,
                    "label": str(st.get("label") or sid),
                    "min_sessions": st_min_sess,
                    "max_sessions": st_max_sess,
                    "search_ratio_percent": st_ratio,
                    "fyp_ratio_percent": max(0, 100 - st_ratio),
                    "follow_enabled": bool(st_follow.get("enabled", True)),
                    "follows_per_session_min": int(st_follow.get("follows_per_session_min", 0)),
                    "follows_per_session_max": int(st_follow.get("follows_per_session_max", 1)),
                    "has_probabilities_override": bool(st.get("probabilities")),
                    "has_dwell_override": bool(st.get("dwell_time")),
                }
            )

        return WarmingStagePlan(
            stage_id=selected_id,
            label=label,
            completed_sessions=completed,
            search_time_ratio=ratio,
            search_blocks_min=min(b_min, b_max),
            search_blocks_max=max(b_min, b_max),
            videos_per_term_min=min(v_min, v_max),
            videos_per_term_max=max(v_min, v_max),
            search_dwell_min_sec=min(d_min, d_max),
            search_dwell_max_sec=max(d_min, d_max),
            min_sessions=int(selected_cfg.get("min_sessions", 0)),
            follow=copy.deepcopy(selected_cfg.get("follow") or {}),
            probabilities_overrides=copy.deepcopy(selected_cfg.get("probabilities") or {}),
            dwell_time_overrides=copy.deepcopy(selected_cfg.get("dwell_time") or {}),
            all_stages=all_stages_summary,
            stage_override=override if is_override else "auto",
            is_override=is_override,
            next_stage_id=next_id,
            next_stage_sessions_required=next_req,
            sessions_until_next_stage=until_next,
        )

    @classmethod
    def compute_session_plan(
        cls,
        stage: WarmingStagePlan,
        duration_minutes: Optional[int],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Translate stage parameters into concrete session search budget and block counts."""
        effective_minutes = int(duration_minutes) if duration_minutes and duration_minutes > 0 else 15
        total_seconds = effective_minutes * 60
        if stage.search_time_ratio <= 0.0 or stage.search_blocks_max <= 0:
            target_search_seconds = 0
            target_search_blocks = 0
        else:
            target_search_seconds = int(round(total_seconds * stage.search_time_ratio))
            target_search_blocks = random.randint(stage.search_blocks_min, stage.search_blocks_max)

        warming_cfg = config.get("warming") or {}
        warmup_min = int(warming_cfg.get("warmup_fyp_min_videos", 1))
        warmup_max = int(warming_cfg.get("warmup_fyp_max_videos", 3))
        interlude_min = int(warming_cfg.get("interlude_fyp_min_videos", 2))
        interlude_max = int(warming_cfg.get("interlude_fyp_max_videos", 4))

        eff_sections = cls.get_effective_runtime_sections(config, stage)
        eff_follow = eff_sections["follow"]

        return {
            "stage_id": stage.stage_id,
            "stage_label": stage.label,
            "target_search_seconds": target_search_seconds,
            "target_search_blocks": target_search_blocks,
            "warmup_fyp_videos": random.randint(min(warmup_min, warmup_max), max(warmup_min, warmup_max)),
            "interlude_fyp_min": min(interlude_min, interlude_max),
            "interlude_fyp_max": max(interlude_min, interlude_max),
            "follow_enabled": bool(eff_follow.get("enabled", True)),
            "follows_per_session_min": int(eff_follow.get("follows_per_session_min", 0)),
            "follows_per_session_max": int(eff_follow.get("follows_per_session_max", 1)),
        }
