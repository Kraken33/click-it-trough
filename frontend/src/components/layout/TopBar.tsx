import {
  CheckCircle2,
  Hand,
  Heart,
  MessageCircle,
  Pause,
  Play,
  Power,
  RotateCcw,
  Sparkles,
  Square,
  Wifi,
  Wrench,
  AlertCircle,
} from 'lucide-react';
import type { AccountProfile, DeviceRecord, SessionStats, WarmingStageInfo } from '../../types';
import { getPlatformMeta } from '../../utils/platform';
import { getDeviceModelTag } from '../../utils/device';
import { PopoverMenu, type PopoverMenuItem } from '../ui/PopoverMenu';

interface TopBarProps {
  device: DeviceRecord | null;
  account: AccountProfile | null;
  stats: SessionStats;
  warmingStage: WarmingStageInfo | null;
  isConnected: boolean;
  selectedDuration: number;
  isSearching: boolean;
  busyFlags: {
    testingTags: boolean;
    testingSwipe: boolean;
    testingComment: boolean;
    closingApp: boolean;
    recoveringFeed: boolean;
  };
  onDurationChange: (minutes: number) => void;
  onStart: () => void;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
  onOpenDoctor: () => void;
  onTestTags: () => void;
  onTestSwipe: () => void;
  onTestLike: () => void;
  onTestComment: () => void;
  onRecoverFeed: () => void;
  onCloseApp: () => void;
}

