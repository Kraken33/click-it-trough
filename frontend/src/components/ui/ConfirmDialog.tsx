import { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from 'react';
import { AlertTriangle, HelpCircle } from 'lucide-react';

export interface ConfirmOptions {
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: 'danger' | 'primary';
}

interface ConfirmContextValue {
  confirm: (options: ConfirmOptions) => Promise<boolean>;
}

const ConfirmContext = createContext<ConfirmContextValue | null>(null);

export function useConfirm(): (options: ConfirmOptions) => Promise<boolean> {
  const ctx = useContext(ConfirmContext);
  if (!ctx) {
    throw new Error('useConfirm must be used within ConfirmProvider');
  }
  return ctx.confirm;
}

export function ConfirmProvider({ children }: { children: React.ReactNode }) {
  const [pending, setPending] = useState<ConfirmOptions | null>(null);
  const resolverRef = useRef<((val: boolean) => void) | null>(null);
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const titleId = useId();

  const confirm = useCallback((options: ConfirmOptions) => {
    return new Promise<boolean>((resolve) => {
      resolverRef.current = resolve;
      setPending(options);
    });
  }, []);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (pending && !dlg.open) {
      dlg.returnValue = '';
      dlg.showModal();
    } else if (!pending && dlg.open) {
      dlg.close();
    }
  }, [pending]);

  // Safari fallback for <dialog closedby="any">
  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg || 'closedBy' in HTMLDialogElement.prototype) return;

    const outside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };

    let pressedOutside = false;
    const onDown = (e: PointerEvent) => {
      pressedOutside = outside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && outside(e)) {
        dlg.close('cancel');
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

  const handleClose = () => {
    const dlg = dialogRef.current;
    const result = dlg?.returnValue === 'confirm';
    if (dlg) {
      dlg.returnValue = '';
    }
    const resolve = resolverRef.current;
    resolverRef.current = null;
    setPending(null);
    resolve?.(result);
  };

  const isDanger = (pending?.tone ?? 'danger') === 'danger';

  return (
    <ConfirmContext.Provider value={{ confirm }}>
      {children}
      <dialog
        ref={dialogRef}
        aria-labelledby={titleId}
        {...({ closedby: 'any' } as any)}
        onClose={handleClose}
        className="m-auto w-[92vw] max-w-md rounded-2xl bg-[#11131c] text-slate-100 border border-white/12 p-0 shadow-2xl overflow-hidden"
      >
        {pending && (
          <div className="p-5 space-y-4">
            <div className="flex items-start gap-3.5">
              <div
                className={`p-2.5 rounded-xl border flex-shrink-0 ${
                  isDanger
                    ? 'bg-rose-500/15 border-rose-500/30 text-rose-400'
                    : 'bg-indigo-500/15 border-indigo-500/30 text-indigo-400'
                }`}
              >
                {isDanger ? <AlertTriangle className="w-5 h-5" /> : <HelpCircle className="w-5 h-5" />}
              </div>
              <div className="min-w-0">
                <h1 id={titleId} className="text-sm font-semibold text-white leading-snug">
                  {pending.title}
                </h1>
                <p className="text-xs text-slate-400 mt-1.5 leading-relaxed">{pending.description}</p>
              </div>
            </div>

            <form method="dialog" className="flex items-center justify-end gap-2 pt-2 border-t border-white/8">
              <button
                type="submit"
                value="cancel"
                autoFocus
                className="px-3.5 py-2 rounded-xl text-xs font-medium bg-white/5 hover:bg-white/10 text-slate-200 border border-white/10 transition cursor-pointer"
              >
                {pending.cancelLabel || 'Cancel'}
              </button>
              <button
                type="submit"
                value="confirm"
                className={`px-4 py-2 rounded-xl text-xs font-semibold text-white transition cursor-pointer ${
                  isDanger
                    ? 'bg-rose-600 hover:bg-rose-500 shadow-sm shadow-rose-600/25'
                    : 'bg-indigo-600 hover:bg-indigo-500 shadow-sm shadow-indigo-600/25'
                }`}
              >
                {pending.confirmLabel || 'Confirm'}
              </button>
            </form>
          </div>
        )}
      </dialog>
    </ConfirmContext.Provider>
  );
}
