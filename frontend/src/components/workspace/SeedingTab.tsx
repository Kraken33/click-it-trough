import { useState } from 'react';
import {
  BookMarked,
  Check,
  Copy,
  Download,
  FolderPlus,
  Key,
  Layers,
  Link2,
  Play,
  RefreshCw,
  Search,
  Sliders,
  Sparkles,
  Square,
  Unlink,
  X,
} from 'lucide-react';
import { STARTER_NICHE_PACKS, type StarterNichePack } from '../../config/starterPacks';
import { STAGE_ORDER, formatFollowSummary, resolveStagesMap } from '../../config/warmingStages';
import type { AccountProfile, SeedProfile, SessionStats, WarmingStageInfo } from '../../types';
import { parseBulkInput } from '../../utils/bulkInput';
import type { PlatformMeta } from '../../utils/platform';
import { Accordion } from '../ui/Accordion';

interface SeedingTabProps {
  config: any;
  stats: SessionStats;
  account: AccountProfile | null;
  platformMeta: PlatformMeta;
  warmingStage: WarmingStageInfo | null;
  seedProfiles: SeedProfile[];
  activeSeedProfile: SeedProfile | null;
  activeSeedSource: 'profile' | 'custom' | 'global';
  isUpdatingSeedProfile: boolean;
  isSearching: boolean;
  activeSearchTerm: string | null;
  aiState: {
    scope: 'last_1' | 'last_5' | 'last_10' | 'all';
    apiKey: string;
    model: string;
    isGenerating: boolean;
    isExporting: boolean;
    copiedPrompt: boolean;
    error: string | null;
  };
  onUpdateConfigAndSave: (updated: any) => void;
  onOpenStageConfig?: () => void;
  onAssignSeedProfile: (profileId: string, mode?: 'link' | 'detach_keep' | 'use_global' | 'custom') => void;
  onSaveSeedsAsProfile: (name: string) => Promise<void>;
  onOpenNicheLibrary: (profileId?: string) => void;
  onInstallStarterPack: (pack: StarterNichePack) => Promise<void>;
  onAddSeedTerms: (rawInput: string) => void;
  onRemoveSeedTerm: (term: string) => void;
  onClearAllSeedTerms: () => void;
  onTriggerSearch: (term?: string) => void;
  onStop: () => void;
  onAddKeywords: (rawInput: string) => void;
  onRemoveKeyword: (kw: string) => void;
  onClearAllKeywords: () => void;
  onAiScopeChange: (scope: 'last_1' | 'last_5' | 'last_10' | 'all') => void;
  onAiKeyChange: (key: string) => void;
  onAiModelChange: (model: string) => void;
  onCopyLlmPrompt: () => void;
  onDownloadLlmPromptJson: () => void;
  onGenerateWithAi: () => void;
  onClearAiError: () => void;
}

