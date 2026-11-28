import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react';

export type ToastTone = 'success' | 'error' | 'warning' | 'info';

export interface ToastItem {
  id: string;
  tone: ToastTone;
  title: string;
  description?: string;
  durationMs?: number;
}

interface ToastContextValue {
  toast: (opts: Omit<ToastItem, 'id'>) => void;
  dismissToast: (id: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error('useToast must be used within ToastProvider');
  }
  return ctx;
}

function ToastPopoverCard({
  item,
  index,
  onDismiss,
}: {
  item: ToastItem;
  index: number;
  onDismiss: (id: string) => void;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const pausedRef = useRef(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (typeof (el as any).showPopover === 'function') {
      try {
        (el as any).showPopover();
      } catch {
        // Ignore if already open
      }
    }
    const onToggle = (e: Event) => {
      const te = e as ToggleEvent;
      if (te.newState === 'closed') {
        onDismiss(item.id);
      }
    };
    el.addEventListener('toggle', onToggle);
    return () => {
      el.removeEventListener('toggle', onToggle);
    };
  }, [item.id, onDismiss]);

  useEffect(() => {
    const ms = item.durationMs ?? (item.tone === 'error' ? 5200 : 3400);
    if (ms <= 0) return;
    let remaining = ms;
    let lastTick = Date.now();
    const timer = window.setInterval(() => {
      const now = Date.now();
      if (!pausedRef.current) {
        remaining -= now - lastTick;
      }
      lastTick = now;
      if (remaining <= 0) {
        window.clearInterval(timer);
        const el = ref.current;
        if (el && typeof (el as any).hidePopover === 'function') {
          try {
            (el as any).hidePopover();
          } catch {
            onDismiss(item.id);
          }
        } else {
          onDismiss(item.id);
        }
      }
    }, 200);
    return () => window.clearInterval(timer);
  }, [item.durationMs, item.id, item.tone, onDismiss]);

  const toneStyles: Record<ToastTone, { border: string; icon: React.ReactNode }> = {
    success: {
      border: 'border-emerald-500/35 bg-[#111521]',
      icon: <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0 mt-0.5" />,
    },
    error: {
      border: 'border-rose-500/40 bg-[#17121b]',
      icon: <XCircle className="w-4 h-4 text-rose-400 flex-shrink-0 mt-0.5" />,
    },
    warning: {
      border: 'border-amber-500/40 bg-[#171512]',
      icon: <AlertTriangle className="w-4 h-4 text-amber-400 flex-shrink-0 mt-0.5" />,
    },
    info: {
      border: 'border-indigo-500/35 bg-[#111320]',
      icon: <Info className="w-4 h-4 text-indigo-400 flex-shrink-0 mt-0.5" />,
    },
  };

  const style = toneStyles[item.tone];
  const offsetBottom = 20 + index * 78;

  return (
    <div
      ref={ref}
      id={`wf-toast-${item.id}`}
      {...({ popover: 'manual' } as any)}
      style={{ bottom: `${offsetBottom}px` }}
      onFocus={() => {
        pausedRef.current = true;
      }}
      onBlur={() => {
        pausedRef.current = false;
      }}
      onMouseEnter={() => {
        pausedRef.current = true;
      }}
      onMouseLeave={() => {
        pausedRef.current = false;
      }}
      className="wf-toast-item"
    >
      <div
        className={`flex items-start gap-3 px-4 py-3 rounded-xl border shadow-2xl shadow-black/50 backdrop-blur-md ${style.border}`}
      >
        {style.icon}
        <div className="flex-1 min-w-0">
          <p className="text-xs font-semibold text-slate-100 leading-snug">{item.title}</p>
          {item.description && (
            <p className="text-[11px] text-slate-400 mt-0.5 leading-snug break-words">{item.description}</p>
          )}
        </div>
        <button
          type="button"
          {...({ popovertarget: `wf-toast-${item.id}`, popovertargetaction: 'hide' } as any)}
          onClick={() => onDismiss(item.id)}
          aria-label="Close notification"
          className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition flex-shrink-0 cursor-pointer"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const [liveAnnouncement, setLiveAnnouncement] = useState('');

  const dismissToast = useCallback((id: string) => {
    setItems((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const toast = useCallback((opts: Omit<ToastItem, 'id'>) => {
    // Suppress background toasts while a blocking modal dialog is open
    if (typeof document !== 'undefined' && document.querySelector('dialog:modal')) {
      return;
    }
    const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setItems((prev) => [...prev.slice(-3), { ...opts, id }]);

    const text = opts.description ? `${opts.title}. ${opts.description}` : opts.title;
    if (typeof document !== 'undefined' && typeof (document as any).ariaNotify === 'function') {
      try {
        (document as any).ariaNotify(text);
        return;
      } catch {
        // Fall through to live region
      }
    }
    setLiveAnnouncement('');
    requestAnimationFrame(() => setLiveAnnouncement(text));
  }, []);

  return (
    <ToastContext.Provider value={{ toast, dismissToast }}>
      {children}
      <div role="region" aria-label="Notifications">
        <p className="sr-only-live">Screen reader notifications</p>
        <div aria-live="polite" aria-atomic="true" className="sr-only-live">
          {liveAnnouncement}
        </div>
        {items.map((item, idx) => (
          <ToastPopoverCard key={item.id} item={item} index={idx} onDismiss={dismissToast} />
        ))}
      </div>
    </ToastContext.Provider>
  );
}
