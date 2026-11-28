interface RangeFieldProps {
  label: string;
  sublabel?: string;
  minVal: number;
  maxVal: number;
  step?: number;
  minLimit?: number;
  maxLimit?: number;
  unit?: string;
  isPercent?: boolean;
  badgeColor?: 'rose' | 'indigo' | 'cyan' | 'amber' | 'emerald';
  onChange: (newMin: number, newMax: number) => void;
}

export function RangeField({
  label,
  sublabel,
  minVal,
  maxVal,
  step = 0.1,
  minLimit = 0,
  maxLimit = 100,
  unit = '',
  isPercent = false,
  badgeColor = 'indigo',
  onChange,
}: RangeFieldProps) {
  const badgeClasses =
    badgeColor === 'indigo'
      ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30'
      : badgeColor === 'cyan'
      ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30'
      : badgeColor === 'amber'
      ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
      : badgeColor === 'emerald'
      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
      : 'bg-rose-500/15 text-rose-300 border-rose-500/30';

  const accentColor =
    badgeColor === 'indigo'
      ? 'accent-indigo-500'
      : badgeColor === 'cyan'
      ? 'accent-cyan-500'
      : badgeColor === 'amber'
      ? 'accent-amber-500'
      : badgeColor === 'emerald'
      ? 'accent-emerald-500'
      : 'accent-rose-500';

  const safeMin = Number(minVal ?? minLimit);
  const safeMax = Number(maxVal ?? maxLimit);

  return (
    <div className="p-3.5 bg-white/[0.02] border border-white/8 rounded-xl flex flex-col gap-2.5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <span className="text-xs font-semibold text-slate-200">{label}</span>
          {sublabel && <p className="text-[11px] text-slate-400 mt-0.5">{sublabel}</p>}
        </div>
        <span
          className={`text-[11px] font-mono font-medium px-2 py-0.5 rounded-md border tabular-nums flex-shrink-0 ${badgeClasses}`}
        >
          {isPercent
            ? `${Math.round(safeMin * 100)}% – ${Math.round(safeMax * 100)}%`
            : `${safeMin}${unit} – ${safeMax}${unit}`}
        </span>
      </div>
      <div className="grid grid-cols-2 gap-4 pt-0.5">
        <div className="flex flex-col gap-1.5">
          <div className="flex justify-between items-center text-[11px] text-slate-400">
            <span>Min</span>
            <input
              type="number"
              step={isPercent ? Math.max(1, Math.round(step * 100)) : step}
              min={isPercent ? Math.round(minLimit * 100) : minLimit}
              max={isPercent ? Math.round(safeMax * 100) : safeMax}
              value={isPercent ? Math.round(safeMin * 100) : safeMin}
              onChange={(e) => {
                const val = Number(e.target.value);
                const n = isPercent ? val / 100 : val;
                onChange(Math.min(n, safeMax), safeMax);
              }}
              className="w-16 bg-[#0b0d14] border border-white/12 text-right text-slate-200 px-2 py-0.5 rounded-md text-xs tabular-nums outline-none focus:border-indigo-500"
            />
          </div>
          <input
            type="range"
            step={step}
            min={minLimit}
            max={maxLimit}
            value={safeMin}
            onChange={(e) => {
              const val = Number(e.target.value);
              onChange(Math.min(val, safeMax), safeMax);
            }}
            className={`${accentColor} w-full cursor-pointer`}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <div className="flex justify-between items-center text-[11px] text-slate-400">
            <span>Max</span>
            <input
              type="number"
              step={isPercent ? Math.max(1, Math.round(step * 100)) : step}
              min={isPercent ? Math.round(safeMin * 100) : safeMin}
              max={isPercent ? Math.round(maxLimit * 100) : maxLimit}
              value={isPercent ? Math.round(safeMax * 100) : safeMax}
              onChange={(e) => {
                const val = Number(e.target.value);
                const n = isPercent ? val / 100 : val;
                onChange(safeMin, Math.max(n, safeMin));
              }}
              className="w-16 bg-[#0b0d14] border border-white/12 text-right text-slate-200 px-2 py-0.5 rounded-md text-xs tabular-nums outline-none focus:border-indigo-500"
            />
          </div>
          <input
            type="range"
            step={step}
            min={minLimit}
            max={maxLimit}
            value={safeMax}
            onChange={(e) => {
              const val = Number(e.target.value);
              onChange(safeMin, Math.max(val, safeMin));
            }}
            className={`${accentColor} w-full cursor-pointer`}
          />
        </div>
      </div>
    </div>
  );
}