export function SeedingTab({
  config,
  stats,
  account,
  platformMeta,
  warmingStage,
  seedProfiles,
  activeSeedProfile,
  activeSeedSource,
  isUpdatingSeedProfile,
  isSearching,
  activeSearchTerm,
  aiState,
  onUpdateConfigAndSave,
  onOpenStageConfig,
  onAssignSeedProfile,
  onSaveSeedsAsProfile,
  onOpenNicheLibrary,
  onInstallStarterPack,
  onAddSeedTerms,
  onRemoveSeedTerm,
  onClearAllSeedTerms,
  onTriggerSearch,
  onStop,
  onAddKeywords,
  onRemoveKeyword,
  onClearAllKeywords,
  onAiScopeChange,
  onAiKeyChange,
  onAiModelChange,
  onCopyLlmPrompt,
  onDownloadLlmPromptJson,
  onGenerateWithAi,
  onClearAiError,
}: SeedingTabProps) {
  const [newSeedTerm, setNewSeedTerm] = useState('');
  const [newKeyword, setNewKeyword] = useState('');
  const [showQuickSave, setShowQuickSave] = useState(false);
  const [quickProfileName, setQuickProfileName] = useState('');
  const [showAiKeyInput, setShowAiKeyInput] = useState(false);
  const [installingPackId, setInstallingPackId] = useState<string | null>(null);

  if (!config) return null;

  const seedTerms: string[] = config.niche?.seed_terms || [];
  const targetKeywords: string[] = config.niche?.target_keywords || [];
  const stagesMap = resolveStagesMap(config);
  const activeStageKey =
    warmingStage?.stage_id && STAGE_ORDER.includes(warmingStage.stage_id as any)
      ? (warmingStage.stage_id as keyof typeof stagesMap)
      : 'stage_1_seed';
  const activeStageCfg = stagesMap[activeStageKey];
  const bulkSeedCount = parseBulkInput(newSeedTerm, false).length;
  const bulkKwCount = parseBulkInput(newKeyword, true).length;

  const handleQuickSave = async () => {
    if (!quickProfileName.trim()) return;
    await onSaveSeedsAsProfile(quickProfileName.trim());
    setQuickProfileName('');
    setShowQuickSave(false);
  };

  return (
    <div className="space-y-5">
      {/* Card 1: Warming Stage Mode */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3.5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <Layers className="w-4 h-4 text-cyan-400" />
              <h2 className="text-xs font-semibold text-white">Search-First Warming Stage</h2>
              <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                {warmingStage?.label || 'Stage 1: Cold Seed'}
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-1">
              Trains the {platformMeta.label} algorithm by searching your niche seeds deeply, then gradually shifting toward organic {platformMeta.feedLabel} browsing.
            </p>
          </div>
          <div className="text-right tabular-nums">
            <div className="text-xs font-semibold text-cyan-300">
              {warmingStage?.search_ratio_percent ?? Math.round(activeStageCfg.search_time_ratio * 100)}% Search /{' '}
              {warmingStage?.fyp_ratio_percent ?? 100 - Math.round(activeStageCfg.search_time_ratio * 100)}% {platformMeta.feedLabel}
            </div>
            <div className="text-[11px] text-slate-400 mt-0.5">
              {warmingStage?.completed_sessions ?? 0} completed session(s) ·{' '}
              <span className="text-emerald-300/90">
                {formatFollowSummary(activeStageCfg, platformMeta.followPluralLabel.toLowerCase())}
              </span>
            </div>
          </div>
        </div>

        <div className="w-full h-2 bg-white/[0.06] rounded-full overflow-hidden flex">
          <div
            className="h-full bg-gradient-to-r from-cyan-500 to-indigo-500 transition-all"
            style={{
              width: `${warmingStage?.search_ratio_percent ?? Math.round(activeStageCfg.search_time_ratio * 100)}%`,
            }}
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-white/8">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-xs text-slate-400">
              Stage Progression {account ? `(@${account.handle})` : ''}
            </span>
            {onOpenStageConfig && (
              <button
                type="button"
                onClick={onOpenStageConfig}
                className="px-2 py-0.5 rounded-lg bg-cyan-500/12 hover:bg-cyan-500/20 text-cyan-200 border border-cyan-500/30 text-[11px] font-medium inline-flex items-center gap-1 transition cursor-pointer"
              >
                <Sliders className="w-3 h-3" /> Configure Stages
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {[
              { id: 'auto', label: 'Auto' },
              ...STAGE_ORDER.map((sid, idx) => {
                const sp = Math.round(stagesMap[sid].search_time_ratio * 100);
                return {
                  id: sid,
                  label: `Stage ${idx + 1} (${sp}/${100 - sp})`,
                };
              }),
            ].map((opt) => {
              const active = (config.warming?.stage_override || 'auto') === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() =>
                    onUpdateConfigAndSave({
                      ...config,
                      warming: { ...config.warming, mode: 'search_first', stage_override: opt.id },
                    })
                  }
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-medium border transition cursor-pointer ${
                    active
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
      </div>

      {/* Card 2: Niche Pack / Seed Profile Linker */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 flex-wrap">
            <BookMarked className="w-4 h-4 text-indigo-400" />
            <h2 className="text-xs font-semibold text-white">Active Niche Pack</h2>
            {activeSeedProfile ? (
              <span className="px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 text-[11px] font-medium inline-flex items-center gap-1">
                <Link2 className="w-3 h-3" />
                Linked · {activeSeedProfile.account_count} account(s)
              </span>
            ) : activeSeedSource === 'custom' ? (
              <span className="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 text-[11px] font-medium">
                Custom Account Seeds
              </span>
            ) : (
              <span className="px-2 py-0.5 rounded-full bg-white/[0.06] text-slate-300 border border-white/10 text-[11px] font-medium">
                Default Seeds
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {!activeSeedProfile && seedTerms.length > 0 && account && (
              <button
                type="button"
                onClick={() => setShowQuickSave((v) => !v)}
                className="px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-200 border border-indigo-500/30 text-[11px] font-medium inline-flex items-center gap-1 transition cursor-pointer"
              >
                <FolderPlus className="w-3 h-3" /> Save as Pack
              </button>
            )}
            <button
              type="button"
              onClick={() => onOpenNicheLibrary(activeSeedProfile?.profile_id)}
              className="px-2.5 py-1 rounded-lg bg-white/[0.04] hover:bg-white/[0.08] text-slate-200 border border-white/10 text-[11px] font-medium transition cursor-pointer"
            >
              Manage Packs ({seedProfiles.length})
            </button>
          </div>
        </div>

        {account && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select Niche Pack"
              value={
                activeSeedProfile
                  ? activeSeedProfile.profile_id
                  : activeSeedSource === 'custom'
                  ? '__custom__'
                  : '__global__'
              }
              disabled={isUpdatingSeedProfile}
              onChange={(e) => {
                const val = e.target.value;
                if (val === '__global__') {
                  onAssignSeedProfile('', 'use_global');
                } else if (val === '__custom__') {
                  onAssignSeedProfile('', activeSeedProfile ? 'detach_keep' : 'custom');
                } else {
                  onAssignSeedProfile(val, 'link');
                }
              }}
              className="flex-1 min-w-[220px] bg-[#0b0d14] border border-white/10 rounded-xl px-3 py-2 text-xs text-slate-100 outline-none focus:border-indigo-500"
            >
              <option value="__global__">Workspace Default Seeds</option>
              <option value="__custom__">
                {activeSeedProfile ? 'Detach to Custom Account Seeds' : 'Custom Account-Specific Seeds'}
              </option>
              {seedProfiles.length > 0 && (
                <optgroup label="Saved Niche Packs">
                  {seedProfiles.map((sp) => (
                    <option key={sp.profile_id} value={sp.profile_id}>
                      {sp.name} ({sp.seed_terms.length} seeds)
                    </option>
                  ))}
                </optgroup>
              )}
            </select>

            {activeSeedProfile && (
              <button
                type="button"
                disabled={isUpdatingSeedProfile}
                onClick={() => onAssignSeedProfile('', 'detach_keep')}
                className="px-3 py-2 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] text-amber-300 border border-amber-500/30 text-xs font-medium inline-flex items-center gap-1.5 transition cursor-pointer"
              >
                <Unlink className="w-3.5 h-3.5" /> Detach
              </button>
            )}
          </div>
        )}

        {showQuickSave && !activeSeedProfile && (
          <div className="flex items-center gap-2 pt-2 border-t border-white/8">
            <input
              type="text"
              value={quickProfileName}
              onChange={(e) => setQuickProfileName(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleQuickSave()}
              placeholder="New pack name (e.g. Fitness Creator)"
              className="flex-1 bg-[#0b0d14] border border-white/12 rounded-xl px-3 py-1.5 text-xs text-white outline-none focus:border-indigo-500"
            />
            <button
              type="button"
              disabled={!quickProfileName.trim() || isUpdatingSeedProfile}
              onClick={handleQuickSave}
              className="px-3 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              Save &amp; Link
            </button>
          </div>
        )}

        {/* Quick 1-Click Starter Packs */}
        <div className="pt-2 border-t border-white/8 space-y-2">
          <div className="text-[11px] font-medium text-slate-400">
            Quick-start with a curated Niche Pack:
          </div>
          <div className="flex flex-wrap gap-1.5">
            {STARTER_NICHE_PACKS.map((pack) => (
              <button
                key={pack.id}
                type="button"
                disabled={installingPackId !== null}
                onClick={async () => {
                  setInstallingPackId(pack.id);
                  try {
                    await onInstallStarterPack(pack);
                  } finally {
                    setInstallingPackId(null);
                  }
                }}
                className="px-2.5 py-1 rounded-lg bg-white/[0.03] hover:bg-indigo-500/15 text-slate-300 hover:text-indigo-200 border border-white/8 hover:border-indigo-500/35 text-[11px] font-medium transition cursor-pointer disabled:opacity-50"
              >
                {installingPackId === pack.id ? 'Applying...' : `+ ${pack.name}`}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Card 3: Search Seed Terms */}
      <div className="p-4 rounded-2xl bg-[#10121b] border border-white/8 space-y-3.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Search className="w-4 h-4 text-cyan-400" />
            <h2 className="text-xs font-semibold text-white">
              Search Seed Terms ({seedTerms.length})
            </h2>
          </div>
          {seedTerms.length > 0 && (
            <button
              type="button"
              onClick={onClearAllSeedTerms}
              className="text-[11px] text-slate-400 hover:text-rose-400 transition cursor-pointer"
            >
              Clear all
            </button>
          )}
        </div>

        <div className="flex gap-2">
          <input
            type="text"
            placeholder="Add terms separated by commas or #hashtags (e.g. ai tools, startup ideas, web design)"
            value={newSeedTerm}
            onChange={(e) => setNewSeedTerm(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && newSeedTerm.trim()) {
                onAddSeedTerms(newSeedTerm);
                setNewSeedTerm('');
              }
            }}
            className="flex-1 bg-[#0b0d14] border border-white/10 text-slate-100 text-xs rounded-xl px-3 py-2 outline-none focus:border-cyan-500"
          />
          <button
            type="button"
            disabled={bulkSeedCount === 0}
            onClick={() => {
              onAddSeedTerms(newSeedTerm);
              setNewSeedTerm('');
            }}
            className="px-4 py-2 bg-cyan-600 hover:bg-cyan-500 text-white rounded-xl text-xs font-semibold transition whitespace-nowrap disabled:opacity-40 cursor-pointer"
          >
            {bulkSeedCount > 1 ? `Add ${bulkSeedCount}` : 'Add Term'}
          </button>
        </div>

        <div className="flex flex-wrap gap-1.5 max-h-44 overflow-y-auto">
          {seedTerms.length === 0 ? (
            <p className="text-xs text-slate-500 py-3">
              No search seed terms yet. Pick a Starter Niche Pack above or type your own terms.
            </p>
          ) : (
            seedTerms.map((term) => (
              <span
                key={term}
                className="px-2.5 py-1 rounded-lg bg-white/[0.04] text-cyan-200 border border-cyan-500/20 text-xs inline-flex items-center gap-2"
              >
                <Search className="w-3 h-3 text-cyan-400/80" />
                <span>{term}</span>
                <button
                  type="button"
                  title={`Search "${term}" on ${platformMeta.label} now`}
                  onClick={() => onTriggerSearch(term)}
                  disabled={isSearching}
                  className="p-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/30 text-cyan-300 transition cursor-pointer disabled:opacity-40"
                >
                  <Play className="w-2.5 h-2.5 fill-current" />
                </button>
                <button
                  type="button"
                  aria-label={`Remove ${term}`}
                  onClick={() => onRemoveSeedTerm(term)}
                  className="text-slate-500 hover:text-rose-400 transition cursor-pointer"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))
          )}
        </div>

        <div className="pt-3 border-t border-white/8 flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={config.niche?.seed_search_enabled ?? true}
              onChange={(e) =>
                onUpdateConfigAndSave({
                  ...config,
                  niche: { ...config.niche, seed_search_enabled: e.target.checked },
                })
              }
              className="accent-cyan-500 rounded cursor-pointer"
            />
            <span className="text-xs text-slate-200 font-medium">
              Run search seeding blocks automatically during sessions
            </span>
          </label>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onTriggerSearch()}
              disabled={isSearching || seedTerms.length === 0}
              className="px-3.5 py-1.5 rounded-xl bg-cyan-600/20 hover:bg-cyan-600/30 text-cyan-200 border border-cyan-500/35 text-xs font-semibold inline-flex items-center gap-1.5 transition cursor-pointer disabled:opacity-40"
            >
              {isSearching ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                  Seeding ({activeSearchTerm || 'Niche'})...
                </>
              ) : (
                <>
                  <Search className="w-3.5 h-3.5" />
                  Run Search Seed Now
                </>
              )}
            </button>
            {(isSearching || stats.state === 'RUNNING' || stats.state === 'PAUSED') && (
              <button
                type="button"
                onClick={onStop}
                className="px-3 py-1.5 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 border border-rose-500/35 text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
              >
                <Square className="w-3 h-3 fill-current" /> Stop
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Card 4: Collapsible Advanced OCR & AI Tag Expansion */}
      <Accordion
        title="Advanced: On-Screen OCR Keywords & AI Expansion"
        subtitle="Optional per-post caption scanning and AI-powered seed discovery from your session history"
        badge={
          <span
            className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${
              config.warming?.fyp_ocr_enabled
                ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30'
                : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
            }`}
          >
            {config.warming?.fyp_ocr_enabled ? 'Per-Post OCR: ON' : 'Fast Mode Active'}
          </span>
        }
      >
        {/* Per-post OCR Toggle */}
        <div className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex items-center justify-between gap-4">
          <div>
            <span className="text-xs font-semibold text-slate-200">
              Enable Per-{platformMeta.itemSingular} Caption OCR Scanning
            </span>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Keep OFF for faster, natural {platformMeta.feedLabel} browsing. Safety guards and search navigation still run automatically.
            </p>
          </div>
          <label className="relative inline-flex items-center cursor-pointer flex-shrink-0">
            <input
              type="checkbox"
              checked={Boolean(config.warming?.fyp_ocr_enabled)}
              onChange={(e) =>
                onUpdateConfigAndSave({
                  ...config,
                  warming: { ...config.warming, fyp_ocr_enabled: e.target.checked },
                })
              }
              className="sr-only peer"
            />
            <div className="w-9 h-5 bg-slate-700 rounded-full peer peer-checked:after:translate-x-full after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-indigo-600" />
          </label>
        </div>

        {/* Target Keywords */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200">
              Caption OCR Keywords ({targetKeywords.length})
            </span>
            {targetKeywords.length > 0 && (
              <button
                type="button"
                onClick={onClearAllKeywords}
                className="text-[11px] text-slate-400 hover:text-rose-400 cursor-pointer"
              >
                Clear all
              </button>
            )}
          </div>
          <div className="flex gap-2">
            <input
              type="text"
              placeholder="Add keywords (e.g. saas, ai, coding, startup)"
              value={newKeyword}
              onChange={(e) => setNewKeyword(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && newKeyword.trim()) {
                  onAddKeywords(newKeyword);
                  setNewKeyword('');
                }
              }}
              className="flex-1 bg-[#0b0d14] border border-white/10 text-slate-100 text-xs rounded-xl px-3 py-1.5 outline-none focus:border-indigo-500"
            />
            <button
              type="button"
              disabled={bulkKwCount === 0}
              onClick={() => {
                onAddKeywords(newKeyword);
                setNewKeyword('');
              }}
              className="px-3.5 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white rounded-xl text-xs font-semibold cursor-pointer disabled:opacity-40"
            >
              {bulkKwCount > 1 ? `Add ${bulkKwCount}` : 'Add'}
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5 max-h-32 overflow-y-auto">
            {targetKeywords.map((kw) => (
              <span
                key={kw}
                className="px-2 py-0.5 rounded-lg bg-white/[0.04] text-indigo-200 border border-indigo-500/20 text-[11px] inline-flex items-center gap-1.5"
              >
                #{kw}
                <button
                  type="button"
                  aria-label={`Remove ${kw}`}
                  onClick={() => onRemoveKeyword(kw)}
                  className="text-slate-500 hover:text-rose-400 cursor-pointer"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
        </div>

        {/* AI Niche Expansion */}
        <div className="p-3.5 rounded-xl bg-purple-500/8 border border-purple-500/25 space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="text-xs font-semibold text-white inline-flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-purple-400" />
                AI Niche Discovery
              </div>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Analyze captions from recent sessions to discover fresh search seeds.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowAiKeyInput((v) => !v)}
              className="px-2.5 py-1 rounded-lg bg-white/[0.05] hover:bg-white/[0.1] text-slate-300 border border-white/10 text-[11px] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <Key className="w-3 h-3 text-purple-400" />
              {aiState.apiKey ? 'Key Saved' : 'OpenAI Key'}
            </button>
          </div>

          {showAiKeyInput && (
            <div className="flex gap-2">
              <input
                type="password"
                placeholder="sk-proj-..."
                value={aiState.apiKey}
                onChange={(e) => onAiKeyChange(e.target.value)}
                className="flex-1 bg-[#0b0d14] border border-white/12 text-slate-200 text-xs rounded-xl px-3 py-1.5 outline-none focus:border-purple-500"
              />
              <select
                value={aiState.model}
                onChange={(e) => onAiModelChange(e.target.value)}
                className="bg-[#0b0d14] border border-white/12 text-slate-200 text-xs rounded-xl px-2.5 py-1.5 outline-none"
              >
                <option value="gpt-4o-mini">gpt-4o-mini</option>
                <option value="gpt-4o">gpt-4o</option>
              </select>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <select
              aria-label="History scope"
              value={aiState.scope}
              onChange={(e) => onAiScopeChange(e.target.value as any)}
              className="bg-[#0b0d14] border border-white/10 text-slate-200 text-xs rounded-xl px-2.5 py-1.5 outline-none"
            >
              <option value="last_1">Last Session</option>
              <option value="last_5">Last 5 Sessions</option>
              <option value="last_10">Last 10 Sessions</option>
              <option value="all">All History</option>
            </select>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onCopyLlmPrompt}
                disabled={aiState.isExporting}
                className="px-2.5 py-1.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] text-slate-200 border border-white/10 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
              >
                {aiState.copiedPrompt ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-emerald-400" /> Copied
                  </>
                ) : (
                  <>
                    <Copy className="w-3.5 h-3.5 text-slate-400" /> Copy Prompt
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={onDownloadLlmPromptJson}
                disabled={aiState.isExporting}
                aria-label="Download OCR JSON"
                className="p-1.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] text-slate-300 border border-white/10 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={onGenerateWithAi}
                disabled={aiState.isGenerating}
                className="px-3.5 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
              >
                {aiState.isGenerating ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" /> Analyzing...
                  </>
                ) : (
                  <>
                    <Sparkles className="w-3.5 h-3.5" /> Generate Seeds
                  </>
                )}
              </button>
            </div>
          </div>

          {aiState.error && (
            <div className="p-2.5 rounded-xl bg-rose-500/15 border border-rose-500/35 text-rose-200 text-xs flex items-center justify-between">
              <span>{aiState.error}</span>
              <button type="button" onClick={onClearAiError} className="text-rose-300 hover:text-white cursor-pointer">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>
      </Accordion>
    </div>
  );
}
