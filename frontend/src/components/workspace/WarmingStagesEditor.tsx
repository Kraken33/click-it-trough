import { useState } from 'react';
import {
  Clock,
  Globe,
  Heart,
  Layers,
  RotateCcw,
  Search,
  Sliders,
  UserPlus,
} from 'lucide-react';
import {
  DEFAULT_WARMING_STAGES,
  STAGE_ORDER,
  computeStageSessionRanges,
  formatFollowSummary,
  hasDwellOverrides,
  hasEngagementOverrides,
  resolveStagesMap,
} from '../../config/warmingStages';
import type {
  AccountProfile,
  WarmingStageConfig,
  WarmingStageId,
  WarmingStageInfo,
} from '../../types';
import type { PlatformMeta } from '../../utils/platform';
import { RangeField } from '../ui/RangeField';

interface WarmingStagesEditorProps {
  config: any;
  account: AccountProfile | null;
  platformMeta: PlatformMeta;
  warmingStage: WarmingStageInfo | null;
  onChangeConfig: (next: any) => void;
  onSaveStagesAsDefault: (
    stages: Record<WarmingStageId, WarmingStageConfig>,
    applyToAll: boolean
  ) => Promise<void>;
  onResetStagesToDefaults: () => Promise<void>;
}

const STAGE_NUMBER: Record<WarmingStageId, number> = {
  stage_1_seed: 1,
  stage_2_blend: 2,
  stage_3_maintain: 3,
};

