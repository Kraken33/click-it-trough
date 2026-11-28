import { useEffect, useId, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Rocket,
  Stethoscope,
  X,
  XCircle,
} from 'lucide-react';
import type { DeviceRecord } from '../../types';

export interface DoctorCheck {
  id: string;
  label: string;
  status: 'ok' | 'warn' | 'error';
  detail: string;
}

interface ConnectionDoctorModalProps {
  open: boolean;
  devices: DeviceRecord[];
  wdaLaunching: Record<string, boolean>;
  onClose: () => void;
  onDiscoverDevices: () => Promise<void>;
  onLaunchWda: (deviceId: string) => Promise<void>;
}

export function ConnectionDoctorModal({
  open,
  devices,
  wdaLaunching,
  onClose,
  onDiscoverDevices,
  onLaunchWda,
}: ConnectionDoctorModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();
  const [checks, setChecks] = useState<DoctorCheck[]>([]);
  const [overallReady, setOverallReady] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  const runDoctor = async () => {
    setIsLoading(true);
    try {
      const res = await fetch('/api/system/doctor');
      if (res.ok) {
        const data = await res.json();
        setChecks(data.checks || []);
        setOverallReady(Boolean(data.overall_ready));
      }
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
      runDoctor();
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open]);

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

  const realDevices = devices.filter((d) => d.device_id !== 'default');

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      {...({ closedby: 'any' } as any)}
      onClose={onClose}
      className="m-auto w-[92vw] max-w-xl rounded-2xl bg-[#11131c] text-slate-100 border border-white/12 p-0 shadow-2xl overflow-hidden"
    >
      <div className="flex flex-col max-h-[85vh]">
        <div className="px-5 py-4 border-b border-white/8 flex items-center justify-between bg-white/[0.02]">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-400">
              <Stethoscope className="w-4 h-4" />
            </div>
            <div>
              <h1 id={titleId} className="text-sm font-semibold text-white">
                System Health &amp; Phone Connection
              </h1>
              <p className="text-xs text-slate-400 mt-0.5">
                {overallReady
                  ? 'All systems ready for automated warming.'
                  : 'Complete any highlighted checks below to connect your iPhone.'}
              </p>
            </div>
          </div>
          <button
            type="button"
            autoFocus
            onClick={() => dialogRef.current?.close()}
            aria-label="Close System Health"
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-4">
          {/* Diagnostic Checks */}
          <div className="space-y-2">
            {checks.map((c) => (
              <div
                key={c.id}
                className="p-3 rounded-xl bg-white/[0.02] border border-white/8 flex items-start gap-3"
              >
                {c.status === 'ok' ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 mt-0.5 flex-shrink-0" />
                ) : c.status === 'error' ? (
                  <XCircle className="w-4 h-4 text-rose-400 mt-0.5 flex-shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 text-amber-400 mt-0.5 flex-shrink-0" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="text-xs font-semibold text-slate-100">{c.label}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">{c.detail}</div>
                </div>
              </div>
            ))}
          </div>

          {/* Detected iPhones Quick Bridge Launcher */}
          {realDevices.length > 0 && (
            <div className="space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Detected iPhones
              </div>
              {realDevices.map((dev) => {
                const launching = Boolean(wdaLaunching[dev.device_id]) || dev.wda_launch?.status === 'starting';
                return (
                  <div
                    key={dev.device_id}
                    className="p-3 rounded-xl bg-[#0c0e15] border border-white/8 flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-white truncate">{dev.name}</div>
                      <div className="text-[11px] text-slate-400 font-mono truncate">
                        {dev.wda_alive ? 'Bridge Online & Ready' : dev.wda_launch?.last_error || 'Bridge Offline'}
                      </div>
                    </div>
                    {dev.wda_alive ? (
                      <span className="px-2.5 py-1 rounded-lg bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[11px] font-semibold">
                        Connected
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={launching}
                        onClick={async () => {
                          await onLaunchWda(dev.device_id);
                          await runDoctor();
                        }}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition cursor-pointer disabled:opacity-50"
                      >
                        <Rocket className="w-3.5 h-3.5" />
                        {launching ? 'Starting...' : 'Launch Bridge'}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="px-5 py-3.5 border-t border-white/8 bg-white/[0.02] flex items-center justify-between">
          <button
            type="button"
            disabled={isLoading}
            onClick={async () => {
              await onDiscoverDevices();
              await runDoctor();
            }}
            className="px-3.5 py-2 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] text-slate-200 border border-white/10 text-xs font-medium inline-flex items-center gap-1.5 transition cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin text-indigo-400' : ''}`} />
            Scan USB &amp; Re-check
          </button>
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition cursor-pointer"
          >
            Done
          </button>
        </div>
      </div>
    </dialog>
  );
}
