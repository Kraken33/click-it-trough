import { useState } from 'react';
import {
  ArrowLeftRight,
  CheckCircle2,
  Layers,
  Plus,
  RefreshCw,
  Trash2,
  User,
  XCircle,
} from 'lucide-react';
import type { AccountProfile, DeviceRecord } from '../types';

interface AccountManagerProps {
  device: DeviceRecord;
  selectedAccountId: string;
  switchingAccountId: string | null;
  switchFeedback: { ok: boolean; msg: string } | null;
  onSelectAccount: (accountId: string) => void;
  onSwitchNow: (accountId: string) => void;
  onAddAccount: (handle: string, displayName: string, cloneFromId?: string) => Promise<void>;
  onToggleAccountEnabled: (account: AccountProfile) => void;
  onDeleteAccount: (accountId: string) => void;
  onRunAllSequentially: () => void;
}

export function AccountManager({
  device,
  selectedAccountId,
  switchingAccountId,
  switchFeedback,
  onSelectAccount,
  onSwitchNow,
  onAddAccount,
  onToggleAccountEnabled,
  onDeleteAccount,
  onRunAllSequentially,
}: AccountManagerProps) {
  const [showAddForm, setShowAddForm] = useState(false);
  const [newHandle, setNewHandle] = useState('');
  const [newDisplayName, setNewDisplayName] = useState('');
  const [cloneFromId, setCloneFromId] = useState('');
  const [isCreating, setIsCreating] = useState(false);

  const selectedAcct = device.accounts.find((a) => a.account_id === selectedAccountId) || device.accounts[0];
  const isDeviceBusy = device.session?.state === 'RUNNING' || device.session?.state === 'PAUSED' || Boolean(device.batch?.active);
  const enabledCount = device.accounts.filter((a) => a.enabled).length;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newHandle.trim()) return;
    setIsCreating(true);
    try {
      await onAddAccount(newHandle.trim(), newDisplayName.trim(), cloneFromId || undefined);
      setNewHandle('');
      setNewDisplayName('');
      setCloneFromId('');
      setShowAddForm(false);
    } finally {
      setIsCreating(false);
    }
  };

  return (
    <div className="bg-[#12131a] border border-gray-800 rounded-2xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <User className="w-4 h-4 text-cyan-400" />
          <span className="text-xs font-bold text-white">
            TikTok Accounts on {device.name}
          </span>
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-gray-800 text-gray-300">
            {device.accounts.length} profile(s)
          </span>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {selectedAcct && (
            <button
              onClick={() => onSwitchNow(selectedAcct.account_id)}
              disabled={isDeviceBusy || switchingAccountId !== null}
              className="px-2.5 py-1.5 rounded-xl bg-purple-600/20 hover:bg-purple-600/30 text-purple-300 border border-purple-500/30 text-xs font-semibold flex items-center gap-1.5 transition disabled:opacity-50"
              title="Use TikTok's built-in Account Switcher on the phone via OCR"
            >
              {switchingAccountId === selectedAcct.account_id ? (
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <ArrowLeftRight className="w-3.5 h-3.5" />
              )}
              Switch on Phone
            </button>
          )}

          {enabledCount >= 2 && (
            <button
              onClick={onRunAllSequentially}
              disabled={isDeviceBusy}
              className="px-2.5 py-1.5 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 border border-cyan-500/30 text-xs font-semibold flex items-center gap-1.5 transition disabled:opacity-50"
              title="Warm all enabled accounts on this iPhone back-to-back with randomized cooldowns"
            >
              <Layers className="w-3.5 h-3.5" /> Run All Sequentially
            </button>
          )}

          <button
            onClick={() => setShowAddForm((prev) => !prev)}
            className="px-2.5 py-1.5 rounded-xl bg-gray-900 hover:bg-gray-800 text-gray-200 border border-gray-700 text-xs font-semibold flex items-center gap-1 transition"
          >
            <Plus className="w-3.5 h-3.5 text-pink-400" /> Add Account
          </button>
        </div>
      </div>

      {/* Account Pills Strip */}
      <div className="flex flex-wrap gap-2">
        {device.accounts.map((acct) => {
          const isSelected = acct.account_id === selectedAccountId;
          const isPhoneActive = acct.account_id === device.active_account_id;
          const todayVideos = acct.today_usage?.videos_watched ?? 0;
          const maxVideos = acct.daily_limits?.max_daily_videos ?? 150;

          return (
            <div
              key={acct.account_id}
              onClick={() => onSelectAccount(acct.account_id)}
              className={`cursor-pointer px-3 py-2 rounded-xl border text-xs flex items-center gap-2 transition ${
                isSelected
                  ? 'bg-pink-500/15 border-pink-500/40 text-white'
                  : 'bg-gray-900/70 border-gray-800 text-gray-300 hover:border-gray-700'
              } ${!acct.enabled ? 'opacity-55' : ''}`}
            >
              <span className="font-mono font-semibold text-cyan-300">@{acct.handle}</span>
              {isPhoneActive && (
                <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-semibold">
                  Active
                </span>
              )}
              <span className="text-[10px] text-gray-400">
                {todayVideos}/{maxVideos} vid
              </span>

              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onToggleAccountEnabled(acct);
                }}
                title={acct.enabled ? 'Disable in scheduler/batch' : 'Enable in scheduler/batch'}
                className={`px-1.5 py-0.5 rounded text-[10px] font-medium border ${
                  acct.enabled
                    ? 'bg-gray-800 text-gray-300 border-gray-700'
                    : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                }`}
              >
                {acct.enabled ? 'ON' : 'OFF'}
              </button>

              {device.accounts.length > 1 && (
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    if (confirm(`Delete account profile @${acct.handle}?`)) {
                      onDeleteAccount(acct.account_id);
                    }
                  }}
                  title="Delete account profile"
                  className="text-gray-500 hover:text-rose-400 transition"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              )}
            </div>
          );
        })}
      </div>

      {/* Sequential Batch Progress */}
      {device.batch?.active && (
        <div className="p-2.5 rounded-xl bg-cyan-950/30 border border-cyan-500/30 text-xs text-cyan-200 flex items-center justify-between">
          <span>{device.batch.status_text}</span>
          <span className="font-mono text-[11px]">
            {device.batch.completed.length}/{device.batch.queue.length} done
          </span>
        </div>
      )}

      {/* Switch Result Toast */}
      {switchFeedback && (
        <div
          className={`p-2.5 rounded-xl border text-xs flex items-center gap-2 ${
            switchFeedback.ok
              ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
              : 'bg-rose-500/15 border-rose-500/30 text-rose-300'
          }`}
        >
          {switchFeedback.ok ? (
            <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
          ) : (
            <XCircle className="w-4 h-4 flex-shrink-0" />
          )}
          <span>{switchFeedback.msg}</span>
        </div>
      )}

      {/* Add Account Form */}
      {showAddForm && (
        <form onSubmit={handleCreate} className="p-3 rounded-xl bg-gray-900/90 border border-gray-800 grid grid-cols-1 sm:grid-cols-4 gap-2">
          <input
            type="text"
            value={newHandle}
            onChange={(e) => setNewHandle(e.target.value)}
            placeholder="@tiktok_handle"
            required
            className="bg-black/50 border border-gray-700 rounded-lg px-2.5 py-1.5 text-xs text-white outline-none focus:border-pink-500"
          />
          <input
            type="text"
            value={newDisplayName}
            onChange={(e) => setNewDisplayName(e.target.value)}
            placeholder="Display label (optional)"
            className="bg-black/50 border border-gray-700 rounded-lg px-2.5 py-1.5 text-xs text-white outline-none focus:border-pink-500"
          />
          <select
            value={cloneFromId}
            onChange={(e) => setCloneFromId(e.target.value)}
            className="bg-black/50 border border-gray-700 rounded-lg px-2.5 py-1.5 text-xs text-gray-300 outline-none"
          >
            <option value="">Base template config</option>
            {device.accounts.map((a) => (
              <option key={a.account_id} value={a.account_id}>
                Clone from @{a.handle}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={isCreating}
            className="px-3 py-1.5 rounded-lg bg-pink-600 hover:bg-pink-500 text-white text-xs font-semibold transition disabled:opacity-50"
          >
            {isCreating ? 'Adding...' : 'Create Profile'}
          </button>
        </form>
      )}
    </div>
  );
}
