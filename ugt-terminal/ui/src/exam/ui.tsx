import type { ReactNode } from 'react';
import { clsx } from 'clsx';
import { AlertTriangle, Loader2 } from 'lucide-react';
import { STATUS_INFO } from './data';

// Elementi grafici della sezione Progetti d'esame, nello stile delle card di UGT.

// Lettere greche dentro etichette in maiuscolo: text-transform le cambierebbe (δ → Δ, ν → N)
export const G = ({ children }: { children: ReactNode }) => <span className="normal-case">{children}</span>;

export const Panel = ({ title, right, children, note, className }: {
  title: ReactNode; right?: ReactNode; children: ReactNode; note?: ReactNode; className?: string;
}) => (
  <section className={clsx('bg-[#0d0d0d] border border-[#1a1a1a] flex flex-col min-w-0', className)}>
    <header className="min-h-8 px-3 py-1.5 border-b border-[#1a1a1a] bg-[#121212] flex items-center justify-between gap-3">
      <h3 className="text-[10px] font-bold uppercase tracking-[0.2em] text-[#888]">{title}</h3>
      {right}
    </header>
    <div className="p-3 flex-1 min-w-0">{children}</div>
    {note && <footer className="px-3 pb-3 -mt-1 text-[11px] leading-relaxed text-[#6f6f6f]">{note}</footer>}
  </section>
);

export const Notice = ({ text, tone = 'warn' }: { text: ReactNode; tone?: 'warn' | 'error' | 'info' }) => (
  <div className={clsx('px-4 py-3 border text-[11px] leading-relaxed flex gap-2 items-start',
    tone === 'error' ? 'border-[#ff3e3e]/40 bg-[#ff3e3e]/5 text-[#ffb3b3]'
      : tone === 'info' ? 'border-white/10 bg-white/[0.02] text-[#9a9a9a]'
        : 'border-[#ffb800]/30 bg-[#ffb800]/5 text-[#e8cf8a]')}>
    <AlertTriangle size={13} className="mt-0.5 shrink-0" />
    <div className="min-w-0 break-words">{text}</div>
  </div>
);

export const Loading = ({ text = 'Caricamento' }: { text?: string }) => (
  <div className="flex items-center gap-2 px-4 py-6 text-[10px] uppercase tracking-[0.2em] text-[#606060]">
    <Loader2 size={12} className="animate-spin" /> {text}
  </div>
);

export const StatusBadge = ({ status, title }: { status: string; title?: string }) => {
  const s = STATUS_INFO[status] || { label: status, cls: 'text-[#888] border-white/10' };
  return (
    <span title={title} className={clsx('inline-block text-[9px] font-bold px-1.5 py-0.5 border leading-none whitespace-nowrap', s.cls)}>
      {s.label}
    </span>
  );
};

export const Tabs = <T extends string>({ tabs, active, onChange }: {
  tabs: readonly { id: T; label: ReactNode }[]; active: T; onChange: (id: T) => void;
}) => (
  // su telefono le schede vanno a capo come pulsanti, così sono tutte visibili
  <div className="flex gap-1 border-b border-[#1a1a1a] max-md:flex-wrap max-md:border-b-0" role="tablist">
    {tabs.map((t) => (
      <button key={t.id} type="button" role="tab" aria-selected={active === t.id} onClick={() => onChange(t.id)}
        className={clsx('shrink-0 px-3 py-2 text-[10px] font-bold uppercase tracking-[0.2em] transition-colors md:border-b-2 md:-mb-px',
          'max-md:border max-md:px-2.5 max-md:py-1.5 max-md:tracking-[0.12em]',
          active === t.id ? 'md:border-neoGreen text-neoGreen max-md:border-neoGreen/60 max-md:bg-neoGreen/10'
            : 'md:border-transparent text-[#606060] max-md:border-white/10 hover:text-white')}>
        {t.label}
      </button>
    ))}
  </div>
);

export const Chips = <T extends string>({ items, active, onChange, color }: {
  items: readonly { id: T; label: ReactNode }[]; active: T; onChange: (id: T) => void; color?: (id: T) => string;
}) => (
  <div className="flex flex-wrap gap-1">
    {items.map((it) => (
      <button key={it.id} type="button" onClick={() => onChange(it.id)}
        className={clsx('px-2.5 py-1 text-[10px] font-bold uppercase tracking-widest border transition-colors',
          active === it.id ? 'bg-neoGreen text-black border-neoGreen' : 'text-[#8a8a8a] border-white/10 hover:text-white hover:border-white/30')}
        style={active !== it.id && color ? { color: color(it.id) } : undefined}>
        {it.label}
      </button>
    ))}
  </div>
);

export const Kpi = ({ label, value, sub, tone }: { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: string }) => (
  <div className="bg-white/[0.02] border border-white/5 px-3 py-2.5 min-w-0">
    <div className="text-[9px] font-bold uppercase tracking-[0.2em] text-[#606060]">{label}</div>
    <div className={clsx('text-lg font-bold tracking-tight mt-1 truncate', tone || 'text-white')}>{value}</div>
    {sub && <div className="text-[10px] text-[#6f6f6f] mt-0.5 leading-snug">{sub}</div>}
  </div>
);

export const Legend = ({ items }: { items: { label: string; color: string; dashed?: boolean }[] }) => (
  <div className="flex flex-wrap gap-x-3 gap-y-1 mt-2">
    {items.map((k) => (
      <span key={k.label} className="text-[9px] font-bold uppercase tracking-wider inline-flex items-center gap-1.5" style={{ color: k.color }}>
        <span className="inline-block w-3" style={{ borderTop: `2px ${k.dashed ? 'dashed' : 'solid'} ${k.color}` }} />
        {k.label}
      </span>
    ))}
  </div>
);

// Colore di sfondo per una differenza di log score: verde a favore, rosso contro, intensità
// crescente fino a |x| = 20
export const heat = (x: number | null | undefined) => {
  if (typeof x !== 'number' || !Number.isFinite(x) || Math.abs(x) < 0.05) return 'transparent';
  const a = 0.06 + 0.34 * Math.min(1, Math.abs(x) / 20);
  return x > 0 ? `rgba(0,255,65,${a})` : `rgba(255,62,62,${a})`;
};

export const chartTooltip = {
  contentStyle: { backgroundColor: '#0a0a0a', border: '1px solid #2a2a2a', borderRadius: 0, padding: 8, fontFamily: 'JetBrains Mono, monospace' },
  itemStyle: { fontSize: 10, padding: 0 }, labelStyle: { color: '#888', fontSize: 10, marginBottom: 4 },
};
export const axis = { tick: { fill: '#555', fontSize: 9, fontFamily: 'JetBrains Mono, monospace' }, stroke: '#222' };
