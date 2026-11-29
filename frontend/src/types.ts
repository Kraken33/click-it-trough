export type Platform = 'tiktok' | 'instagram' | 'youtube' | 'threads';

export interface NicheSuggestions {
  search_seeds: Array<{ term: string; reason: string }>;
  target_keywords: Array<{ keyword: string; reason: string }>;
}

export type WarmingStageId = 'stage_1_seed' | 'stage_2_blend' | 'stage_3_maintain';

export interface WarmingStageFollowConfig {
  enabled: boolean;
  follows_per_session_min: number;
  follows_per_session_max: number;
  follow_probability_min: number;
  follow_probability_max: number;
}

export interface WarmingStageProbabilitiesOverride {
  like_base_min?: number;
  like_base_max?: number;
  like_base?: number;
  like_niche_min?: number;
  like_niche_max?: number;
  like_niche?: number;
  favorite_base_min?: number;
  favorite_base_max?: number;
  favorite_base?: number;
  favorite_niche_min?: number;
  favorite_niche_max?: number;
  favorite_niche?: number;
  comment_drawer_base_min?: number;
  comment_drawer_base_max?: number;
  comment_drawer_view_base?: number;
  comment_drawer_niche_min?: number;
  comment_drawer_niche_max?: number;
  comment_drawer_view_niche?: number;
}

export interface WarmingStageDwellOverride {
  min_seconds?: number;
  max_seconds?: number;
  mean_seconds?: number;
  niche_match_multiplier_min?: number;
  niche_match_multiplier_max?: number;
  niche_match_multiplier?: number;
}

export interface WarmingStageConfig {
  label: string;
  min_sessions: number;
  search_time_ratio: number;
  search_blocks_min: number;
  search_blocks_max: number;
  videos_per_term_min: number;
  videos_per_term_max: number;
  search_dwell_min_sec: number;
  search_dwell_max_sec: number;
  follow: WarmingStageFollowConfig;
  probabilities: WarmingStageProbabilitiesOverride;
  dwell_time: WarmingStageDwellOverride;
}

export interface WarmingStageSummaryItem {
  stage_id: WarmingStageId | string;
  label: string;
  min_sessions: number;
  max_sessions: number | null;
  search_ratio_percent: number;
  fyp_ratio_percent: number;
  follow_enabled: boolean;
  follows_per_session_min: number;
  follows_per_session_max: number;
  has_probabilities_override?: boolean;
  has_dwell_override?: boolean;
}

export interface WarmingStageInfo {
  stage_id: WarmingStageId | string;
  label: string;
  completed_sessions: number;
  min_sessions?: number;
  search_time_ratio: number;
  search_ratio_percent: number;
  fyp_ratio_percent: number;
  search_blocks_min: number;
  search_blocks_max: number;
  videos_per_term_min: number;
  videos_per_term_max: number;
  search_dwell_min_sec: number;
  search_dwell_max_sec: number;
  follow?: WarmingStageFollowConfig;
  probabilities_overrides?: WarmingStageProbabilitiesOverride;
  dwell_time_overrides?: WarmingStageDwellOverride;
  all_stages?: WarmingStageSummaryItem[];
  stage_override: string;
  is_override: boolean;
  next_stage_id: string | null;
  next_stage_sessions_required: number | null;
  sessions_until_next_stage: number;
}

export interface SeedTermStat {
  seed_term: string;
  videos_watched: number;
  likes_count: number;
  favorites_count: number;
  avg_dwell_seconds: number;
}

export interface AnalyticsSummary {
  lifetime: {
    total_sessions: number;
    total_duration_seconds: number;
    total_videos_watched: number;
    total_likes: number;
    total_favorites: number;
    total_comments: number;
    total_follows: number;
    total_ads_skipped: number;
    total_lives_skipped: number;
    total_niche_matched: number;
    total_search_videos?: number;
    total_fyp_videos?: number;
    total_search_blocks?: number;
    like_rate_percent: number;
    favorite_rate_percent: number;
    follow_rate_percent: number;
    niche_match_rate_percent: number;
    search_ratio_percent?: number;
    avg_niche_dwell_seconds: number;
    avg_generic_dwell_seconds: number;
    avg_search_dwell_seconds?: number;
    avg_fyp_dwell_seconds?: number;
    unique_seed_terms_used?: number;
  };
  today: {
    today_sessions: number;
    today_duration_seconds: number;
    today_videos_watched: number;
    today_likes: number;
    today_favorites: number;
    today_follows: number;
  };
  top_seed_terms?: SeedTermStat[];
  warming_stage?: WarmingStageInfo;
  warming_health_score: {
    score: number;
    rating: string;
    mode?: string;
    factors: {
      niche_alignment: { score: number; weight: number; mode?: string; value_percent?: number; details: string };
      engagement_balance: { score: number; weight: number; value_percent?: number; details: string };
      dwell_differentiation: { score: number; weight: number; ratio?: number; details: string };
      session_stability: { score: number; weight: number; clean_rate_percent?: number; details: string };
    };
  };
}

export interface AnalyticsTrends {
  session_progression: Array<{
    session_id: string;
    device_id?: string;
    account_id?: string;
    platform?: Platform;
    start_time: string;
    duration_seconds: number;
    videos_watched: number;
    likes_count: number;
    favorites_count: number;
    follows_count: number;
    niche_matched_count: number;
    niche_match_rate: number;
    search_videos_watched?: number;
    fyp_videos_watched?: number;
    warming_stage?: string;
    state: string;
  }>;
  top_keywords: Array<{
    keyword: string;
    count: number;
  }>;
  top_seed_terms?: SeedTermStat[];
}

