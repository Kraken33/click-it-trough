import { useState } from 'react';
import {
  BarChart3,
  Bookmark,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  FileText,
  Heart,
  History,
  MessageCircle,
  RefreshCw,
  Search,
  SkipForward,
  Tag,
  Trash2,
  TrendingUp,
  UserPlus,
} from 'lucide-react';
import type {
  AnalyticsSummary,
  AnalyticsTrends,
  Platform,
  SavedSession,
} from '../../types';
import { ALL_PLATFORMS, getPlatformMeta } from '../../utils/platform';

interface AnalyticsTabProps {
  summary: AnalyticsSummary | null;
  trends: AnalyticsTrends | null;
  sessions: SavedSession[];
  expandedSessionId: string | null;
  sessionDetails: Record<string, SavedSession>;
  scope: 'account' | 'device' | 'fleet';
  platformFilter: 'all' | Platform;
  isLoading: boolean;
  isLoadingDetail: boolean;
  scopeQuery: string;
  onChangeScope: (scope: 'account' | 'device' | 'fleet') => void;
  onChangePlatform: (pf: 'all' | Platform) => void;
  onRefresh: () => void;
  onToggleExpandSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
  onClearAllSessions: () => void;
}

function formatDuration(totalSeconds: number): string {
  if (!totalSeconds || totalSeconds <= 0) return '0s';
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${seconds}s`;
  return `${seconds}s`;
}

function HealthScoreRing({ score, rating }: { score: number; rating: string }) {
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  const r = 46;
  const circ = 2 * Math.PI * r;
  const offset = circ - (clamped / 100) * circ;
  const strokeColor =
    clamped >= 80
      ? '#10b981'
      : clamped >= 65
      ? '#06b6d4'
      : clamped >= 50
      ? '#f59e0b'
      : '#f43f5e';

  return (
    <div className="flex flex-col items-center justify-center text-center">
      <div className="relative w-28 h-28 flex items-center justify-center">
        <svg viewBox="0 0 112 112" className="w-full h-full -rotate-90">
          <circle
            cx="56"
            cy="56"
            r={r}
            fill="none"
            stroke="rgba(255,255,255,0.08)"
            strokeWidth="8"
          />
          <circle
            cx="56"
            cy="56"
            r={r}
            fill="none"
            stroke={strokeColor}
            strokeWidth="8"
            strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={offset}
            className="transition-all duration-500"
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-3xl font-bold text-white tabular-nums leading-none">{clamped}</span>
          <span className="text-[11px] text-slate-400 mt-1">/ 100</span>
        </div>
      </div>
      <span className="mt-2.5 px-3 py-1 rounded-full text-xs font-semibold bg-white/[0.06] text-slate-100 border border-white/10">
        {rating}
      </span>
    </div>
  );
}

function SessionTrendChart({
  data,
}: {
  data: AnalyticsTrends['session_progression'];
}) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const slice = data.slice(-14);
  if (slice.length === 0) {
    return (
      <div className="text-center py-8 text-xs text-slate-500">
        Trend chart will populate after your first completed warming session.
      </div>
    );
  }

  const points = slice.map((s) => {
    const hasSearch = (s.search_videos_watched ?? 0) > 0;
    const pct =
      hasSearch && s.videos_watched > 0
        ? Math.round(((s.search_videos_watched ?? 0) / s.videos_watched) * 100)
        : Math.round((s.niche_match_rate || 0) * 100);
    return {
      id: s.session_id,
      pct: Math.max(0, Math.min(100, pct)),
      videos: s.videos_watched,
      likes: s.likes_count,
      date: s.start_time ? new Date(s.start_time).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : '',
    };
  });

  const width = 460;
  const height = 140;
  const padX = 20;
  const padY = 16;
  const plotW = width - padX * 2;
  const plotH = height - padY * 2;

  const coords = points.map((p, idx) => {
    const x =
      points.length === 1
        ? padX + plotW / 2
        : padX + (idx / (points.length - 1)) * plotW;
    const y = padY + plotH - (p.pct / 100) * plotH;
    return { ...p, x, y };
  });

  const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x} ${c.y}`).join(' ');
  const areaPath = `${linePath} L ${coords[coords.length - 1].x} ${padY + plotH} L ${coords[0].x} ${padY + plotH} Z`;
  const active = hoveredIdx !== null ? coords[hoveredIdx] : coords[coords.length - 1];

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-[11px] text-slate-400">
        <span>
          {active.date || active.id}: <strong className="text-cyan-300">{active.pct}%</strong> conditioning ·{' '}
          <strong className="text-white">{active.videos}</strong> items ·{' '}
          <strong className="text-rose-300">{active.likes}</strong> likes
        </span>
        <span className="text-slate-500">Last {coords.length} sessions</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-36 overflow-visible">
        <defs>
          <linearGradient id="wf-trend-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#06b6d4" stopOpacity="0.32" />
            <stop offset="100%" stopColor="#06b6d4" stopOpacity="0.0" />
          </linearGradient>
        </defs>

        {[0, 50, 100].map((v) => {
          const y = padY + plotH - (v / 100) * plotH;
          return (
            <line
              key={v}
              x1={padX}
              x2={width - padX}
              y1={y}
              y2={y}
              stroke="rgba(255,255,255,0.06)"
              strokeDasharray="3 3"
            />
          );
        })}

        <path d={areaPath} fill="url(#wf-trend-fill)" />
        <path
          d={linePath}
          fill="none"
          stroke="#22d3ee"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {coords.map((c, idx) => (
          <g
            key={c.id + idx}
            onMouseEnter={() => setHoveredIdx(idx)}
            onMouseLeave={() => setHoveredIdx(null)}
            className="cursor-pointer"
          >
            <circle cx={c.x} cy={c.y} r="10" fill="transparent" />
            <circle
              cx={c.x}
              cy={c.y}
              r={hoveredIdx === idx ? 5 : 3.5}
              fill={hoveredIdx === idx ? '#ffffff' : '#22d3ee'}
              stroke="#090a0f"
              strokeWidth="1.5"
            />
          </g>
        ))}
      </svg>
    </div>
  );
}