export function TopBar({
  device,
  account,
  stats,
  warmingStage,
  isConnected,
  selectedDuration,
  isSearching,
  busyFlags,
  onDurationChange,
  onStart,
  onPause,
  onResume,
  onStop,
  onOpenDoctor,
  onTestTags,
  onTestSwipe,
  onTestLike,
  onTestComment,
  onRecoverFeed,
  onCloseApp,
}: TopBarProps) {
  const meta = getPlatformMeta(account?.platform);
  const modelTag = getDeviceModelTag(device?.model);
  const isRunning = stats.state === 'RUNNING';
  const isPaused = stats.state === 'PAUSED';
  const isActive = isRunning || isPaused || isSearching;

  const toolItems: PopoverMenuItem[] = [
    {
      id: 'test-swipe',
      label: busyFlags.testingSwipe ? 'Swiping...' : 'Test Swipe Gesture',
      description: 'Verify natural touch curve on phone',
      icon: <Hand className="w-3.5 h-3.5 text-slate-300" />,
      disabled: busyFlags.testingSwipe,
      onSelect: onTestSwipe,
    },
    {
      id: 'test-like',
      label: 'Test Like Tap',
      description: 'Send a double-tap like to current item',
      icon: <Heart className="w-3.5 h-3.5 text-rose-400" />,
      onSelect: onTestLike,
    },
    {
      id: 'test-comment',
      label: busyFlags.testingComment ? 'Testing Comments...' : 'Test Comments Drawer',
      description: 'Open and dismiss the comments sheet',
      icon: <MessageCircle className="w-3.5 h-3.5 text-sky-400" />,
      disabled: busyFlags.testingComment,
      onSelect: onTestComment,
    },
    {
      id: 'test-tags',
      label: busyFlags.testingTags ? 'Scanning Screen...' : 'Scan Screen OCR Tags',
      description: 'Check current caption against niche keywords',
      icon: <Sparkles className="w-3.5 h-3.5 text-indigo-400" />,
      disabled: busyFlags.testingTags,
      tone: 'accent',
      onSelect: onTestTags,
    },
    {
      id: 'recover-feed',
      label: busyFlags.recoveringFeed ? 'Recovering...' : `Return to ${meta.feedLabel}`,
      description: `Dismiss popups and recover ${meta.label} feed`,
      icon: <RotateCcw className="w-3.5 h-3.5 text-teal-400" />,
      disabled: busyFlags.recoveringFeed,
      onSelect: onRecoverFeed,
    },
    {
      id: 'close-app',
      label: busyFlags.closingApp ? 'Closing App...' : `Close ${meta.label}`,
      description: 'Return iPhone to Home Screen',
      icon: <Power className="w-3.5 h-3.5 text-amber-400" />,
      disabled: busyFlags.closingApp,
      tone: 'danger',
      onSelect: onCloseApp,
    },
  ];

  return (
    <header className="h-14 border-b border-white/8 bg-[#0c0d14]/90 backdrop-blur-md px-5 flex items-center justify-between gap-4 sticky top-0 z-30">
      {/* Left: Active Context Breadcrumb */}
      <div className="flex items-center gap-2.5 min-w-0">
        <span className={`px-2 py-0.5 rounded-md text-[11px] font-semibold border ${meta.headerBadgeClasses}`}>
          {meta.label}
        </span>
        <span className="text-sm font-semibold text-white truncate font-mono">
          {account ? `@${account.handle}` : device?.name || 'iPhone'}
        </span>
        {modelTag && (
          <span
            title={device ? `${device.name} (${device.model})` : modelTag}
            className="hidden sm:inline-flex items-center px-1.5 py-0.5 rounded bg-white/[0.06] text-slate-300 border border-white/10 text-[10px] font-mono font-semibold flex-shrink-0"
          >
            {modelTag}
          </span>
        )}
        {warmingStage && (
          <span className="hidden md:inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-white/[0.05] text-slate-300 border border-white/10">
            {warmingStage.label}
          </span>
        )}
      </div>

      {/* Right: Status Pill, Device Tools Popover, Primary Session Controls */}
      <div className="flex items-center gap-2.5 flex-shrink-0">
        <button
          type="button"
          onClick={onOpenDoctor}
          className={`px-2.5 py-1.5 rounded-xl text-xs font-medium border inline-flex items-center gap-1.5 transition cursor-pointer ${
            isConnected
              ? 'bg-emerald-500/10 hover:bg-emerald-500/15 text-emerald-300 border-emerald-500/25'
              : 'bg-amber-500/10 hover:bg-amber-500/15 text-amber-300 border-amber-500/30'
          }`}
          title="Open System Health & Connection Doctor"
        >
          {isConnected ? (
            <>
              {device?.connection_type === 'wifi' ? (
                <Wifi className="w-3.5 h-3.5 text-cyan-300" />
              ) : (
                <CheckCircle2 className="w-3.5 h-3.5" />
              )}
              <span className="hidden sm:inline">
                {device?.connection_type === 'wifi' ? 'Wi-Fi Connected' : 'USB Connected'}
              </span>
            </>
          ) : (
            <>
              <AlertCircle className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Setup Needed</span>
            </>
          )}
        </button>

        <PopoverMenu
          label="Device Tools"
          icon={<Wrench className="w-3.5 h-3.5 text-slate-400" />}
          items={toolItems}
        />

        <div className="h-5 w-px bg-white/10 hidden sm:block" />

        <select
          aria-label="Session duration"
          value={selectedDuration}
          onChange={(e) => onDurationChange(Number(e.target.value))}
          disabled={isRunning}
          className="hidden sm:block bg-[#12141f] border border-white/10 text-slate-200 text-xs rounded-xl px-2.5 py-1.5 outline-none focus:border-indigo-500 disabled:opacity-50 cursor-pointer"
        >
          <option value={10}>10 min</option>
          <option value={15}>15 min</option>
          <option value={20}>20 min</option>
          <option value={30}>30 min</option>
          <option value={45}>45 min</option>
        </select>

        {isRunning ? (
          <button
            type="button"
            onClick={onPause}
            className="px-3.5 py-1.5 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 text-amber-200 border border-amber-500/35 text-xs font-semibold inline-flex items-center gap-1.5 transition cursor-pointer"
          >
            <Pause className="w-3.5 h-3.5" /> Pause
          </button>
        ) : isPaused ? (
          <button
            type="button"
            onClick={onResume}
            className="px-3.5 py-1.5 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-200 border border-emerald-500/35 text-xs font-semibold inline-flex items-center gap-1.5 transition cursor-pointer"
          >
            <Play className="w-3.5 h-3.5 fill-current" /> Resume
          </button>
        ) : (
          <button
            type="button"
            onClick={onStart}
            className="px-4 py-1.5 rounded-xl bg-gradient-to-r from-rose-600 to-indigo-600 hover:from-rose-500 hover:to-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-md shadow-rose-600/20 transition cursor-pointer"
          >
            <Play className="w-3.5 h-3.5 fill-current" /> Start Warming
          </button>
        )}

        {isActive && (
          <button
            type="button"
            onClick={onStop}
            className="px-3 py-1.5 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 border border-rose-500/40 text-xs font-semibold inline-flex items-center gap-1.5 transition cursor-pointer"
          >
            <Square className="w-3 h-3 fill-current" /> Stop
          </button>
        )}
      </div>
    </header>
  );
}
