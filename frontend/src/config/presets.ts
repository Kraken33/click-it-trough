export type StrategyPresetId = 'safe' | 'balanced' | 'growth' | 'custom';

export interface StrategyPreset {
  id: Exclude<StrategyPresetId, 'custom'>;
  name: string;
  badge: string;
  description: string;
  idealFor: string;
  accent: 'emerald' | 'indigo' | 'amber';
  patch: {
    dwell_time: {
      min_seconds: number;
      max_seconds: number;
      mean_seconds: number;
      niche_match_multiplier_min: number;
      niche_match_multiplier_max: number;
      niche_match_multiplier: number;
    };
    probabilities: {
      like_base_min: number;
      like_base_max: number;
      like_base: number;
      like_niche_min: number;
      like_niche_max: number;
      like_niche: number;
      favorite_base_min: number;
      favorite_base_max: number;
      favorite_base: number;
      favorite_niche_min: number;
      favorite_niche_max: number;
      favorite_niche: number;
      comment_drawer_base_min: number;
      comment_drawer_base_max: number;
      comment_drawer_view_base: number;
      comment_drawer_niche_min: number;
      comment_drawer_niche_max: number;
      comment_drawer_view_niche: number;
    };
    follow: {
      enabled: boolean;
      follows_per_session_min: number;
      follows_per_session_max: number;
      follow_probability_min: number;
      follow_probability_max: number;
    };
    safety: {
      max_daily_videos: number;
      max_daily_likes: number;
      max_daily_favorites: number;
      max_daily_follows: number;
    };
    scheduler: {
      sessions_per_day: number;
      session_duration_min: number;
      session_duration_max: number;
      start_jitter_minutes: number;
    };
  };
}

