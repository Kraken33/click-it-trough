import {
  ArrowRight,
  Camera,
  CheckCircle2,
  Layers,
  Pause,
  Play,
  RefreshCw,
  Rocket,
  Smartphone,
  Square,
  XCircle,
} from 'lucide-react';
import type { DeviceRecord } from '../types';
import { getPlatformMeta } from '../utils/platform';
import { getDeviceModelTag } from '../utils/device';

interface FleetOverviewProps {
  devices: DeviceRecord[];
  screens: Record<string, string>;
  selectedDuration: number;
  wdaLaunching: Record<string, boolean>;
  onOpenDevice: (deviceId: string) => void;
  onStartDevice: (deviceId: string, accountId?: string) => void;
  onPauseDevice: (deviceId: string) => void;
  onResumeDevice: (deviceId: string) => void;
  onStopDevice: (deviceId: string) => void;
  onStartAllAccounts: (deviceId: string) => void;
  onCaptureScreen: (deviceId: string) => void;
  onLaunchWda: (deviceId: string) => void;
  onSwitchAccount: (deviceId: string, accountId: string) => void;
  onDiscoverDevices: () => void;
}

export function FleetOverview({
  devices,
  screens,
  selectedDuration,
  wdaLaunching,
  onOpenDevice,
  onStartDevice,
  onPauseDevice,
  onResumeDevice,
  onStopDevice,
  onStartAllAccounts,
  onCaptureScreen,
  onLaunchWda,
  onSwitchAccount,
  onDiscoverDevices,
}: FleetOverviewProps) {
  return (
    <div className="max-w-7xl mx-auto w-full p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-[#10121b] border border-white/8 rounded-2xl p-5">
        <div>
          <h2 className="text-base font-bold text-white flex items-center gap-2">
            <Layers className="w-4 h-4 text-cyan-400" /> Connected iPhones
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Monitor your connected iPhones side-by-side and run warming sessions across TikTok, Instagram, YouTube Shorts, and Threads.
          </p>
        </div>
        <button
          onClick={onDiscoverDevices}
          className="px-3.5 py-2 rounded-xl text-xs font-semibold bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/30 flex items-center gap-2 transition cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Scan USB iPhones
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
        {devices.map((dev) => {
          const stats = dev.session;
          const isRunning = stats?.state === 'RUNNING';
          const isPaused = stats?.state === 'PAUSED';
          const screenB64 = screens[dev.device_id];
          const nichePct =
            stats && stats.videos_watched > 0
              ? Math.round((stats.niche_matched_count / stats.videos_watched) * 100)
              : 0;
          const isLaunching = Boolean(wdaLaunching[dev.device_id]) || dev.wda_launch?.status === 'starting';
          const modelTag = getDeviceModelTag(dev.model);

          return (
            <div
              key={dev.device_id}
              className="bg-[#12131a] border border-gray-800 rounded-2xl p-4 flex flex-col gap-4 shadow-lg"
            >
              {/* Card Header */}
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <Smartphone className="w-4 h-4 text-pink-400 flex-shrink-0" />
                    <h3 className="text-sm font-bold text-white truncate">{dev.name}</h3>
                    {modelTag && (
                      <span
                        title={dev.model}
                        className="text-[10px] px-1.5 py-0.5 rounded bg-white/[0.06] text-slate-300 border border-white/10 font-mono font-semibold flex-shrink-0"
                      >
                        {modelTag}
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-gray-500 font-mono truncate mt-0.5">
                    {dev.device_id}
                  </p>
                </div>

                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold inline-flex items-center gap-1 flex-shrink-0 ${
                    dev.wda_alive
                      ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                      : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                  }`}
                >
                  {dev.wda_alive ? (
                    <>
                      <CheckCircle2 className="w-3 h-3" /> Connected
                    </>
                  ) : (
                    <>
                      <XCircle className="w-3 h-3" /> Offline
                    </>
                  )}
                </span>
              </div>

              {/* Bridge Launch Helper when Offline */}
              {!dev.wda_alive && dev.device_id !== 'default' && (
                <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/8 flex items-center justify-between gap-2">
                  <div className="text-[11px] text-slate-400 truncate">
                    {dev.wda_launch?.last_error ? (
                      <span className="text-rose-300">{dev.wda_launch.last_error}</span>
                    ) : (
                      <span>Phone Bridge offline</span>
                    )}
                  </div>
                  <button
                    onClick={() => onLaunchWda(dev.device_id)}
                    disabled={isLaunching}
                    className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600/20 hover:bg-indigo-600/30 text-indigo-200 border border-indigo-500/30 flex items-center gap-1 flex-shrink-0 cursor-pointer"
                  >
                    <Rocket className="w-3 h-3" />
                    {isLaunching ? 'Starting...' : 'Launch Bridge'}
                  </button>
                </div>
              )}

              {/* Active Account Selector */}
              <div className="flex items-center justify-between gap-2 bg-gray-900/60 border border-gray-800 rounded-xl px-3 py-2">
                <span className="text-[11px] text-gray-400">Account:</span>
                <select
                  value={dev.active_account_id || ''}
                  disabled={isRunning || isPaused}
                  onChange={(e) => onSwitchAccount(dev.device_id, e.target.value)}
                  className="bg-gray-950 border border-gray-700 text-xs text-cyan-300 rounded-lg px-2 py-1 flex-1 font-mono outline-none"
                >
                  {dev.accounts.map((a) => {
                    const meta = getPlatformMeta(a.platform);
                    return (
                      <option key={a.account_id} value={a.account_id}>
                        [{meta.badge}] @{a.handle} ({a.today_usage?.videos_watched ?? 0}/{a.daily_limits?.max_daily_videos ?? meta.defaultMaxVideos})
                      </option>
                    );
                  })}
                </select>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                    isRunning
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : isPaused
                      ? 'bg-amber-500/20 text-amber-300'
                      : 'bg-gray-800 text-gray-400'
                  }`}
                >
                  {stats?.state || 'IDLE'}
                </span>
              </div>

              {/* Screen Thumbnail + Telemetry */}
              <div className="flex gap-3">
                <div
                  onClick={() => onCaptureScreen(dev.device_id)}
                  title="Click to refresh screen"
                  className="w-24 h-44 rounded-xl bg-black border border-gray-800 overflow-hidden flex-shrink-0 flex items-center justify-center cursor-pointer hover:border-pink-500/40 transition"
                >
                  {screenB64 ? (
                    <img
                      src={`data:image/jpeg;base64,${screenB64}`}
                      alt={dev.name}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <div className="text-center p-2 text-gray-500 flex flex-col items-center gap-1">
                      <Camera className="w-4 h-4" />
                      <span className="text-[10px]">Snapshot</span>
                    </div>
                  )}
                </div>

                <div className="flex-1 flex flex-col justify-between text-xs min-w-0">
                  <div className="grid grid-cols-3 gap-1.5">
                    <div className="p-2 rounded-lg bg-gray-900/70 border border-gray-800">
                      <div className="text-[10px] text-gray-400">Videos</div>
                      <div className="text-sm font-bold text-white">{stats?.videos_watched ?? 0}</div>
                    </div>
                    <div className="p-2 rounded-lg bg-gray-900/70 border border-gray-800">
                      <div className="text-[10px] text-pink-400">Likes</div>
                      <div className="text-sm font-bold text-white">{stats?.likes_count ?? 0}</div>
                    </div>
                    <div className="p-2 rounded-lg bg-gray-900/70 border border-gray-800">
                      <div className="text-[10px] text-cyan-400">Niche</div>
                      <div className="text-sm font-bold text-white">{nichePct}%</div>
                    </div>
                  </div>

                  <div className="p-2 rounded-lg bg-black/40 border border-gray-800/80 text-[11px] text-gray-300 truncate">
                    {dev.batch?.active ? dev.batch.status_text : stats?.current_action || 'Ready'}
                  </div>

                  <div className="text-[11px] text-gray-500 flex items-center justify-between">
                    <span>{dev.accounts.length} account(s)</span>
                    <span>{selectedDuration}m run</span>
                  </div>
                </div>
              </div>

              {/* Card Action Buttons */}
              <div className="grid grid-cols-2 gap-2">
                {isRunning ? (
                  <button
                    onClick={() => onPauseDevice(dev.device_id)}
                    className="py-2 px-3 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/30 text-xs font-semibold flex items-center justify-center gap-1.5"
                  >
                    <Pause className="w-3.5 h-3.5" /> Pause
                  </button>
                ) : isPaused ? (
                  <button
                    onClick={() => onResumeDevice(dev.device_id)}
                    className="py-2 px-3 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/30 text-xs font-semibold flex items-center justify-center gap-1.5"
                  >
                    <Play className="w-3.5 h-3.5" /> Resume
                  </button>
                ) : (
                  <button
                    onClick={() => onStartDevice(dev.device_id, dev.active_account_id)}
                    className="py-2 px-3 rounded-xl bg-gradient-to-r from-pink-600 to-rose-600 hover:from-pink-500 hover:to-rose-500 text-white text-xs font-semibold flex items-center justify-center gap-1.5"
                  >
                    <Play className="w-3.5 h-3.5 fill-current" /> Start
                  </button>
                )}

                {isRunning || isPaused || dev.batch?.active ? (
                  <button
                    onClick={() => onStopDevice(dev.device_id)}
                    className="py-2 px-3 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 border border-rose-500/40 text-xs font-semibold flex items-center justify-center gap-1.5"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" /> Stop
                  </button>
                ) : (
                  <button
                    onClick={() => onStartAllAccounts(dev.device_id)}
                    disabled={dev.accounts.filter((a) => a.enabled).length === 0}
                    className="py-2 px-3 rounded-xl bg-gray-900 hover:bg-gray-800 text-cyan-300 border border-cyan-500/30 text-xs font-semibold flex items-center justify-center gap-1.5 disabled:opacity-40"
                  >
                    <Layers className="w-3.5 h-3.5" /> Run All Accts
                  </button>
                )}
              </div>

              <button
                onClick={() => onOpenDevice(dev.device_id)}
                className="w-full py-2 rounded-xl bg-gray-900/90 hover:bg-gray-800 text-gray-200 border border-gray-800 text-xs font-medium flex items-center justify-center gap-1.5 transition"
              >
                Open Device Workspace <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