export interface VideoInteraction {
  id: number;
  session_id: string;
  timestamp: string;
  caption: string;
  matched_keywords: string[];
  is_niche: boolean;
  is_ad: boolean;
  is_live: boolean;
  dwell_time_seconds: number;
  action_liked: boolean;
  action_favorited: boolean;
  action_comment_viewed: boolean;
  action_followed: boolean;
  action_skipped_early: boolean;
  source?: 'search' | 'fyp' | string;
  seed_term?: string;
}

export interface SavedSession {
  session_id: string;
  device_id?: string;
  account_id?: string;
  platform?: Platform;
  start_time: string;
  end_time?: string;
  duration_seconds: number;
  state: string;
  videos_watched: number;
  likes_count: number;
  favorites_count: number;
  comments_viewed: number;
  follows_count: number;
  session_follow_target: number;
  ads_skipped: number;
  lives_skipped: number;
  niche_matched_count: number;
  niche_match_rate: number;
  search_videos_watched?: number;
  fyp_videos_watched?: number;
  search_blocks_completed?: number;
  warming_stage?: string;
  target_keywords: string[];
  exit_reason: string;
  videos?: VideoInteraction[];
}

export interface SessionStats {
  session_id: string;
  device_id?: string;
  account_id?: string;
  account_handle?: string;
  platform?: Platform;
  start_time: string;
  duration_seconds: number;
  videos_watched: number;
  likes_count: number;
  favorites_count: number;
  comments_viewed: number;
  follows_count: number;
  session_follow_target: number;
  ads_skipped: number;
  lives_skipped: number;
  niche_matched_count: number;
  search_videos_watched?: number;
  fyp_videos_watched?: number;
  search_blocks_completed?: number;
  warming_stage?: string;
  current_source?: string;
  active_seed_term?: string;
  current_action: string;
  current_dwell_remaining: number;
  current_caption: string;
  current_matched_keywords: string[];
  state: 'IDLE' | 'RUNNING' | 'PAUSED' | 'CAPTCHA_HALTED' | 'STOPPED';
}

export interface DeviceStatus {
  connected: boolean;
  wda_alive: boolean;
  usb_devices_count: number;
  usb_devices: Array<{ serial: string; udid: string }>;
  screen_size: { width: number; height: number } | null;
}

export interface SeedProfile {
  profile_id: string;
  name: string;
  description: string;
  seed_terms: string[];
  account_count: number;
  assigned_account_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface AccountProfile {
  account_id: string;
  device_id: string;
  handle: string;
  display_name: string;
  platform?: Platform;
  seed_profile_id?: string;
  seed_profile_name?: string;
  seed_profile_seed_count?: number;
  config_overrides: Record<string, any>;
  enabled: boolean;
  sort_order: number;
  last_warmed_at: string;
  warming_stage?: WarmingStageInfo;
  today_usage?: {
    sessions: number;
    videos_watched: number;
    likes_count: number;
    favorites_count: number;
    follows_count: number;
  };
  daily_limits?: {
    max_daily_videos: number;
    max_daily_likes: number;
    max_daily_favorites: number;
    max_daily_follows: number;
  };
}

export interface ScheduledSlot {
  account_id: string;
  account_handle: string;
  platform?: Platform;
  window: string;
  start_time: string;
  duration_minutes: number;
  executed: boolean;
}

export interface BatchState {
  active: boolean;
  queue: string[];
  completed: string[];
  current_account_id: string;
  cooldown_remaining_sec: number;
  status_text: string;
}

export interface DeviceRecord {
  device_id: string;
  name: string;
  model: string;
  wda_url: string;
  local_port: number;
  tunnel_ip: string;
  bundle_id: string;
  screen_width: number;
  screen_height: number;
  active_account_id: string;
  enabled: boolean;
  wda_alive: boolean;
  usb_connected: boolean;
  connection_type?: 'usb' | 'wifi' | string;
  wda_launch?: {
    status: string;
    last_error?: string;
  };
  accounts: AccountProfile[];
  session: SessionStats;
  batch?: BatchState;
  scheduler?: {
    enabled: boolean;
    upcoming: ScheduledSlot[];
  };
}

export interface OcrObservation {
  text: string;
  cx: number;
  cy: number;
  w: number;
  h: number;
}

export interface BreadcrumbItem {
  time: string;
  category: string;
  message: string;
  meta?: Record<string, any>;
}

export interface FailureReportSummary {
  total: number;
  unresolved: number;
  critical: number;
  last_24h: number;
  by_category: Record<string, number>;
}

export interface FailureReportItem {
  failure_id: string;
  timestamp: string;
  session_id: string;
  device_id: string;
  account_id: string;
  account_handle: string;
  platform: Platform;
  severity: 'critical' | 'error' | 'warning' | string;
  category: string;
  component: string;
  step: string;
  summary: string;
  detected_state: string;
  detected_markers: string[];
  ocr_text: string;
  ocr_observations_count?: number;
  breadcrumbs_count?: number;
  exception_type: string;
  exception_message: string;
  traceback: string;
  context: Record<string, any>;
  suggested_hints: string[];
  screenshot_path: string;
  annotated_screenshot_path: string;
  report_json_path: string;
  report_md_path: string;
  resolved: boolean;
  resolution_note: string;
  has_screenshot: boolean;
  has_annotated_screenshot: boolean;
}

export interface FailureReportDetail extends FailureReportItem {
  ocr_observations: OcrObservation[];
  breadcrumbs: BreadcrumbItem[];
  markdown_report: string;
}