export const STRATEGY_PRESETS: StrategyPreset[] = [
  {
    id: 'safe',
    name: 'Safe Warmup',
    badge: 'New Accounts',
    description: 'Gentle pacing with low daily caps and conservative engagement rates.',
    idealFor: 'Freshly created accounts (Days 1–5)',
    accent: 'emerald',
    patch: {
      dwell_time: {
        min_seconds: 4.0,
        max_seconds: 14.0,
        mean_seconds: 10.0,
        niche_match_multiplier_min: 1.6,
        niche_match_multiplier_max: 2.4,
        niche_match_multiplier: 2.0,
      },
      probabilities: {
        like_base_min: 0.03,
        like_base_max: 0.08,
        like_base: 0.05,
        like_niche_min: 0.2,
        like_niche_max: 0.32,
        like_niche: 0.26,
        favorite_base_min: 0.01,
        favorite_base_max: 0.02,
        favorite_base: 0.015,
        favorite_niche_min: 0.06,
        favorite_niche_max: 0.12,
        favorite_niche: 0.09,
        comment_drawer_base_min: 0.01,
        comment_drawer_base_max: 0.02,
        comment_drawer_view_base: 0.015,
        comment_drawer_niche_min: 0.04,
        comment_drawer_niche_max: 0.1,
        comment_drawer_view_niche: 0.07,
      },
      follow: {
        enabled: true,
        follows_per_session_min: 0,
        follows_per_session_max: 1,
        follow_probability_min: 0.3,
        follow_probability_max: 0.5,
      },
      safety: {
        max_daily_videos: 65,
        max_daily_likes: 15,
        max_daily_favorites: 6,
        max_daily_follows: 4,
      },
      scheduler: {
        sessions_per_day: 2,
        session_duration_min: 10,
        session_duration_max: 16,
        start_jitter_minutes: 25,
      },
    },
  },
  {
    id: 'balanced',
    name: 'Balanced Growth',
    badge: 'Recommended',
    description: 'Natural human browsing cadence that steadily locks in your target niche.',
    idealFor: 'Most creator & brand accounts',
    accent: 'indigo',
    patch: {
      dwell_time: {
        min_seconds: 3.5,
        max_seconds: 12.0,
        mean_seconds: 11.0,
        niche_match_multiplier_min: 1.8,
        niche_match_multiplier_max: 2.8,
        niche_match_multiplier: 2.2,
      },
      probabilities: {
        like_base_min: 0.05,
        like_base_max: 0.14,
        like_base: 0.1,
        like_niche_min: 0.35,
        like_niche_max: 0.52,
        like_niche: 0.42,
        favorite_base_min: 0.01,
        favorite_base_max: 0.04,
        favorite_base: 0.025,
        favorite_niche_min: 0.12,
        favorite_niche_max: 0.22,
        favorite_niche: 0.17,
        comment_drawer_base_min: 0.01,
        comment_drawer_base_max: 0.03,
        comment_drawer_view_base: 0.02,
        comment_drawer_niche_min: 0.06,
        comment_drawer_niche_max: 0.15,
        comment_drawer_view_niche: 0.1,
      },
      follow: {
        enabled: true,
        follows_per_session_min: 1,
        follows_per_session_max: 2,
        follow_probability_min: 0.5,
        follow_probability_max: 0.7,
      },
      safety: {
        max_daily_videos: 120,
        max_daily_likes: 30,
        max_daily_favorites: 12,
        max_daily_follows: 10,
      },
      scheduler: {
        sessions_per_day: 3,
        session_duration_min: 12,
        session_duration_max: 22,
        start_jitter_minutes: 20,
      },
    },
  },
  {
    id: 'growth',
    name: 'Active Conditioning',
    badge: 'Aged Accounts',
    description: 'Higher session volume and faster niche signal reinforcement.',
    idealFor: 'Established accounts (2+ weeks old)',
    accent: 'amber',
    patch: {
      dwell_time: {
        min_seconds: 3.0,
        max_seconds: 15.0,
        mean_seconds: 12.0,
        niche_match_multiplier_min: 2.0,
        niche_match_multiplier_max: 3.0,
        niche_match_multiplier: 2.5,
      },
      probabilities: {
        like_base_min: 0.07,
        like_base_max: 0.18,
        like_base: 0.12,
        like_niche_min: 0.45,
        like_niche_max: 0.65,
        like_niche: 0.55,
        favorite_base_min: 0.02,
        favorite_base_max: 0.05,
        favorite_base: 0.035,
        favorite_niche_min: 0.16,
        favorite_niche_max: 0.28,
        favorite_niche: 0.22,
        comment_drawer_base_min: 0.02,
        comment_drawer_base_max: 0.05,
        comment_drawer_view_base: 0.035,
        comment_drawer_niche_min: 0.1,
        comment_drawer_niche_max: 0.2,
        comment_drawer_view_niche: 0.15,
      },
      follow: {
        enabled: true,
        follows_per_session_min: 1,
        follows_per_session_max: 3,
        follow_probability_min: 0.6,
        follow_probability_max: 0.8,
      },
      safety: {
        max_daily_videos: 165,
        max_daily_likes: 45,
        max_daily_favorites: 18,
        max_daily_follows: 15,
      },
      scheduler: {
        sessions_per_day: 3,
        session_duration_min: 16,
        session_duration_max: 28,
        start_jitter_minutes: 15,
      },
    },
  },
];

export function detectActivePreset(config: any): StrategyPresetId {
  if (!config) return 'custom';
  const maxVids = Number(config.safety?.max_daily_videos ?? -1);
  const maxLikes = Number(config.safety?.max_daily_likes ?? -1);
  const likeNicheMin = Number(config.probabilities?.like_niche_min ?? -1);
  for (const preset of STRATEGY_PRESETS) {
    if (
      Math.abs(maxVids - preset.patch.safety.max_daily_videos) <= 5 &&
      Math.abs(maxLikes - preset.patch.safety.max_daily_likes) <= 3 &&
      Math.abs(likeNicheMin - preset.patch.probabilities.like_niche_min) <= 0.03
    ) {
      return preset.id;
    }
  }
  return 'custom';
}
