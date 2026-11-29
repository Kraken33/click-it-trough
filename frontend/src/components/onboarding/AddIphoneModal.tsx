import { useEffect, useId, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  RefreshCw,
  Rocket,
  Smartphone,
  Terminal,
  Wifi,
  X,
} from 'lucide-react';
import type { DeviceRecord, Platform } from '../../types';
import { formatDeviceDisplayName, getDeviceModelTag } from '../../utils/device';
import { Accordion } from '../ui/Accordion';

interface WdaActionRequired {
  code: string;
  title: string;
  steps: string[];
}

interface SetupStatusPayload {
  device_id: string;
  wda_alive: boolean;
  wda_url: string;
  connection_type: string;
  wda_launch: {
    status: string;
    phase?: string;
    last_error?: string;
    action_required?: WdaActionRequired | null;
    server_url?: string;
    log_tail?: string[];
  };
}

interface AddIphoneModalProps {
  open: boolean;
  initialDeviceId?: string;
  devices: DeviceRecord[];
  onClose: () => void;
  onDiscoverDevices: () => Promise<void>;
  onLaunchWda: (deviceId: string) => Promise<void>;
  onSelectDeviceAndOpen: (deviceId: string) => void;
  onAddFirstAccount: (deviceId: string, handle: string, platform: Platform) => Promise<void>;
}

