import { useId, useRef } from 'react';
import { ChevronDown } from 'lucide-react';

export interface PopoverMenuItem {
  id: string;
  label: string;
  description?: string;
  icon: React.ReactNode;
  disabled?: boolean;
  loading?: boolean;
  tone?: 'default' | 'danger' | 'accent';
  onSelect: () => void;
}

interface PopoverMenuProps {
  label: string;
  icon?: React.ReactNode;
  items: PopoverMenuItem[];
  buttonClassName?: string;
}

export function PopoverMenu({ label, icon, items, buttonClassName }: PopoverMenuProps) {
  const rawId = useId();
  const panelId = `wf-popover-${rawId.replace(/:/g, '')}`;
  const panelRef = useRef<HTMLDivElement | null>(null);

  const handleItemClick = (item: PopoverMenuItem) => {
    if (item.disabled) return;
    if (panelRef.current && typeof (panelRef.current as any).hidePopover === 'function') {
      try {
        (panelRef.current as any).hidePopover();
      } catch {
        // Ignore
      }
    }
    item.onSelect();
  };

  return (
    <>
      <button
        type="button"
        {...({ popovertarget: panelId } as any)}
        className={
          buttonClassName ||
          'px-3 py-1.5 rounded-xl text-xs font-medium bg-white/[0.04] hover:bg-white/[0.08] text-slate-200 border border-white/10 inline-flex items-center gap-1.5 transition cursor-pointer'
        }
      >
        {icon}
        <span>{label}</span>
        <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
      </button>

      {/* Button group revealed inside a native popover (not an ARIA menu) */}
      <div
        ref={panelRef}
        id={panelId}
        {...({ popover: 'auto' } as any)}
        className="wf-popover-panel"
      >
        <div className="w-64 rounded-2xl bg-[#12141f] border border-white/12 shadow-2xl shadow-black/60 p-1.5 space-y-0.5">
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              disabled={item.disabled}
              onClick={() => handleItemClick(item)}
              className={`w-full text-left px-2.5 py-2 rounded-xl flex items-start gap-2.5 transition cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                item.tone === 'danger'
                  ? 'hover:bg-rose-500/15 text-rose-300'
                  : item.tone === 'accent'
                  ? 'hover:bg-indigo-500/15 text-indigo-200'
                  : 'hover:bg-white/[0.06] text-slate-200'
              }`}
            >
              <span className="mt-0.5 flex-shrink-0">{item.icon}</span>
              <span className="min-w-0 flex-1">
                <span className="block text-xs font-medium leading-tight">{item.label}</span>
                {item.description && (
                  <span className="block text-[11px] text-slate-400 mt-0.5 leading-snug">
                    {item.description}
                  </span>
                )}
              </span>
            </button>
          ))}
        </div>
      </div>
    </>
  );
}
