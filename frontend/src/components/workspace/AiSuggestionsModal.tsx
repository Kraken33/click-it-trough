import { useEffect, useId, useRef } from 'react';
import { Check, CheckCircle2, RefreshCw, Search, Sparkles, Tag, X } from 'lucide-react';
import type { NicheSuggestions } from '../../types';

interface AiSuggestionsModalProps {
  open: boolean;
  suggestions: NicheSuggestions | null;
  selectedSeeds: Record<string, boolean>;
  selectedKeywords: Record<string, boolean>;
  isApplying: boolean;
  applySuccessMsg: string | null;
  onToggleSeed: (term: string, checked: boolean) => void;
  onToggleAllSeeds: () => void;
  onToggleKeyword: (kw: string, checked: boolean) => void;
  onToggleAllKeywords: () => void;
  onApply: () => void;
  onClose: () => void;
}

export function AiSuggestionsModal({
  open,
  suggestions,
  selectedSeeds,
  selectedKeywords,
  isApplying,
  applySuccessMsg,
  onToggleSeed,
  onToggleAllSeeds,
  onToggleKeyword,
  onToggleAllKeywords,
  onApply,
  onClose,
}: AiSuggestionsModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (open && suggestions && !dlg.open) {
      dlg.showModal();
    } else if ((!open || !suggestions) && dlg.open) {
      dlg.close();
    }
  }, [open, suggestions]);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg || 'closedBy' in HTMLDialogElement.prototype) return;
    const outside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressed = false;
    const down = (e: PointerEvent) => {
      pressed = outside(e);
    };
    const up = (e: PointerEvent) => {
      if (pressed && outside(e)) dlg.close();
      pressed = false;
    };
    dlg.addEventListener('pointerdown', down);
    dlg.addEventListener('pointerup', up);
    return () => {
      dlg.removeEventListener('pointerdown', down);
      dlg.removeEventListener('pointerup', up);
    };
  }, []);

  const totalSelected =
    Object.values(selectedSeeds).filter(Boolean).length +
    Object.values(selectedKeywords).filter(Boolean).length;

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      {...({ closedby: 'any' } as any)}
      onClose={onClose}
      className="m-auto w-[92vw] max-w-2xl rounded-2xl bg-[#11131c] text-slate-100 border border-white/12 p-0 shadow-2xl overflow-hidden"
    >
      {suggestions && (
        <div className="flex flex-col max-h-[85vh]">
          <div className="px-5 py-4 border-b border-white/8 flex items-center justify-between bg-white/[0.02]">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-purple-500/15 border border-purple-500/30 text-purple-300">
                <Sparkles className="w-4 h-4" />
              </div>
              <div>
                <h1 id={titleId} className="text-sm font-semibold text-white">
                  Review Discovered Niche Seeds &amp; Keywords
                </h1>
                <p className="text-xs text-slate-400">
                  Select items to add to your active account configuration.
                </p>
              </div>
            </div>
            <button
              type="button"
              autoFocus
              onClick={() => dialogRef.current?.close()}
              aria-label="Close suggestions"
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="p-5 overflow-y-auto space-y-5 flex-1">
            {/* Search Seeds */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-semibold text-cyan-300 inline-flex items-center gap-1.5">
                  <Search className="w-3.5 h-3.5" />
                  Recommended Search Seeds ({suggestions.search_seeds.length})
                </span>
                {suggestions.search_seeds.length > 0 && (
                  <button
                    type="button"
                    onClick={onToggleAllSeeds}
                    className="text-xs text-cyan-400 hover:text-cyan-300 cursor-pointer"
                  >
                    {suggestions.search_seeds.every((s) => selectedSeeds[s.term])
                      ? 'Deselect All'
                      : 'Select All'}
                  </button>
                )}
              </div>

              {suggestions.search_seeds.length === 0 ? (
                <p className="text-xs text-slate-500 italic p-3 rounded-xl bg-white/[0.02] border border-white/8">
                  No new search seeds suggested.
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-2">
                  {suggestions.search_seeds.map((s) => (
                    <label
                      key={s.term}
                      className={`p-3 rounded-xl border flex items-start gap-3 cursor-pointer transition select-none ${
                        selectedSeeds[s.term]
                          ? 'bg-cyan-500/10 border-cyan-500/35 text-slate-100'
                          : 'bg-white/[0.02] border-white/8 text-slate-400'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={!!selectedSeeds[s.term]}
                        onChange={(e) => onToggleSeed(s.term, e.target.checked)}
                        className="accent-cyan-500 rounded mt-0.5"
                      />
                      <div className="flex-1 min-w-0">
                        <div className="font-mono text-xs font-semibold text-cyan-300">{s.term}</div>
                        {s.reason && <p className="text-[11px] text-slate-400 mt-0.5">{s.reason}</p>}
                      </div>
                    </label>
                  ))}
                </div>
              )}
            </div>

            {/* Target Keywords */}
            <div className="pt-3 border-t border-white/8">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-semibold text-rose-300 inline-flex items-center gap-1.5">
                  <Tag className="w-3.5 h-3.5" />
                  Recommended Target Keywords ({suggestions.target_keywords.length})
                </span>
                {suggestions.target_keywords.length > 0 && (
                  <button
                    type="button"
                    onClick={onToggleAllKeywords}
                    className="text-xs text-rose-400 hover:text-rose-300 cursor-pointer"
                  >
                    {suggestions.target_keywords.every((k) => selectedKeywords[k.keyword])
                      ? 'Deselect All'
                      : 'Select All'}
                  </button>
                )}
              </div>

              {suggestions.target_keywords.length === 0 ? (
                <p className="text-xs text-slate-500 italic p-3 rounded-xl bg-white/[0.02] border border-white/8">
                  No new target keywords suggested.
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-2">
                  {suggestions.target_keywords.map((k) => (
                    <label
                      key={k.keyword}
                      className={`p-3 rounded-xl border flex items-start gap-3 cursor-pointer transition select-none ${
                        selectedKeywords[k.keyword]
                          ? 'bg-rose-500/10 border-rose-500/35 text-slate-100'
                          : 'bg-white/[0.02] border-white/8 text-slate-400'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={!!selectedKeywords[k.keyword]}
                        onChange={(e) => onToggleKeyword(k.keyword, e.target.checked)}
                        className="accent-rose-500 rounded mt-0.5"
                      />
                      <div className="flex-1 min-w-0">
                        <div className="font-mono text-xs font-semibold text-rose-300">
                          #{k.keyword}
                        </div>
                        {k.reason && <p className="text-[11px] text-slate-400 mt-0.5">{k.reason}</p>}
                      </div>
                    </label>
                  ))}
                </div>
              )}
            </div>

            {applySuccessMsg && (
              <div className="p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-xs flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
                <span>{applySuccessMsg}</span>
              </div>
            )}
          </div>

          <div className="px-5 py-3.5 border-t border-white/8 bg-white/[0.02] flex items-center justify-between">
            <span className="text-xs text-slate-400 tabular-nums">
              Selected: <strong className="text-white">{totalSelected}</strong>
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => dialogRef.current?.close()}
                className="px-3.5 py-2 rounded-xl text-xs font-medium text-slate-300 hover:text-white bg-white/[0.04] hover:bg-white/[0.08] border border-white/10 transition cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={onApply}
                disabled={isApplying || totalSelected === 0}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition disabled:opacity-45 cursor-pointer"
              >
                {isApplying ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    Applying...
                  </>
                ) : (
                  <>
                    <Check className="w-3.5 h-3.5" />
                    Apply Selected
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </dialog>
  );
}
