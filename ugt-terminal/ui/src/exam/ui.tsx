import { useEffect, useLayoutEffect, useRef, type ReactNode } from 'react';
import { Check, TriangleAlert, type LucideIcon } from 'lucide-react';
import { Loading as BaseLoading, Notice as BaseNotice, cx } from '../components/ui';
import { STATUS_INFO } from './data';

// I pezzi della sezione Esami, fatti con quelli del resto di UGT (components/ui) e con gli stessi
// nomi di colore. Qui stanno le sole cose che servono alle schede dei progetti: il riquadro con
// titolo e nota, i riquadri dei valori, le legende e lo stile comune dei grafici.

// ── riquadro ─────────────────────────────────────────────────────────────────

type PanelProps = {
  title: ReactNode;
  /** accanto al titolo, in grigio: che cosa contiene il riquadro */
  meta?: ReactNode;
  icon?: LucideIcon;
  right?: ReactNode;
  children: ReactNode;
  /** spiegazione sotto il contenuto */
  note?: ReactNode;
  className?: string;
};

export function Panel({ title, meta, icon: Icon, right, children, note, className }: PanelProps) {
  return (
    <section className={cx('flex min-w-0 flex-col overflow-hidden rounded border border-line bg-s1', className)}>
      <header className="flex min-h-[36px] flex-wrap items-center gap-x-2 gap-y-1 border-b border-line bg-s2 px-3 py-1.5">
        {Icon ? <Icon size={16} className="shrink-0 text-t3" aria-hidden /> : null}
        <h3 className="text-14 font-semibold text-t1">{title}</h3>
        {meta ? <span className="min-w-0 text-12 text-t3">{meta}</span> : null}
        {right ? <div className="ml-auto flex min-w-0 items-center gap-2">{right}</div> : null}
      </header>
      <div className="min-w-0 flex-1 p-3">{children}</div>
      {note ? <footer className="border-t border-line px-3 py-2 text-12 text-t2">{note}</footer> : null}
    </section>
  );
}

// ── avvisi e attese ──────────────────────────────────────────────────────────

/** Avviso di una scheda. `warn` e `error` sono problemi; `info` è una nota in grigio. */
export function Notice({ text, tone = 'warn' }: { text: ReactNode; tone?: 'warn' | 'error' | 'info' }) {
  return <BaseNotice tone={tone}><div className="break-words">{text}</div></BaseNotice>;
}

export function Loading({ text = 'Caricamento' }: { text?: string }) {
  return <BaseLoading what={text} className="justify-start" compact />;
}

/** Nessuna riga, nessun dato: una frase in grigio dentro il riquadro. */
export const Quiet = ({ children }: { children: ReactNode }) => <p className="py-1 text-14 text-t2">{children}</p>;

// ── segni ────────────────────────────────────────────────────────────────────

/** Esito del test di copertura del VaR: la parola, con un'icona. L'ambra solo quando il VaR sbaglia. */
export function StatusBadge({ status, title }: { status: string; title?: string }) {
  const s = STATUS_INFO[status];
  const Icon = s?.alert ? TriangleAlert : status === 'coverage_ok' ? Check : null;
  return (
    <span title={title}
      className={cx('inline-flex items-center gap-1 whitespace-nowrap rounded-sm border px-1.5 py-px text-12 font-medium',
        s?.alert ? 'border-warn text-warn' : status === 'coverage_ok' ? 'border-line2 text-t1' : 'border-line text-t3')}>
      {Icon ? <Icon size={12} aria-hidden /> : null}
      {s?.label || status}
    </span>
  );
}

export type Mark = { color: string; dash?: string };

/** Il trattino colorato che dice di che colore è una serie in un grafico. */
export function Swatch({ color, dash, square }: Mark & { square?: boolean }) {
  if (square) return <span aria-hidden className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: color }} />;
  return <span aria-hidden className="inline-block w-4 shrink-0" style={{ borderTop: `2px ${dash ? 'dashed' : 'solid'} ${color}` }} />;
}

