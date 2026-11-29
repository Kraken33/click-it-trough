import { useState } from 'react';
import {
  Activity,
  Bookmark,
  CheckCircle2,
  Heart,
  MessageCircle,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserPlus,
  Zap,
} from 'lucide-react';
import {
  STAGE_ORDER,
  computeStageSessionRanges,
  formatFollowSummary,
  resolveStagesMap,
} from '../../config/warmingStages';
import type { AccountProfile, SessionStats, WarmingStageInfo } from '../../types';
import type { PlatformMeta } from '../../utils/platform';

export interface ActivityLogEntry {
  time: string;
  msg: string;
  type: 'info' | 'like' | 'ad' | 'niche' | 'failure';
}

interface LiveWorkspaceTabProps {
  stats: SessionStats;
  account: AccountProfile | null;
  config: any;
  platformMeta: PlatformMeta;
  warmingStage: WarmingStageInfo | null;
  activityLogs: ActivityLogEntry[];
}

function formatSeconds(sec: number) {
  const mins = Math.floor(sec / 60);
  const secs = sec % 60;
  return `${mins}m ${secs < 10 ? '0' : ''}${secs}s`;
}

export function LiveWorkspaceTab({
  stats,
  account,
  config,
  platformMeta,
  warmingStage,
  activityLogs,
}: LiveWorkspaceTabProps) {
  const [logFilter, setLogFilter] = useState<'all' | 'actions' | 'alerts'>('all');

  const fypOcrEnabled = Boolean(config?.warming?.fyp_ocr_enabled);
  const matchRate =
    stats.videos_watched > 0
      ? Math.round((stats.niche_matched_count / stats.videos_watched) * 100)
      : 0;
  const searchPct =
    stats.videos_watched > 0
      ? Math.round(((stats.search_videos_watched ?? 0) / stats.videos_watched) * 100)
      : warmingStage?.search_ratio_percent ?? 80;

  const totalEngagements =
    stats.likes_count +
    (platformMeta.supportsFavorites ? stats.favorites_count : 0) +
    stats.follows_count;

  const todayVideos = (account?.today_usage?.videos_watched ?? 0) + (stats.state === 'RUNNING' ? stats.videos_watched : 0);
  const maxDailyVideos =
    config?.safety?.max_daily_videos ??
    account?.daily_limits?.max_daily_videos ??
    platformMeta.defaultMaxVideos;
  const quotaPct = Math.min(100, Math.round((todayVideos / Math.max(1, maxDailyVideos)) * 100));

  const todayLikes = (account?.today_usage?.likes_count ?? 0) + (stats.state === 'RUNNING' ? stats.likes_count : 0);
  const maxDailyLikes = config?.safety?.max_daily_likes ?? account?.daily_limits?.max_daily_likes ?? 30;

  const stagesMap = resolveStagesMap(config);
  const stageSessionRanges = computeStageSessionRanges(stagesMap);
  const activeStageKey =
    warmingStage?.stage_id && STAGE_ORDER.includes(warmingStage.stage_id as any)
      ? (warmingStage.stage_id as keyof typeof stagesMap)
      : 'stage_1_seed';
  const activeStageCfg = stagesMap[activeStageKey];
  const idleFollowTarget = activeStageCfg.follow.enabled
    ? activeStageCfg.follow.follows_per_session_max
    : 0;

  const stageIdx =
    warmingStage?.stage_id === 'stage_3_maintain'
      ? 2
      : warmingStage?.stage_id === 'stage_2_blend'
      ? 1
      : 0;

  const filteredLogs = activityLogs.filter((log) => {
    if (logFilter === 'alerts') return log.type === 'failure' || log.type === 'ad';
    if (logFilter === 'actions') return log.type === 'like' || log.type === 'niche';
    return true;
  });

  return (
    <div className="space-y-5">
      {/* 4 Focused Primary KPI Cards */}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 flex flex-col">
          <span className="text-xs text-slate-400 font-medium">{platformMeta.itemLabel} Watched</span>
          <span className="text-2xl font-bold text-white mt-1.5 tabular-nums">
            {stats.videos_watched}
          </span>
          <span className="text-[11px] text-slate-500 mt-1 tabular-nums">
            {formatSeconds(stats.duration_seconds)} active
          </span>
        </div>

        <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 flex flex-col">
          <span className="text-xs text-rose-300 font-medium inline-flex items-center gap-1.5">
            <Heart className="w-3.5 h-3.5 text-rose-400" />
            Engagements
          </span>
          <span className="text-2xl font-bold text-white mt-1.5 tabular-nums">
            {totalEngagements}
          </span>
          <span className="text-[11px] text-slate-400 mt-1 tabular-nums truncate">
            {stats.likes_count} likes
            {platformMeta.supportsFavorites ? ` · ${stats.favorites_count} saved` : ''} · {stats.follows_count} follows
          </span>
        </div>

        <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 flex flex-col">
          <span className="text-xs text-cyan-300 font-medium inline-flex items-center gap-1.5">
            {fypOcrEnabled ? (
              <>
                <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                Niche Match Rate
              </>
            ) : (
              <>
                <Search className="w-3.5 h-3.5 text-cyan-400" />
                Search Conditioning
              </>
            )}
          </span>
          <span className="text-2xl font-bold text-white mt-1.5 tabular-nums">
            {fypOcrEnabled ? `${matchRate}%` : `${searchPct}%`}
          </span>
          <span className="text-[11px] text-slate-400 mt-1 tabular-nums">
            {fypOcrEnabled
              ? `${stats.niche_matched_count} matched ${platformMeta.itemLabel.toLowerCase()}`
              : `${stats.search_videos_watched ?? 0} search · ${stats.fyp_videos_watched ?? 0} ${platformMeta.feedLabel}`}
          </span>
        </div>

        <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs text-emerald-300 font-medium inline-flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                Daily Safety Cap
              </span>
              <span className="text-[11px] font-mono text-slate-300 tabular-nums">
                {todayVideos}/{maxDailyVideos}
              </span>
            </div>
            <div className="w-full h-2 bg-white/[0.06] rounded-full overflow-hidden mt-2.5">
              <div
                className={`h-full rounded-full transition-all ${
                  quotaPct >= 90
                    ? 'bg-amber-400'
                    : 'bg-gradient-to-r from-emerald-500 to-cyan-500'
                }`}
                style={{ width: `${quotaPct}%` }}
              />
            </div>
          </div>
          <span className="text-[11px] text-slate-400 mt-2 tabular-nums">
            Likes today: {todayLikes}/{maxDailyLikes}
          </span>
        </div>
      </div>

      {/* Compact Secondary Telemetry Chips */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="px-2.5 py-1 rounded-lg bg-[#10121b] border border-white/8 text-slate-300 inline-flex items-center gap-1.5 tabular-nums">
          <MessageCircle className="w-3.5 h-3.5 text-indigo-400" />
          Comments: <strong className="text-white">{stats.comments_viewed}</strong>
        </span>
        {platformMeta.supportsFavorites && (
          <span className="px-2.5 py-1 rounded-lg bg-[#10121b] border border-white/8 text-slate-300 inline-flex items-center gap-1.5 tabular-nums">
            <Bookmark className="w-3.5 h-3.5 text-amber-400" />
            {platformMeta.bookmarkLabel}: <strong className="text-white">{stats.favorites_count}</strong>
          </span>
        )}
        <span className="px-2.5 py-1 rounded-lg bg-[#10121b] border border-white/8 text-slate-300 inline-flex items-center gap-1.5 tabular-nums">
          <UserPlus className="w-3.5 h-3.5 text-emerald-400" />
          {platformMeta.followLabel} Target:{' '}
          <strong className="text-white">
            {stats.follows_count}/{stats.state === 'RUNNING' ? stats.session_follow_target : idleFollowTarget}
          </strong>
        </span>
        <span className="px-2.5 py-1 rounded-lg bg-[#10121b] border border-white/8 text-slate-400 inline-flex items-center gap-1.5 tabular-nums">
          <ShieldAlert className="w-3.5 h-3.5 text-rose-400" />
          Ads skipped: {stats.ads_skipped}
        </span>
        <span className="px-2.5 py-1 rounded-lg bg-[#10121b] border border-white/8 text-slate-400 inline-flex items-center gap-1.5 tabular-nums">
          <Zap className="w-3.5 h-3.5 text-sky-400" />
          Lives skipped: {stats.lives_skipped}
        </span>
      </div>

      {/* Account Readiness Milestone Card */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xs font-semibold text-white">Account Warming Progress</h2>
            <p className="text-[11px] text-slate-400 mt-0.5">
              {stageIdx === 2
                ? 'This account is fully conditioned and ready to post regularly.'
                : warmingStage?.sessions_until_next_stage
                ? `${warmingStage.sessions_until_next_stage} more completed session(s) to reach the next stage.`
                : 'Complete daily warming sessions to build natural niche signals.'}
            </p>
          </div>
          <span
            className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border ${
              stageIdx === 2
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                : stageIdx === 1
                ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30'
                : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
            }`}
          >
            {stageIdx === 2 ? 'Ready to Post' : warmingStage?.label || 'Stage 1 · Cold Seed'}
          </span>
        </div>

        <div className="grid grid-cols-3 gap-2">
          {STAGE_ORDER.map((sid, idx) => {
            const st = stagesMap[sid];
            const pct = Math.round(st.search_time_ratio * 100);
            const followText = formatFollowSummary(st, platformMeta.followPluralLabel.toLowerCase());
            const done = idx < stageIdx;
            const current = idx === stageIdx;
            return (
              <div
                key={sid}
                className={`p-2.5 rounded-xl border text-xs ${
                  current
                    ? 'bg-indigo-500/12 border-indigo-500/35 text-white'
                    : done
                    ? 'bg-emerald-500/8 border-emerald-500/25 text-emerald-200'
                    : 'bg-white/[0.02] border-white/6 text-slate-500'
                }`}
              >
                <div className="font-semibold flex items-center gap-1.5">
                  {done && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />}
                  <span className="truncate">
                    {idx + 1}. {st.label}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 mt-0.5 truncate tabular-nums">
                  {pct}% Search · {stageSessionRanges[sid]}
                </div>
                <div className="text-[10px] text-emerald-300/80 mt-0.5 truncate tabular-nums">
                  {followText}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Live Activity Feed */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 flex flex-col">
        <div className="flex items-center justify-between gap-2 mb-3">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-indigo-400" />
            <h2 className="text-xs font-semibold text-white">Live Activity Feed</h2>
          </div>
          <div className="flex items-center gap-1 bg-white/[0.03] border border-white/8 rounded-lg p-0.5 text-[11px]">
            {(['all', 'actions', 'alerts'] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setLogFilter(f)}
                className={`px-2 py-0.5 rounded-md font-medium capitalize transition cursor-pointer ${
                  logFilter === f
                    ? 'bg-white/10 text-white'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {f}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-1.5 font-mono text-xs max-h-[320px] overflow-y-auto pr-1">
          {filteredLogs.length === 0 ? (
            <div className="text-center py-10 text-slate-500 font-sans text-xs">
              {activityLogs.length === 0
                ? 'Start a warming session to watch real-time actions here.'
                : 'No events match this filter yet.'}
            </div>
          ) : (
            filteredLogs.map((log, i) => (
              <div
                key={`${log.time}-${i}`}
                className={`px-3 py-2 rounded-xl border flex items-center justify-between gap-3 ${
                  log.type === 'failure'
                    ? 'bg-rose-500/12 border-rose-500/30 text-rose-200'
                    : log.type === 'like'
                    ? 'bg-rose-500/8 border-rose-500/20 text-rose-200'
                    : log.type === 'ad'
                    ? 'bg-emerald-500/8 border-emerald-500/20 text-emerald-200'
                    : log.type === 'niche'
                    ? 'bg-indigo-500/12 border-indigo-500/25 text-indigo-200'
                    : 'bg-white/[0.02] border-white/6 text-slate-300'
                }`}
              >
                <span className="truncate">{log.msg}</span>
                <span className="text-[11px] text-slate-500 tabular-nums flex-shrink-0">
                  {log.time}
                </span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
