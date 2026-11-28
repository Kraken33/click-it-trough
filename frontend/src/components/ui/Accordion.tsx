import { ChevronRight } from 'lucide-react';

interface AccordionProps {
  title: string;
  subtitle?: string;
  badge?: React.ReactNode;
  defaultOpen?: boolean;
  children: React.ReactNode;
}

export function Accordion({
  title,
  subtitle,
  badge,
  defaultOpen = false,
  children,
}: AccordionProps) {
  return (
    <details
      open={defaultOpen}
      className="wf-accordion rounded-2xl border border-white/8 bg-[#10121b] overflow-hidden"
    >
      <summary className="px-4 py-3.5 flex items-center justify-between gap-3 hover:bg-white/[0.03] transition select-none">
        <div className="flex items-center gap-2.5 min-w-0">
          <ChevronRight className="wf-accordion-chevron w-4 h-4 text-slate-400 flex-shrink-0" />
          <div className="min-w-0">
            <span className="text-xs font-semibold text-slate-100 block">{title}</span>
            {subtitle && (
              <span className="text-[11px] text-slate-400 block mt-0.5">{subtitle}</span>
            )}
          </div>
        </div>
        {badge && <div className="flex-shrink-0">{badge}</div>}
      </summary>
      <div className="px-4 pb-4 pt-2 border-t border-white/8 space-y-4">{children}</div>
    </details>
  );
}
