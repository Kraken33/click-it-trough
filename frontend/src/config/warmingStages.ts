import type { WarmingStageConfig, WarmingStageId } from '../types';

export const STAGE_ORDER: WarmingStageId[] = [
  'stage_1_seed',
  'stage_2_blend',
  'stage_3_maintain',
];

export const DEFAULT_WARMING_STAGES: Record<WarmingStageId, WarmingStageConfig> = {
  stage_1_seed: {
    label: 'Cold Seed',
    min_sessions: 0,
    search_time_ratio: 0.8,
    search_blocks_min: 2,
    search_blocks_max: 4,
    videos_per_term_min: 8,
    videos_per_term_max: 14,
    search_dwell_min_sec: 10,
    search_dwell_max_sec: 22,
    follow: {
      enabled: true,
      follows_per_session_min: 2,
      follows_per_session_max: 4,
      follow_probability_min: 0.55,
      follow_probability_max: 0.75,
    },
    probabilities: {},
    dwell_time: {},
  },
  stage_2_blend: {
    label: 'Algorithm Blend',
    min_sessions: 6,
    search_time_ratio: 0.35,
    search_blocks_min: 1,
    search_blocks_max: 2,
    videos_per_term_min: 5,
    videos_per_term_max: 9,
    search_dwell_min_sec: 8,
    search_dwell_max_sec: 18,
    follow: {
      enabled: true,
      follows_per_session_min: 0,
      follows_per_session_max: 1,
      follow_probability_min: 0.15,
      follow_probability_max: 0.3,
    },
    probabilities: {},
    dwell_time: {},
  },
  stage_3_maintain: {
    label: 'Organic Maintain',
    min_sessions: 16,
    search_time_ratio: 0.15,
    search_blocks_min: 0,
    search_blocks_max: 1,
    videos_per_term_min: 3,
    videos_per_term_max: 6,
    search_dwell_min_sec: 7,
    search_dwell_max_sec: 15,
    follow: {
      enabled: true,
      follows_per_session_min: 0,
      follows_per_session_max: 1,
      follow_probability_min: 0.05,
      follow_probability_max: 0.15,
    },
    probabilities: {},
    dwell_time: {},
  },
};

export function resolveStagesMap(config: any): Record<WarmingStageId, WarmingStageConfig> {
  const raw = config?.warming?.stages || {};
  const result = {} as Record<WarmingStageId, WarmingStageConfig>;
  for (const sid of STAGE_ORDER) {
    const def = DEFAULT_WARMING_STAGES[sid];
    const ov = raw[sid] || {};
    result[sid] = {
      label: typeof ov.label === 'string' && ov.label.trim() ? ov.label : def.label,
      min_sessions: Number.isFinite(Number(ov.min_sessions)) ? Number(ov.min_sessions) : def.min_sessions,
      search_time_ratio: Number.isFinite(Number(ov.search_time_ratio))
        ? Number(ov.search_time_ratio)
        : def.search_time_ratio,
      search_blocks_min: Number.isFinite(Number(ov.search_blocks_min))
        ? Number(ov.search_blocks_min)
        : def.search_blocks_min,
      search_blocks_max: Number.isFinite(Number(ov.search_blocks_max))
        ? Number(ov.search_blocks_max)
        : def.search_blocks_max,
      videos_per_term_min: Number.isFinite(Number(ov.videos_per_term_min))
        ? Number(ov.videos_per_term_min)
        : def.videos_per_term_min,
      videos_per_term_max: Number.isFinite(Number(ov.videos_per_term_max))
        ? Number(ov.videos_per_term_max)
        : def.videos_per_term_max,
      search_dwell_min_sec: Number.isFinite(Number(ov.search_dwell_min_sec))
        ? Number(ov.search_dwell_min_sec)
        : def.search_dwell_min_sec,
      search_dwell_max_sec: Number.isFinite(Number(ov.search_dwell_max_sec))
        ? Number(ov.search_dwell_max_sec)
        : def.search_dwell_max_sec,
      follow: {
        enabled: typeof ov.follow?.enabled === 'boolean' ? ov.follow.enabled : def.follow.enabled,
        follows_per_session_min: Number.isFinite(Number(ov.follow?.follows_per_session_min))
          ? Number(ov.follow.follows_per_session_min)
          : def.follow.follows_per_session_min,
        follows_per_session_max: Number.isFinite(Number(ov.follow?.follows_per_session_max))
          ? Number(ov.follow.follows_per_session_max)
          : def.follow.follows_per_session_max,
        follow_probability_min: Number.isFinite(Number(ov.follow?.follow_probability_min))
          ? Number(ov.follow.follow_probability_min)
          : def.follow.follow_probability_min,
        follow_probability_max: Number.isFinite(Number(ov.follow?.follow_probability_max))
          ? Number(ov.follow.follow_probability_max)
          : def.follow.follow_probability_max,
      },
      probabilities:
        ov.probabilities && typeof ov.probabilities === 'object' ? { ...ov.probabilities } : {},
      dwell_time: ov.dwell_time && typeof ov.dwell_time === 'object' ? { ...ov.dwell_time } : {},
    };
  }
  return result;
}

export function computeStageSessionRanges(
  stages: Record<WarmingStageId, WarmingStageConfig>
): Record<WarmingStageId, string> {
  const ordered = [...STAGE_ORDER].sort(
    (a, b) => (stages[a]?.min_sessions ?? 0) - (stages[b]?.min_sessions ?? 0)
  );
  const ranges = {} as Record<WarmingStageId, string>;
  ordered.forEach((sid, idx) => {
    const start = stages[sid]?.min_sessions ?? 0;
    if (idx + 1 < ordered.length) {
      const nextStart = stages[ordered[idx + 1]]?.min_sessions ?? start + 1;
      const end = Math.max(start, nextStart - 1);
      ranges[sid] = start === end ? `Session ${start}` : `${start}–${end} sessions`;
    } else {
      ranges[sid] = `${start}+ sessions`;
    }
  });
  return ranges;
}

export function hasEngagementOverrides(stage: WarmingStageConfig): boolean {
  return Object.keys(stage.probabilities || {}).length > 0;
}

export function hasDwellOverrides(stage: WarmingStageConfig): boolean {
  return Object.keys(stage.dwell_time || {}).length > 0;
}

export function formatFollowSummary(
  stage: WarmingStageConfig,
  followPluralLower: string
): string {
  if (!stage.follow.enabled || stage.follow.follows_per_session_max <= 0) {
    return `${followPluralLower}: Off`;
  }
  const lo = stage.follow.follows_per_session_min;
  const hi = stage.follow.follows_per_session_max;
  return lo === hi ? `${lo} ${followPluralLower}` : `${lo}–${hi} ${followPluralLower}`;
}
