from dataclasses import asdict, dataclass
import random
from typing import Any, Dict, List, Optional


DEFAULT_STAGES: Dict[str, Dict[str, Any]] = {
    "stage_1_seed": {
        "label": "Stage 1: Cold Seed",
        "min_sessions": 0,
        "search_time_ratio": 0.80,
        "search_blocks_min": 2,
        "search_blocks_max": 4,
        "videos_per_term_min": 8,
        "videos_per_term_max": 14,
        "search_dwell_min_sec": 10.0,
        "search_dwell_max_sec": 22.0,
    },
    "stage_2_blend": {
        "label": "Stage 2: Algorithm Blend",
        "min_sessions": 6,
        "search_time_ratio": 0.55,
        "search_blocks_min": 2,
        "search_blocks_max": 3,
        "videos_per_term_min": 6,
        "videos_per_term_max": 10,
        "search_dwell_min_sec": 8.0,
        "search_dwell_max_sec": 18.0,
    },
    "stage_3_maintain": {
        "label": "Stage 3: Organic Maintain",
        "min_sessions": 16,
        "search_time_ratio": 0.30,
        "search_blocks_min": 1,
        "search_blocks_max": 2,
        "videos_per_term_min": 4,
        "videos_per_term_max": 8,
        "search_dwell_min_sec": 7.0,
        "search_dwell_max_sec": 15.0,
    },
}

STAGE_ORDER: List[str] = ["stage_1_seed", "stage_2_blend", "stage_3_maintain"]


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
    def _merged_stages(config: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        warming_cfg = config.get("warming") or {}
        custom_stages = warming_cfg.get("stages") or {}
        merged: Dict[str, Dict[str, Any]] = {}
        for stage_id in STAGE_ORDER:
            base = dict(DEFAULT_STAGES[stage_id])
            override = custom_stages.get(stage_id)
            if isinstance(override, dict):
                base.update(override)
            merged[stage_id] = base
        return merged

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
        target_search_seconds = int(round(total_seconds * stage.search_time_ratio))
        target_search_blocks = random.randint(stage.search_blocks_min, stage.search_blocks_max)

        warming_cfg = config.get("warming") or {}
        warmup_min = int(warming_cfg.get("warmup_fyp_min_videos", 1))
        warmup_max = int(warming_cfg.get("warmup_fyp_max_videos", 3))
        interlude_min = int(warming_cfg.get("interlude_fyp_min_videos", 2))
        interlude_max = int(warming_cfg.get("interlude_fyp_max_videos", 4))

        return {
            "stage_id": stage.stage_id,
            "stage_label": stage.label,
            "target_search_seconds": target_search_seconds,
            "target_search_blocks": target_search_blocks,
            "warmup_fyp_videos": random.randint(min(warmup_min, warmup_max), max(warmup_min, warmup_max)),
            "interlude_fyp_min": min(interlude_min, interlude_max),
            "interlude_fyp_max": max(interlude_min, interlude_max),
        }