type ChipItem<T extends string> = { id: T; label: ReactNode };

/** Scelte in riga dentro una scheda (asset, periodo, modello). `mark` aggiunge il colore della serie. */
export function Chips<T extends string>({ items, active, onChange, mark, label }: {
  items: readonly ChipItem<T>[]; active: T; onChange: (id: T) => void; mark?: (id: T) => Mark; label?: string;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1">
      {items.map((it) => {
        const on = active === it.id;
        return (
          <button key={it.id} type="button" aria-pressed={on} onClick={() => onChange(it.id)}
            className={cx('inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded px-2.5 text-14 font-medium transition-colors',
              on ? 'bg-accent-bg text-accent' : 'text-t2 hover:bg-s2 hover:text-t1')}>
            {mark ? <Swatch {...mark(it.id)} /> : null}
            {it.label}
          </button>
        );
      })}
    </div>
  );
}

type KpiTone = 'gain' | 'loss' | 'warn' | 'muted';
const KPI_TONE: Record<KpiTone, string> = { gain: 'text-gain', loss: 'text-loss', warn: 'text-warn', muted: 'text-t3' };

/** Un valore con la sua etichetta. Il colore solo dove ha un significato: un numero con il segno, o un avviso. */
export function Kpi({ label, value, sub, tone, text }: { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: KpiTone; text?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 rounded-sm bg-s2 px-3 py-2.5">
      <span className="text-12 text-t2">{label}</span>
      <span className={cx('break-words font-semibold', text ? 'text-16' : 'num text-20', tone ? KPI_TONE[tone] : 'text-t1')}>{value}</span>
      {sub ? <span className="text-12 text-t3">{sub}</span> : null}
    </div>
  );
}

export function Legend({ items }: { items: (Mark & { label: string; square?: boolean })[] }) {
  return (
    <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
      {items.map((k) => (
        <span key={k.label} className="inline-flex items-center gap-1.5 text-12 text-t2">
          <Swatch color={k.color} dash={k.dash} square={k.square} />
          {k.label}
        </span>
      ))}
    </div>
  );
}

// ── tabelle ──────────────────────────────────────────────────────────────────

// Le classi comuni delle tabelle dei progetti: intestazioni in grigio a 12 px, celle a 14 px con
// una riga sottile sotto, numeri a larghezza fissa a destra.
/**
 * Un collegamento di una parola dentro una tabella: sul telefono l'area che si tocca cresce sopra e sotto.
 * Su un elemento in linea il margine interno verticale non sposta le righe.
 */
export const TOUCH_INLINE = 'max-md:py-2';

export const T = {
  table: 'w-full text-14',
  head: 'border-b border-line text-left text-12 text-t3',
  th: 'whitespace-nowrap py-2 pr-4 font-medium',
  row: 'border-b border-line',
  td: 'py-2 pr-4 text-t2',
  first: 'py-2 pr-4 font-semibold text-t1',
  right: 'text-right',
  n: 'num whitespace-nowrap py-2 pr-4 text-right text-t1',
};

/**
 * Il riquadro di una tabella. Se a grandezza normale la tabella non entra, passa al carattere
 * piccolo e a colonne più strette (regola in index.css); solo se non basta scorre di lato. La
 * misura si rifà a ogni disegno, perché cambiano la larghezza della finestra, le righe e l'ordine.
 */
