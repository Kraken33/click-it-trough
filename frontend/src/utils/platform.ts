import type { Platform } from '../types';

export interface PlatformMeta {
  id: Platform;
  label: string;
  badge: string;
  feedLabel: string;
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
    feedLabel: 'FYP',
    defaultMaxVideos: 150,
    handlePlaceholder: '@tiktok_handle',
    defaultTemplateLabel: 'Base template config',
    badgeClasses: 'bg-pink-500/15 text-pink-300 border-pink-500/30',
    headerBadgeClasses: 'bg-pink-500/10 text-pink-400 border-pink-500/20',
    selectedPillClasses: 'bg-pink-500/15 border-pink-500/40 text-white',
    filterActiveClasses: 'bg-pink-500/20 text-pink-300 border-pink-500/40',
    submitButtonClasses: 'bg-pink-600 hover:bg-pink-500',
  },
  instagram: {
    id: 'instagram',
    label: 'Instagram',
    badge: 'IG',
    feedLabel: 'Reels',
    defaultMaxVideos: 120,
    handlePlaceholder: '@instagram_handle',
    defaultTemplateLabel: 'IG defaults template',
    badgeClasses: 'bg-gradient-to-r from-fuchsia-500/20 to-amber-500/20 text-fuchsia-300 border-fuchsia-500/30',
    headerBadgeClasses: 'bg-gradient-to-r from-fuchsia-500/20 to-amber-500/20 text-fuchsia-300 border-fuchsia-500/30',
    selectedPillClasses: 'bg-fuchsia-500/15 border-fuchsia-500/40 text-white',
    filterActiveClasses: 'bg-fuchsia-500/20 text-fuchsia-300 border-fuchsia-500/40',
    submitButtonClasses: 'bg-gradient-to-r from-fuchsia-600 to-amber-600 hover:from-fuchsia-500 hover:to-amber-500',
  },
  youtube: {
    id: 'youtube',
    label: 'YouTube',
    badge: 'YT',
    feedLabel: 'Shorts',
    defaultMaxVideos: 120,
    handlePlaceholder: '@youtube_handle',
    defaultTemplateLabel: 'YT Shorts defaults template',
    badgeClasses: 'bg-red-500/15 text-red-300 border-red-500/30',
    headerBadgeClasses: 'bg-red-500/15 text-red-300 border-red-500/30',
    selectedPillClasses: 'bg-red-500/15 border-red-500/40 text-white',
    filterActiveClasses: 'bg-red-500/20 text-red-300 border-red-500/40',
    submitButtonClasses: 'bg-red-600 hover:bg-red-500',
  },
  threads: {
    id: 'threads',
    label: 'Threads',
    badge: 'TH',
    feedLabel: 'For You',
    defaultMaxVideos: 120,
    handlePlaceholder: '@threads_handle',
    defaultTemplateLabel: 'Threads defaults template',
    badgeClasses: 'bg-zinc-200/15 text-zinc-100 border-zinc-400/35',
    headerBadgeClasses: 'bg-zinc-200/15 text-zinc-100 border-zinc-400/35',
    selectedPillClasses: 'bg-zinc-200/15 border-zinc-400/45 text-white',
    filterActiveClasses: 'bg-zinc-200/20 text-zinc-100 border-zinc-400/45',
    submitButtonClasses: 'bg-zinc-700 hover:bg-zinc-600',
  },
};

export function getPlatformMeta(value?: string | null): PlatformMeta {
  return PLATFORM_META[normalizePlatform(value)];
}
