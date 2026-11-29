import { useEffect, useId, useRef, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Hand,
  RefreshCw,
  Rocket,
  Smartphone,
  Sparkles,
  Wifi,
  X,
} from 'lucide-react';
import { BRAND } from '../../config/brand';
import { STARTER_NICHE_PACKS, type StarterNichePack } from '../../config/starterPacks';
import type { DeviceRecord } from '../../types';
import { formatDeviceDisplayName } from '../../utils/device';

interface OnboardingWizardProps {
  open: boolean;
  devices: DeviceRecord[];
  wdaLaunching: Record<string, boolean>;
  onClose: () => void;
  onDiscoverDevices: () => Promise<void>;
  onLaunchWda: (deviceId: string) => Promise<void>;
  onConnectWifi: (address: string, name?: string) => Promise<{ ok: boolean; error?: string }>;
  onInstallStarterPack: (pack: StarterNichePack) => Promise<void>;
  onTestSwipe: () => Promise<void>;
  onStartWarming: () => Promise<void>;
}

export function OnboardingWizard({
  open,
  devices,
  wdaLaunching,
  onClose,
  onDiscoverDevices,
  onLaunchWda,
  onConnectWifi,
  onInstallStarterPack,
  onTestSwipe,
  onStartWarming,
}: OnboardingWizardProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();
  const [step, setStep] = useState<number>(0);
  const [connectMode, setConnectMode] = useState<'usb' | 'wifi'>('usb');
  const [wifiIp, setWifiIp] = useState('');
  const [wifiErr, setWifiErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [selectedPackId, setSelectedPackId] = useState<string>(STARTER_NICHE_PACKS[0].id);
  const [installedPack, setInstalledPack] = useState<string | null>(null);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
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

  const realDevice = devices.find((d) => d.device_id !== 'default') || devices[0];
  const hasRealDevice = Boolean(devices.some((d) => d.device_id !== 'default'));
  const bridgeReady = Boolean(devices.some((d) => d.wda_alive));

  const steps = [
    { label: 'Connect iPhone', done: hasRealDevice || bridgeReady },
    { label: 'Start Bridge', done: bridgeReady },
    { label: 'Pick Niche', done: Boolean(installedPack) },
    { label: 'Test & Launch', done: false },
  ];

  const handleInstallPack = async () => {
    const pack = STARTER_NICHE_PACKS.find((p) => p.id === selectedPackId);
    if (!pack) return;
    setBusy(true);
    try {
      await onInstallStarterPack(pack);
      setInstalledPack(pack.name);
      setStep(3);
    } finally {
      setBusy(false);
    }
  };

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
            <div className="p-2 rounded-xl bg-gradient-to-tr from-rose-500/20 to-indigo-500/20 border border-indigo-500/30 text-indigo-300">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h1 id={titleId} className="text-sm font-semibold text-white">
                Welcome to {BRAND.name} — Quick Setup
              </h1>
              <p className="text-xs text-slate-400 mt-0.5">
                Get your first iPhone warming in under 2 minutes.
              </p>
            </div>
          </div>
          <button
            type="button"
            autoFocus
            onClick={() => dialogRef.current?.close()}
            aria-label="Close setup wizard"
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Step Indicator */}
        <div className="px-6 py-3 border-b border-white/8 grid grid-cols-4 gap-2 bg-[#0d0f17]">
          {steps.map((s, idx) => (
            <button
              key={s.label}
              type="button"
              onClick={() => setStep(idx)}
              className={`px-2.5 py-2 rounded-xl text-left text-xs border transition cursor-pointer flex items-center gap-2 ${
                step === idx
                  ? 'bg-indigo-500/15 border-indigo-500/40 text-white font-semibold'
                  : s.done
                  ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
                  : 'bg-white/[0.02] border-white/8 text-slate-400 hover:text-slate-200'
              }`}
            >
              {s.done ? (
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />
              ) : (
                <span className="w-4 h-4 rounded-full bg-white/10 text-[10px] font-mono flex items-center justify-center flex-shrink-0">
                  {idx + 1}
                </span>
              )}
              <span className="truncate">{s.label}</span>
            </button>
          ))}
        </div>

        {/* Step Body */}
        <div className="p-6 overflow-y-auto space-y-4">
          {step === 0 && (
            <div className="space-y-4">
              <div className="flex items-center gap-1.5 bg-[#0c0e15] border border-white/8 rounded-xl p-1 w-fit text-xs">
                <button
                  type="button"
                  onClick={() => setConnectMode('usb')}
                  className={`px-3 py-1.5 rounded-lg font-medium inline-flex items-center gap-1.5 transition cursor-pointer ${
                    connectMode === 'usb' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  <Smartphone className="w-3.5 h-3.5" /> USB Cable
                </button>
                <button
                  type="button"
                  onClick={() => setConnectMode('wifi')}
                  className={`px-3 py-1.5 rounded-lg font-medium inline-flex items-center gap-1.5 transition cursor-pointer ${
                    connectMode === 'wifi' ? 'bg-cyan-600 text-white' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  <Wifi className="w-3.5 h-3.5" /> Wi-Fi (Unplugged)
                </button>
              </div>

              {connectMode === 'usb' ? (
                <div className="p-4 rounded-2xl bg-white/[0.02] border border-white/8 space-y-2.5 text-xs text-slate-300">
                  <div className="font-semibold text-white flex items-center gap-2">
                    <Smartphone className="w-4 h-4 text-indigo-400" />
                    Plug in your iPhone via USB (one-time pairing)
                  </div>
                  <ol className="list-decimal list-inside space-y-1.5 text-slate-400 leading-relaxed">
                    <li>Connect your iPhone to your Mac using a USB cable and unlock the screen.</li>
                    <li>Tap <strong className="text-slate-200">Trust This Computer</strong> when prompted.</li>
                    <li>
                      Enable <strong className="text-slate-200">Developer Mode</strong> in iPhone Settings &rarr; Privacy &amp; Security. After pairing once, you can switch to Wi-Fi anytime.
                    </li>
                  </ol>
                </div>
              ) : (
                <div className="p-4 rounded-2xl bg-white/[0.02] border border-cyan-500/25 space-y-3 text-xs text-slate-300">
                  <div className="font-semibold text-white flex items-center gap-2">
                    <Wifi className="w-4 h-4 text-cyan-400" />
                    Connect over Wi-Fi (same network)
                  </div>
                  <p className="text-slate-400 leading-relaxed">
                    Already paired once via USB? Enter your iPhone&apos;s Wi-Fi IP address (Settings &rarr; Wi-Fi &rarr; &ldquo;i&rdquo;) to connect wirelessly with no cable.
                  </p>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={wifiIp}
                      onChange={(e) => setWifiIp(e.target.value)}
                      placeholder="e.g. 192.168.1.42"
                      className="flex-1 bg-[#0b0d14] border border-white/12 rounded-xl px-3 py-2 text-xs text-white font-mono outline-none focus:border-cyan-500"
                    />
                    <button
                      type="button"
                      disabled={busy || !wifiIp.trim()}
                      onClick={async () => {
                        setBusy(true);
                        setWifiErr(null);
                        try {
                          const res = await onConnectWifi(wifiIp.trim());
                          if (res.ok) {
                            setStep(2);
                          } else {
                            setWifiErr(res.error || 'Could not reach iPhone over Wi-Fi.');
                          }
                        } finally {
                          setBusy(false);
                        }
                      }}
                      className="px-4 py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white font-semibold cursor-pointer disabled:opacity-50"
                    >
                      {busy ? 'Connecting...' : 'Connect Wi-Fi'}
                    </button>
                  </div>
                  {wifiErr && <p className="text-[11px] text-rose-300">{wifiErr}</p>}
                </div>
              )}

              <div className="flex items-center justify-between p-3.5 rounded-xl bg-[#0c0e15] border border-white/8">
                <div className="text-xs">
                  {hasRealDevice || bridgeReady ? (
                    <span className="text-emerald-300 font-semibold inline-flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4" />
                      Detected: {realDevice ? formatDeviceDisplayName(realDevice) : 'iPhone'} ({realDevice?.connection_type === 'wifi' ? 'Wi-Fi' : 'USB'})
                    </span>
                  ) : (
                    <span className="text-slate-400">No iPhone detected yet.</span>
                  )}
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      await onDiscoverDevices();
                    } finally {
                      setBusy(false);
                    }
                  }}
                  className="px-3.5 py-1.5 rounded-xl bg-white/[0.06] hover:bg-white/[0.12] text-white border border-white/10 text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin text-indigo-400' : ''}`} />
                  Scan USB &amp; Wi-Fi
                </button>
              </div>
            </div>
          )}

          {step === 1 && (
            <div className="space-y-4">
              <div className="p-4 rounded-2xl bg-white/[0.02] border border-white/8 space-y-2 text-xs">
                <div className="font-semibold text-white flex items-center gap-2">
                  <Rocket className="w-4 h-4 text-indigo-400" />
                  2. Start the Phone Bridge
                </div>
                <p className="text-slate-400 leading-relaxed">
                  The bridge lets {BRAND.name} mirror your screen and perform natural human gestures directly on your iPhone over USB.
                </p>
              </div>

              <div className="p-4 rounded-xl bg-[#0c0e15] border border-white/8 flex items-center justify-between gap-3">
                <div className="text-xs">
                  {bridgeReady ? (
                    <span className="text-emerald-300 font-semibold inline-flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4" />
                      Phone Bridge is online and ready!
                    </span>
                  ) : (
                    <span className="text-slate-300">
                      {realDevice && realDevice.device_id !== 'default'
                        ? `Ready to start bridge on ${formatDeviceDisplayName(realDevice)}`
                        : 'Connect an iPhone in Step 1 first.'}
                    </span>
                  )}
                </div>
                {!bridgeReady && realDevice && realDevice.device_id !== 'default' && (
                  <button
                    type="button"
                    disabled={Boolean(wdaLaunching[realDevice.device_id])}
                    onClick={() => onLaunchWda(realDevice.device_id)}
                    className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                  >
                    <Rocket className="w-3.5 h-3.5" />
                    {wdaLaunching[realDevice.device_id] ? 'Starting...' : 'Launch Bridge'}
                  </button>
                )}
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-3">
              <div className="text-xs text-slate-400">
                Choose a starter niche pack to link to your active account (you can edit or add custom search terms anytime).
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {STARTER_NICHE_PACKS.map((pack) => {
                  const selected = selectedPackId === pack.id;
                  return (
                    <button
                      key={pack.id}
                      type="button"
                      onClick={() => setSelectedPackId(pack.id)}
                      className={`p-3.5 rounded-xl border text-left transition cursor-pointer ${
                        selected
                          ? 'bg-indigo-500/15 border-indigo-500/45 text-white'
                          : 'bg-white/[0.02] border-white/8 text-slate-300 hover:border-white/20'
                      }`}
                    >
                      <div className="text-xs font-semibold text-white">{pack.name}</div>
                      <p className="text-[11px] text-slate-400 mt-1">{pack.description}</p>
                      <div className="text-[10px] text-indigo-300 mt-2 font-mono">
                        {pack.seed_terms.length} search seeds included
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-4">
              <div className="p-4 rounded-2xl bg-emerald-500/8 border border-emerald-500/25 space-y-2 text-xs">
                <div className="font-semibold text-emerald-300 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4" />
                  You&apos;re ready to warm your account!
                </div>
                <p className="text-slate-300 leading-relaxed">
                  Open TikTok, Instagram, YouTube, or Threads on your iPhone, run a quick swipe test to verify touch control, then start your first warming session.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      await onTestSwipe();
                    } finally {
                      setBusy(false);
                    }
                  }}
                  className="py-2.5 px-4 rounded-xl bg-white/[0.06] hover:bg-white/[0.1] text-white border border-white/12 text-xs font-semibold inline-flex items-center justify-center gap-2 cursor-pointer"
                >
                  <Hand className="w-4 h-4 text-cyan-400" />
                  Run Quick Swipe Test
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      await onStartWarming();
                      dialogRef.current?.close();
                    } finally {
                      setBusy(false);
                    }
                  }}
                  className="py-2.5 px-4 rounded-xl bg-gradient-to-r from-rose-600 to-indigo-600 hover:from-rose-500 hover:to-indigo-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-2 shadow-md shadow-rose-600/20 cursor-pointer"
                >
                  <Sparkles className="w-4 h-4" />
                  Start First Session
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-white/8 bg-white/[0.02] flex items-center justify-between">
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            className="text-xs text-slate-400 hover:text-white transition cursor-pointer"
          >
            Skip for now
          </button>

          <div className="flex items-center gap-2">
            {step > 0 && (
              <button
                type="button"
                onClick={() => setStep((s) => Math.max(0, s - 1))}
                className="px-3.5 py-2 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] text-slate-200 border border-white/10 text-xs font-medium cursor-pointer"
              >
                Back
              </button>
            )}
            {step === 2 ? (
              <button
                type="button"
                disabled={busy}
                onClick={handleInstallPack}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
              >
                {busy ? 'Applying...' : 'Apply Niche Pack'}
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            ) : step < 3 ? (
              <button
                type="button"
                onClick={() => setStep((s) => Math.min(3, s + 1))}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
              >
                Continue
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            ) : null}
          </div>
        </div>
      </div>
    </dialog>
  );
}
