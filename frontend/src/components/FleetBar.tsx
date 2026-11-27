import { LayoutGrid, Play, RefreshCw, Smartphone, Square } from 'lucide-react';
import type { DeviceRecord } from '../types';
import { getPlatformMeta } from '../utils/platform';

interface FleetBarProps {
  devices: DeviceRecord[];
  selectedDeviceId: string;
  viewMode: 'device' | 'fleet';
  isDiscovering: boolean;
  isFleetBusy: boolean;
  onSelectViewMode: (mode: 'device' | 'fleet') => void;
  onSelectDevice: (deviceId: string) => void;
  onDiscoverDevices: () => void;
  onStartAllDevices: () => void;
  onStopAllDevices: () => void;
}

export function FleetBar({
  devices,
  selectedDeviceId,
  viewMode,
  isDiscovering,
  isFleetBusy,
  onSelectViewMode,
  onSelectDevice,
  onDiscoverDevices,
  onStartAllDevices,
  onStopAllDevices,
}: FleetBarProps) {
  const runningCount = devices.filter(
    (d) => d.session?.state === 'RUNNING' || d.session?.state === 'PAUSED' || d.batch?.active
  ).length;
  const nameCounts = devices.reduce<Record<string, number>>((acc, d) => {
    acc[d.name] = (acc[d.name] || 0) + 1;
    return acc;
  }, {});

  return (
    <div className="border-b border-gray-800/80 bg-[#0b0d14] px-6 py-2.5 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-2 flex-wrap">
        <button
          onClick={() => onSelectViewMode('fleet')}
          className={`px-3 py-1.5 rounded-xl text-xs font-semibold flex items-center gap-1.5 border transition ${
            viewMode === 'fleet'
              ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40 shadow-sm shadow-cyan-500/10'
              : 'bg-gray-900/70 hover:bg-gray-800 text-gray-300 border-gray-800'
          }`}
        >
          <LayoutGrid className="w-3.5 h-3.5" />
          Fleet ({devices.length})
          {runningCount > 0 && (
            <span className="ml-1 px-1.5 py-0.2 rounded-full bg-emerald-500/20 text-emerald-300 text-[10px]">
              {runningCount} live
            </span>
          )}
        </button>

        <div className="h-4 w-px bg-gray-800 mx-1" />

        {devices.map((dev) => {
          const isSelected = viewMode === 'device' && selectedDeviceId === dev.device_id;
          const isRunning = dev.session?.state === 'RUNNING' || dev.batch?.active;
          const activeAcct = dev.accounts.find((a) => a.account_id === dev.active_account_id);
          const handleLabel = activeAcct ? `@${activeAcct.handle}` : '';
          const acctPlatform = getPlatformMeta(activeAcct?.platform).badge;

          return (
            <button
              key={dev.device_id}
              onClick={() => {
                onSelectDevice(dev.device_id);
                onSelectViewMode('device');
              }}
              className={`px-3 py-1.5 rounded-xl text-xs font-medium flex items-center gap-2 border transition ${
                isSelected
                  ? 'bg-pink-500/15 text-white border-pink-500/40 shadow-sm shadow-pink-500/10'
                  : 'bg-gray-900/70 hover:bg-gray-800 text-gray-300 border-gray-800'
              }`}
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  dev.wda_alive ? 'bg-emerald-400' : 'bg-gray-500'
                }`}
              />
              <Smartphone className="w-3.5 h-3.5 text-gray-400" />
              <span className="font-semibold">{dev.name}</span>
              {nameCounts[dev.name] > 1 && dev.model && (
                <span className="text-[10px] text-gray-400 font-mono">({dev.model})</span>
              )}
              {activeAcct && (
                <span
                  className={`px-1 py-0.2 rounded text-[9px] font-bold ${
                    acctPlatform === 'IG'
                      ? 'bg-fuchsia-500/20 text-fuchsia-300'
                      : 'bg-pink-500/20 text-pink-300'
                  }`}
                >
                  {acctPlatform}
                </span>
              )}
              {handleLabel && (
                <span className="text-[11px] text-cyan-300/90 font-mono">{handleLabel}</span>
              )}
              {isRunning && (
                <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-bold animate-pulse">
                  RUN
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="flex items-center gap-2">
        <button
          onClick={onDiscoverDevices}
          disabled={isDiscovering}
          className="px-3 py-1.5 rounded-xl text-xs font-medium bg-gray-900 hover:bg-gray-800 text-gray-200 border border-gray-700 flex items-center gap-1.5 transition disabled:opacity-60"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-cyan-400 ${isDiscovering ? 'animate-spin' : ''}`} />
          {isDiscovering ? 'Scanning USB...' : 'Discover Devices'}
        </button>

        <button
          onClick={onStartAllDevices}
          disabled={isFleetBusy || devices.length === 0}
          className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-gradient-to-r from-pink-600 to-rose-600 hover:from-pink-500 hover:to-rose-500 text-white flex items-center gap-1.5 shadow-sm shadow-pink-500/20 transition disabled:opacity-50"
        >
          <Play className="w-3.5 h-3.5 fill-current" /> Start All
        </button>

        {runningCount > 0 && (
          <button
            onClick={onStopAllDevices}
            disabled={isFleetBusy}
            className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 border border-rose-500/40 flex items-center gap-1.5 transition"
          >
            <Square className="w-3.5 h-3.5 fill-current" /> Stop All
          </button>
        )}
      </div>
    </div>
  );
}