export function WarmingStagesEditor({
  config,
  account,
  platformMeta,
  warmingStage,
  onChangeConfig,
  onSaveStagesAsDefault,
  onResetStagesToDefaults,
}: WarmingStagesEditorProps) {
  const initialStage =
    (warmingStage?.stage_id as WarmingStageId) &&
    STAGE_ORDER.includes(warmingStage?.stage_id as WarmingStageId)
      ? (warmingStage!.stage_id as WarmingStageId)
      : 'stage_1_seed';

  const [selectedStageId, setSelectedStageId] = useState<WarmingStageId>(initialStage);
  const [showDefaultPanel, setShowDefaultPanel] = useState(false);
  const [applyToAllAccounts, setApplyToAllAccounts] = useState(true);
  const [isSavingDefault, setIsSavingDefault] = useState(false);
  const [isResetting, setIsResetting] = useState(false);

  const stages = resolveStagesMap(config);
  const sessionRanges = computeStageSessionRanges(stages);
  const activeStage = stages[selectedStageId];
  const searchPct = Math.round(activeStage.search_time_ratio * 100);
  const feedPct = Math.max(0, 100 - searchPct);
  const engCustom = hasEngagementOverrides(activeStage);
  const dwellCustom = hasDwellOverrides(activeStage);

  const followSingular = platformMeta.followLabel;
  const followPlural = platformMeta.followPluralLabel;
  const followPluralLower = followPlural.toLowerCase();

  const updateStage = (stageId: WarmingStageId, updater: (prev: WarmingStageConfig) => WarmingStageConfig) => {
    const nextStages: Record<WarmingStageId, WarmingStageConfig> = {
      ...stages,
      [stageId]: updater(stages[stageId]),
    };
    onChangeConfig({
      ...config,
      warming: {
        ...config.warming,
        mode: config.warming?.mode || 'search_first',
        stages: nextStages,
      },
    });
  };

  const toggleEngagementOverrides = (enabled: boolean) => {
    updateStage(selectedStageId, (prev) => {
      if (!enabled) {
        return { ...prev, probabilities: {} };
      }
      const base = config.probabilities || {};
      return {
        ...prev,
        probabilities: {
          like_base_min: base.like_base_min ?? 0.05,
          like_base_max: base.like_base_max ?? 0.15,
          like_base: base.like_base ?? 0.1,
          like_niche_min: base.like_niche_min ?? 0.35,
          like_niche_max: base.like_niche_max ?? 0.55,
          like_niche: base.like_niche ?? 0.45,
          ...(platformMeta.supportsFavorites
            ? {
                favorite_niche_min: base.favorite_niche_min ?? 0.12,
                favorite_niche_max: base.favorite_niche_max ?? 0.22,
                favorite_niche: base.favorite_niche ?? 0.17,
              }
            : {}),
          comment_drawer_niche_min: base.comment_drawer_niche_min ?? 0.06,
          comment_drawer_niche_max: base.comment_drawer_niche_max ?? 0.15,
          comment_drawer_view_niche: base.comment_drawer_view_niche ?? 0.1,
        },
      };
    });
  };

  const toggleDwellOverrides = (enabled: boolean) => {
    updateStage(selectedStageId, (prev) => {
      if (!enabled) {
        return { ...prev, dwell_time: {} };
      }
      const base = config.dwell_time || {};
      return {
        ...prev,
        dwell_time: {
          min_seconds: base.min_seconds ?? 3.5,
          max_seconds: base.max_seconds ?? 12.0,
          niche_match_multiplier_min: base.niche_match_multiplier_min ?? 1.8,
          niche_match_multiplier_max: base.niche_match_multiplier_max ?? 2.8,
          niche_match_multiplier: base.niche_match_multiplier ?? 2.2,
        },
      };
    });
  };

  const handleSaveAsDefault = async () => {
    setIsSavingDefault(true);
    try {
      await onSaveStagesAsDefault(stages, applyToAllAccounts);
      setShowDefaultPanel(false);
    } finally {
      setIsSavingDefault(false);
    }
  };

  const handleReset = async () => {
    setIsResetting(true);
    try {
      if (account) {
        await onResetStagesToDefaults();
      } else {
        onChangeConfig({
          ...config,
          warming: {
            ...config.warming,
            stages: DEFAULT_WARMING_STAGES,
          },
        });
      }
    } finally {
      setIsResetting(false);
    }
  };

  const followCadenceHint = (() => {
    if (!activeStage.follow.enabled || activeStage.follow.follows_per_session_max <= 0) {
      return `Auto-${followSingular.toLowerCase()} is turned off during this stage.`;
    }
    const maxF = activeStage.follow.follows_per_session_max;
    const minF = activeStage.follow.follows_per_session_min;
    const maxP = Math.round(activeStage.follow.follow_probability_max * 100);
    const minP = Math.round(activeStage.follow.follow_probability_min * 100);
    if (minF === 0 && maxF <= 1 && maxP <= 20) {
      return `Very rare: ${minF}–${maxF} per session at ${minP}%–${maxP}% chance (most sessions will skip ${followPluralLower}).`;
    }
    if (minF === 0 && maxF <= 1) {
      return `Rare: ${minF}–${maxF} per session at ${minP}%–${maxP}% chance.`;
    }
    return `Active: targets ${minF}–${maxF} ${followPluralLower} per session at ${minP}%–${maxP}% trigger chance (capped by Daily Safety Limits).`;
  })();

  const thresholdWarning =
    stages.stage_2_blend.min_sessions <= stages.stage_1_seed.min_sessions ||
    stages.stage_3_maintain.min_sessions <= stages.stage_2_blend.min_sessions;

  return (
    <div
      id="warming-stages-section"
      className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-4 scroll-mt-4"
    >
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <Layers className="w-4 h-4 text-cyan-400" />
            <h2 className="text-xs font-semibold text-white">Warming Stages Configuration</h2>
            {warmingStage && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                Active: {warmingStage.label}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Customize search pacing, {followPluralLower}, and optional engagement overrides for each of the 3 warming stages
            {account ? ` (@${account.handle})` : ''}.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={isResetting}
            onClick={handleReset}
            className="px-2.5 py-1.5 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] text-slate-300 border border-white/10 text-[11px] font-medium inline-flex items-center gap-1.5 transition cursor-pointer disabled:opacity-50"
          >
            <RotateCcw className="w-3 h-3" />
            {account ? 'Reset to Defaults' : 'Restore Built-in'}
          </button>
          <button
            type="button"
            onClick={() => setShowDefaultPanel((v) => !v)}
            className="px-2.5 py-1.5 rounded-xl bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-200 border border-indigo-500/35 text-[11px] font-medium inline-flex items-center gap-1.5 transition cursor-pointer"
          >
            <Globe className="w-3 h-3" />
            Save as Workspace Default
          </button>
        </div>
      </div>

      {/* Inline Save-as-Workspace-Default Confirmation Panel */}
      {showDefaultPanel && (
        <div className="p-3.5 rounded-xl bg-indigo-500/10 border border-indigo-500/30 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold text-white">
                Save current 3-stage configuration as Workspace Default
              </div>
              <p className="text-[11px] text-slate-300 mt-0.5">
                Writes these Stage 1–3 settings to <code className="text-indigo-200">default_config.yaml</code> for future accounts.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowDefaultPanel(false)}
                className="px-2.5 py-1.5 rounded-lg bg-white/[0.06] hover:bg-white/[0.12] text-slate-200 text-[11px] font-medium cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={isSavingDefault}
                onClick={handleSaveAsDefault}
                className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-semibold cursor-pointer disabled:opacity-50"
              >
                {isSavingDefault ? 'Saving...' : 'Confirm & Save Default'}
              </button>
            </div>
          </div>
          <label className="inline-flex items-center gap-2 text-xs text-slate-200 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={applyToAllAccounts}
              onChange={(e) => setApplyToAllAccounts(e.target.checked)}
              className="accent-indigo-500 rounded cursor-pointer"
            />
            Also apply to all existing accounts (clears per-account stage overrides)
          </label>
        </div>
      )}

      {/* Stage Progression Override Selector */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 rounded-xl bg-white/[0.02] border border-white/8">
        <span className="text-xs text-slate-300 font-medium">
          Progression Mode
        </span>
        <div className="flex flex-wrap gap-1.5">
          {[
            { id: 'auto', label: 'Auto (by sessions)' },
            ...STAGE_ORDER.map((sid) => ({
              id: sid,
              label: `Pin Stage ${STAGE_NUMBER[sid]}`,
            })),
          ].map((opt) => {
            const isSelected = (config.warming?.stage_override || 'auto') === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() =>
                  onChangeConfig({
                    ...config,
                    warming: {
                      ...config.warming,
                      mode: 'search_first',
                      stage_override: opt.id,
                    },
                  })
                }
                className={`px-2.5 py-1 rounded-lg text-[11px] font-medium border transition cursor-pointer ${
                  isSelected
                    ? 'bg-indigo-500/20 text-indigo-200 border-indigo-500/40'
                    : 'bg-white/[0.03] text-slate-400 border-white/8 hover:text-white'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* 3-Stage Selector Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
        {STAGE_ORDER.map((sid) => {
          const st = stages[sid];
          const isEditing = selectedStageId === sid;
          const isCurrent = warmingStage?.stage_id === sid;
          const pct = Math.round(st.search_time_ratio * 100);
          const customBadges = [
            hasEngagementOverrides(st) ? 'Rates' : null,
            hasDwellOverrides(st) ? 'Dwell' : null,
          ].filter(Boolean);

          return (
            <button
              key={sid}
              type="button"
              onClick={() => setSelectedStageId(sid)}
              className={`p-3 rounded-xl border text-left transition cursor-pointer flex flex-col gap-2 ${
                isEditing
                  ? 'bg-cyan-500/10 border-cyan-500/45 shadow-sm'
                  : 'bg-white/[0.02] border-white/8 hover:border-white/20'
              }`}
            >
              <div className="flex items-center justify-between gap-1.5">
                <span className="text-xs font-semibold text-white truncate">
                  {STAGE_NUMBER[sid]}. {st.label}
                </span>
                {isCurrent && (
                  <span className="px-1.5 py-0.5 rounded-full text-[9px] font-bold uppercase tracking-wider bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex-shrink-0">
                    Current
                  </span>
                )}
              </div>

              <div className="text-[11px] text-slate-400 tabular-nums">
                {sessionRanges[sid]}
              </div>

              {/* Mini Search / Feed Bar */}
              <div className="space-y-1">
                <div className="flex items-center justify-between text-[10px] tabular-nums">
                  <span className="text-cyan-300 font-medium">{pct}% Search</span>
                  <span className="text-slate-400">{100 - pct}% {platformMeta.feedLabel}</span>
                </div>
                <div className="w-full h-1.5 bg-white/[0.08] rounded-full overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-cyan-500 to-indigo-500"
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-1 pt-1.5 border-t border-white/6 text-[10px] tabular-nums">
                <span className="text-emerald-300/90 font-medium">
                  {formatFollowSummary(st, followPluralLower)}
                </span>
                <span className="text-slate-400">
                  {st.search_blocks_min}–{st.search_blocks_max} blk
                </span>
              </div>

              {customBadges.length > 0 && (
                <div className="flex gap-1">
                  {customBadges.map((b) => (
                    <span
                      key={b}
                      className="px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/25 text-[9px] font-medium"
                    >
                      Custom {b}
                    </span>
                  ))}
                </div>
              )}
            </button>
          );
        })}
      </div>

      {thresholdWarning && (
        <div className="px-3 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200">
          Tip: Stage thresholds work best in ascending order (Stage 1 &lt; Stage 2 &lt; Stage 3). Auto-progression always sorts stages by their starting session count.
        </div>
      )}

      {/* Selected Stage Detail Editor */}
      <div className="p-4 rounded-xl bg-[#0c0e16] border border-white/10 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-white/8">
          <div className="flex items-center gap-2">
            <span className="px-2 py-0.5 rounded-md bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 text-[11px] font-semibold">
              Stage {STAGE_NUMBER[selectedStageId]}
            </span>
            <span className="text-xs font-semibold text-white">{activeStage.label}</span>
          </div>
          <span className="text-[11px] text-slate-400 tabular-nums">
            {sessionRanges[selectedStageId]}
          </span>
        </div>

        {/* Section A: Progression & Search Pacing */}
        <div className="space-y-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Search className="w-3.5 h-3.5 text-cyan-400" />
            Progression &amp; Search Pacing
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1.5">
              <span className="text-[11px] text-slate-400 font-medium">Stage Name</span>
              <input
                type="text"
                value={activeStage.label}
                onChange={(e) =>
                  updateStage(selectedStageId, (prev) => ({
                    ...prev,
                    label: e.target.value,
                  }))
                }
                className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white outline-none focus:border-cyan-500"
              />
            </label>

            <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1.5">
              <span className="text-[11px] text-slate-400 font-medium">
                Starts After Completed Sessions
              </span>
              <input
                type="number"
                min={0}
                max={500}
                disabled={selectedStageId === 'stage_1_seed'}
                value={activeStage.min_sessions}
                onChange={(e) =>
                  updateStage(selectedStageId, (prev) => ({
                    ...prev,
                    min_sessions: Math.max(0, Number(e.target.value) || 0),
                  }))
                }
                className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white tabular-nums outline-none focus:border-cyan-500 disabled:opacity-50"
              />
            </label>
          </div>

          {/* Search vs Feed Ratio Slider */}
          <div className="p-3.5 rounded-xl bg-white/[0.02] border border-white/8 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <span className="text-xs font-semibold text-slate-200">
                  Search vs {platformMeta.feedLabel} Time Split
                </span>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Set to 0% for pure organic {platformMeta.feedLabel} browsing with no search blocks.
                </p>
              </div>
              <span className="text-[11px] font-mono font-semibold px-2 py-0.5 rounded-md bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 tabular-nums flex-shrink-0">
                {searchPct}% Search / {feedPct}% {platformMeta.feedLabel}
              </span>
            </div>
            <div className="w-full h-2 bg-white/[0.08] rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-cyan-500 to-indigo-500 transition-all"
                style={{ width: `${searchPct}%` }}
              />
            </div>
            <input
              type="range"
              min={0}
              max={95}
              step={5}
              value={searchPct}
              onChange={(e) => {
                const nextPct = Number(e.target.value);
                updateStage(selectedStageId, (prev) => ({
                  ...prev,
                  search_time_ratio: Number((nextPct / 100).toFixed(2)),
                }));
              }}
              className="accent-cyan-500 w-full cursor-pointer"
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            <RangeField
              label="Search Blocks per Session"
              sublabel="Set min to 0 so some sessions skip search entirely"
              minVal={activeStage.search_blocks_min}
              maxVal={activeStage.search_blocks_max}
              step={1}
              minLimit={0}
              maxLimit={8}
              unit=" blocks"
              badgeColor="cyan"
              onChange={(min, max) =>
                updateStage(selectedStageId, (prev) => ({
                  ...prev,
                  search_blocks_min: min,
                  search_blocks_max: max,
                }))
              }
            />
            <RangeField
              label={`${platformMeta.itemLabel} per Search Term`}
              sublabel={`How many ${platformMeta.itemLabel.toLowerCase()} to watch per search block`}
              minVal={activeStage.videos_per_term_min}
              maxVal={activeStage.videos_per_term_max}
              step={1}
              minLimit={1}
              maxLimit={30}
              unit={` ${platformMeta.itemLabel.toLowerCase()}`}
              badgeColor="indigo"
              onChange={(min, max) =>
                updateStage(selectedStageId, (prev) => ({
                  ...prev,
                  videos_per_term_min: min,
                  videos_per_term_max: max,
                }))
              }
            />
          </div>

          <RangeField
            label="Search Stream Watch Dwell"
            sublabel={`Watch time per ${platformMeta.itemSingular} inside search results`}
            minVal={activeStage.search_dwell_min_sec}
            maxVal={activeStage.search_dwell_max_sec}
            step={0.5}
            minLimit={2}
            maxLimit={45}
            unit="s"
            badgeColor="cyan"
            onChange={(min, max) =>
              updateStage(selectedStageId, (prev) => ({
                ...prev,
                search_dwell_min_sec: min,
                search_dwell_max_sec: max,
              }))
            }
          />
        </div>

        {/* Section B: Creator Follows / Subscribes */}
        <div className="space-y-3 pt-4 border-t border-white/8">
          <div className="flex items-center justify-between gap-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <UserPlus className="w-3.5 h-3.5 text-emerald-400" />
              Creator {followPlural} (Stage {STAGE_NUMBER[selectedStageId]})
            </div>
            <label className="inline-flex items-center gap-2 text-xs text-slate-200 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={activeStage.follow.enabled}
                onChange={(e) =>
                  updateStage(selectedStageId, (prev) => ({
                    ...prev,
                    follow: { ...prev.follow, enabled: e.target.checked },
                  }))
                }
                className="accent-emerald-500 rounded cursor-pointer"
              />
              Enable Auto-{followSingular}
            </label>
          </div>

          <div className={`grid grid-cols-1 lg:grid-cols-2 gap-3 ${activeStage.follow.enabled ? '' : 'opacity-50 pointer-events-none'}`}>
            <RangeField
              label={`${followPlural} per Session`}
              sublabel="Sampled quota for each session in this stage"
              minVal={activeStage.follow.follows_per_session_min}
              maxVal={activeStage.follow.follows_per_session_max}
              step={1}
              minLimit={0}
              maxLimit={10}
              unit={` ${followPluralLower}`}
              badgeColor="emerald"
              onChange={(min, max) =>
                updateStage(selectedStageId, (prev) => ({
                  ...prev,
                  follow: {
                    ...prev.follow,
                    follows_per_session_min: min,
                    follows_per_session_max: max,
                  },
                }))
              }
            />
            <RangeField
              label={`${followSingular} Probability`}
              sublabel="Chance to trigger on matching creators until quota is met"
              minVal={activeStage.follow.follow_probability_min}
              maxVal={activeStage.follow.follow_probability_max}
              step={0.01}
              minLimit={0}
              maxLimit={1}
              isPercent
              badgeColor="emerald"
              onChange={(min, max) =>
                updateStage(selectedStageId, (prev) => ({
                  ...prev,
                  follow: {
                    ...prev.follow,
                    follow_probability_min: min,
                    follow_probability_max: max,
                  },
                }))
              }
            />
          </div>

          <p className="text-[11px] text-slate-400">{followCadenceHint}</p>
        </div>

        {/* Section C: Optional Engagement & Feed Dwell Overrides */}
        <div className="space-y-3 pt-4 border-t border-white/8">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Sliders className="w-3.5 h-3.5 text-indigo-400" />
            Optional Stage Overrides (Likes, Saves, Comments &amp; Feed Dwell)
          </div>

          {/* Engagement Rates Override */}
          <div className="p-3.5 rounded-xl bg-white/[0.02] border border-white/8 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 min-w-0">
                <Heart className="w-3.5 h-3.5 text-rose-400 flex-shrink-0" />
                <div>
                  <span className="text-xs font-semibold text-slate-100 block">
                    Engagement Rates (Likes{platformMeta.supportsFavorites ? `, ${platformMeta.bookmarkLabel}` : ''} &amp; Comments)
                  </span>
                  <span className="text-[11px] text-slate-400 block">
                    {engCustom
                      ? 'Overriding account baseline probabilities during this stage.'
                      : 'Inheriting account baseline probabilities from Strategy & Safety.'}
                  </span>
                </div>
              </div>
              <label className="inline-flex items-center gap-2 text-[11px] font-medium text-slate-200 cursor-pointer flex-shrink-0">
                <input
                  type="checkbox"
                  checked={engCustom}
                  onChange={(e) => toggleEngagementOverrides(e.target.checked)}
                  className="accent-rose-500 rounded cursor-pointer"
                />
                Customize
              </label>
            </div>

            {engCustom && (
              <div className="space-y-3 pt-2 border-t border-white/8">
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                  <RangeField
                    label="Base Like Rate"
                    sublabel={`General ${platformMeta.feedLabel} content`}
                    minVal={activeStage.probabilities.like_base_min ?? config.probabilities?.like_base_min ?? 0.05}
                    maxVal={activeStage.probabilities.like_base_max ?? config.probabilities?.like_base_max ?? 0.15}
                    step={0.01}
                    minLimit={0}
                    maxLimit={0.5}
                    isPercent
                    badgeColor="rose"
                    onChange={(min, max) =>
                      updateStage(selectedStageId, (prev) => ({
                        ...prev,
                        probabilities: {
                          ...prev.probabilities,
                          like_base_min: min,
                          like_base_max: max,
                          like_base: Number(((min + max) / 2).toFixed(2)),
                        },
                      }))
                    }
                  />
                  <RangeField
                    label="Niche / Search Like Rate"
                    sublabel="Engagement on search & niche-matched content"
                    minVal={activeStage.probabilities.like_niche_min ?? config.probabilities?.like_niche_min ?? 0.35}
                    maxVal={activeStage.probabilities.like_niche_max ?? config.probabilities?.like_niche_max ?? 0.55}
                    step={0.01}
                    minLimit={0}
                    maxLimit={0.9}
                    isPercent
                    badgeColor="rose"
                    onChange={(min, max) =>
                      updateStage(selectedStageId, (prev) => ({
                        ...prev,
                        probabilities: {
                          ...prev.probabilities,
                          like_niche_min: min,
                          like_niche_max: max,
                          like_niche: Number(((min + max) / 2).toFixed(2)),
                        },
                      }))
                    }
                  />
                </div>
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                  {platformMeta.supportsFavorites && (
                    <RangeField
                      label={`Niche ${platformMeta.bookmarkLabel} Rate`}
                      sublabel="Save/bookmark probability on niche content"
                      minVal={
                        activeStage.probabilities.favorite_niche_min ??
                        config.probabilities?.favorite_niche_min ??
                        0.12
                      }
                      maxVal={
                        activeStage.probabilities.favorite_niche_max ??
                        config.probabilities?.favorite_niche_max ??
                        0.22
                      }
                      step={0.01}
                      minLimit={0}
                      maxLimit={0.6}
                      isPercent
                      badgeColor="amber"
                      onChange={(min, max) =>
                        updateStage(selectedStageId, (prev) => ({
                          ...prev,
                          probabilities: {
                            ...prev.probabilities,
                            favorite_niche_min: min,
                            favorite_niche_max: max,
                            favorite_niche: Number(((min + max) / 2).toFixed(2)),
                          },
                        }))
                      }
                    />
                  )}
                  <RangeField
                    label="Niche Comment Sheet Open Rate"
                    sublabel="Briefly read comments on niche content"
                    minVal={
                      activeStage.probabilities.comment_drawer_niche_min ??
                      config.probabilities?.comment_drawer_niche_min ??
                      0.06
                    }
                    maxVal={
                      activeStage.probabilities.comment_drawer_niche_max ??
                      config.probabilities?.comment_drawer_niche_max ??
                      0.15
                    }
                    step={0.01}
                    minLimit={0}
                    maxLimit={0.4}
                    isPercent
                    badgeColor="indigo"
                    onChange={(min, max) =>
                      updateStage(selectedStageId, (prev) => ({
                        ...prev,
                        probabilities: {
                          ...prev.probabilities,
                          comment_drawer_niche_min: min,
                          comment_drawer_niche_max: max,
                          comment_drawer_view_niche: Number(((min + max) / 2).toFixed(2)),
                        },
                      }))
                    }
                  />
                </div>
              </div>
            )}
          </div>

          {/* Feed Dwell Override */}
          <div className="p-3.5 rounded-xl bg-white/[0.02] border border-white/8 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 min-w-0">
                <Clock className="w-3.5 h-3.5 text-indigo-400 flex-shrink-0" />
                <div>
                  <span className="text-xs font-semibold text-slate-100 block">
                    {platformMeta.feedLabel} Watch Dwell
                  </span>
                  <span className="text-[11px] text-slate-400 block">
                    {dwellCustom
                      ? 'Overriding account baseline feed watch duration during this stage.'
                      : 'Inheriting account baseline feed dwell from Strategy & Safety.'}
                  </span>
                </div>
              </div>
              <label className="inline-flex items-center gap-2 text-[11px] font-medium text-slate-200 cursor-pointer flex-shrink-0">
                <input
                  type="checkbox"
                  checked={dwellCustom}
                  onChange={(e) => toggleDwellOverrides(e.target.checked)}
                  className="accent-indigo-500 rounded cursor-pointer"
                />
                Customize
              </label>
            </div>

            {dwellCustom && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 pt-2 border-t border-white/8">
                <RangeField
                  label={`Normal ${platformMeta.feedLabel} Dwell Range`}
                  sublabel={`Watch time per organic ${platformMeta.itemSingular}`}
                  minVal={activeStage.dwell_time.min_seconds ?? config.dwell_time?.min_seconds ?? 3.5}
                  maxVal={activeStage.dwell_time.max_seconds ?? config.dwell_time?.max_seconds ?? 12.0}
                  step={0.5}
                  minLimit={1}
                  maxLimit={60}
                  unit="s"
                  badgeColor="indigo"
                  onChange={(min, max) =>
                    updateStage(selectedStageId, (prev) => ({
                      ...prev,
                      dwell_time: {
                        ...prev.dwell_time,
                        min_seconds: min,
                        max_seconds: max,
                      },
                    }))
                  }
                />
                <RangeField
                  label="Niche Match Dwell Multiplier"
                  sublabel="Longer watch time when feed content matches your niche"
                  minVal={
                    activeStage.dwell_time.niche_match_multiplier_min ??
                    config.dwell_time?.niche_match_multiplier_min ??
                    1.8
                  }
                  maxVal={
                    activeStage.dwell_time.niche_match_multiplier_max ??
                    config.dwell_time?.niche_match_multiplier_max ??
                    2.8
                  }
                  step={0.1}
                  minLimit={1.0}
                  maxLimit={4.0}
                  unit="x"
                  badgeColor="cyan"
                  onChange={(min, max) =>
                    updateStage(selectedStageId, (prev) => ({
                      ...prev,
                      dwell_time: {
                        ...prev.dwell_time,
                        niche_match_multiplier_min: min,
                        niche_match_multiplier_max: max,
                        niche_match_multiplier: Number(((min + max) / 2).toFixed(2)),
                      },
                    }))
                  }
                />
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
