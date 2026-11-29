import {
  Calendar,
  CheckCircle2,
  Clock,
  Heart,
  MessageCircle,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Sliders,
  Sparkles,
  UserPlus,
  Zap,
} from 'lucide-react';
import {
  STRATEGY_PRESETS,
  detectActivePreset,
  type StrategyPreset,
} from '../../config/presets';
import type {
  AccountProfile,
  DeviceRecord,
  WarmingStageConfig,
  WarmingStageId,
  WarmingStageInfo,
} from '../../types';
import { getPlatformMeta, type PlatformMeta } from '../../utils/platform';
import { Accordion } from '../ui/Accordion';
import { RangeField } from '../ui/RangeField';
import { WarmingStagesEditor } from './WarmingStagesEditor';

interface StrategyAndSafetyTabProps {
  config: any;
  isDirty: boolean;
  isSaving: boolean;
  account: AccountProfile | null;
  device: DeviceRecord | null;
  platformMeta: PlatformMeta;
  warmingStage: WarmingStageInfo | null;
  onChangeConfig: (next: any) => void;
  onSaveConfig: () => Promise<void>;
  onDiscardChanges: () => void;
  onSaveStagesAsDefault: (
    stages: Record<WarmingStageId, WarmingStageConfig>,
    applyToAll: boolean
  ) => Promise<void>;
  onResetStagesToDefaults: () => Promise<void>;
}

const DEFAULT_WINDOWS: Array<{ key: string; label: string; defaultStart: string; defaultEnd: string }> = [
  { key: 'morning', label: 'Morning', defaultStart: '08:30', defaultEnd: '10:15' },
  { key: 'afternoon', label: 'Afternoon', defaultStart: '12:45', defaultEnd: '14:30' },
  { key: 'evening', label: 'Evening', defaultStart: '19:30', defaultEnd: '22:15' },
];

