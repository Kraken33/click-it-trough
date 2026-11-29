import {
  Activity,
  BarChart3,
  BookMarked,
  Bug,
  Layers,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Smartphone,
  Stethoscope,
  Sparkles,
  Wifi,
} from 'lucide-react';
import { BRAND } from '../../config/brand';
import type { DeviceRecord } from '../../types';
import { getPlatformMeta } from '../../utils/platform';
import { getDeviceModelTag } from '../../utils/device';

export type WorkspaceSection =
  | 'live'
  | 'seeding'
  | 'strategy'
  | 'analytics'
  | 'diagnostics'
  | 'niche_library'
  | 'fleet';

interface SidebarProps {
  activeSection: WorkspaceSection;
  devices: DeviceRecord[];
  selectedDeviceId: string;
  selectedAccountId: string;
  seedProfilesCount: number;
  unresolvedFailuresCount: number;
  isDiscovering: boolean;
  onSelectSection: (section: WorkspaceSection) => void;
  onSelectDevice: (deviceId: string) => void;
  onSelectAccount: (deviceId: string, accountId: string) => void;
  onDiscoverDevices: () => void;
  onOpenDoctor: () => void;
  onOpenOnboarding: () => void;
  onOpenAddIphone: (deviceId?: string) => void;
}

export function Sidebar({
  activeSection,
  devices,
  selectedDeviceId,
  selectedAccountId,
  seedProfilesCount,
  unresolvedFailuresCount,
  isDiscovering,
  onSelectSection,
  onSelectDevice,
  onSelectAccount,
  onDiscoverDevices,
  onOpenDoctor,
  onOpenOnboarding,
  onOpenAddIphone,
}: SidebarProps) {
  const navItems: Array<{
    id: WorkspaceSection;
    label: string;
    icon: React.ReactNode;
    badge?: number | string;
    badgeTone?: 'rose' | 'slate';
  }> = [
    { id: 'live', label: 'Live Control', icon: <Activity className="w-4 h-4" /> },
    { id: 'seeding', label: 'Niche & Seeding', icon: <Search className="w-4 h-4" /> },
    { id: 'strategy', label: 'Safety & Schedule', icon: <ShieldCheck className="w-4 h-4" /> },
    { id: 'analytics', label: 'Analytics', icon: <BarChart3 className="w-4 h-4" /> },
    {
      id: 'diagnostics',
      label: 'Diagnostics',
      icon: <Bug className="w-4 h-4" />,
      badge: unresolvedFailuresCount > 0 ? unresolvedFailuresCount : undefined,
      badgeTone: 'rose',
    },
  ];

  const anyOnline = devices.some((d) => d.wda_alive);

  return (
    <aside className="w-60 flex-shrink-0 border-r border-white/8 bg-[#0c0d14] flex flex-col h-screen sticky top-0 select-none">
      {/* Brand Header */}
      <div className="px-4 h-14 border-b border-white/8 flex items-center justify-between">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-rose-500 via-purple-500 to-cyan-400 p-[1.5px] shadow-md shadow-rose-500/15 flex-shrink-0">
            <div className="w-full h-full bg-[#0c0d14] rounded-[10px] flex items-center justify-center font-bold text-xs text-white tracking-tight">
              {BRAND.shortName}
            </div>
          </div>
          <div className="min-w-0">
            <div className="text-sm font-bold text-white tracking-tight truncate">{BRAND.name}</div>
            <div className="text-[11px] text-slate-400 truncate">{BRAND.tagline}</div>
          </div>
        </div>
      </div>

      {/* Scrollable Navigation */}
      <div className="flex-1 overflow-y-auto px-3 py-4 space-y-6">
        {/* Primary Workspace Nav */}
        <nav aria-label="Workspace navigation" className="space-y-1">
          <div className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Workspace
          </div>
          {navItems.map((item) => {
            const active = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectSection(item.id)}
                className={`w-full px-2.5 py-2 rounded-xl text-xs font-medium flex items-center justify-between gap-2 transition cursor-pointer ${
                  active
                    ? 'bg-white/[0.08] text-white shadow-sm ring-1 ring-white/10'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-white/[0.04]'
                }`}
              >
                <span className="flex items-center gap-2.5 min-w-0">
                  <span className={active ? 'text-indigo-400' : 'text-slate-500'}>{item.icon}</span>
                  <span className="truncate">{item.label}</span>
                </span>
                {item.badge !== undefined && (
                  <span
                    className={`px-1.5 py-0.5 rounded-full text-[10px] font-mono font-semibold tabular-nums ${
                      item.badgeTone === 'rose'
                        ? 'bg-rose-500/20 text-rose-300 border border-rose-500/35'
                        : 'bg-white/8 text-slate-300'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Library */}
        <div className="space-y-1">
          <div className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Library
          </div>
          <button
            type="button"
            onClick={() => onSelectSection('niche_library')}
            className={`w-full px-2.5 py-2 rounded-xl text-xs font-medium flex items-center justify-between gap-2 transition cursor-pointer ${
              activeSection === 'niche_library'
                ? 'bg-white/[0.08] text-white shadow-sm ring-1 ring-white/10'
                : 'text-slate-400 hover:text-slate-100 hover:bg-white/[0.04]'
            }`}
          >
            <span className="flex items-center gap-2.5">
              <BookMarked
                className={`w-4 h-4 ${
                  activeSection === 'niche_library' ? 'text-indigo-400' : 'text-slate-500'
                }`}
              />
              <span>Niche Packs</span>
            </span>
            <span className="px-1.5 py-0.5 rounded-md bg-white/6 text-slate-400 text-[10px] font-mono tabular-nums">
              {seedProfilesCount}
            </span>
          </button>

          {devices.length > 1 && (
            <button
              type="button"
              onClick={() => onSelectSection('fleet')}
              className={`w-full px-2.5 py-2 rounded-xl text-xs font-medium flex items-center justify-between gap-2 transition cursor-pointer ${
                activeSection === 'fleet'
                  ? 'bg-white/[0.08] text-white shadow-sm ring-1 ring-white/10'
                  : 'text-slate-400 hover:text-slate-100 hover:bg-white/[0.04]'
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Layers
                  className={`w-4 h-4 ${
                    activeSection === 'fleet' ? 'text-cyan-400' : 'text-slate-500'
                  }`}
                />
                <span>All iPhones</span>
              </span>
              <span className="px-1.5 py-0.5 rounded-md bg-white/6 text-slate-400 text-[10px] font-mono tabular-nums">
                {devices.length}
              </span>
            </button>
          )}
        </div>

        {/* Connected iPhones & Accounts */}
        <div className="space-y-2">
          <div className="px-2.5 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              My iPhones
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => onOpenAddIphone()}
                title="Add & set up a new iPhone"
                className="px-1.5 py-0.5 rounded-lg text-[10px] font-semibold bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-300 border border-indigo-500/30 inline-flex items-center gap-0.5 transition cursor-pointer"
              >
                <Plus className="w-3 h-3" /> Add
              </button>
              <button
                type="button"
                onClick={onDiscoverDevices}
                disabled={isDiscovering}
                title="Scan USB & Wi-Fi for connected iPhones"
                className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-white/8 transition cursor-pointer disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isDiscovering ? 'animate-spin text-cyan-400' : ''}`} />
              </button>
            </div>
          </div>

          <div className="space-y-1.5">
            {devices.map((dev) => {
              const isSelectedDev = dev.device_id === selectedDeviceId;
              const isRunning = dev.session?.state === 'RUNNING' || Boolean(dev.batch?.active);
              const modelTag = getDeviceModelTag(dev.model);
              return (
                <div
                  key={dev.device_id}
                  className={`rounded-xl border transition ${
                    isSelectedDev
                      ? 'bg-white/[0.04] border-white/12'
                      : 'bg-transparent border-transparent hover:bg-white/[0.02]'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      onSelectDevice(dev.device_id);
                      if (activeSection === 'fleet' || activeSection === 'niche_library') {
                        onSelectSection('live');
                      }
                    }}
                    className="w-full px-2.5 py-2 flex items-center gap-2 text-left cursor-pointer"
                  >
                    <span
                      className={`w-2 h-2 rounded-full flex-shrink-0 ${
                        dev.wda_alive ? 'bg-emerald-400' : 'bg-slate-600'
                      }`}
                    />
                    {dev.connection_type === 'wifi' ? (
                      <Wifi className="w-3.5 h-3.5 text-cyan-400 flex-shrink-0" />
                    ) : (
                      <Smartphone className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" />
                    )}
                    <span className="flex items-center gap-1.5 min-w-0 flex-1">
                      <span className="text-xs font-semibold text-slate-200 truncate">
                        {dev.name}
                      </span>
                      {modelTag && (
                        <span
                          title={dev.model}
                          className="px-1.5 py-0.5 rounded bg-white/[0.06] text-slate-300 border border-white/10 text-[9px] font-mono font-semibold flex-shrink-0"
                        >
                          {modelTag}
                        </span>
                      )}
                    </span>
                    {isRunning ? (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-semibold">
                        Live
                      </span>
                    ) : !dev.wda_alive && dev.device_id !== 'default' ? (
                      <span
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenAddIphone(dev.device_id);
                        }}
                        className="px-1.5 py-0.5 rounded bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/30 text-[10px] font-semibold"
                      >
                        Set Up
                      </span>
                    ) : null}
                  </button>

                  {isSelectedDev && dev.accounts.length > 0 && (
                    <div className="px-2 pb-2 space-y-0.5">
                      {dev.accounts.map((acct) => {
                        const isSelectedAcct = acct.account_id === selectedAccountId;
                        const meta = getPlatformMeta(acct.platform);
                        return (
                          <button
                            key={acct.account_id}
                            type="button"
                            onClick={() => {
                              onSelectAccount(dev.device_id, acct.account_id);
                              if (activeSection === 'fleet' || activeSection === 'niche_library') {
                                onSelectSection('live');
                              }
                            }}
                            className={`w-full px-2 py-1.5 rounded-lg text-[11px] flex items-center gap-2 transition cursor-pointer ${
                              isSelectedAcct
                                ? 'bg-indigo-500/15 text-white font-medium'
                                : 'text-slate-400 hover:text-slate-200 hover:bg-white/[0.04]'
                            }`}
                          >
                            <span
                              className={`px-1 py-0.2 rounded text-[9px] font-bold border ${meta.badgeClasses}`}
                            >
                              {meta.badge}
                            </span>
                            <span className="truncate font-mono">@{acct.handle}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Footer: Setup Guide & Connection Doctor */}
      <div className="p-3 border-t border-white/8 space-y-1.5">
        {!anyOnline && (
          <button
            type="button"
            onClick={onOpenOnboarding}
            className="w-full px-3 py-2 rounded-xl text-xs font-semibold bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-200 border border-indigo-500/30 flex items-center justify-center gap-2 transition cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            Setup Checklist
          </button>
        )}
        <button
          type="button"
          onClick={onOpenDoctor}
          className="w-full px-3 py-2 rounded-xl text-xs font-medium bg-white/[0.03] hover:bg-white/[0.07] text-slate-300 border border-white/8 flex items-center justify-between transition cursor-pointer"
        >
          <span className="flex items-center gap-2">
            <Stethoscope className="w-3.5 h-3.5 text-slate-400" />
            System Health
          </span>
          <span
            className={`w-2 h-2 rounded-full ${anyOnline ? 'bg-emerald-400' : 'bg-amber-400'}`}
          />
        </button>
      </div>
    </aside>
  );
}