export function AnalyticsTab({
  summary,
  trends,
  sessions,
  expandedSessionId,
  sessionDetails,
  scope,
  platformFilter,
  isLoading,
  isLoadingDetail,
  scopeQuery,
  onChangeScope,
  onChangePlatform,
  onRefresh,
  onToggleExpandSession,
  onDeleteSession,
  onClearAllSessions,
}: AnalyticsTabProps) {
  return (
    <div className="space-y-5">
      {/* Header & Filters */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-2">
          <h2 className="text-sm font-semibold text-white flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-cyan-400" />
            Warming Analytics &amp; Session History
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1 bg-white/[0.03] border border-white/8 rounded-lg p-0.5">
              {(['account', 'device', 'fleet'] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => onChangeScope(s)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition cursor-pointer ${
                    scope === s
                      ? 'bg-indigo-500/20 text-indigo-200'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {s === 'account' ? 'This Account' : s === 'device' ? 'This iPhone' : 'All'}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-1 bg-white/[0.03] border border-white/8 rounded-lg p-0.5">
              {(['all', ...ALL_PLATFORMS] as const).map((pf) => (
                <button
                  key={pf}
                  type="button"
                  onClick={() => onChangePlatform(pf)}
                  className={`px-2 py-1 rounded-md text-[11px] font-medium transition cursor-pointer ${
                    platformFilter === pf
                      ? 'bg-white/10 text-white'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {pf === 'all' ? 'All Platforms' : getPlatformMeta(pf).label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading}
            className="px-3 py-1.5 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] text-slate-200 border border-white/10 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin text-cyan-400' : ''}`} />
            Refresh
          </button>
          <button
            type="button"
            onClick={() =>
              window.open(`/api/sessions/export/download?format=csv${scopeQuery ? `&${scopeQuery}` : ''}`, '_blank')
            }
            className="px-3 py-1.5 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/30 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" /> CSV
          </button>
          <button
            type="button"
            onClick={() =>
              window.open(`/api/sessions/export/download?format=json${scopeQuery ? `&${scopeQuery}` : ''}`, '_blank')
            }
            className="px-3 py-1.5 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] text-slate-200 border border-white/10 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <FileText className="w-3.5 h-3.5 text-indigo-400" /> JSON
          </button>
          {sessions.length > 0 && (
            <button
              type="button"
              onClick={onClearAllSessions}
              className="px-3 py-1.5 rounded-xl bg-rose-500/12 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
            >
              <Trash2 className="w-3.5 h-3.5" /> Clear
            </button>
          )}
        </div>
      </div>

      {/* Health Score Hero */}
      {summary && (
        <div className="p-5 rounded-2xl bg-[#10121b] border border-white/8 grid grid-cols-1 md:grid-cols-12 gap-5 items-center">
          <div className="md:col-span-4 flex flex-col items-center justify-center p-4 rounded-xl bg-[#0b0d14] border border-white/6">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-3">
              Warming Health Score
            </span>
            <HealthScoreRing
              score={summary.warming_health_score.score}
              rating={summary.warming_health_score.rating}
            />
          </div>

          <div className="md:col-span-8 grid grid-cols-1 sm:grid-cols-2 gap-3">
            {[
              {
                label:
                  summary.warming_health_score.factors.niche_alignment.mode === 'legacy_ocr'
                    ? 'Niche Alignment'
                    : 'Search Conditioning',
                icon:
                  summary.warming_health_score.factors.niche_alignment.mode === 'legacy_ocr' ? (
                    <Tag className="w-3.5 h-3.5 text-cyan-400" />
                  ) : (
                    <Search className="w-3.5 h-3.5 text-cyan-400" />
                  ),
                score: summary.warming_health_score.factors.niche_alignment.score,
                details: summary.warming_health_score.factors.niche_alignment.details,
                bar: 'bg-cyan-500',
              },
              {
                label: 'Engagement Balance',
                icon: <Heart className="w-3.5 h-3.5 text-rose-400" />,
                score: summary.warming_health_score.factors.engagement_balance.score,
                details: summary.warming_health_score.factors.engagement_balance.details,
                bar: 'bg-rose-500',
              },
              {
                label: 'Dwell Depth',
                icon: <Clock className="w-3.5 h-3.5 text-indigo-400" />,
                score: summary.warming_health_score.factors.dwell_differentiation.score,
                details: summary.warming_health_score.factors.dwell_differentiation.details,
                bar: 'bg-indigo-500',
              },
              {
                label: 'Session Stability',
                icon: <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />,
                score: summary.warming_health_score.factors.session_stability.score,
                details: summary.warming_health_score.factors.session_stability.details,
                bar: 'bg-emerald-500',
              },
            ].map((f) => (
              <div
                key={f.label}
                className="p-3.5 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col justify-between gap-2"
              >
                <div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-slate-100 inline-flex items-center gap-1.5">
                      {f.icon}
                      {f.label}
                    </span>
                    <span className="font-mono text-[11px] text-slate-300 tabular-nums">
                      {f.score} pts
                    </span>
                  </div>
                  <div className="w-full h-1.5 bg-white/[0.06] rounded-full overflow-hidden mt-2">
                    <div
                      className={`h-full rounded-full ${f.bar}`}
                      style={{ width: `${Math.min(100, f.score)}%` }}
                    />
                  </div>
                </div>
                <p className="text-[11px] text-slate-400 leading-snug">{f.details}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Lifetime KPI Strip */}
      {summary && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3.5 rounded-2xl bg-[#10121b] border border-white/8">
            <span className="text-[11px] text-slate-400">Lifetime Watch Time</span>
            <div className="text-xl font-bold text-white mt-1 tabular-nums">
              {formatDuration(summary.lifetime.total_duration_seconds)}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
              {summary.lifetime.total_sessions} sessions
            </div>
          </div>

          <div className="p-3.5 rounded-2xl bg-[#10121b] border border-white/8">
            <span className="text-[11px] text-slate-400">Search-Seeded Share</span>
            <div className="text-xl font-bold text-cyan-300 mt-1 tabular-nums">
              {(summary.lifetime.total_search_videos ?? 0) > 0
                ? `${summary.lifetime.search_ratio_percent ?? 0}%`
                : `${summary.lifetime.niche_match_rate_percent}%`}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
              {summary.lifetime.total_videos_watched} total items
            </div>
          </div>

          <div className="p-3.5 rounded-2xl bg-[#10121b] border border-white/8">
            <span className="text-[11px] text-slate-400">Total Engagements</span>
            <div className="text-xl font-bold text-rose-300 mt-1 tabular-nums">
              {summary.lifetime.total_likes + summary.lifetime.total_favorites + summary.lifetime.total_follows}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
              {summary.lifetime.total_likes} likes · {summary.lifetime.total_follows} follows
            </div>
          </div>

          <div className="p-3.5 rounded-2xl bg-[#10121b] border border-white/8">
            <span className="text-[11px] text-slate-400">Avg Niche / Search Dwell</span>
            <div className="text-xl font-bold text-indigo-300 mt-1 tabular-nums">
              {(summary.lifetime.avg_search_dwell_seconds ?? 0) > 0
                ? `${summary.lifetime.avg_search_dwell_seconds}s`
                : `${summary.lifetime.avg_niche_dwell_seconds}s`}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
              vs{' '}
              {(summary.lifetime.avg_search_dwell_seconds ?? 0) > 0
                ? `${summary.lifetime.avg_fyp_dwell_seconds ?? 0}s feed`
                : `${summary.lifetime.avg_generic_dwell_seconds}s generic`}
            </div>
          </div>
        </div>
      )}

      {/* Trend Chart & Top Seeds */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3">
          <h3 className="text-xs font-semibold text-white inline-flex items-center gap-1.5">
            <TrendingUp className="w-4 h-4 text-cyan-400" />
            Conditioning Progression
          </h3>
          <SessionTrendChart data={trends?.session_progression || []} />
        </div>

        <div className="lg:col-span-5 p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3">
          <h3 className="text-xs font-semibold text-white inline-flex items-center gap-1.5">
            <Search className="w-4 h-4 text-cyan-400" />
            Top Search Seed Terms
          </h3>
          {(trends?.top_seed_terms?.length || summary?.top_seed_terms?.length) ? (
            <div className="flex flex-wrap gap-1.5">
              {(trends?.top_seed_terms || summary?.top_seed_terms || []).map((st, idx) => (
                <span
                  key={idx}
                  className="px-2.5 py-1 rounded-lg bg-cyan-500/10 border border-cyan-500/25 text-cyan-200 text-xs inline-flex items-center gap-2"
                >
                  <span>{st.seed_term}</span>
                  <span className="text-[10px] font-mono text-cyan-300/80 tabular-nums">
                    {st.videos_watched} · {st.avg_dwell_seconds}s
                  </span>
                </span>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-500 py-6 text-center">
              Top seed terms will appear after your first search-seeded sessions.
            </p>
          )}
        </div>
      </div>

      {/* Session History Inspector */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold text-white inline-flex items-center gap-1.5">
            <History className="w-4 h-4 text-cyan-400" />
            Session History ({sessions.length})
          </h3>
        </div>

        {sessions.length === 0 ? (
          <div className="text-center py-8 text-xs text-slate-500">
            No completed sessions yet. Start warming from Live Control to record history.
          </div>
        ) : (
          <div className="space-y-2">
            {sessions.map((sess) => {
              const expanded = expandedSessionId === sess.session_id;
              const detail = sessionDetails[sess.session_id];
              const pMeta = getPlatformMeta(sess.platform);
              return (
                <div
                  key={sess.session_id}
                  className="rounded-xl border border-white/8 bg-[#0c0e15] overflow-hidden"
                >
                  <div
                    onClick={() => onToggleExpandSession(sess.session_id)}
                    className="p-3.5 flex flex-wrap items-center justify-between gap-3 cursor-pointer hover:bg-white/[0.03] transition"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      {expanded ? (
                        <ChevronUp className="w-4 h-4 text-cyan-400 flex-shrink-0" />
                      ) : (
                        <ChevronDown className="w-4 h-4 text-slate-500 flex-shrink-0" />
                      )}
                      <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold border ${pMeta.badgeClasses}`}>
                        {pMeta.badge}
                      </span>
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-100 truncate">
                          {sess.start_time ? new Date(sess.start_time).toLocaleString() : sess.session_id}
                        </div>
                        <div className="text-[11px] text-slate-500 truncate">
                          {sess.state}
                          {sess.exit_reason ? ` · ${sess.exit_reason}` : ''}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-3 text-xs text-slate-300 tabular-nums">
                      <span>{formatDuration(sess.duration_seconds)}</span>
                      <span>
                        <strong className="text-white">{sess.videos_watched}</strong> {pMeta.itemLabel.toLowerCase()}
                      </span>
                      <span className="inline-flex items-center gap-1 text-rose-300">
                        <Heart className="w-3 h-3" /> {sess.likes_count}
                      </span>
                      <span className="inline-flex items-center gap-1 text-emerald-300">
                        <UserPlus className="w-3 h-3" /> {sess.follows_count}
                      </span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDeleteSession(sess.session_id);
                        }}
                        aria-label="Delete session"
                        className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 transition cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {expanded && (
                    <div className="p-3.5 border-t border-white/8 bg-[#090a0f]">
                      {isLoadingDetail && !detail ? (
                        <div className="py-4 text-center text-xs text-slate-400 inline-flex items-center gap-2 justify-center w-full">
                          <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
                          Loading session log...
                        </div>
                      ) : detail?.videos?.length ? (
                        <div className="overflow-x-auto">
                          <table className="w-full text-xs text-left">
                            <thead>
                              <tr className="border-b border-white/8 text-slate-500 text-[11px]">
                                <th className="py-2 px-2">#</th>
                                <th className="py-2 px-2">Time</th>
                                <th className="py-2 px-2">Caption / Context</th>
                                <th className="py-2 px-2">Dwell</th>
                                <th className="py-2 px-2">Actions</th>
                                <th className="py-2 px-2">Source</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-white/6">
                              {detail.videos.map((vid, vIdx) => (
                                <tr key={vid.id || vIdx} className="hover:bg-white/[0.02]">
                                  <td className="py-2 px-2 font-mono text-slate-500">{vIdx + 1}</td>
                                  <td className="py-2 px-2 font-mono text-slate-400 whitespace-nowrap tabular-nums">
                                    {vid.timestamp ? new Date(vid.timestamp).toLocaleTimeString() : ''}
                                  </td>
                                  <td className="py-2 px-2 text-slate-300 max-w-xs truncate" title={vid.caption}>
                                    {vid.caption || <span className="text-slate-600">Fast feed browse</span>}
                                  </td>
                                  <td className="py-2 px-2 font-mono text-indigo-300 whitespace-nowrap tabular-nums">
                                    {vid.dwell_time_seconds}s
                                  </td>
                                  <td className="py-2 px-2">
                                    <div className="flex items-center gap-1.5 flex-wrap">
                                      {vid.action_liked && (
                                        <span className="px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 text-[10px] inline-flex items-center gap-1">
                                          <Heart className="w-2.5 h-2.5" /> Like
                                        </span>
                                      )}
                                      {vid.action_favorited && (
                                        <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 text-[10px] inline-flex items-center gap-1">
                                          <Bookmark className="w-2.5 h-2.5" /> Saved
                                        </span>
                                      )}
                                      {vid.action_comment_viewed && (
                                        <span className="px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-300 text-[10px] inline-flex items-center gap-1">
                                          <MessageCircle className="w-2.5 h-2.5" /> Comments
                                        </span>
                                      )}
                                      {vid.action_followed && (
                                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] inline-flex items-center gap-1">
                                          <UserPlus className="w-2.5 h-2.5" /> Followed
                                        </span>
                                      )}
                                      {vid.action_skipped_early && (
                                        <span className="px-1.5 py-0.5 rounded bg-white/[0.06] text-slate-400 text-[10px] inline-flex items-center gap-1">
                                          <SkipForward className="w-2.5 h-2.5" /> Skipped
                                        </span>
                                      )}
                                      {!vid.action_liked &&
                                        !vid.action_favorited &&
                                        !vid.action_comment_viewed &&
                                        !vid.action_followed &&
                                        !vid.action_skipped_early && (
                                          <span className="text-slate-500 text-[11px]">Watched</span>
                                        )}
                                    </div>
                                  </td>
                                  <td className="py-2 px-2 whitespace-nowrap">
                                    {vid.is_ad ? (
                                      <span className="px-1.5 py-0.5 rounded bg-rose-500/12 text-rose-300 text-[10px] font-semibold">
                                        Ad
                                      </span>
                                    ) : vid.source === 'search' ? (
                                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 text-[10px] font-semibold">
                                        Search{vid.seed_term ? `: ${vid.seed_term}` : ''}
                                      </span>
                                    ) : (
                                      <span className="px-1.5 py-0.5 rounded bg-white/[0.06] text-slate-400 text-[10px]">
                                        Feed
                                      </span>
                                    )}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <p className="text-xs text-slate-500 text-center py-3">
                          No detailed interactions recorded.
                        </p>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
