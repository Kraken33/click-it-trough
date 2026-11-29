import type { Platform } from '../types';

export interface PlatformMeta {
  id: Platform;
  label: string;
  badge: string;
  feedLabel: string;
  itemLabel: string;
  itemSingular: string;
  bookmarkLabel: string;
  followLabel: string;
  followPluralLabel: string;
  supportsFavorites: boolean;
  supportsProfileVideoWatch: boolean;
  defaultMaxVideos: number;
  handlePlaceholder: string;
  defaultTemplateLabel: string;
  badgeClasses: string;
  headerBadgeClasses: string;
  selectedPillClasses: string;
  filterActiveClasses: string;
  submitButtonClasses: string;
}

export const ALL_PLATFORMS: Platform[] = ['tiktok', 'instagram', 'youtube', 'threads'];

export function normalizePlatform(value?: string | null): Platform {
  const cleaned = (value || '').trim().toLowerCase();
  if (cleaned === 'instagram' || cleaned === 'ig') return 'instagram';
  if (cleaned === 'youtube' || cleaned === 'yt' || cleaned === 'shorts') return 'youtube';
  if (cleaned === 'threads' || cleaned === 'th' || cleaned === 'barcelona') return 'threads';
  return 'tiktok';
}

export const PLATFORM_META: Record<Platform, PlatformMeta> = {
  tiktok: {
    id: 'tiktok',
    label: 'TikTok',
    badge: 'TT',
    feedLabel: 'For You',
    itemLabel: 'Videos',
    itemSingular: 'video',
    bookmarkLabel: 'Bookmarked',
    followLabel: 'Follow',
    followPluralLabel: 'Follows',
    supportsFavorites: true,
    supportsProfileVideoWatch: true,
    defaultMaxVideos: 150,
    handlePlaceholder: '@tiktok_handle',
    defaultTemplateLabel: 'TikTok defaults',
    badgeClasses: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    headerBadgeClasses: 'bg-rose-500/10 text-rose-300 border-rose-500/25',
    selectedPillClasses: 'bg-rose-500/15 border-rose-500/40 text-white',
    filterActiveClasses: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
    submitButtonClasses: 'bg-rose-600 hover:bg-rose-500',
  },
  instagram: {
    id: 'instagram',
    label: 'Instagram',
    badge: 'IG',
    feedLabel: 'Reels',
    itemLabel: 'Reels',
    itemSingular: 'reel',
    bookmarkLabel: 'Saved',
    followLabel: 'Follow',
    followPluralLabel: 'Follows',
    supportsFavorites: true,
    supportsProfileVideoWatch: true,
    defaultMaxVideos: 120,
    handlePlaceholder: '@instagram_handle',
    defaultTemplateLabel: 'Instagram defaults',
    badgeClasses: 'bg-fuchsia-500/15 text-fuchsia-300 border-fuchsia-500/30',
    headerBadgeClasses: 'bg-fuchsia-500/10 text-fuchsia-300 border-fuchsia-500/25',
    selectedPillClasses: 'bg-fuchsia-500/15 border-fuchsia-500/40 text-white',
    filterActiveClasses: 'bg-fuchsia-500/20 text-fuchsia-200 border-fuchsia-500/40',
    submitButtonClasses: 'bg-fuchsia-600 hover:bg-fuchsia-500',
  },
  youtube: {
    id: 'youtube',
    label: 'YouTube',
    badge: 'YT',
    feedLabel: 'Shorts',
    itemLabel: 'Shorts',
    itemSingular: 'short',
    bookmarkLabel: 'Saved',
    followLabel: 'Subscribe',
    followPluralLabel: 'Subscribes',
    supportsFavorites: false,
    supportsProfileVideoWatch: false,
    defaultMaxVideos: 120,
    handlePlaceholder: '@youtube_handle',
    defaultTemplateLabel: 'YouTube Shorts defaults',
    badgeClasses: 'bg-red-500/15 text-red-300 border-red-500/30',
    headerBadgeClasses: 'bg-red-500/10 text-red-300 border-red-500/25',
    selectedPillClasses: 'bg-red-500/15 border-red-500/40 text-white',
    filterActiveClasses: 'bg-red-500/20 text-red-200 border-red-500/40',
    submitButtonClasses: 'bg-red-600 hover:bg-red-500',
  },
  threads: {
    id: 'threads',
    label: 'Threads',
    badge: 'TH',
    feedLabel: 'For You',
    itemLabel: 'Posts',
    itemSingular: 'post',
    bookmarkLabel: 'Saved',
    followLabel: 'Follow',
    followPluralLabel: 'Follows',
    supportsFavorites: false,
    supportsProfileVideoWatch: false,
    defaultMaxVideos: 120,
    handlePlaceholder: '@threads_handle',
    defaultTemplateLabel: 'Threads defaults',
    badgeClasses: 'bg-slate-200/15 text-slate-100 border-slate-400/35',
    headerBadgeClasses: 'bg-slate-200/10 text-slate-200 border-slate-400/30',
    selectedPillClasses: 'bg-slate-200/15 border-slate-400/45 text-white',
    filterActiveClasses: 'bg-slate-200/20 text-slate-100 border-slate-400/45',
    submitButtonClasses: 'bg-slate-700 hover:bg-slate-600',
  },
};

export function getPlatformMeta(value?: string | null): PlatformMeta {
  return PLATFORM_META[normalizePlatform(value)];
}
