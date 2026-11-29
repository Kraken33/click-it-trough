import { useEffect, useMemo, useState } from 'react';
import {
  BookMarked,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Plus,
  Search,
  Smartphone,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import type { DeviceRecord, SeedProfile } from '../types';
import { parseBulkInput } from '../utils/bulkInput';
import { getPlatformMeta } from '../utils/platform';
import { formatDeviceDisplayName } from '../utils/device';
import { STARTER_NICHE_PACKS, type StarterNichePack } from '../config/starterPacks';
import { useConfirm } from './ui/ConfirmDialog';

interface SeedProfilesManagerProps {
  profiles: SeedProfile[];
  devices: DeviceRecord[];
  initialSelectedProfileId?: string;
  onRefreshAll: () => Promise<void>;
  onJumpToAccount?: (deviceId: string, accountId: string) => void;
}

export function SeedProfilesManager({
  profiles,
  devices,
  initialSelectedProfileId,
  onRefreshAll,
  onJumpToAccount,
}: SeedProfilesManagerProps) {
  const [selectedProfileId, setSelectedProfileId] = useState<string>(
    initialSelectedProfileId || profiles[0]?.profile_id || ''
  );
  const [profileQuery, setProfileQuery] = useState('');
  const [seedFilter, setSeedFilter] = useState('');

  // Create form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [createName, setCreateName] = useState('');
  const [createDesc, setCreateDesc] = useState('');
  const [createSeedSource, setCreateSeedSource] = useState<'empty' | 'global' | string>('empty');
  const [createBulkSeeds, setCreateBulkSeeds] = useState('');
  const [isCreating, setIsCreating] = useState(false);

  // Selected profile edit state
  const [editName, setEditName] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [bulkInput, setBulkInput] = useState('');
  const [isSaving, setIsSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; msg: string } | null>(null);

  // Delete confirmation state
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [keepSeedsOnDelete, setKeepSeedsOnDelete] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  // Bulk account assignment state
  const [draftAssignedIds, setDraftAssignedIds] = useState<string[]>([]);
  const [isSavingAssignments, setIsSavingAssignments] = useState(false);
  const [installingPackId, setInstallingPackId] = useState<string | null>(null);
  const confirmDialog = useConfirm();

  useEffect(() => {
    if (initialSelectedProfileId && profiles.some((p) => p.profile_id === initialSelectedProfileId)) {
      setSelectedProfileId(initialSelectedProfileId);
    }
  }, [initialSelectedProfileId]);

  useEffect(() => {
    if (!profiles.some((p) => p.profile_id === selectedProfileId)) {
      setSelectedProfileId(profiles[0]?.profile_id || '');
    }
  }, [profiles, selectedProfileId]);

  const selectedProfile = useMemo(
    () => profiles.find((p) => p.profile_id === selectedProfileId) || null,
    [profiles, selectedProfileId]
  );

  useEffect(() => {
    if (selectedProfile) {
      setEditName(selectedProfile.name);
      setEditDesc(selectedProfile.description || '');
      setDraftAssignedIds(selectedProfile.assigned_account_ids || []);
      setConfirmingDelete(false);
      setKeepSeedsOnDelete(false);
      setSeedFilter('');
    }
  }, [selectedProfile?.profile_id, selectedProfile?.updated_at, selectedProfile?.account_count]);

  const filteredProfiles = useMemo(() => {
    const q = profileQuery.trim().toLowerCase();
    if (!q) return profiles;
    return profiles.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        (p.description || '').toLowerCase().includes(q) ||
        p.seed_terms.some((t) => t.toLowerCase().includes(q))
    );
  }, [profiles, profileQuery]);

  const filteredSeeds = useMemo(() => {
    if (!selectedProfile) return [];
    const q = seedFilter.trim().toLowerCase();
    if (!q) return selectedProfile.seed_terms;
    return selectedProfile.seed_terms.filter((t) => t.toLowerCase().includes(q));
  }, [selectedProfile, seedFilter]);

  const allAccounts = useMemo(() => {
    const rows: Array<{
      deviceId: string;
      deviceName: string;
      account: DeviceRecord['accounts'][number];
    }> = [];
    for (const dev of devices) {
      for (const acct of dev.accounts || []) {
        rows.push({ deviceId: dev.device_id, deviceName: formatDeviceDisplayName(dev), account: acct });
      }
    }
    return rows;
  }, [devices]);

  const assignmentsDirty = useMemo(() => {
    if (!selectedProfile) return false;
    const orig = [...(selectedProfile.assigned_account_ids || [])].sort().join(',');
    const cur = [...draftAssignedIds].sort().join(',');
    return orig !== cur;
  }, [selectedProfile, draftAssignedIds]);

  const detailsDirty = Boolean(
    selectedProfile &&
      (editName.trim() !== selectedProfile.name || editDesc.trim() !== (selectedProfile.description || ''))
  );

  const flash = (ok: boolean, msg: string) => {
    setFeedback({ ok, msg });
    setTimeout(() => setFeedback(null), 3200);
  };

  const handleCreateProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!createName.trim()) return;
    setIsCreating(true);
    try {
      const payload: Record<string, any> = {
        name: createName.trim(),
        description: createDesc.trim(),
      };
      const typedSeeds = parseBulkInput(createBulkSeeds, false);
      if (typedSeeds.length > 0) {
        payload.seed_terms = typedSeeds;
      } else if (createSeedSource === 'global') {
        payload.import_global_seeds = true;
      } else if (createSeedSource !== 'empty') {
        payload.duplicate_from_profile_id = createSeedSource;
      } else {
        payload.seed_terms = [];
      }

      const res = await fetch('/api/seed-profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        flash(false, data.detail || 'Failed to create seed profile');
        return;
      }
      await onRefreshAll();
      if (data.profile?.profile_id) {
        setSelectedProfileId(data.profile.profile_id);
      }
      setCreateName('');
      setCreateDesc('');
      setCreateBulkSeeds('');
      setCreateSeedSource('empty');
      setShowCreateForm(false);
      flash(true, `Created profile "${data.profile?.name || createName.trim()}"`);
    } finally {
      setIsCreating(false);
    }
  };

  const updateProfileOnServer = async (
    profileId: string,
    body: { name?: string; description?: string; seed_terms?: string[] },
    successMsg: string
  ) => {
    setIsSaving(true);
    try {
      const res = await fetch(`/api/seed-profiles/${encodeURIComponent(profileId)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        flash(false, data.detail || 'Failed to update seed profile');
        return;
      }
      await onRefreshAll();
      flash(true, successMsg);
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveDetails = async () => {
    if (!selectedProfile || !editName.trim()) return;
    await updateProfileOnServer(
      selectedProfile.profile_id,
      { name: editName.trim(), description: editDesc.trim() },
      `Saved details for "${editName.trim()}"`
    );
  };

  const handleAddSeeds = async () => {
    if (!selectedProfile || !bulkInput.trim()) return;
    const incoming = parseBulkInput(bulkInput, false);
    if (incoming.length === 0) return;
    const existingLower = new Set(selectedProfile.seed_terms.map((t) => t.toLowerCase()));
    const fresh = incoming.filter((t) => !existingLower.has(t.toLowerCase()));
    if (fresh.length === 0) {
      setBulkInput('');
      flash(true, 'All entered terms are already in this profile');
      return;
    }
    const nextTerms = [...selectedProfile.seed_terms, ...fresh];
    setBulkInput('');
    await updateProfileOnServer(
      selectedProfile.profile_id,
      { seed_terms: nextTerms },
      `Added ${fresh.length} seed term(s) · synced to ${selectedProfile.account_count} account(s)`
    );
  };

  const handleRemoveSeed = async (term: string) => {
    if (!selectedProfile) return;
    const nextTerms = selectedProfile.seed_terms.filter((t) => t !== term);
    await updateProfileOnServer(
      selectedProfile.profile_id,
      { seed_terms: nextTerms },
      `Removed "${term}"`
    );
  };

  const handleClearSeeds = async () => {
    if (!selectedProfile || selectedProfile.seed_terms.length === 0) return;
    const ok = await confirmDialog({
      title: `Clear all ${selectedProfile.seed_terms.length} seed terms?`,
      description: `This removes every search seed from "${selectedProfile.name}".`,
      confirmLabel: 'Clear Terms',
      tone: 'danger',
    });
    if (!ok) {
      return;
    }
    await updateProfileOnServer(
      selectedProfile.profile_id,
      { seed_terms: [] },
      `Cleared all seed terms from "${selectedProfile.name}"`
    );
  };

  const handleCreateStarterPack = async (pack: StarterNichePack) => {
    setInstallingPackId(pack.id);
    try {
      const res = await fetch('/api/seed-profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: pack.name,
          description: pack.description,
          seed_terms: pack.seed_terms,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        flash(false, data.detail || `Could not install "${pack.name}"`);
        return;
      }
      await onRefreshAll();
      if (data.profile?.profile_id) {
        setSelectedProfileId(data.profile.profile_id);
      }
      flash(true, `Added "${pack.name}" starter pack (${pack.seed_terms.length} seeds)`);
    } finally {
      setInstallingPackId(null);
    }
  };

  const handleImportGlobalSeeds = async () => {
    if (!selectedProfile) return;
    setIsSaving(true);
    try {
      const cfgRes = await fetch('/api/config');
      if (!cfgRes.ok) {
        flash(false, 'Failed to read global default seeds');
        return;
      }
      const cfgData = await cfgRes.json();
      const globalSeeds: string[] = cfgData?.niche?.seed_terms || [];
      const existingLower = new Set(selectedProfile.seed_terms.map((t) => t.toLowerCase()));
      const fresh = globalSeeds.filter((t) => !existingLower.has(String(t).toLowerCase()));
      if (fresh.length === 0) {
        flash(true, 'All global default seeds are already in this profile');
        return;
      }
      await updateProfileOnServer(
        selectedProfile.profile_id,
        { seed_terms: [...selectedProfile.seed_terms, ...fresh] },
        `Imported ${fresh.length} global default seed term(s)`
      );
    } finally {
      setIsSaving(false);
    }
  };

  const handleDuplicateProfile = async () => {
    if (!selectedProfile) return;
    setIsSaving(true);
    try {
      const res = await fetch('/api/seed-profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: `${selectedProfile.name} (Copy)`,
          duplicate_from_profile_id: selectedProfile.profile_id,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.profile?.profile_id) {
        await onRefreshAll();
        setSelectedProfileId(data.profile.profile_id);
        flash(true, `Duplicated as "${data.profile.name}"`);
      }
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteProfile = async () => {
    if (!selectedProfile) return;
    setIsDeleting(true);
    try {
      const res = await fetch(
        `/api/seed-profiles/${encodeURIComponent(selectedProfile.profile_id)}?keep_seeds=${keepSeedsOnDelete ? 'true' : 'false'}`,
        { method: 'DELETE' }
      );
      if (!res.ok) {
        flash(false, 'Failed to delete profile');
        return;
      }
      const deletedName = selectedProfile.name;
      setConfirmingDelete(false);
      await onRefreshAll();
      flash(true, `Deleted profile "${deletedName}"`);
    } finally {
      setIsDeleting(false);
    }
  };

  const toggleDraftAccount = (accountId: string) => {
    setDraftAssignedIds((prev) =>
      prev.includes(accountId) ? prev.filter((id) => id !== accountId) : [...prev, accountId]
    );
  };

  const handleSaveAssignments = async () => {
    if (!selectedProfile) return;
    setIsSavingAssignments(true);
    try {
      const res = await fetch(
        `/api/seed-profiles/${encodeURIComponent(selectedProfile.profile_id)}/accounts`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ account_ids: draftAssignedIds }),
        }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        flash(false, data.detail || 'Failed to update account assignments');
        return;
      }
      await onRefreshAll();
      flash(
        true,
        `Updated "${selectedProfile.name}" · now live-linked to ${draftAssignedIds.length} account(s)`
      );
    } finally {
      setIsSavingAssignments(false);
    }
  };

  const bulkCount = parseBulkInput(bulkInput, false).length;
  const createBulkCount = parseBulkInput(createBulkSeeds, false).length;

  return (
    <div className="max-w-7xl mx-auto w-full p-6 space-y-5">
      {/* Top Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-[#10121b] border border-white/8 rounded-2xl p-5">
        <div>
          <h2 className="text-base font-bold text-white flex items-center gap-2">
            <BookMarked className="w-4 h-4 text-cyan-400" /> Niche Seed Packs
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Create reusable niche search collections and live-link them to any of your accounts.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowCreateForm((prev) => !prev)}
          className="px-3.5 py-2 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white flex items-center gap-1.5 shadow-md shadow-indigo-500/15 transition cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" /> New Niche Pack
        </button>
      </div>

      {/* Curated 1-Click Starter Packs */}
      <div className="bg-[#10121b] border border-white/8 rounded-2xl p-4 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-200">Quick-Install Starter Niche Packs</span>
          <span className="text-[11px] text-slate-500">1-click creator templates</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {STARTER_NICHE_PACKS.map((pack) => (
            <button
              key={pack.id}
              type="button"
              disabled={installingPackId !== null}
              onClick={() => handleCreateStarterPack(pack)}
              className="px-3 py-1.5 rounded-xl bg-white/[0.04] hover:bg-indigo-500/15 text-slate-200 hover:text-indigo-200 border border-white/10 hover:border-indigo-500/35 text-xs font-medium transition cursor-pointer disabled:opacity-50"
            >
              {installingPackId === pack.id ? 'Installing...' : `+ ${pack.name} (${pack.seed_terms.length})`}
            </button>
          ))}
        </div>
      </div>

      {/* Feedback Toast */}
      {feedback && (
        <div
          className={`p-3 rounded-xl border text-xs flex items-center justify-between ${
            feedback.ok
              ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
              : 'bg-rose-500/15 border-rose-500/30 text-rose-300'
          }`}
        >
          <span className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
            {feedback.msg}
          </span>
          <button type="button" onClick={() => setFeedback(null)} className="text-gray-400 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Create New Profile Form */}
      {showCreateForm && (
        <form
          onSubmit={handleCreateProfile}
          className="bg-[#12131a] border border-cyan-500/40 rounded-2xl p-5 space-y-3 shadow-lg shadow-cyan-950/20"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-cyan-300 flex items-center gap-1.5">
              <Plus className="w-3.5 h-3.5" /> Create Seed Search Profile
            </span>
            <button
              type="button"
              onClick={() => setShowCreateForm(false)}
              className="text-xs text-gray-400 hover:text-white"
            >
              Cancel
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input
              type="text"
              required
              value={createName}
              onChange={(e) => setCreateName(e.target.value)}
              placeholder="Profile name (e.g. Cryptocurrency Blog)"
              className="bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
            />
            <input
              type="text"
              value={createDesc}
              onChange={(e) => setCreateDesc(e.target.value)}
              placeholder="Description (optional)"
              className="bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-xs text-white outline-none focus:border-cyan-500"
            />
            <select
              value={createSeedSource}
              onChange={(e) => setCreateSeedSource(e.target.value)}
              disabled={createBulkCount > 0}
              className="bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-xs text-gray-200 outline-none focus:border-cyan-500 disabled:opacity-50"
            >
              <option value="empty">Start empty (or paste seeds below)</option>
              <option value="global">Seed from Global Default Config</option>
              {profiles.map((p) => (
                <option key={p.profile_id} value={p.profile_id}>
                  Duplicate from "{p.name}" ({p.seed_terms.length} seeds)
                </option>
              ))}
            </select>
          </div>

          <div>
            <textarea
              rows={3}
              value={createBulkSeeds}
              onChange={(e) => setCreateBulkSeeds(e.target.value)}
              placeholder="Optional initial search seeds — paste comma-separated, newline-separated, or #hashtags (e.g. bitcoin news, crypto trading, ethereum defi, solana ecosystem)"
              className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-xs text-gray-200 outline-none focus:border-cyan-500 resize-y"
            />
          </div>

          <div className="flex items-center justify-between">
            <span className="text-[11px] text-gray-400">
              {createBulkCount > 0
                ? `${createBulkCount} seed term(s) parsed from input`
                : 'You can add or bulk-paste more seeds anytime after creating.'}
            </span>
            <button
              type="submit"
              disabled={isCreating || !createName.trim()}
              className="px-4 py-2 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white transition disabled:opacity-50 cursor-pointer"
            >
              {isCreating ? 'Creating...' : 'Create Profile'}
            </button>
          </div>
        </form>
      )}

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left Column: Profiles Directory */}
        <div className="lg:col-span-4 bg-[#12131a] border border-gray-800 rounded-2xl p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-gray-200">
              Saved Profiles ({profiles.length})
            </span>
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={profileQuery}
              onChange={(e) => setProfileQuery(e.target.value)}
              placeholder="Filter profiles or seed terms..."
              className="w-full bg-gray-900 border border-gray-800 rounded-lg pl-8 pr-3 py-1.5 text-xs text-gray-200 outline-none focus:border-cyan-500"
            />
          </div>

          <div className="space-y-2 max-h-[600px] overflow-y-auto pr-1">
            {filteredProfiles.length === 0 ? (
              <div className="text-center py-10 px-3 text-gray-500 text-xs space-y-2">
                <BookMarked className="w-7 h-7 mx-auto text-gray-600" />
                <p>
                  {profiles.length === 0
                    ? 'No seed profiles yet. Click "New Seed Profile" to create your first niche.'
                    : 'No profiles match your filter.'}
                </p>
              </div>
            ) : (
              filteredProfiles.map((p) => {
                const isSelected = p.profile_id === selectedProfile?.profile_id;
                return (
                  <button
                    key={p.profile_id}
                    type="button"
                    onClick={() => setSelectedProfileId(p.profile_id)}
                    className={`w-full text-left p-3 rounded-xl border transition cursor-pointer ${
                      isSelected
                        ? 'bg-cyan-500/15 border-cyan-500/40 shadow-sm shadow-cyan-500/10'
                        : 'bg-gray-900/70 border-gray-800 hover:border-gray-700'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className={`text-xs font-bold truncate ${isSelected ? 'text-white' : 'text-gray-200'}`}>
                        {p.name}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-mono flex-shrink-0">
                        {p.seed_terms.length} seeds
                      </span>
                    </div>
                    {p.description && (
                      <p className="text-[11px] text-gray-400 line-clamp-2 mt-1">{p.description}</p>
                    )}
                    <div className="flex items-center justify-between mt-2 text-[10px] text-gray-500">
                      <span className="inline-flex items-center gap-1 text-indigo-300">
                        <Users className="w-3 h-3" /> {p.account_count} account(s)
                      </span>
                      {p.seed_terms.length > 0 && (
                        <span className="truncate max-w-[150px] font-mono text-gray-500">
                          {p.seed_terms.slice(0, 2).join(', ')}
                          {p.seed_terms.length > 2 ? '…' : ''}
                        </span>
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right Column: Selected Profile Editor */}
        <div className="lg:col-span-8 space-y-4">
          {!selectedProfile ? (
            <div className="bg-[#12131a] border border-gray-800 rounded-2xl p-10 text-center text-gray-400 space-y-3">
              <BookMarked className="w-10 h-10 mx-auto text-gray-600" />
              <p className="text-sm font-semibold text-gray-200">Select or Create a Seed Search Profile</p>
              <p className="text-xs text-gray-500 max-w-md mx-auto">
                Organize search seeds by niche (like Cryptocurrency Blog, Fitness, or AI Tools) and apply them across multiple accounts with live synchronization.
              </p>
            </div>
          ) : (
            <>
              {/* Card 1: Profile Metadata & Actions */}
              <div className="bg-[#12131a] border border-gray-800 rounded-2xl p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-white flex items-center gap-2">
                    Profile Settings
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 font-medium">
                      Live-linked to {selectedProfile.account_count} account(s)
                    </span>
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={handleDuplicateProfile}
                      disabled={isSaving}
                      className="px-2.5 py-1.5 rounded-lg bg-gray-900 hover:bg-gray-800 text-gray-300 border border-gray-700 text-xs font-medium flex items-center gap-1 transition cursor-pointer"
                    >
                      <Copy className="w-3 h-3" /> Duplicate
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmingDelete((prev) => !prev)}
                      className="px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 text-xs font-medium flex items-center gap-1 transition cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" /> Delete
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
                  <div className="md:col-span-5">
                    <label className="text-[10px] text-gray-400 block mb-1">Profile Name</label>
                    <input
                      type="text"
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-1.5 text-xs text-white outline-none focus:border-cyan-500"
                    />
                  </div>
                  <div className="md:col-span-5">
                    <label className="text-[10px] text-gray-400 block mb-1">Description</label>
                    <input
                      type="text"
                      value={editDesc}
                      onChange={(e) => setEditDesc(e.target.value)}
                      placeholder="Optional notes about this niche..."
                      className="w-full bg-gray-900 border border-gray-700 rounded-lg px-3 py-1.5 text-xs text-gray-200 outline-none focus:border-cyan-500"
                    />
                  </div>
                  <div className="md:col-span-2 flex items-end">
                    <button
                      type="button"
                      onClick={handleSaveDetails}
                      disabled={!detailsDirty || isSaving || !editName.trim()}
                      className="w-full py-1.5 px-3 rounded-lg text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 text-white transition disabled:opacity-40 cursor-pointer"
                    >
                      Save
                    </button>
                  </div>
                </div>

                {/* Delete Confirmation Drawer */}
                {confirmingDelete && (
                  <div className="p-3 rounded-xl bg-rose-950/30 border border-rose-500/40 space-y-2.5">
                    <p className="text-xs text-rose-200 font-semibold">
                      Delete "{selectedProfile.name}"?
                      {selectedProfile.account_count > 0 &&
                        ` (${selectedProfile.account_count} account(s) are currently linked to this profile.)`}
                    </p>
                    {selectedProfile.account_count > 0 && (
                      <label className="flex items-center gap-2 text-xs text-gray-300 cursor-pointer select-none">
                        <input
                          type="checkbox"
                          checked={keepSeedsOnDelete}
                          onChange={(e) => setKeepSeedsOnDelete(e.target.checked)}
                          className="accent-cyan-500 rounded"
                        />
                        <span>Keep a copy of these {selectedProfile.seed_terms.length} seed(s) as custom overrides on unlinked accounts</span>
                      </label>
                    )}
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={handleDeleteProfile}
                        disabled={isDeleting}
                        className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-semibold transition cursor-pointer disabled:opacity-50"
                      >
                        {isDeleting ? 'Deleting...' : 'Confirm Delete'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmingDelete(false)}
                        className="px-3 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 text-xs font-medium transition cursor-pointer"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
              </div>

              {/* Card 2: Search Seed Terms Editor */}
              <div className="bg-[#12131a] border border-gray-800 rounded-2xl p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Search className="w-4 h-4 text-cyan-400" />
                    <span className="text-xs font-bold text-white">
                      Search Seed Terms ({selectedProfile.seed_terms.length})
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={handleImportGlobalSeeds}
                      disabled={isSaving}
                      className="px-2.5 py-1 rounded-lg bg-gray-900 hover:bg-gray-800 text-cyan-300 border border-gray-700 text-[11px] font-medium flex items-center gap-1 transition cursor-pointer"
                      title="Append workspace default seed terms"
                    >
                      <Download className="w-3 h-3" /> Import Default Seeds
                    </button>
                    {selectedProfile.seed_terms.length > 0 && (
                      <button
                        type="button"
                        onClick={handleClearSeeds}
                        disabled={isSaving}
                        className="text-[11px] text-gray-500 hover:text-rose-400 transition cursor-pointer"
                      >
                        Clear all ({selectedProfile.seed_terms.length})
                      </button>
                    )}
                  </div>
                </div>

                <div className="flex flex-col sm:flex-row gap-2">
                  <textarea
                    rows={2}
                    value={bulkInput}
                    onChange={(e) => setBulkInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey && !bulkInput.includes('\n')) {
                        e.preventDefault();
                        handleAddSeeds();
                      }
                    }}
                    placeholder="Add single or bulk seeds: #bitcoin #defi #web3, or comma / newline separated list..."
                    className="flex-1 bg-gray-900 border border-gray-700 text-gray-200 text-xs rounded-lg px-3 py-2 outline-none focus:border-cyan-500 resize-y"
                  />
                  <button
                    type="button"
                    onClick={handleAddSeeds}
                    disabled={isSaving || bulkCount === 0}
                    className="px-4 py-2 bg-cyan-600 hover:bg-cyan-500 text-white rounded-lg text-xs font-semibold transition whitespace-nowrap disabled:opacity-40 cursor-pointer self-stretch sm:self-end"
                  >
                    {bulkCount > 1 ? `Add (${bulkCount}) Terms` : 'Add Term'}
                  </button>
                </div>

                {selectedProfile.seed_terms.length > 10 && (
                  <div className="relative">
                    <Search className="w-3 h-3 text-gray-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={seedFilter}
                      onChange={(e) => setSeedFilter(e.target.value)}
                      placeholder="Filter seed terms in this profile..."
                      className="w-full bg-gray-950 border border-gray-800 rounded-lg pl-7 pr-3 py-1 text-[11px] text-gray-300 outline-none focus:border-cyan-500"
                    />
                  </div>
                )}

                <div className="flex flex-wrap gap-1.5 max-h-56 overflow-y-auto p-1">
                  {filteredSeeds.length === 0 ? (
                    <p className="text-xs text-gray-500 italic py-4 px-2">
                      {selectedProfile.seed_terms.length === 0
                        ? 'No search seed terms yet. Paste or add terms above.'
                        : 'No seed terms match your filter.'}
                    </p>
                  ) : (
                    filteredSeeds.map((term) => (
                      <span
                        key={term}
                        className="px-2.5 py-1 rounded-lg bg-white/[0.04] text-cyan-200 border border-cyan-500/20 text-xs inline-flex items-center gap-2"
                      >
                        <Search className="w-3 h-3 text-cyan-400/80" />
                        <span>{term}</span>
                        <button
                          type="button"
                          onClick={() => handleRemoveSeed(term)}
                          disabled={isSaving}
                          className="text-gray-500 hover:text-rose-400 transition cursor-pointer"
                          title={`Remove "${term}"`}
                        >
                          ×
                        </button>
                      </span>
                    ))
                  )}
                </div>
              </div>

              {/* Card 3: Assigned Accounts (Cross-Device Bulk Assignment) */}
              <div className="bg-[#12131a] border border-gray-800 rounded-2xl p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-xs font-bold text-white flex items-center gap-2">
                      <Users className="w-4 h-4 text-indigo-400" />
                      Assigned Accounts ({draftAssignedIds.length} / {allAccounts.length})
                    </span>
                    <p className="text-[11px] text-gray-400 mt-0.5">
                      Select which accounts should use "{selectedProfile.name}". Changes sync live to all checked accounts.
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setDraftAssignedIds(allAccounts.map((r) => r.account.account_id))}
                      className="text-[11px] px-2 py-1 rounded bg-gray-900 hover:bg-gray-800 text-gray-300 border border-gray-800 transition cursor-pointer"
                    >
                      Select All
                    </button>
                    <button
                      type="button"
                      onClick={() => setDraftAssignedIds([])}
                      className="text-[11px] px-2 py-1 rounded bg-gray-900 hover:bg-gray-800 text-gray-400 border border-gray-800 transition cursor-pointer"
                    >
                      Unselect All
                    </button>
                    <button
                      type="button"
                      onClick={handleSaveAssignments}
                      disabled={!assignmentsDirty || isSavingAssignments}
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold flex items-center gap-1.5 transition disabled:opacity-40 cursor-pointer"
                    >
                      <Check className="w-3.5 h-3.5" />
                      {isSavingAssignments ? 'Applying...' : 'Apply Assignments'}
                    </button>
                  </div>
                </div>

                {allAccounts.length === 0 ? (
                  <p className="text-xs text-gray-500 italic py-4">No accounts registered on any device yet.</p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-64 overflow-y-auto pr-1">
                    {allAccounts.map(({ deviceId, deviceName, account }) => {
                      const checked = draftAssignedIds.includes(account.account_id);
                      const meta = getPlatformMeta(account.platform);
                      const otherProfile =
                        account.seed_profile_id && account.seed_profile_id !== selectedProfile.profile_id
                          ? account.seed_profile_name || account.seed_profile_id
                          : '';

                      return (
                        <div
                          key={account.account_id}
                          onClick={() => toggleDraftAccount(account.account_id)}
                          className={`p-2.5 rounded-xl border flex items-center justify-between gap-2 cursor-pointer transition ${
                            checked
                              ? 'bg-indigo-500/15 border-indigo-500/40'
                              : 'bg-gray-900/60 border-gray-800 hover:border-gray-700'
                          }`}
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleDraftAccount(account.account_id)}
                              onClick={(e) => e.stopPropagation()}
                              className="accent-indigo-500 rounded cursor-pointer"
                            />
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5">
                                <span
                                  className={`px-1 py-0.2 rounded text-[9px] font-bold uppercase border ${meta.badgeClasses}`}
                                >
                                  {meta.badge}
                                </span>
                                <span className="text-xs font-mono font-semibold text-cyan-300 truncate">
                                  @{account.handle}
                                </span>
                              </div>
                              <div className="flex items-center gap-1.5 mt-0.5 text-[10px] text-gray-500">
                                <Smartphone className="w-2.5 h-2.5" />
                                <span className="truncate">{deviceName}</span>
                                {otherProfile && (
                                  <span className="px-1.5 py-0.2 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 truncate max-w-[120px]">
                                    Currently: {otherProfile}
                                  </span>
                                )}
                              </div>
                            </div>
                          </div>

                          {onJumpToAccount && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onJumpToAccount(deviceId, account.account_id);
                              }}
                              className="text-[10px] px-2 py-1 rounded bg-gray-800 hover:bg-gray-700 text-gray-300 flex-shrink-0"
                            >
                              Open
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
