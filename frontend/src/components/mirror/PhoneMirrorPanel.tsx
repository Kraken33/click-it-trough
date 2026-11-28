import { useRef, useState } from 'react';
import {
  Clock,
  Hand,
  RefreshCw,
  Search,
  SkipForward,
  Smartphone,
} from 'lucide-react';
import type { SessionStats } from '../../types';

interface PhoneMirrorPanelProps {
  screenB64: string | null;
  stats: SessionStats;
  feedLabel: string;
  fypOcrEnabled: boolean;
  autoMirror: boolean;
  isFetchingScreen: boolean;
  isSearching: boolean;
  activeSearchTerm: string | null;
  onToggleAutoMirror: () => void;
  onRefreshScreen: () => void;
  onSkip: () => void;
  onTriggerSearch: () => void;
  onRemoteTouch: (payload: {
    action: 'tap' | 'swipe';
    x?: number;
    y?: number;
    from_x?: number;
    from_y?: number;
    to_x?: number;
    to_y?: number;
  }) => Promise<void>;
}

export function PhoneMirrorPanel({
  screenB64,
  stats,
  feedLabel,
  fypOcrEnabled,
  autoMirror,
  isFetchingScreen,
  isSearching,
  activeSearchTerm,
  onToggleAutoMirror,
  onRefreshScreen,
  onSkip,
  onTriggerSearch,
  onRemoteTouch,
}: PhoneMirrorPanelProps) {
  const [interactive, setInteractive] = useState(false);
  const [isSendingTouch, setIsSendingTouch] = useState(false);
  const [ripple, setRipple] = useState<{ xPct: number; yPct: number; key: number } | null>(null);
  const screenRef = useRef<HTMLDivElement | null>(null);
  const dragStartRef = useRef<{ x: number; y: number; clientX: number; clientY: number } | null>(null);

  const isRunning = stats.state === 'RUNNING';
  const canInteract = (interactive || stats.state === 'CAPTCHA_HALTED') && !isRunning;

  const getNormalizedCoords = (e: React.PointerEvent<HTMLDivElement>) => {
    const el = screenRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    return { x, y };
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!canInteract || isSendingTouch || !screenB64) return;
    const pos = getNormalizedCoords(e);
    if (!pos) return;
    dragStartRef.current = { x: pos.x, y: pos.y, clientX: e.clientX, clientY: e.clientY };
  };

  const handlePointerUp = async (e: React.PointerEvent<HTMLDivElement>) => {
    if (!canInteract || isSendingTouch || !dragStartRef.current) return;
    const start = dragStartRef.current;
    dragStartRef.current = null;
    const end = getNormalizedCoords(e);
    if (!end) return;

    const distPx = Math.hypot(e.clientX - start.clientX, e.clientY - start.clientY);
    setRipple({ xPct: end.x * 100, yPct: end.y * 100, key: Date.now() });
    setTimeout(() => setRipple(null), 550);

    setIsSendingTouch(true);
    try {
      if (distPx > 24) {
        await onRemoteTouch({
          action: 'swipe',
          from_x: start.x,
          from_y: start.y,
          to_x: end.x,
          to_y: end.y,
        });
      } else {
        await onRemoteTouch({
          action: 'tap',
          x: end.x,
          y: end.y,
        });
      }
    } finally {
      setIsSendingTouch(false);
    }
  };

  return (
    <div className="flex flex-col items-center w-full max-w-[330px] mx-auto">
      {/* Mirror Header */}
      <div className="w-full flex items-center justify-between mb-2.5 px-1">
        <span className="text-xs font-medium text-slate-300 flex items-center gap-2">
          <span
            className={`w-2 h-2 rounded-full ${
              screenB64 ? 'bg-emerald-400' : 'bg-slate-600'
            }`}
          />
          Live Screen
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setInteractive((v) => !v)}
            disabled={isRunning}
            title={
              isRunning
                ? 'Pause session to tap or swipe directly on the phone'
                : 'Click to tap or drag to swipe directly on your iPhone'
            }
            className={`text-[11px] px-2.5 py-1 rounded-lg font-medium border inline-flex items-center gap-1 transition cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
              canInteract
                ? 'bg-indigo-500/20 text-indigo-200 border-indigo-400/40'
                : 'bg-white/[0.04] text-slate-400 border-white/10 hover:text-slate-200'
            }`}
          >
            <Hand className="w-3 h-3" />
            {canInteract ? 'Touch ON' : 'Remote Touch'}
          </button>
          <button
            type="button"
            onClick={onToggleAutoMirror}
            className={`text-[11px] px-2 py-1 rounded-lg font-medium border transition cursor-pointer ${
              autoMirror
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                : 'bg-white/[0.04] text-slate-400 border-white/10'
            }`}
          >
            {autoMirror ? 'Live' : 'Manual'}
          </button>
          <button
            type="button"
            onClick={onRefreshScreen}
            aria-label="Refresh iPhone screen"
            className="p-1.5 rounded-lg bg-white/[0.04] hover:bg-white/[0.08] text-slate-400 hover:text-white border border-white/10 transition cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetchingScreen ? 'animate-spin text-indigo-400' : ''}`} />
          </button>
        </div>
      </div>

      {/* Responsive iPhone Frame */}
      <div
        className={`relative w-full aspect-[9/19.2] max-h-[600px] bg-[#05060a] rounded-[42px] p-2.5 shadow-2xl shadow-black/60 border-[3px] transition ${
          canInteract
            ? 'border-indigo-500/60 ring-2 ring-indigo-500/20'
            : 'border-slate-700/80 ring-1 ring-white/10'
        }`}
      >
        {/* Dynamic Island */}
        <div className="w-20 h-5 bg-black rounded-full absolute top-4 left-1/2 -translate-x-1/2 z-20 pointer-events-none" />

        {/* Inner Display */}
        <div
          ref={screenRef}
          onPointerDown={handlePointerDown}
          onPointerUp={handlePointerUp}
          className={`w-full h-full bg-[#10121c] rounded-[34px] overflow-hidden relative flex flex-col justify-between select-none ${
            canInteract && screenB64 ? 'cursor-crosshair' : ''
          }`}
        >
          {screenB64 ? (
            <img
              src={`data:image/jpeg;base64,${screenB64}`}
              alt="Live iPhone screen"
              draggable={false}
              className="w-full h-full object-cover pointer-events-none"
            />
          ) : (
            <button
              type="button"
              onClick={onRefreshScreen}
              className="flex-1 flex flex-col items-center justify-center p-6 text-center text-slate-500 cursor-pointer hover:bg-white/[0.02] transition"
            >
              <Smartphone className="w-12 h-12 stroke-[1.25] text-slate-600 mb-3" />
              <p className="text-xs font-semibold text-slate-300">Screen Standby</p>
              <p className="text-[11px] text-slate-500 mt-1">Click to capture live snapshot</p>
            </button>
          )}

          {/* Tap Ripple Feedback */}
          {ripple && (
            <span
              key={ripple.key}
              style={{ left: `${ripple.xPct}%`, top: `${ripple.yPct}%` }}
              className="absolute -translate-x-1/2 -translate-y-1/2 w-9 h-9 rounded-full border-2 border-indigo-400 bg-indigo-400/25 animate-ping pointer-events-none z-30"
            />
          )}

          {/* Top Status Pills */}
          <div className="absolute top-9 left-3 right-3 flex items-center justify-between gap-1.5 pointer-events-none z-10">
            <div className="flex items-center gap-1.5">
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold backdrop-blur-md shadow ${
                  stats.state === 'RUNNING'
                    ? 'bg-emerald-500/85 text-white'
                    : stats.state === 'PAUSED'
                    ? 'bg-amber-500/85 text-black'
                    : stats.state === 'CAPTCHA_HALTED'
                    ? 'bg-rose-500/90 text-white'
                    : 'bg-slate-900/80 text-slate-200 border border-white/10'
                }`}
              >
                {stats.state === 'CAPTCHA_HALTED'
                  ? 'CHECK NEEDED'
                  : stats.state === 'RUNNING'
                  ? 'WARMING'
                  : stats.state}
              </span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-medium backdrop-blur-md bg-black/65 text-slate-200 border border-white/10 truncate max-w-[130px]">
                {stats.current_source === 'SEARCH'
                  ? stats.active_seed_term || 'Search Mode'
                  : fypOcrEnabled
                  ? `${feedLabel} · OCR`
                  : `${feedLabel} · Fast`}
              </span>
            </div>

            {stats.current_dwell_remaining > 0 && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold tabular-nums bg-black/75 backdrop-blur-md text-rose-300 border border-rose-500/30 inline-flex items-center gap-1">
                <Clock className="w-2.5 h-2.5" />
                {stats.current_dwell_remaining.toFixed(1)}s
              </span>
            )}
          </div>

          {/* Remote Touch Hint Pill */}
          {canInteract && screenB64 && (
            <div className="absolute bottom-3 left-3 right-3 bg-indigo-950/85 backdrop-blur-md border border-indigo-400/35 rounded-xl px-3 py-1.5 text-[11px] text-indigo-100 text-center pointer-events-none z-10">
              {isSendingTouch
                ? 'Sending touch to iPhone...'
                : 'Click to tap or drag to swipe directly on screen'}
            </div>
          )}

          {/* Bottom Caption Overlay (when not in touch mode) */}
          {!canInteract && stats.current_caption && (
            <div className="absolute bottom-3 left-3 right-3 bg-black/80 backdrop-blur-md p-2.5 rounded-2xl border border-white/10 text-[11px] text-slate-200 z-10 pointer-events-none">
              <p className="line-clamp-2 leading-relaxed">{stats.current_caption}</p>
              {stats.current_matched_keywords.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-1.5">
                  {stats.current_matched_keywords.map((kw, i) => (
                    <span
                      key={i}
                      className="px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-200 text-[10px] font-medium"
                    >
                      #{kw}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Compact Quick Action Strip */}
      <div className="w-full mt-3 grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={onSkip}
          disabled={!isRunning}
          className="py-2 px-3 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] text-slate-200 border border-white/8 text-xs font-medium inline-flex items-center justify-center gap-1.5 transition cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
        >
          <SkipForward className="w-3.5 h-3.5" />
          Skip Current
        </button>
        <button
          type="button"
          onClick={onTriggerSearch}
          disabled={isSearching}
          className="py-2 px-3 rounded-xl bg-cyan-500/12 hover:bg-cyan-500/20 text-cyan-200 border border-cyan-500/25 text-xs font-medium inline-flex items-center justify-center gap-1.5 transition cursor-pointer disabled:opacity-50"
        >
          {isSearching ? (
            <>
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              <span className="truncate">{activeSearchTerm || 'Seeding...'}</span>
            </>
          ) : (
            <>
              <Search className="w-3.5 h-3.5" />
              Seed Search
            </>
          )}
        </button>
      </div>
    </div>
  );
}