export function AddIphoneModal({
  open,
  initialDeviceId,
  devices,
  onClose,
  onDiscoverDevices,
  onLaunchWda,
  onSelectDeviceAndOpen,
  onAddFirstAccount,
}: AddIphoneModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();
  const [step, setStep] = useState<0 | 1 | 2>(0);
  const [targetDeviceId, setTargetDeviceId] = useState<string>('');
  const [isScanning, setIsScanning] = useState(false);
  const [isLaunching, setIsLaunching] = useState(false);
  const [setupStatus, setSetupStatus] = useState<SetupStatusPayload | null>(null);
  const [newHandle, setNewHandle] = useState('');
  const [newPlatform, setNewPlatform] = useState<Platform>('instagram');
  const [isAddingAcct, setIsAddingAcct] = useState(false);

  const realDevices = devices.filter((d) => d.device_id !== 'default');
  const targetDevice =
    realDevices.find((d) => d.device_id === targetDeviceId) ||
    realDevices.find((d) => !d.wda_alive) ||
    realDevices[0] ||
    null;

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
      setSetupStatus(null);
      if (initialDeviceId) {
        setTargetDeviceId(initialDeviceId);
        setStep(1);
      } else {
        setStep(0);
        // Auto-scan USB/Wi-Fi as soon as modal opens
        setIsScanning(true);
        onDiscoverDevices().finally(() => setIsScanning(false));
      }
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open, initialDeviceId]);

  // Safari fallback for closedby="any"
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

  // Poll setup-status while on Step 1 (Install & Start Bridge)
  useEffect(() => {
    if (!open || step !== 1 || !targetDevice) return;
    let cancelled = false;

    const poll = async () => {
      try {
        const res = await fetch(`/api/devices/${encodeURIComponent(targetDevice.device_id)}/setup-status`);
        if (!res.ok || cancelled) return;
        const data: SetupStatusPayload = await res.json();
        if (cancelled) return;
        setSetupStatus(data);
        if (data.wda_alive) {
          setIsLaunching(false);
          await onDiscoverDevices();
          setStep(2);
        } else if (data.wda_launch?.status === 'error' || data.wda_launch?.phase === 'action_required') {
          setIsLaunching(false);
        }
      } catch {
        // Ignore transient poll errors
      }
    };

    poll();
    const timer = window.setInterval(poll, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [open, step, targetDevice?.device_id]);

  const handleInstallBridge = async () => {
    if (!targetDevice) return;
    setIsLaunching(true);
    setSetupStatus(null);
    try {
      await onLaunchWda(targetDevice.device_id);
    } catch {
      setIsLaunching(false);
    }
  };

  const handleOpenXcode = async () => {
    await fetch('/api/system/open-xcode-wda', { method: 'POST' });
  };

  const phase = setupStatus?.wda_launch?.phase || (isLaunching ? 'building' : 'idle');
  const actionReq = setupStatus?.wda_launch?.action_required || null;
  const logTail = setupStatus?.wda_launch?.log_tail || [];

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      {...({ closedby: 'any' } as any)}
      onClose={onClose}
      className="m-auto w-[92vw] max-w-2xl rounded-2xl bg-[#11131c] text-slate-100 border border-white/12 p-0 shadow-2xl overflow-hidden"
    >
      <div className="flex flex-col max-h-[88vh]">
        {/* Header */}
        <div className="px-6 py-4 border-b border-white/8 flex items-center justify-between bg-white/[0.02]">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-300">
              <Smartphone className="w-4 h-4" />
            </div>
            <div>
              <h1 id={titleId} className="text-sm font-semibold text-white">
                Add &amp; Set Up New iPhone
              </h1>
              <p className="text-xs text-slate-400 mt-0.5">
                Automatically install Phone Bridge onto a brand-new iPhone in ~60 seconds.
              </p>
            </div>
          </div>
          <button
            type="button"
            autoFocus
            onClick={() => dialogRef.current?.close()}
            aria-label="Close Add iPhone dialog"
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Stepper */}
        <div className="px-6 py-3 border-b border-white/8 grid grid-cols-3 gap-2 bg-[#0d0f17] text-xs">
          {[
            { idx: 0 as const, label: '1. Plug In & Detect' },
            { idx: 1 as const, label: '2. Install Bridge' },
            { idx: 2 as const, label: '3. Ready to Warm' },
          ].map((s) => (
            <button
              key={s.idx}
              type="button"
              onClick={() => setStep(s.idx)}
              className={`px-3 py-2 rounded-xl border text-left font-medium transition cursor-pointer flex items-center gap-2 ${
                step === s.idx
                  ? 'bg-indigo-500/15 border-indigo-500/40 text-white font-semibold'
                  : step > s.idx
                  ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
                  : 'bg-white/[0.02] border-white/8 text-slate-400'
              }`}
            >
              {step > s.idx && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />}
              <span className="truncate">{s.label}</span>
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto space-y-4">
          {step === 0 && (
            <div className="space-y-4">
              <div className="p-4 rounded-2xl bg-white/[0.02] border border-white/8 space-y-2.5 text-xs">
                <div className="font-semibold text-white">Before installing on a brand-new iPhone:</div>
                <ol className="list-decimal list-inside space-y-1.5 text-slate-300 leading-relaxed">
                  <li>Plug the new iPhone into your Mac with a USB cable and unlock the screen.</li>
                  <li>Tap <strong className="text-white">Trust This Computer</strong> and enter your iPhone passcode.</li>
                  <li>
                    Turn on <strong className="text-white">Developer Mode</strong> on the iPhone:{' '}
                    <span className="text-slate-400">Settings &rarr; Privacy &amp; Security &rarr; Developer Mode &rarr; ON</span>.
                  </li>
                </ol>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-200">
                    Detected iPhones ({realDevices.length})
                  </span>
                  <button
                    type="button"
                    disabled={isScanning}
                    onClick={async () => {
                      setIsScanning(true);
                      try {
                        await onDiscoverDevices();
                      } finally {
                        setIsScanning(false);
                      }
                    }}
                    className="px-3 py-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-white border border-white/10 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${isScanning ? 'animate-spin text-cyan-400' : ''}`} />
                    {isScanning ? 'Scanning...' : 'Scan for New iPhone'}
                  </button>
                </div>

                {realDevices.length === 0 ? (
                  <div className="p-6 rounded-xl bg-[#0c0e15] border border-white/8 text-center text-xs text-slate-400">
                    No iPhone detected yet. Make sure the cable is connected, the screen is unlocked, and you tapped <strong>Trust</strong>.
                  </div>
                ) : (
                  <div className="space-y-2">
                    {realDevices.map((dev) => {
                      const selected = targetDevice?.device_id === dev.device_id;
                      const modelTag = getDeviceModelTag(dev.model);
                      return (
                        <button
                          key={dev.device_id}
                          type="button"
                          onClick={() => setTargetDeviceId(dev.device_id)}
                          className={`w-full p-3.5 rounded-xl border text-left flex items-center justify-between gap-3 transition cursor-pointer ${
                            selected
                              ? 'bg-indigo-500/15 border-indigo-500/45'
                              : 'bg-[#0c0e15] border-white/8 hover:border-white/20'
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="text-xs font-semibold text-white flex items-center gap-2">
                              <span className="truncate">{dev.name}</span>
                              {modelTag && (
                                <span
                                  title={dev.model}
                                  className="px-1.5 py-0.5 rounded bg-white/[0.06] text-slate-300 border border-white/10 text-[10px] font-mono font-semibold flex-shrink-0"
                                >
                                  {modelTag}
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] font-mono text-slate-500 truncate mt-0.5">
                              {dev.device_id}
                            </div>
                          </div>
                          <span
                            className={`px-2.5 py-1 rounded-full text-[11px] font-semibold flex-shrink-0 ${
                              dev.wda_alive
                                ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                                : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                            }`}
                          >
                            {dev.wda_alive ? 'Already Ready' : 'Needs Setup'}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}

          {step === 1 && targetDevice && (
            <div className="space-y-4">
              <div className="p-4 rounded-2xl bg-[#0c0e15] border border-white/8 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-white flex items-center gap-2">
                    <Smartphone className="w-4 h-4 text-indigo-400" />
                    <span className="truncate">{targetDevice.name}</span>
                    {getDeviceModelTag(targetDevice.model) && (
                      <span
                        title={targetDevice.model}
                        className="px-1.5 py-0.5 rounded bg-white/[0.06] text-slate-300 border border-white/10 text-[10px] font-mono font-semibold flex-shrink-0"
                      >
                        {getDeviceModelTag(targetDevice.model)}
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    {phase === 'building'
                      ? 'Building & signing Phone Bridge for this iPhone (first install takes ~30–60s)...'
                      : phase === 'installing'
                      ? 'Installing & launching Phone Bridge on your iPhone...'
                      : phase === 'action_required'
                      ? 'One quick tap needed on your iPhone to finish setup.'
                      : 'Click Install & Start Bridge to automatically install WebDriverAgent onto this iPhone.'}
                  </div>
                </div>

                <button
                  type="button"
                  disabled={isLaunching || phase === 'building' || phase === 'installing'}
                  onClick={handleInstallBridge}
                  className="px-4 py-2 rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 hover:from-indigo-500 hover:to-cyan-500 text-white text-xs font-semibold inline-flex items-center gap-2 shadow-md shadow-indigo-600/20 cursor-pointer disabled:opacity-50"
                >
                  {isLaunching || phase === 'building' || phase === 'installing' ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      Installing...
                    </>
                  ) : (
                    <>
                      <Rocket className="w-3.5 h-3.5" />
                      {actionReq ? 'I Did It — Retry Install' : 'Install & Start Bridge'}
                    </>
                  )}
                </button>
              </div>

              {/* First-Time Trust Expectation Notice */}
              {!actionReq && (
                <div className="p-3 rounded-xl bg-white/[0.02] border border-white/8 text-[11px] text-slate-400 leading-relaxed">
                  <strong className="text-slate-200">First time on this iPhone?</strong> After Phone Bridge installs, iOS requires one quick trust tap in{' '}
                  <span className="text-slate-200">Settings &rarr; General &rarr; VPN &amp; Device Management &rarr; Developer App &rarr; Trust</span>, then click{' '}
                  <strong className="text-slate-200">Retry Install</strong>.
                </div>
              )}

              {/* Animated Progress Indicator */}
              {(isLaunching || phase === 'building' || phase === 'installing') && (
                <div className="p-3.5 rounded-xl bg-indigo-500/10 border border-indigo-500/25 space-y-2">
                  <div className="flex items-center justify-between text-xs text-indigo-200 font-medium">
                    <span>
                      {phase === 'installing'
                        ? 'Installing & launching on iPhone...'
                        : 'Compiling & signing Phone Bridge...'}
                    </span>
                    <span className="text-[11px] text-indigo-300">Keep iPhone unlocked</span>
                  </div>
                  <div className="w-full h-1.5 bg-white/10 rounded-full overflow-hidden">
                    <div
                      className={`h-full bg-gradient-to-r from-indigo-500 to-cyan-400 rounded-full transition-all duration-700 ${
                        phase === 'installing' ? 'w-4/5' : 'w-2/5 animate-pulse'
                      }`}
                    />
                  </div>
                </div>
              )}

              {/* Smart Action Required Card */}
              {actionReq && (
                <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/35 space-y-3">
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="w-4 h-4 text-amber-400 mt-0.5 flex-shrink-0" />
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-amber-200">{actionReq.title}</div>
                      <ol className="list-decimal list-inside space-y-1 text-xs text-amber-100/90 mt-2 leading-relaxed">
                        {actionReq.steps.map((st, idx) => (
                          <li key={idx}>{st}</li>
                        ))}
                      </ol>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {actionReq.code === 'xcode_signing' && (
                      <button
                        type="button"
                        onClick={handleOpenXcode}
                        className="px-3.5 py-1.5 rounded-xl bg-white/10 hover:bg-white/15 text-white border border-white/15 text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                        Open in Xcode
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={handleInstallBridge}
                      className="px-3.5 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-black text-xs font-semibold cursor-pointer"
                    >
                      I Completed This — Retry Install
                    </button>
                  </div>
                </div>
              )}

              {/* Generic Error Fallback */}
              {!actionReq && setupStatus?.wda_launch?.status === 'error' && setupStatus.wda_launch.last_error && (
                <div className="p-3.5 rounded-xl bg-rose-500/12 border border-rose-500/35 text-xs text-rose-200 space-y-2">
                  <div className="font-semibold">Install hit an error:</div>
                  <div className="font-mono text-[11px] break-all">{setupStatus.wda_launch.last_error}</div>
                  <button
                    type="button"
                    onClick={handleOpenXcode}
                    className="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-white text-[11px] font-medium inline-flex items-center gap-1.5 cursor-pointer"
                  >
                    <ExternalLink className="w-3 h-3" /> Open Signing in Xcode
                  </button>
                </div>
              )}

              {/* Collapsible Live Log */}
              {logTail.length > 0 && (
                <Accordion
                  title="View Live Installer Log"
                  subtitle="Technical xcodebuild output"
                  badge={<Terminal className="w-3.5 h-3.5 text-slate-400" />}
                >
                  <pre className="p-3 rounded-xl bg-black/60 border border-white/8 text-[11px] font-mono text-slate-300 overflow-x-auto max-h-40">
                    {logTail.join('\n')}
                  </pre>
                </Accordion>
              )}
            </div>
          )}

          {step === 2 && targetDevice && (
            <div className="space-y-4">
              <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 space-y-2 text-xs">
                <div className="font-semibold text-emerald-300 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4" />
                  {formatDeviceDisplayName(targetDevice)} is connected and ready!
                </div>
                <p className="text-slate-300 leading-relaxed">
                  Phone Bridge is live{setupStatus?.wda_url ? ` at ${setupStatus.wda_url}` : ''}.{' '}
                  {setupStatus?.connection_type === 'wifi' && (
                    <span className="inline-flex items-center gap-1 text-cyan-300 font-medium">
                      <Wifi className="w-3.5 h-3.5" /> You can unplug the USB cable now and run over Wi-Fi!
                    </span>
                  )}
                </p>
              </div>

              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!newHandle.trim()) return;
                  setIsAddingAcct(true);
                  try {
                    await onAddFirstAccount(targetDevice.device_id, newHandle.trim(), newPlatform);
                    onSelectDeviceAndOpen(targetDevice.device_id);
                    dialogRef.current?.close();
                  } finally {
                    setIsAddingAcct(false);
                  }
                }}
                className="p-4 rounded-2xl bg-[#0c0e15] border border-white/8 space-y-3"
              >
                <div className="text-xs font-semibold text-white">
                  Add your first account on this iPhone (optional)
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                  <select
                    value={newPlatform}
                    onChange={(e) => setNewPlatform(e.target.value as Platform)}
                    className="sm:col-span-4 bg-[#11131c] border border-white/12 rounded-xl px-3 py-2 text-xs text-white outline-none"
                  >
                    <option value="instagram">Instagram</option>
                    <option value="tiktok">TikTok</option>
                    <option value="youtube">YouTube Shorts</option>
                    <option value="threads">Threads</option>
                  </select>
                  <input
                    type="text"
                    value={newHandle}
                    onChange={(e) => setNewHandle(e.target.value)}
                    placeholder="@account_handle"
                    className="sm:col-span-5 bg-[#11131c] border border-white/12 rounded-xl px-3 py-2 text-xs text-white font-mono outline-none focus:border-indigo-500"
                  />
                  <button
                    type="submit"
                    disabled={isAddingAcct || !newHandle.trim()}
                    className="sm:col-span-3 px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
                  >
                    {isAddingAcct ? 'Adding...' : 'Add & Open'}
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-white/8 bg-white/[0.02] flex items-center justify-between">
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            className="text-xs text-slate-400 hover:text-white cursor-pointer"
          >
            Close
          </button>

          <div className="flex items-center gap-2">
            {step === 0 && (
              <button
                type="button"
                disabled={!targetDevice}
                onClick={() => setStep(1)}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-45"
              >
                Continue to Install
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
            {step === 2 && targetDevice && (
              <button
                type="button"
                onClick={() => {
                  onSelectDeviceAndOpen(targetDevice.device_id);
                  dialogRef.current?.close();
                }}
                className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
              >
                Open iPhone Workspace
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </dialog>
  );
}