export function TableBox({ children, className, onFit }: {
  children: ReactNode; className?: string;
  /** dopo ogni misura: `true` se la tabella esce dal riquadro anche a carattere piccolo */
  onFit?: (overflows: boolean) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const told = useRef(onFit);
  told.current = onFit;
  const fit = () => {
    const el = ref.current;
    if (!el || el.clientWidth === 0) return;
    el.removeAttribute('data-dense');
    if (el.scrollWidth > el.clientWidth + 1) el.setAttribute('data-dense', 'true');
    told.current?.(el.scrollWidth > el.clientWidth + 1);
  };
  useLayoutEffect(fit);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(fit);
    observer.observe(el);
    // i caratteri arrivano dopo il primo disegno e cambiano le larghezze
    void document.fonts?.ready.then(fit);
    return () => observer.disconnect();
  }, []);
  return <div ref={ref} className={cx('overflow-x-auto', className)}>{children}</div>;
}

/**
 * Una riga di tabella che porta a un'altra pagina: con il mouse si apre toccandola in qualsiasi
 * punto; chi usa la tastiera ha il collegamento vero nella prima cella.
 */
export const rowLink = (href: string) => ({
  onClick: (e: { target: EventTarget | null }) => {
    if ((e.target as HTMLElement | null)?.closest?.('a, button')) return;
    window.location.hash = href.replace(/^#/, '');
  },
});

// ── mappa di calore ──────────────────────────────────────────────────────────

/** Il limite della scala: il più piccolo multiplo di 4 che contiene il valore più lontano da zero. */
export const heatBound = (values: (number | null | undefined)[]): number => {
  const max = Math.max(0, ...values.map((v) => (typeof v === 'number' && Number.isFinite(v) ? Math.abs(v) : 0)));
  return Math.max(4, Math.ceil(max / 4) * 4);
};

/**
 * Fondo di una cella per un valore con il segno: dal blu (negativo) all'arancio (positivo), con lo
 * zero del colore del riquadro. Si ferma all'80% del colore pieno, così il numero scritto sopra
 * resta leggibile anche nella cella più carica.
 */
export const heat = (x: number | null | undefined, bound: number): string => {
  if (typeof x !== 'number' || !Number.isFinite(x) || bound <= 0) return 'var(--heat-zero)';
  const share = Math.round(80 * Math.min(1, Math.abs(x) / bound));
  if (share === 0) return 'var(--heat-zero)';
  return `color-mix(in srgb, var(${x > 0 ? '--heat-pos' : '--heat-neg'}) ${share}%, var(--heat-zero))`;
};

/** La scala della mappa di calore, a gradini, con i due estremi scritti. */
export function HeatScale({ bound, lo, hi }: { bound: number; lo: string; hi: string }) {
  const steps = [-1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1];
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span className="num text-12 text-t2">{lo}</span>
      <span aria-hidden className="inline-flex h-2.5 overflow-hidden rounded-sm border border-line">
        {steps.map((s) => <span key={s} className="h-full w-4" style={{ background: heat(s * bound, bound) }} />)}
      </span>
      <span className="num text-12 text-t2">{hi}</span>
    </span>
  );
}

// ── grafici ──────────────────────────────────────────────────────────────────

// Stile comune dei grafici (recharts). I colori sono nomi di design/tokens.css: negli attributi di
// un disegno SVG si scrivono come var(--nome).
export const C = {
  text: 'var(--text)', text2: 'var(--text-2)', muted: 'var(--text-muted)', line: 'var(--border)', line2: 'var(--border-strong)',
  accent: 'var(--accent)', warn: 'var(--warn)', loss: 'var(--loss)', gain: 'var(--gain)', surface: 'var(--surface-1)',
};
export const axis = {
  tick: { fill: C.muted, fontSize: 11 },
  stroke: C.line,
  tickLine: false,
};
export const chartTooltip = {
  contentStyle: { backgroundColor: 'var(--surface-3)', border: '1px solid var(--border-strong)', borderRadius: 'var(--radius)', padding: '6px 8px' },
  itemStyle: { fontSize: 12, padding: 0, color: C.text },
  labelStyle: { color: C.text2, fontSize: 12, marginBottom: 2 },
  cursor: { stroke: C.line2 },
  isAnimationActive: false,
};