export function StrategyAndSafetyTab({
  config,
  isDirty,
  isSaving,
  account,
  device,
  platformMeta,
  warmingStage,
  onChangeConfig,
  onSaveConfig,
  onDiscardChanges,
  onSaveStagesAsDefault,
  onResetStagesToDefaults,
}: StrategyAndSafetyTabProps) {
  if (!config) return null;

  const activePreset = detectActivePreset(config);
  const windows: Record<string, [string, string]> = config.scheduler?.windows || {};

  const applyPreset = (preset: StrategyPreset) => {
    const next = {
      ...config,
      dwell_time: { ...config.dwell_time, ...preset.patch.dwell_time },
      probabilities: { ...config.probabilities, ...preset.patch.probabilities },
      follow: { ...config.follow, ...preset.patch.follow },
      safety: { ...config.safety, ...preset.patch.safety },
      scheduler: { ...config.scheduler, ...preset.patch.scheduler },
    };
    if (!platformMeta.supportsFavorites) {
      next.safety.max_daily_favorites = 0;
      next.probabilities.favorite_base_min = 0;
      next.probabilities.favorite_base_max = 0;
      next.probabilities.favorite_base = 0;
      next.probabilities.favorite_niche_min = 0;
      next.probabilities.favorite_niche_max = 0;
      next.probabilities.favorite_niche = 0;
    }
    onChangeConfig(next);
  };

  const toggleWindow = (winKey: string, defaultStart: string, defaultEnd: string, enabled: boolean) => {
    const nextWindows = { ...windows };
    if (enabled) {
      nextWindows[winKey] = [defaultStart, defaultEnd];
    } else {
      delete nextWindows[winKey];
    }
    onChangeConfig({
      ...config,
      scheduler: {
        ...config.scheduler,
        sessions_per_day: Object.keys(nextWindows).length,
        windows: nextWindows,
      },
    });
  };

  const updateWindowTime = (winKey: string, idx: 0 | 1, value: string) => {
    const current = windows[winKey] || ['09:00', '10:30'];
    const updatedPair: [string, string] = idx === 0 ? [value, current[1]] : [current[0], value];
    onChangeConfig({
      ...config,
      scheduler: {
        ...config.scheduler,
        windows: {
          ...windows,
          [winKey]: updatedPair,
        },
      },
    });
  };

  return (
    <div className="space-y-5 pb-20">
      {/* 1. One-Click Warming Strategy Presets */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xs font-semibold text-white flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-indigo-400" />
              Warming Strategy Preset
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Pick a proven profile for {account ? `@${account.handle}` : 'your account'} — no manual tuning required.
            </p>
          </div>
          {activePreset === 'custom' && (
            <span className="px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/[0.06] text-slate-300 border border-white/10">
              Custom Settings
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {STRATEGY_PRESETS.map((preset) => {
            const selected = activePreset === preset.id;
            const ringClasses =
              preset.accent === 'emerald'
                ? 'border-emerald-500/50 bg-emerald-500/10'
                : preset.accent === 'amber'
                ? 'border-amber-500/50 bg-amber-500/10'
                : 'border-indigo-500/50 bg-indigo-500/10';
            const badgeClasses =
              preset.accent === 'emerald'
                ? 'bg-emerald-500/20 text-emerald-300'
                : preset.accent === 'amber'
                ? 'bg-amber-500/20 text-amber-300'
                : 'bg-indigo-500/20 text-indigo-300';

            return (
              <button
                key={preset.id}
                type="button"
                onClick={() => applyPreset(preset)}
                className={`p-3.5 rounded-xl border text-left transition cursor-pointer flex flex-col justify-between gap-2 ${
                  selected
                    ? `${ringClasses} shadow-sm`
                    : 'bg-white/[0.02] border-white/8 hover:border-white/20'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-white">{preset.name}</span>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${badgeClasses}`}>
                      {preset.badge}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-400 mt-1.5 leading-relaxed">
                    {preset.description}
                  </p>
                </div>
                <div className="pt-2 border-t border-white/6 flex items-center justify-between text-[11px] text-slate-300 tabular-nums">
                  <span>{preset.patch.safety.max_daily_videos}/day cap</span>
                  <span>{preset.patch.scheduler.sessions_per_day}x daily</span>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* 1.5. Configurable 3-Stage Warming Parameters */}
      <WarmingStagesEditor
        config={config}
        account={account}
        platformMeta={platformMeta}
        warmingStage={warmingStage}
        onChangeConfig={onChangeConfig}
        onSaveStagesAsDefault={onSaveStagesAsDefault}
        onResetStagesToDefaults={onResetStagesToDefaults}
      />

      {/* 2. Daily Safety Limits (Editable) */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xs font-semibold text-white flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              Daily Safety Limits ({platformMeta.label})
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Hard daily caps automatically stop warming before activity looks unnatural.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1.5">
            <span className="text-[11px] text-slate-400 font-medium">
              Max {platformMeta.itemLabel} / day
            </span>
            <input
              type="number"
              min={10}
              max={400}
              value={config.safety?.max_daily_videos ?? platformMeta.defaultMaxVideos}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  safety: { ...config.safety, max_daily_videos: Math.max(10, Number(e.target.value) || 0) },
                })
              }
              className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-sm font-semibold text-white tabular-nums outline-none focus:border-emerald-500"
            />
          </label>

          <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1.5">
            <span className="text-[11px] text-slate-400 font-medium">Max Likes / day</span>
            <input
              type="number"
              min={0}
              max={150}
              value={config.safety?.max_daily_likes ?? 30}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  safety: { ...config.safety, max_daily_likes: Math.max(0, Number(e.target.value) || 0) },
                })
              }
              className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-sm font-semibold text-white tabular-nums outline-none focus:border-emerald-500"
            />
          </label>

          <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1.5">
            <span className="text-[11px] text-slate-400 font-medium">Max Follows / day</span>
            <input
              type="number"
              min={0}
              max={60}
              value={config.safety?.max_daily_follows ?? 10}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  safety: { ...config.safety, max_daily_follows: Math.max(0, Number(e.target.value) || 0) },
                })
              }
              className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-sm font-semibold text-white tabular-nums outline-none focus:border-emerald-500"
            />
          </label>

          {platformMeta.supportsFavorites && (
            <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1.5">
              <span className="text-[11px] text-slate-400 font-medium">
                Max {platformMeta.bookmarkLabel} / day
              </span>
              <input
                type="number"
                min={0}
                max={80}
                value={config.safety?.max_daily_favorites ?? 12}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    safety: { ...config.safety, max_daily_favorites: Math.max(0, Number(e.target.value) || 0) },
                  })
                }
                className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-sm font-semibold text-white tabular-nums outline-none focus:border-emerald-500"
              />
            </label>
          )}
        </div>

        <div className="flex flex-wrap gap-4 pt-2 border-t border-white/8 text-xs text-slate-300">
          <label className="inline-flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={config.safety?.auto_pause_on_captcha ?? true}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  safety: { ...config.safety, auto_pause_on_captcha: e.target.checked },
                })
              }
              className="accent-emerald-500 rounded"
            />
            Auto-pause on security challenge
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={config.safety?.play_sound_on_alert ?? true}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  safety: { ...config.safety, play_sound_on_alert: e.target.checked },
                })
              }
              className="accent-emerald-500 rounded"
            />
            Play sound alert
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={config.safety?.macos_notification ?? true}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  safety: { ...config.safety, macos_notification: e.target.checked },
                })
              }
              className="accent-emerald-500 rounded"
            />
            macOS desktop notification
          </label>
        </div>
      </div>

      {/* 3. Editable Autonomous Daily Schedule */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h2 className="text-xs font-semibold text-white flex items-center gap-2">
              <Calendar className="w-4 h-4 text-cyan-400" />
              Autonomous Daily Schedule
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Runs hands-free daily sessions with randomized start times and 10–15 min cooldowns between accounts.
            </p>
          </div>

          <label className="relative inline-flex items-center cursor-pointer flex-shrink-0">
            <input
              type="checkbox"
              aria-label="Enable Daily Schedule"
              checked={config.scheduler?.enabled ?? false}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  scheduler: { ...config.scheduler, enabled: e.target.checked },
                })
              }
              className="sr-only peer"
            />
            <div className="w-10 h-5 bg-slate-700 rounded-full peer peer-checked:after:translate-x-5 after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-emerald-500" />
          </label>
        </div>

        {/* Duration & Jitter */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1">
            <span className="text-[11px] text-slate-400">Min Session (min)</span>
            <input
              type="number"
              min={5}
              max={60}
              value={config.scheduler?.session_duration_min ?? 12}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  scheduler: { ...config.scheduler, session_duration_min: Number(e.target.value) || 12 },
                })
              }
              className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white tabular-nums outline-none focus:border-cyan-500"
            />
          </label>
          <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1">
            <span className="text-[11px] text-slate-400">Max Session (min)</span>
            <input
              type="number"
              min={5}
              max={90}
              value={config.scheduler?.session_duration_max ?? 24}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  scheduler: { ...config.scheduler, session_duration_max: Number(e.target.value) || 24 },
                })
              }
              className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white tabular-nums outline-none focus:border-cyan-500"
            />
          </label>
          <label className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex flex-col gap-1">
            <span className="text-[11px] text-slate-400">Start Jitter (± min)</span>
            <input
              type="number"
              min={0}
              max={60}
              value={config.scheduler?.start_jitter_minutes ?? 20}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  scheduler: { ...config.scheduler, start_jitter_minutes: Number(e.target.value) || 0 },
                })
              }
              className="bg-[#0b0d14] border border-white/12 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white tabular-nums outline-none focus:border-cyan-500"
            />
          </label>
        </div>

        {/* Time Windows */}
        <div className="space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Daily Time Windows
          </div>
          {DEFAULT_WINDOWS.map((w) => {
            const pair = windows[w.key];
            const isEnabled = Boolean(pair);
            return (
              <div
                key={w.key}
                className={`p-3 rounded-xl border flex flex-wrap items-center justify-between gap-3 transition ${
                  isEnabled
                    ? 'bg-white/[0.03] border-white/10'
                    : 'bg-white/[0.01] border-white/6 opacity-60'
                }`}
              >
                <label className="flex items-center gap-2.5 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={isEnabled}
                    onChange={(e) => toggleWindow(w.key, w.defaultStart, w.defaultEnd, e.target.checked)}
                    className="accent-cyan-500 rounded cursor-pointer"
                  />
                  <span className="text-xs font-semibold text-slate-100">{w.label}</span>
                </label>

                {isEnabled && (
                  <div className="flex items-center gap-2 text-xs">
                    <input
                      type="time"
                      value={pair[0]}
                      onChange={(e) => updateWindowTime(w.key, 0, e.target.value)}
                      className="bg-[#0b0d14] border border-white/12 rounded-lg px-2 py-1 text-xs text-slate-200 tabular-nums outline-none focus:border-cyan-500"
                    />
                    <span className="text-slate-500">to</span>
                    <input
                      type="time"
                      value={pair[1]}
                      onChange={(e) => updateWindowTime(w.key, 1, e.target.value)}
                      className="bg-[#0b0d14] border border-white/12 rounded-lg px-2 py-1 text-xs text-slate-200 tabular-nums outline-none focus:border-cyan-500"
                    />
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Today's Generated Slots Preview */}
        <div className="pt-3 border-t border-white/8 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Today&apos;s Planned Sessions ({device?.scheduler?.upcoming?.length || 0})
            </span>
          </div>
          {(device?.scheduler?.upcoming || []).length > 0 ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {device!.scheduler!.upcoming.map((slot, idx) => {
                const slotMeta = getPlatformMeta(slot.platform);
                return (
                  <div
                    key={`${slot.account_id}-${slot.window}-${idx}`}
                    className="px-3 py-2 rounded-xl bg-[#0c0e15] border border-white/8 flex items-center justify-between gap-2 text-xs"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`px-1.5 py-0.5 rounded text-[9px] font-bold border ${slotMeta.badgeClasses}`}>
                        {slotMeta.badge}
                      </span>
                      <div className="min-w-0">
                        <div className="font-medium text-slate-200 capitalize truncate">
                          {slot.window} · @{slot.account_handle}
                        </div>
                        <div className="text-[11px] text-slate-400 tabular-nums">
                          {slot.start_time} · {slot.duration_minutes}m
                        </div>
                      </div>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                        slot.executed
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : 'bg-white/[0.06] text-slate-300'
                      }`}
                    >
                      {slot.executed ? 'Done' : 'Queued'}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-xs text-slate-500 py-2">
              No upcoming slots scheduled today. Enable the scheduler above and save to generate a plan.
            </p>
          )}
        </div>
      </div>

      {/* 4. Advanced Biometric & Probability Tuning (Collapsed by Default) */}
      <Accordion
        title="Advanced: Account Baseline Dwell & Engagement"
        subtitle="Baseline watch durations, like/save probabilities, and comment behavior inherited by warming stages without custom overrides"
        badge={
          <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-white/[0.05] text-slate-300 border border-white/10 inline-flex items-center gap-1">
            <Sliders className="w-3 h-3" /> Power Controls
          </span>
        }
      >
        {/* Dwell Times */}
        <div className="space-y-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-indigo-400" />
            Watch Duration ({platformMeta.feedLabel})
          </div>
          <RangeField
            label={`Normal ${platformMeta.feedLabel} Dwell Range`}
            sublabel={`Randomly sampled watch time per ${platformMeta.itemSingular}`}
            minVal={config.dwell_time?.min_seconds ?? 3.5}
            maxVal={config.dwell_time?.max_seconds ?? 12.0}
            step={0.5}
            minLimit={1}
            maxLimit={60}
            unit="s"
            badgeColor="indigo"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                dwell_time: { ...config.dwell_time, min_seconds: min, max_seconds: max },
              })
            }
          />
          <RangeField
            label="Niche Match Dwell Multiplier"
            sublabel="Longer watch time when content matches your niche"
            minVal={config.dwell_time?.niche_match_multiplier_min ?? 1.8}
            maxVal={config.dwell_time?.niche_match_multiplier_max ?? 2.8}
            step={0.1}
            minLimit={1.0}
            maxLimit={4.0}
            unit="x"
            badgeColor="cyan"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                dwell_time: {
                  ...config.dwell_time,
                  niche_match_multiplier_min: min,
                  niche_match_multiplier_max: max,
                  niche_match_multiplier: Number(((min + max) / 2).toFixed(2)),
                },
              })
            }
          />
          <RangeField
            label="Sponsored / Ad Fast-Skip"
            sublabel="Quickly swipe past ads and promotions"
            minVal={config.dwell_time?.ad_skip_min_seconds ?? 0.8}
            maxVal={config.dwell_time?.ad_skip_max_seconds ?? 1.8}
            step={0.1}
            minLimit={0.3}
            maxLimit={4.0}
            unit="s"
            badgeColor="emerald"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                dwell_time: {
                  ...config.dwell_time,
                  ad_skip_min_seconds: min,
                  ad_skip_max_seconds: max,
                  ad_skip_seconds: Number(((min + max) / 2).toFixed(2)),
                },
              })
            }
          />
        </div>

        {/* Likes & Saves */}
        <div className="space-y-3 pt-3 border-t border-white/8">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Heart className="w-3.5 h-3.5 text-rose-400" />
            Like {platformMeta.supportsFavorites ? `& ${platformMeta.bookmarkLabel} ` : ''}Rates
          </div>
          <RangeField
            label="Base Like Rate"
            sublabel={`General ${platformMeta.feedLabel} content`}
            minVal={config.probabilities?.like_base_min ?? 0.05}
            maxVal={config.probabilities?.like_base_max ?? 0.15}
            step={0.01}
            minLimit={0}
            maxLimit={0.5}
            isPercent
            badgeColor="rose"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                probabilities: {
                  ...config.probabilities,
                  like_base_min: min,
                  like_base_max: max,
                  like_base: Number(((min + max) / 2).toFixed(2)),
                },
              })
            }
          />
          <RangeField
            label="Niche Like Rate"
            sublabel="Higher organic engagement on target niche content"
            minVal={config.probabilities?.like_niche_min ?? 0.35}
            maxVal={config.probabilities?.like_niche_max ?? 0.55}
            step={0.01}
            minLimit={0.05}
            maxLimit={0.9}
            isPercent
            badgeColor="rose"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                probabilities: {
                  ...config.probabilities,
                  like_niche_min: min,
                  like_niche_max: max,
                  like_niche: Number(((min + max) / 2).toFixed(2)),
                },
              })
            }
          />
          {platformMeta.supportsFavorites && (
            <RangeField
              label={`Niche ${platformMeta.bookmarkLabel} Rate`}
              sublabel="High-intent save signal on matched niche content"
              minVal={config.probabilities?.favorite_niche_min ?? 0.12}
              maxVal={config.probabilities?.favorite_niche_max ?? 0.22}
              step={0.01}
              minLimit={0}
              maxLimit={0.6}
              isPercent
              badgeColor="amber"
              onChange={(min, max) =>
                onChangeConfig({
                  ...config,
                  probabilities: {
                    ...config.probabilities,
                    favorite_niche_min: min,
                    favorite_niche_max: max,
                    favorite_niche: Number(((min + max) / 2).toFixed(2)),
                  },
                })
              }
            />
          )}
        </div>

        {/* Comments & Follows */}
        <div className="space-y-3 pt-3 border-t border-white/8">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <MessageCircle className="w-3.5 h-3.5 text-indigo-400" />
            Comments &amp; Creator Follows
          </div>
          <RangeField
            label="Niche Comment Sheet Open Rate"
            sublabel="Briefly browse comments on niche content"
            minVal={config.probabilities?.comment_drawer_niche_min ?? 0.06}
            maxVal={config.probabilities?.comment_drawer_niche_max ?? 0.15}
            step={0.01}
            minLimit={0}
            maxLimit={0.4}
            isPercent
            badgeColor="indigo"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                probabilities: {
                  ...config.probabilities,
                  comment_drawer_niche_min: min,
                  comment_drawer_niche_max: max,
                  comment_drawer_view_niche: Number(((min + max) / 2).toFixed(2)),
                },
              })
            }
          />
          <div className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200 inline-flex items-center gap-1.5">
              <UserPlus className="w-3.5 h-3.5 text-emerald-400" />
              Auto-Follow Niche Creators
            </span>
            <input
              type="checkbox"
              checked={config.follow?.enabled ?? true}
              onChange={(e) =>
                onChangeConfig({
                  ...config,
                  follow: { ...config.follow, enabled: e.target.checked },
                })
              }
              className="accent-emerald-500 rounded cursor-pointer"
            />
          </div>
          <RangeField
            label="Follows per Session"
            sublabel="Randomly sampled creator follow quota per session"
            minVal={config.follow?.follows_per_session_min ?? 1}
            maxVal={config.follow?.follows_per_session_max ?? 3}
            step={1}
            minLimit={0}
            maxLimit={10}
            unit=" follows"
            badgeColor="emerald"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                follow: {
                  ...config.follow,
                  follows_per_session_min: min,
                  follows_per_session_max: max,
                },
              })
            }
          />
        </div>

        {/* Biometric Pauses */}
        <div className="space-y-3 pt-3 border-t border-white/8">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Zap className="w-3.5 h-3.5 text-cyan-400" />
            Human Pauses &amp; Micro-Gestures
          </div>
          <RangeField
            label="Post-Swipe Settle Pause"
            sublabel="Natural eye adjustment delay after swiping"
            minVal={config.probabilities?.post_swipe_pause_min_sec ?? 0.8}
            maxVal={config.probabilities?.post_swipe_pause_max_sec ?? 1.8}
            step={0.1}
            minLimit={0.3}
            maxLimit={4.0}
            unit="s"
            badgeColor="cyan"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                probabilities: {
                  ...config.probabilities,
                  post_swipe_pause_min_sec: min,
                  post_swipe_pause_max_sec: max,
                },
              })
            }
          />
          <RangeField
            label="Rewatch Swipe-Back Chance"
            sublabel="Occasional scroll back to rewatch a previous item"
            minVal={config.probabilities?.rewatch_swipe_back_min ?? 0.02}
            maxVal={config.probabilities?.rewatch_swipe_back_max ?? 0.06}
            step={0.005}
            minLimit={0}
            maxLimit={0.15}
            isPercent
            badgeColor="cyan"
            onChange={(min, max) =>
              onChangeConfig({
                ...config,
                probabilities: {
                  ...config.probabilities,
                  rewatch_swipe_back_min: min,
                  rewatch_swipe_back_max: max,
                  rewatch_swipe_back: Number(((min + max) / 2).toFixed(3)),
                },
              })
            }
          />
        </div>
      </Accordion>

      {/* Sticky Unsaved Changes Bar */}
      {isDirty && (
        <div className="sticky bottom-4 z-20 mx-auto max-w-2xl px-4 py-3 rounded-2xl bg-[#161926]/95 backdrop-blur-md border border-indigo-500/40 shadow-2xl shadow-black/70 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-slate-100">
            <CheckCircle2 className="w-4 h-4 text-indigo-400 flex-shrink-0" />
            <span>
              You have unsaved changes for{' '}
              <strong className="text-white">
                {account ? `@${account.handle}` : 'default settings'}
              </strong>
              .
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onDiscardChanges}
              disabled={isSaving}
              className="px-3 py-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-slate-200 border border-white/10 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" /> Discard
            </button>
            <button
              type="button"
              onClick={onSaveConfig}
              disabled={isSaving}
              className="px-4 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-md shadow-indigo-600/25 cursor-pointer disabled:opacity-50"
            >
              {isSaving ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" /> Saving...
                </>
              ) : (
                <>
                  <Save className="w-3.5 h-3.5" /> Save Changes
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
