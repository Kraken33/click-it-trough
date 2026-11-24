export interface NicheSuggestions {
  search_seeds: Array<{ term: string; reason: string }>;
  target_keywords: Array<{ keyword: string; reason: string }>;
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
    like_rate_percent: number;
    favorite_rate_percent: number;
    follow_rate_percent: number;
    niche_match_rate_percent: number;
    avg_niche_dwell_seconds: number;
    avg_generic_dwell_seconds: number;
  };
  today: {
    today_sessions: number;
    today_duration_seconds: number;
    today_videos_watched: number;
    today_likes: number;
    today_favorites: number;
    today_follows: number;
  };
  warming_health_score: {
    score: number;
    rating: string;
    factors: {
      niche_alignment: { score: number; weight: number; value_percent?: number; details: string };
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
    start_time: string;
    duration_seconds: number;
    videos_watched: number;
    likes_count: number;
    favorites_count: number;
    follows_count: number;
    niche_matched_count: number;
    niche_match_rate: number;
    state: string;
  }>;
  top_keywords: Array<{
    keyword: string;
    count: number;
  }>;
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
}

export interface SavedSession {
  session_id: string;
  device_id?: string;
  account_id?: string;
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
  target_keywords: string[];
  exit_reason: string;
  videos?: VideoInteraction[];
}

export interface SessionStats {
  session_id: string;
  device_id?: string;
  account_id?: string;
  account_handle?: string;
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

export interface AccountProfile {
  account_id: string;
  device_id: string;
  handle: string;
  display_name: string;
  config_overrides: Record<string, any>;
  enabled: boolean;
  sort_order: number;
  last_warmed_at: string;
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
