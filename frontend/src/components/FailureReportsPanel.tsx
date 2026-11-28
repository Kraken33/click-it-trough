import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bug,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Eye,
  Lightbulb,
  RefreshCw,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react';
import type {
  FailureReportDetail,
  FailureReportItem,
  FailureReportSummary,
} from '../types';
import { useConfirm } from './ui/ConfirmDialog';

interface FailureReportsPanelProps {
  selectedDeviceId: string;
  selectedAccountId: string;
  refreshNonce: number;
  onSummaryChange?: (summary: FailureReportSummary) => void;
}

function severityBadge(severity: string) {
  const s = (severity || 'error').toLowerCase();
  if (s === 'critical') {
    return 'bg-red-500/20 text-red-300 border-red-500/40';
  }
  if (s === 'warning') {
    return 'bg-amber-500/20 text-amber-300 border-amber-500/40';
  }
  return 'bg-rose-500/20 text-rose-300 border-rose-500/40';
}

export function FailureReportsPanel({
  selectedDeviceId,
  selectedAccountId,
  refreshNonce,
  onSummaryChange,
}: FailureReportsPanelProps) {
  const [scope, setScope] = useState<'device' | 'fleet'>('device');
  const [statusFilter, setStatusFilter] = useState<'all' | 'unresolved' | 'resolved'>('all');
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [failures, setFailures] = useState<FailureReportItem[]>([]);
  const [summary, setSummary] = useState<FailureReportSummary>({
    total: 0,
    unresolved: 0,
    critical: 0,
    last_24h: 0,
    by_category: {},
  });
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [selectedDetail, setSelectedDetail] = useState<FailureReportDetail | null>(null);
  const [isLoadingDetail, setIsLoadingDetail] = useState<boolean>(false);
  const [showAnnotated, setShowAnnotated] = useState<boolean>(true);
  const [copiedMd, setCopiedMd] = useState<boolean>(false);
  const [resolutionNote, setResolutionNote] = useState<string>('');
  const [isUpdatingResolution, setIsUpdatingResolution] = useState<boolean>(false);
  const [isClearingAll, setIsClearingAll] = useState<boolean>(false);
  const confirmDialog = useConfirm();

  const dialogRef = useRef<HTMLDialogElement | null>(null);

  const fetchFailures = async () => {
    setIsLoading(true);
    try {
      const params = new URLSearchParams({ limit: '60' });
      if (scope === 'device' && selectedDeviceId) {
        params.set('device_id', selectedDeviceId);
      }
      if (statusFilter === 'unresolved') {
        params.set('resolved', 'false');
      } else if (statusFilter === 'resolved') {
        params.set('resolved', 'true');
      }
      if (categoryFilter !== 'all') {
        params.set('category', categoryFilter);
      }
      const res = await fetch(`/api/failures?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setFailures(data.failures || []);
        if (data.summary) {
          setSummary(data.summary);
          onSummaryChange?.(data.summary);
        }
      }
    } catch (e) {
      console.error('Failed to fetch failures', e);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchFailures();
  }, [scope, statusFilter, categoryFilter, selectedDeviceId, selectedAccountId, refreshNonce]);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (selectedDetail && !dlg.open) {
      dlg.showModal();
    } else if (!selectedDetail && dlg.open) {
      dlg.close();
    }
  }, [selectedDetail]);

  // Safari fallback for <dialog closedby="any"> light-dismiss
  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg || 'closedBy' in HTMLDialogElement.prototype) return;

    const isOutside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };

    let pressedOutside = false;
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) {
        dlg.close();
      }
      pressedOutside = false;
    };
    dlg.addEventListener('pointerdown', onDown);
    dlg.addEventListener('pointerup', onUp);
    return () => {
      dlg.removeEventListener('pointerdown', onDown);
      dlg.removeEventListener('pointerup', onUp);
    };
  }, []);

  const openDetail = async (failureId: string) => {
    setIsLoadingDetail(true);
    setShowAnnotated(true);
    setCopiedMd(false);
    try {
      const res = await fetch(`/api/failures/${encodeURIComponent(failureId)}`);
      if (res.ok) {
        const detail: FailureReportDetail = await res.json();
        setResolutionNote(detail.resolution_note || '');
        setSelectedDetail(detail);
      }
    } catch (e) {
      console.error('Failed to load failure detail', e);
    } finally {
      setIsLoadingDetail(false);
    }
  };

  const toggleResolved = async (item: FailureReportItem, noteOverride?: string) => {
    setIsUpdatingResolution(true);
    try {
      const nextResolved = !item.resolved;
      const res = await fetch(`/api/failures/${encodeURIComponent(item.failure_id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          resolved: nextResolved,
          resolution_note: noteOverride !== undefined ? noteOverride : item.resolution_note || '',
        }),
      });
      if (res.ok) {
        const data = await res.json();
        const updated = data.failure;
        if (selectedDetail && selectedDetail.failure_id === item.failure_id) {
          setSelectedDetail((prev) => (prev ? { ...prev, ...updated } : null));
        }
        await fetchFailures();
      }
    } catch (e) {
      console.error('Failed to update failure resolution', e);
    } finally {
      setIsUpdatingResolution(false);
    }
  };

  const deleteFailure = async (failureId: string) => {
    try {
      const res = await fetch(`/api/failures/${encodeURIComponent(failureId)}`, { method: 'DELETE' });
      if (res.ok) {
        if (selectedDetail?.failure_id === failureId) {
          dialogRef.current?.close();
          setSelectedDetail(null);
        }
        await fetchFailures();
      }
    } catch (e) {
      console.error('Failed to delete failure report', e);
    }
  };

  const clearResolved = async () => {
    try {
      const res = await fetch('/api/failures?resolved_only=true', { method: 'DELETE' });
      if (res.ok) {
        await fetchFailures();
      }
    } catch (e) {
      console.error('Failed to clear resolved failures', e);
    }
  };

  const clearAll = async () => {
    if (summary.total === 0 && failures.length === 0) return;
    const ok = await confirmDialog({
      title: `Clear all ${summary.total || failures.length} diagnostic report(s)?`,
      description: 'All captured screenshots and diagnostic logs will be permanently deleted.',
      confirmLabel: 'Clear All',
      tone: 'danger',
    });
    if (!ok) {
      return;
    }
    setIsClearingAll(true);
    try {
      const res = await fetch('/api/failures?resolved_only=false', { method: 'DELETE' });
      if (res.ok) {
        if (selectedDetail) {
          dialogRef.current?.close();
          setSelectedDetail(null);
        }
        await fetchFailures();
      }
    } catch (e) {
      console.error('Failed to clear all failures', e);
    } finally {
      setIsClearingAll(false);
    }
  };

  const copyMarkdown = async () => {
    if (!selectedDetail?.markdown_report) return;
    try {
      await navigator.clipboard.writeText(selectedDetail.markdown_report);
      setCopiedMd(true);
      setTimeout(() => setCopiedMd(false), 2000);
    } catch (e) {
      console.error('Clipboard copy failed', e);
    }
  };

  const categories = Object.keys(summary.by_category || {});

  return (
    <div className="space-y-4">
      {/* KPI Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="p-3 bg-gray-900/70 border border-gray-800 rounded-xl">
          <span className="text-[11px] text-gray-400">Total Reports</span>
          <div className="text-xl font-bold text-white mt-0.5">{summary.total}</div>
        </div>
        <div className="p-3 bg-gray-900/70 border border-red-500/25 rounded-xl">
          <span className="text-[11px] text-red-300">Open / Unresolved</span>
          <div className="text-xl font-bold text-red-400 mt-0.5">{summary.unresolved}</div>
        </div>
        <div className="p-3 bg-gray-900/70 border border-amber-500/25 rounded-xl">
          <span className="text-[11px] text-amber-300">Open Critical</span>
          <div className="text-xl font-bold text-amber-400 mt-0.5">{summary.critical}</div>
        </div>
        <div className="p-3 bg-gray-900/70 border border-cyan-500/25 rounded-xl">
          <span className="text-[11px] text-cyan-300">Last 24 Hours</span>
          <div className="text-xl font-bold text-cyan-400 mt-0.5">{summary.last_24h}</div>
        </div>
      </div>

      {/* Filters & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-gray-900/50 border border-gray-800 rounded-xl p-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-lg bg-gray-950 border border-gray-800 p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setScope('device')}
              className={`px-2.5 py-1 rounded-md font-medium transition ${
                scope === 'device' ? 'bg-pink-500/20 text-pink-300' : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              This Device
            </button>
            <button
              type="button"
              onClick={() => setScope('fleet')}
              className={`px-2.5 py-1 rounded-md font-medium transition ${
                scope === 'fleet' ? 'bg-pink-500/20 text-pink-300' : 'text-gray-400 hover:text-gray-200'
              }`}
            >
              All Devices
            </button>
          </div>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as 'all' | 'unresolved' | 'resolved')}
            className="bg-gray-950 border border-gray-800 text-gray-200 text-xs rounded-lg px-2.5 py-1.5 outline-none focus:border-pink-500"
          >
            <option value="all">All Statuses</option>
            <option value="unresolved">Unresolved Only</option>
            <option value="resolved">Resolved Only</option>
          </select>

          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="bg-gray-950 border border-gray-800 text-gray-200 text-xs rounded-lg px-2.5 py-1.5 outline-none focus:border-pink-500"
          >
            <option value="all">All Categories</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat} ({summary.by_category[cat]})
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={clearResolved}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-gray-950 border border-gray-800 text-gray-300 hover:text-white hover:border-gray-700 transition"
          >
            <Trash2 className="w-3.5 h-3.5 text-gray-400" /> Clear Resolved
          </button>
          <button
            type="button"
            onClick={clearAll}
            disabled={isClearingAll || (summary.total === 0 && failures.length === 0)}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-red-500/10 border border-red-500/30 text-red-300 hover:bg-red-500/20 hover:text-red-200 transition disabled:opacity-40 disabled:pointer-events-none"
          >
            <Trash2 className="w-3.5 h-3.5 text-red-400" /> {isClearingAll ? 'Clearing...' : 'Clear all'}
          </button>
          <button
            type="button"
            onClick={fetchFailures}
            disabled={isLoading}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-gray-950 border border-gray-800 text-gray-200 hover:border-cyan-500/50 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin text-cyan-400' : ''}`} /> Refresh
          </button>
        </div>
      </div>

      {/* Reports List */}
      {isLoading && failures.length === 0 ? (
        <div className="text-center py-12 text-xs text-gray-400">Loading failure reports...</div>
      ) : failures.length === 0 ? (
        <div className="text-center py-12 bg-gray-900/30 border border-gray-800/80 rounded-xl space-y-2">
          <CheckCircle2 className="w-8 h-8 text-emerald-400 mx-auto" />
          <p className="text-sm font-semibold text-gray-200">No Failure Reports</p>
          <p className="text-xs text-gray-500 max-w-md mx-auto">
            Whenever an automation step, swipe, search, recovery, or exception fails, a screenshot and diagnostic report will appear here automatically.
          </p>
        </div>
      ) : (
        <div className="space-y-2.5 max-h-[520px] overflow-y-auto pr-1">
          {failures.map((item) => {
            const hasShot = item.has_annotated_screenshot || item.has_screenshot;
            return (
              <div
                key={item.failure_id}
                className={`p-3 rounded-xl border transition flex items-start gap-3 ${
                  item.resolved
                    ? 'bg-gray-900/30 border-gray-800/70 opacity-75'
                    : 'bg-gray-900/80 border-gray-800 hover:border-red-500/40'
                }`}
              >
                {/* Thumbnail */}
                <button
                  type="button"
                  onClick={() => openDetail(item.failure_id)}
                  className="w-14 h-24 rounded-lg bg-black border border-gray-800 overflow-hidden flex-shrink-0 flex items-center justify-center hover:border-cyan-400 transition"
                  title="Inspect failure screenshot & report"
                >
                  {hasShot ? (
                    <img
                      src={`/api/failures/${encodeURIComponent(item.failure_id)}/screenshot?annotated=true`}
                      alt={`Screenshot for ${item.category}`}
                      className="w-full h-full object-cover"
                      loading="lazy"
                    />
                  ) : (
                    <Bug className="w-5 h-5 text-gray-600" />
                  )}
                </button>

                {/* Metadata */}
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 mb-1">
                    <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded border ${severityBadge(item.severity)}`}>
                      {item.severity}
                    </span>
                    <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-gray-800 text-cyan-300 border border-gray-700">
                      {item.category}
                    </span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-gray-950 text-gray-300 border border-gray-800 uppercase">
                      {item.platform}
                    </span>
                    {item.detected_state && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-purple-500/15 text-purple-300 border border-purple-500/30 font-mono">
                        state={item.detected_state}
                      </span>
                    )}
                    {item.resolved && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                        Resolved
                      </span>
                    )}
                    <span className="text-[11px] text-gray-500 ml-auto font-mono">
                      {item.timestamp?.replace('T', ' ').slice(0, 19)}
                    </span>
                  </div>

                  <p className="text-xs font-medium text-gray-100 line-clamp-2">{item.summary}</p>

                  <div className="flex flex-wrap items-center gap-2 mt-2 text-[11px] text-gray-400">
                    {item.step && <span className="font-mono text-gray-400">step: {item.step}</span>}
                    {item.account_handle && <span>@{item.account_handle}</span>}
                    {item.exception_type && (
                      <span className="text-rose-300 font-mono">{item.exception_type}</span>
                    )}
                  </div>
                </div>

                {/* Row Actions */}
                <div className="flex flex-col gap-1.5 flex-shrink-0">
                  <button
                    type="button"
                    onClick={() => openDetail(item.failure_id)}
                    disabled={isLoadingDetail}
                    className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-300 border border-cyan-500/30 text-[11px] font-semibold transition"
                  >
                    <Eye className="w-3 h-3" /> Inspect
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleResolved(item)}
                    disabled={isUpdatingResolution}
                    className={`flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-medium transition ${
                      item.resolved
                        ? 'bg-gray-800 hover:bg-gray-700 text-gray-300 border-gray-700'
                        : 'bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border-emerald-500/30'
                    }`}
                  >
                    <CheckCircle2 className="w-3 h-3" /> {item.resolved ? 'Reopen' : 'Resolve'}
                  </button>
                  <button
                    type="button"
                    onClick={() => deleteFailure(item.failure_id)}
                    className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-gray-950 hover:bg-red-500/20 text-gray-400 hover:text-red-300 border border-gray-800 text-[11px] transition"
                  >
                    <Trash2 className="w-3 h-3" /> Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Native <dialog> Diagnostic Report Inspector */}
      <dialog
        ref={dialogRef}
        aria-labelledby="failure-dialog-title"
        {...({ closedby: 'any' } as any)}
        onClose={() => setSelectedDetail(null)}
        className="m-auto w-[95vw] max-w-5xl max-h-[90vh] rounded-2xl bg-[#11131a] text-gray-100 border border-gray-800 p-0 shadow-2xl overflow-hidden"
      >
        {selectedDetail && (
          <div className="flex flex-col max-h-[90vh]">
            {/* Modal Header */}
            <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5 border-b border-gray-800 bg-gray-900/70">
              <div className="flex flex-wrap items-center gap-2">
                <ShieldAlert className="w-5 h-5 text-red-400" />
                <h1 id="failure-dialog-title" className="text-sm font-bold text-white font-mono">
                  {selectedDetail.failure_id}
                </h1>
                <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded border ${severityBadge(selectedDetail.severity)}`}>
                  {selectedDetail.severity}
                </span>
                <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-gray-800 text-cyan-300 border border-gray-700">
                  {selectedDetail.category}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={copyMarkdown}
                  className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs font-medium text-gray-200 border border-gray-700 transition"
                >
                  {copiedMd ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedMd ? 'Copied MD' : 'Copy Report'}
                </button>
                <a
                  href={`/api/failures/${encodeURIComponent(selectedDetail.failure_id)}/download?format=md`}
                  className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs font-medium text-gray-200 border border-gray-700 transition"
                >
                  <Download className="w-3.5 h-3.5" /> .md
                </a>
                <a
                  href={`/api/failures/${encodeURIComponent(selectedDetail.failure_id)}/download?format=json`}
                  className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs font-medium text-gray-200 border border-gray-700 transition"
                >
                  <Download className="w-3.5 h-3.5" /> .json
                </a>
                <button
                  type="button"
                  autoFocus
                  onClick={() => dialogRef.current?.close()}
                  aria-label="Close failure report modal"
                  className="p-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 hover:text-white transition"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Modal Body */}
            <div className="flex-1 overflow-y-auto p-5 grid grid-cols-1 lg:grid-cols-12 gap-5">
              {/* Left Column: Screenshot Viewer */}
              <div className="lg:col-span-5 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-gray-300">Captured Screen</span>
                  {(selectedDetail.has_annotated_screenshot || selectedDetail.has_screenshot) && (
                    <div className="flex rounded-lg bg-gray-950 border border-gray-800 p-0.5 text-[11px]">
                      <button
                        type="button"
                        onClick={() => setShowAnnotated(true)}
                        className={`px-2 py-0.5 rounded font-medium transition ${
                          showAnnotated ? 'bg-cyan-500/20 text-cyan-300' : 'text-gray-400 hover:text-gray-200'
                        }`}
                      >
                        Annotated (OCR)
                      </button>
                      <button
                        type="button"
                        onClick={() => setShowAnnotated(false)}
                        className={`px-2 py-0.5 rounded font-medium transition ${
                          !showAnnotated ? 'bg-cyan-500/20 text-cyan-300' : 'text-gray-400 hover:text-gray-200'
                        }`}
                      >
                        Raw
                      </button>
                    </div>
                  )}
                </div>

                <div className="rounded-xl bg-black border border-gray-800 overflow-hidden flex items-center justify-center min-h-[320px]">
                  {selectedDetail.has_annotated_screenshot || selectedDetail.has_screenshot ? (
                    <img
                      src={`/api/failures/${encodeURIComponent(selectedDetail.failure_id)}/screenshot?annotated=${showAnnotated}`}
                      alt="Captured failure screenshot"
                      className="w-full max-h-[560px] object-contain"
                    />
                  ) : (
                    <div className="text-center p-6 text-xs text-gray-500">
                      <AlertTriangle className="w-7 h-7 text-gray-600 mx-auto mb-2" />
                      No screenshot image was available for this failure.
                    </div>
                  )}
                </div>

                <div className="text-[11px] font-mono text-gray-500 break-all space-y-1 bg-gray-950/70 p-2.5 rounded-lg border border-gray-800">
                  <div>raw: {selectedDetail.screenshot_path || '—'}</div>
                  <div>annotated: {selectedDetail.annotated_screenshot_path || '—'}</div>
                </div>
              </div>

              {/* Right Column: Diagnostics */}
              <div className="lg:col-span-7 space-y-4">
                {/* Summary & Resolution */}
                <div className="p-3.5 rounded-xl bg-gray-900/80 border border-gray-800 space-y-2.5">
                  <div className="text-xs font-semibold text-white">{selectedDetail.summary}</div>
                  <div className="flex flex-wrap gap-2 text-[11px] text-gray-400 font-mono">
                    <span>platform: {selectedDetail.platform}</span>
                    <span>• component: {selectedDetail.component || '—'}</span>
                    <span>• step: {selectedDetail.step || '—'}</span>
                    <span>• state: {selectedDetail.detected_state || '—'}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <input
                      type="text"
                      value={resolutionNote}
                      onChange={(e) => setResolutionNote(e.target.value)}
                      placeholder="Optional fix / resolution note..."
                      className="flex-1 min-w-[180px] bg-gray-950 border border-gray-800 rounded-lg px-2.5 py-1.5 text-xs text-gray-200 outline-none focus:border-emerald-500"
                    />
                    <button
                      type="button"
                      disabled={isUpdatingResolution}
                      onClick={() => toggleResolved(selectedDetail, resolutionNote)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
                        selectedDetail.resolved
                          ? 'bg-gray-800 text-gray-200 border-gray-700 hover:bg-gray-700'
                          : 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40 hover:bg-emerald-500/30'
                      }`}
                    >
                      {selectedDetail.resolved ? 'Reopen Issue' : 'Mark Resolved'}
                    </button>
                  </div>
                </div>

                {/* Suggested Hints */}
                {selectedDetail.suggested_hints?.length > 0 && (
                  <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-1.5">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-amber-300">
                      <Lightbulb className="w-4 h-4" /> Suggested Diagnostic Hints
                    </div>
                    <ul className="list-disc list-inside space-y-1 text-xs text-amber-100/90">
                      {selectedDetail.suggested_hints.map((h, i) => (
                        <li key={i}>{h}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Exception & Traceback */}
                {(selectedDetail.exception_type || selectedDetail.traceback) && (
                  <div className="p-3.5 rounded-xl bg-rose-950/30 border border-rose-500/30 space-y-2">
                    <div className="text-xs font-bold text-rose-300 font-mono">
                      {selectedDetail.exception_type}: {selectedDetail.exception_message}
                    </div>
                    {selectedDetail.traceback && (
                      <pre className="text-[11px] font-mono text-rose-100/90 bg-black/60 p-2.5 rounded-lg overflow-x-auto max-h-48">
                        {selectedDetail.traceback}
                      </pre>
                    )}
                  </div>
                )}

                {/* OCR Observations */}
                <div className="p-3.5 rounded-xl bg-gray-900/70 border border-gray-800 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-gray-200">
                      OCR Observations ({selectedDetail.ocr_observations?.length || 0})
                    </span>
                    {selectedDetail.detected_markers?.length > 0 && (
                      <span className="text-[10px] font-mono text-purple-300">
                        markers: {selectedDetail.detected_markers.join(', ')}
                      </span>
                    )}
                  </div>
                  {selectedDetail.ocr_observations?.length > 0 ? (
                    <div className="max-h-44 overflow-y-auto border border-gray-800 rounded-lg">
                      <table className="w-full text-[11px] font-mono">
                        <thead className="bg-gray-950 text-gray-400 sticky top-0">
                          <tr>
                            <th className="text-left px-2 py-1">Text</th>
                            <th className="text-right px-2 py-1">cx</th>
                            <th className="text-right px-2 py-1">cy</th>
                            <th className="text-right px-2 py-1">w×h</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-800/70">
                          {selectedDetail.ocr_observations.map((ob, idx) => (
                            <tr key={idx} className="hover:bg-gray-800/40">
                              <td className="px-2 py-1 text-gray-200">{ob.text}</td>
                              <td className="px-2 py-1 text-right text-cyan-300">{ob.cx}</td>
                              <td className="px-2 py-1 text-right text-cyan-300">{ob.cy}</td>
                              <td className="px-2 py-1 text-right text-gray-400">
                                {ob.w}×{ob.h}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <p className="text-xs text-gray-500">No OCR bounding boxes recorded.</p>
                  )}
                </div>

                {/* Action Breadcrumbs */}
                <div className="p-3.5 rounded-xl bg-gray-900/70 border border-gray-800 space-y-2">
                  <span className="text-xs font-bold text-gray-200">
                    Recent Action Breadcrumbs ({selectedDetail.breadcrumbs?.length || 0})
                  </span>
                  {selectedDetail.breadcrumbs?.length > 0 ? (
                    <div className="max-h-40 overflow-y-auto space-y-1 font-mono text-[11px]">
                      {selectedDetail.breadcrumbs.slice(-25).reverse().map((bc, idx) => (
                        <div key={idx} className="flex items-start justify-between gap-2 px-2 py-1 rounded bg-gray-950/70 border border-gray-800/70">
                          <span className="text-gray-200">{bc.message}</span>
                          <span className="text-[10px] text-gray-500 flex-shrink-0">
                            {bc.time?.slice(11, 19)}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-gray-500">No breadcrumbs recorded.</p>
                  )}
                </div>

                {/* Context JSON */}
                <div className="p-3.5 rounded-xl bg-gray-900/70 border border-gray-800 space-y-2">
                  <span className="text-xs font-bold text-gray-200">Context</span>
                  <pre className="text-[11px] font-mono text-gray-300 bg-black/50 p-2.5 rounded-lg overflow-x-auto max-h-40">
                    {JSON.stringify(selectedDetail.context || {}, null, 2)}
                  </pre>
                </div>
              </div>
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}
