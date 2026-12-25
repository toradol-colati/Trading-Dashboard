import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { BarChart3, Check, ChevronDown, ChevronRight, ChevronUp, Clock, FileText, LineChart as LineIcon, Search, Share2, Table2, TriangleAlert, X, type LucideIcon } from 'lucide-react';
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Button, cx, useSize } from '../../components/ui';
import { useIsMobile } from '../../hooks/useIsMobile';
import { MINUS, ND, num as itNum } from '../../lib/format';
import { day, when } from '../data';
import { C, Kpi, Legend, Notice, Panel, Quiet, T, TOUCH_INLINE, axis, chartTooltip, TableBox } from '../ui';
import type {
  Block, BarsBlock, Column, NetNode, NetworkBlock, Row, SeriesBlock, TableBlock, Tone,
} from './types';

// Disegno dei blocchi di una scheda (numeri, tabelle, testi, barre, serie, reti). I dati arrivano
// già calcolati dal servizio: qui non si calcola nulla, si ordina e si filtra soltanto ciò che è
// nel file.

const NBSP = '\u00a0';
const finite = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x);
// I numeri si scrivono come nel resto di UGT e come nelle frasi calcolate dal servizio: virgola dei
// decimali, punto delle migliaia, segno meno tipografico, nessun segno davanti a uno zero.
export const fixed = (x: number, d = 0) => {
  const t = itNum(Math.abs(x), d);
  return `${x < 0 && Number(Math.abs(x).toFixed(d)) !== 0 ? MINUS : ''}${t}`;
};
export const grouped = fixed;
export const compact = (x: number) => {
  const a = Math.abs(x);
  if (a >= 1e9) return `${fixed(x / 1e9, 2)} mld`;
  if (a >= 1e6) return `${fixed(x / 1e6, 1)} mln`;
  if (a >= 1e4) return `${fixed(x / 1e3, 0)} mila`;
  return fixed(x, a < 10 ? 2 : 0);
};

// Il tono di una riga, di un valore o di un'etichetta lo decide il servizio. Qui diventa un colore
// solo dove il colore ha un significato in UGT: ambra per un avviso, rosso per un errore. Il resto
// si distingue per il peso del testo.
const TONE_TEXT: Record<Tone, string> = { good: 'text-t1', info: 'text-t1', muted: 'text-t3', warn: 'text-warn', bad: 'text-loss' };
const TONE_BADGE: Record<Tone, string> = {
  good: 'border-line2 text-t1', info: 'border-line text-t2', muted: 'border-line text-t3', warn: 'border-warn text-warn', bad: 'border-line2 text-t1',
};
const TONE_KPI: Record<Tone, 'warn' | 'loss' | 'muted' | undefined> = { good: undefined, info: undefined, muted: 'muted', warn: 'warn', bad: 'loss' };
const TONE_FILL: Record<Tone, string> = { good: 'var(--series-4)', info: 'var(--series-1)', muted: 'var(--series-muted)', warn: 'var(--warn)', bad: 'var(--loss)' };

// Colori di gruppi e serie, nell'ordine in cui vengono assegnati (design/tokens.css)
export const GROUP_COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)', 'var(--series-7)', 'var(--series-8)'];
const groupColor = (g: number | undefined) => (finite(g) && g >= 0 ? GROUP_COLORS[g % GROUP_COLORS.length] : 'var(--series-muted)');

const OPEN_ROW = 'Apri il dettaglio della riga', CLOSE_ROW = 'Chiudi il dettaglio della riga';

const safeHref = (href: unknown) => (typeof href === 'string' && /^https?:\/\//i.test(href) ? href : null);
const ExtLink = ({ href, cell, children }: { href: unknown; cell?: boolean; children: ReactNode }) => {
  const h = safeHref(href);
  if (!h) return <>{children}</>;
  // da solo in una cella, sul telefono l'area che si tocca cresce sopra e sotto senza cambiare l'altezza della riga
  return <a href={h} target="_blank" rel="noopener noreferrer" className={cx('text-accent underline underline-offset-2 hover:text-t1', cell && TOUCH_INLINE)}>{children}</a>;
};

// L'esito di una previsione ha la sua icona, così non lo dice solo la parola
const BADGE_ICON: Record<string, LucideIcon> = { giusta: Check, sbagliata: X, aperta: Clock };

const Badge = ({ label, tone }: { label: string; tone?: Tone | null }) => {
  const Icon = tone === 'warn' ? TriangleAlert : BADGE_ICON[label];
  return (
    <span className={cx('inline-flex items-center gap-1 whitespace-nowrap rounded-sm border px-1.5 py-px text-12 font-medium', TONE_BADGE[tone || 'muted'])}>
      {Icon ? <Icon size={12} aria-hidden /> : null}
      {label}
    </span>
  );
};

// --------------------------------------------------------------------------------------------
// tabella
// --------------------------------------------------------------------------------------------
const plain = (v: unknown): string => {
  if (v === null || v === undefined) return '';
  if (Array.isArray(v)) return v.map(plain).join(' ');
  if (typeof v === 'object') return String((v as { label?: unknown }).label ?? '');
  return String(v);
};
const sortValue = (v: unknown): number | string | null => {
  if (v === null || v === undefined || v === '') return null;
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  return plain(v).toLowerCase();
};
const NUMERIC = new Set(['int', 'num', 'pct', 'eur', 'usd', 'bar']);

const Cell = ({ c, v, max }: { c: Column; v: unknown; max: number }) => {
  if (v === null || v === undefined || v === '') return <span className="text-t3">{ND}</span>;
  switch (c.kind) {
    case 'int': return <>{finite(v) ? grouped(v, 0) : plain(v)}</>;
    case 'num': return <>{finite(v) ? fixed(v, c.digits ?? 2) : plain(v)}</>;
    case 'pct': return <>{finite(v) ? `${fixed(v, c.digits ?? 1)}%` : plain(v)}</>;
    case 'eur': return <>{finite(v) ? `${grouped(v, c.digits ?? 0)}${NBSP}€` : plain(v)}</>;
    case 'usd': return <>{finite(v) ? `${compact(v)}${NBSP}$` : plain(v)}</>;
    case 'date': return <>{day(plain(v))}</>;
    case 'when': return <>{when(plain(v))}</>;
    case 'mono': return <span className="num">{plain(v)}</span>;
    case 'link': {
      const o = v as { href?: unknown; label?: unknown };
      return <ExtLink href={o.href} cell>{plain(o.label ?? o.href)}</ExtLink>;
    }
    case 'badge': {
      const o = (typeof v === 'object' ? v : { label: v }) as { label?: unknown; tone?: Tone };
      return <Badge label={plain(o.label)} tone={o.tone} />;
    }
    case 'chips': {
      const list = Array.isArray(v) ? v : [v];
      return (
        <span className="inline-flex flex-wrap gap-1">
          {list.map((x, i) => {
            const o = (typeof x === 'object' && x !== null ? x : { label: x }) as { label?: unknown; tone?: Tone };
            return <Badge key={i} label={plain(o.label)} tone={o.tone} />;
          })}
        </span>
      );
    }
    case 'bar': {
      if (!finite(v)) return <>{plain(v)}</>;
      const share = max > 0 ? Math.max(0, Math.min(1, Math.abs(v) / max)) : 0;
      return (
        <span className="flex min-w-[7rem] items-center gap-2">
          <span className="num w-16 shrink-0 text-right font-medium text-t1">{fixed(v, c.digits ?? 1)}%</span>
          <span className="h-2 flex-1 rounded-sm bg-s3"><span className="block h-full rounded-sm" style={{ width: `${share * 100}%`, background: 'var(--series-1)' }} /></span>
        </span>
      );
    }
    default: return <>{plain(v)}</>;
  }
};

const TableView = ({ b }: { b: TableBlock }) => {
  const [sort, setSort] = useState<{ key: string | null; desc: boolean }>({ key: b.sort ?? null, desc: b.desc ?? true });
  const [query, setQuery] = useState('');
  const [min, setMin] = useState(b.filter?.default ?? 0);
  const [shown, setShown] = useState(b.page ?? 0);
  const [open, setOpen] = useState<number | null>(null);
  const columns = Array.isArray(b.columns) ? b.columns : [];
  const all = Array.isArray(b.rows) ? b.rows : [];

  const rows = useMemo(() => {
    let r = all.map((row, i) => ({ row, i }));
    const f = b.filter;
    if (f) r = r.filter(({ row }) => { const v = row[f.key]; return finite(v) && v >= min; });
    const q = query.trim().toLowerCase();
    if (q) r = r.filter(({ row }) => columns.some((c) => plain(row[c.key]).toLowerCase().includes(q)));
    if (sort.key) {
      const k = sort.key;
      r = r.slice().sort((x, y) => {
        const a = sortValue(x.row[k]), z = sortValue(y.row[k]);
        if (a === null && z === null) return x.i - y.i;
        if (a === null) return 1;
        if (z === null) return -1;
        const cmp = typeof a === 'number' && typeof z === 'number' ? a - z : String(a).localeCompare(String(z), 'it');
        return (sort.desc ? -cmp : cmp) || x.i - y.i;
      });
    }
    return r;
  }, [all, columns, b.filter, min, query, sort]);

  const maxOf = useMemo(() => {
    const m: Record<string, number> = {};
    columns.filter((c) => c.kind === 'bar').forEach((c) => {
      m[c.key] = c.max ?? Math.max(0, ...all.map((r) => (finite(r[c.key]) ? Math.abs(r[c.key] as number) : 0)));
    });
    return m;
  }, [all, columns]);

  const visible = shown > 0 ? rows.slice(0, shown) : rows;
  const hasDetail = all.some((r) => Array.isArray(r._detail) && r._detail.length > 0);
  const f = b.filter;

  // Sul telefono una tabella che non entra nello schermo nemmeno a carattere piccolo diventa un
  // elenco: ogni riga è un riquadro con la prima colonna come titolo e le altre come coppie
  // nome e valore. La scelta si rifà se cambia la larghezza (telefono girato).
  const phone = useIsMobile();
  const [tooWide, setTooWide] = useState(false);
  useEffect(() => {
    let width = window.innerWidth;
    const again = () => { if (window.innerWidth !== width) { width = window.innerWidth; setTooWide(false); } };
    window.addEventListener('resize', again);
    return () => window.removeEventListener('resize', again);
  }, []);
  const asList = phone && tooWide;
  const canSort = b.sortable !== false;
  const numeric = (key: string | null) => NUMERIC.has(columns.find((c) => c.key === key)?.kind ?? '');
  const rightOf = (c: Column) => (c.align ?? (NUMERIC.has(c.kind) && c.kind !== 'bar' ? 'right' : 'left')) === 'right';
  const side = columns.length > 2 ? [...columns].reverse().find((c, j) => c.kind === 'badge' && !c.hide_mobile && j < columns.length - 1) : undefined;
  const mainCols = columns.filter((c, j) => j > 0 && c !== side && !c.hide_mobile);
  const moreCols = columns.filter((c, j) => j > 0 && c !== side && c.hide_mobile);
  const tools = (b.search || f) ? (
    <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
      {b.search && (
        <label className="flex h-8 w-64 min-w-0 items-center gap-2 rounded border border-line bg-bg px-2 focus-within:border-accent max-md:h-11 max-md:w-full">
          <Search size={14} className="shrink-0 text-t3" aria-hidden />
          <input value={query} onChange={(e) => { setQuery(e.target.value); setOpen(null); }} placeholder="Cerca" aria-label={`Cerca in ${b.title}`}
            className="focus-inset w-full min-w-0 bg-transparent text-14 text-t1 placeholder:text-t3" />
        </label>
      )}
      {f && (
        <label className="flex items-center gap-2 text-12 text-t2">
          {f.label}
          <input type="range" min={f.min} max={f.max} step={f.step} value={min} onChange={(e) => { setMin(Number(e.target.value)); setOpen(null); }}
            className="w-32 accent-accent" />
          <span className="num text-t1">{fixed(min, Number.isInteger(f.step) ? 0 : 1)}{f.unit ?? ''}</span>
        </label>
      )}
      <span className="text-12 text-t3">{rows.length === all.length ? `${grouped(all.length)} righe` : `${grouped(rows.length)} righe su ${grouped(all.length)}`}</span>
    </div>
  ) : null;
  // nell'elenco non ci sono intestazioni da toccare: l'ordine si sceglie qui
  const order = asList && canSort && rows.length > 1 ? (
    <div className="mb-3 flex flex-wrap items-center gap-2 text-12 text-t2">
      <label className="flex min-w-0 items-center gap-2">
        Ordina per
        <select value={sort.key ?? ''} onChange={(e) => { setSort({ key: e.target.value || null, desc: numeric(e.target.value) }); setOpen(null); }}
          className="h-11 min-w-0 rounded border border-line bg-bg px-2 text-14 text-t1">
          <option value="">ordine iniziale</option>
          {columns.filter((c) => c.label).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
        </select>
      </label>
      {sort.key ? (
        <Button large icon={sort.desc ? ChevronDown : ChevronUp} onClick={() => { setSort({ key: sort.key, desc: !sort.desc }); setOpen(null); }}>
          {sort.desc ? 'Decrescente' : 'Crescente'}
        </Button>
      ) : null}
    </div>
  ) : null;

  return (
    <Panel title={b.title} icon={Table2} note={b.note || undefined}>
      {tools}
      {order}
      {rows.length === 0 ? (
        <Quiet>{all.length === 0 ? (b.empty || 'Nessuna riga.') : 'Nessuna riga con questi filtri.'}</Quiet>
      ) : asList ? (
        <>
        {/* le intestazioni delle due voci che nell'elenco non hanno un'etichetta accanto: il titolo della riga e ciò che sta alla sua destra */}
        {columns[0]?.label || side?.label ? (
          <div className="flex items-baseline justify-between gap-3 border-b border-line pb-1.5 text-12 text-t3">
            <span>{columns[0]?.label}</span>
            {side?.label ? <span>{side.label}</span> : null}
          </div>
        ) : null}
        <ul className="flex flex-col">
          {visible.map(({ row, i }) => {
            const detail = Array.isArray(row._detail) ? row._detail : [];
            const isOpen = open === i;
            const first = columns[0];
            const pair = (c: Column) => (
              <div key={c.key} className={cx('min-w-0', (c.kind === 'link' || c.kind === 'chips') && 'col-span-2')}>
                <dt className="text-12 text-t3">{c.label}</dt>
                <dd className={cx('break-words text-14 text-t1', (NUMERIC.has(c.kind) || c.kind === 'date' || c.kind === 'when' || c.kind === 'mono') && 'num')}>
                  <Cell c={c} v={row[c.key]} max={maxOf[c.key] ?? 0} />
                </dd>
              </div>
            );
            return (
              <li key={i} className="border-b border-line py-3 last:border-b-0">
                <div className="flex items-start justify-between gap-3">
                  <span className={cx('min-w-0 break-words text-14 font-semibold', row._tone ? TONE_TEXT[row._tone] : 'text-t1',
                    first && (first.kind === 'date' || first.kind === 'when' || first.kind === 'mono' || NUMERIC.has(first.kind)) && 'num')}>
                    {first ? <Cell c={first} v={row[first.key]} max={maxOf[first.key] ?? 0} /> : null}
                  </span>
                  {side ? <span className="shrink-0"><Cell c={side} v={row[side.key]} max={0} /></span> : null}
                </div>
                {mainCols.length > 0 && <dl className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1.5">{mainCols.map(pair)}</dl>}
                {(moreCols.length > 0 || detail.length > 0) && (
                  <button type="button" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : i)}
                    className="mt-1 inline-flex min-h-[44px] items-center gap-1 rounded text-14 text-accent">
                    {isOpen ? <ChevronDown size={16} aria-hidden /> : <ChevronRight size={16} aria-hidden />}
                    {isOpen ? 'Chiudi il dettaglio' : 'Dettaglio'}
                  </button>
                )}
                {isOpen && (
                  <div className="flex flex-col gap-2 rounded-sm bg-s2 p-2.5">
                    {moreCols.length > 0 && <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5">{moreCols.map(pair)}</dl>}
                    {detail.length > 0 && (
                      <ul className="space-y-1.5 text-14 text-t2">
                        {detail.map((d, k) => (
                          <li key={k}>
                            {d.label && <span className="mr-2 text-12 font-medium text-t3">{d.label}</span>}
                            <ExtLink href={d.href}>{d.text}</ExtLink>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
        </>
      ) : (
        <TableBox onFit={phone ? (over) => { if (over) setTooWide(true); } : undefined}>
          <table className={T.table}>
            <thead>
              <tr className={T.head}>
                {hasDetail && <th className="w-6" />}
                {columns.map((c) => {
                  const right = rightOf(c);
                  const active = sort.key === c.key;
                  return (
                    // su uno schermo stretto un'intestazione lunga va a capo: la tabella resta nella pagina
                    <th key={c.key} title={c.help} aria-sort={active ? (sort.desc ? 'descending' : 'ascending') : undefined}
                      className={cx('py-2 pr-4 align-bottom font-medium md:whitespace-nowrap', right && 'text-right', c.hide_mobile && 'max-md:hidden')}>
                      {/* una colonna senza titolo non ha niente da premere */}
                      {canSort && c.label ? (
                        <button type="button" onClick={() => { setSort({ key: c.key, desc: active ? !sort.desc : NUMERIC.has(c.kind) }); setOpen(null); }}
                          className={cx('inline-flex items-center gap-1 rounded-sm hover:text-t1 max-md:-my-2 max-md:min-h-11', right ? 'text-right' : 'text-left', active && 'text-accent')}>
                          {c.label}{active && (sort.desc ? <ChevronDown size={12} aria-hidden /> : <ChevronUp size={12} aria-hidden />)}
                        </button>
                      ) : c.label}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {visible.map(({ row, i }) => {
                const detail = Array.isArray(row._detail) ? row._detail : [];
                const isOpen = open === i;
                return [
                  <tr key={i} onClick={detail.length ? () => setOpen(isOpen ? null : i) : undefined}
                    className={cx(T.row, 'align-top', detail.length && 'cursor-pointer hover:bg-s2', (isOpen || row._tone === 'good') && 'bg-s2')}>
                    {hasDetail && (
                      <td className="py-1.5 pr-1 max-md:py-0">
                        {detail.length ? (
                          // il tasto serve a chi usa la tastiera; con il mouse si apre toccando la riga
                          <button type="button" aria-expanded={isOpen} aria-label={isOpen ? CLOSE_ROW : OPEN_ROW} title={isOpen ? CLOSE_ROW : OPEN_ROW}
                            onClick={(e) => { e.stopPropagation(); setOpen(isOpen ? null : i); }}
                            className="inline-flex h-6 w-6 items-center justify-center rounded text-t3 hover:text-t1 max-md:h-9">
                            {isOpen ? <ChevronDown size={14} aria-hidden /> : <ChevronRight size={14} aria-hidden />}
                          </button>
                        ) : null}
                      </td>
                    )}
                    {columns.map((c, j) => {
                      const right = rightOf(c);
                      return (
                        <td key={c.key} className={cx('py-2 pr-4', right && 'num whitespace-nowrap text-right', c.hide_mobile && 'max-md:hidden',
                          j === 0 ? cx('font-semibold', row._tone ? TONE_TEXT[row._tone] : 'text-t1') : right ? 'text-t1' : 'text-t2',
                          (c.kind === 'date' || c.kind === 'when' || c.kind === 'mono') && 'num whitespace-nowrap')}>
                          <Cell c={c} v={row[c.key]} max={maxOf[c.key] ?? 0} />
                        </td>
                      );
                    })}
                  </tr>,
                  isOpen && (
                    <tr key={`${i}-d`} className={cx(T.row, 'bg-s2')}>
                      <td colSpan={columns.length + 1} className="px-3 py-2">
                        <ul className="max-w-[110ch] space-y-1.5 text-14 text-t2">
                          {detail.map((d, k) => (
                            <li key={k}>
                              {d.label && <span className="mr-2 text-12 font-medium text-t3">{d.label}</span>}
                              <ExtLink href={d.href}>{d.text}</ExtLink>
                            </li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  ),
                ];
              })}
            </tbody>
          </table>
        </TableBox>
      )}
      {shown > 0 && rows.length > shown && (
        <div className="mt-3 flex gap-2">
          <Button onClick={() => setShown(shown + (b.page || 20))}>Altre {Math.min(b.page || 20, rows.length - shown)}</Button>
          <Button onClick={() => setShown(0)}>Tutte ({grouped(rows.length)})</Button>
        </div>
      )}
    </Panel>
  );
};

// --------------------------------------------------------------------------------------------
// barre e serie
// --------------------------------------------------------------------------------------------
const BarsView = ({ b }: { b: BarsBlock }) => {
  const rows = Array.isArray(b.rows) ? b.rows : [];
  const max = b.max ?? Math.max(1e-12, ...rows.map((r) => (finite(r.value) ? Math.abs(r.value) : 0)));
  return (
    <Panel title={b.title} icon={BarChart3} note={b.note || undefined}>
      {rows.length === 0 ? <Quiet>Nessun dato.</Quiet> : (
        <div className="space-y-2">
          {rows.map((r, i) => (
            <div key={i} className="grid grid-cols-[minmax(6rem,14rem)_1fr_auto] items-center gap-3 text-14">
              <span className="truncate text-t2" title={r.label}>{r.label}{r.sub && <span className="text-t3"> · {r.sub}</span>}</span>
              <span className="h-2 rounded-sm bg-s3">
                <span className="block h-full rounded-sm" style={{ width: `${finite(r.value) ? Math.min(100, (Math.abs(r.value) / max) * 100) : 0}%`, background: TONE_FILL[r.tone || 'info'] }} />
              </span>
              <span className={cx('num w-20 text-right font-medium', r.tone === 'warn' || r.tone === 'bad' || r.tone === 'muted' ? TONE_TEXT[r.tone] : 'text-t1')}>
                {finite(r.value) ? `${fixed(r.value, b.digits ?? 1)}${b.unit ?? ''}` : ND}
              </span>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
};

const SeriesView = ({ b }: { b: SeriesBlock }) => {
  const lines = Array.isArray(b.lines) ? b.lines : [];
  const data = (Array.isArray(b.x) ? b.x : []).map((x, i) => {
    const row: Record<string, number | string | null> = { x: typeof x === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x) ? `${x.slice(8, 10)}/${x.slice(5, 7)}/${x.slice(2, 4)}` : x };
    lines.forEach((ln, k) => { const v = ln.values?.[i]; row[`s${k}`] = finite(v) ? v : null; });
    return row;
  });
  // una serie di confronto (tono "muted") è grigia e tratteggiata; le altre prendono i colori in ordine
  const strong = lines.map((ln, k) => (ln.tone === 'muted' ? -1 : k)).filter((k) => k >= 0);
  const mark = (k: number) => (lines[k].tone === 'muted'
    ? { color: 'var(--series-muted)', dash: '4 3' }
    : { color: lines[k].tone === 'warn' ? C.warn : lines[k].tone === 'bad' ? C.loss : GROUP_COLORS[strong.indexOf(k) % GROUP_COLORS.length] });
  const d = b.digits ?? 2;
  return (
    <Panel title={b.title} icon={LineIcon} note={b.note || undefined}>
      {data.length === 0 ? <Quiet>Nessun dato.</Quiet> : (
        <>
          <div className="num h-[220px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                <XAxis dataKey="x" {...axis} minTickGap={40} />
                <YAxis {...axis} width={52} tickFormatter={(v: number) => `${fixed(Number(v), Math.min(d, 2))}${b.unit ?? ''}`} domain={['auto', 'auto']} />
                {b.zero_line && <ReferenceLine y={0} stroke={C.line2} strokeDasharray="3 3" />}
                <Tooltip {...chartTooltip} formatter={(v: number, name: string) => [`${fixed(Number(v), d)}${b.unit ?? ''}`, name]} />
                {lines.map((ln, k) => (
                  <Line key={k} type="linear" dataKey={`s${k}`} name={ln.name} stroke={mark(k).color} strokeDasharray={mark(k).dash} strokeWidth={1.5}
                    dot={data.length <= 40 ? { r: 2, fill: mark(k).color, stroke: 'none' } : false} isAnimationActive={false} connectNulls={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <Legend items={lines.map((ln, k) => ({ label: ln.name, ...mark(k) }))} />
        </>
      )}
    </Panel>
  );
};

// --------------------------------------------------------------------------------------------
// rete: coordinate calcolate in R (igraph), qui solo il disegno
// --------------------------------------------------------------------------------------------
const W = 1000, H = 600, PAD = 36;
// Sotto questa larghezza il disegno non si restringe più e scorre di lato (è la classe min-w-[720px] dell'svg).
const MIN_W = 720;

// Posto dei nomi: a destra del nodo, altrimenti a sinistra, sopra o sotto (al centro, poi di lato), nel primo
// punto in cui il nome non esce dal disegno e non copre un altro nome né il cerchio di un nodo con nome. I nodi più
// grandi scelgono per primi. Dove i nodi sono fitti un nome può coprire il cerchio di un nodo più piccolo, mai
// quello di uno più grande; un nome che non trova posto nemmeno così non viene scritto (resta nel riquadro che
// compare sul nodo), tranne quello del nodo scelto.
// Le misure dei nomi sono in px dello schermo. Il disegno è largo 1000 unità: quando sullo schermo è più stretto,
// `k` (unità per px) le riporta alla grandezza scritta, così un nome non scende mai sotto il corpo più piccolo.
const LABEL_PX = 12, CAPTION_PX = 11, CHAR_W = 7.3;
type Placed = { id: string; text: string; x: number; y: number; anchor: 'start' | 'end' | 'middle' };
type Box = [number, number, number, number];
const cross = (a: Box, o: Box) => a[0] < o[2] && o[0] < a[2] && a[1] < o[3] && o[1] < a[3];
const placeLabels = (wanted: NetNode[], pos: Map<string, { x: number; y: number; r: number }>, first: string | null, k: number): Placed[] => {
  const order = [...wanted].filter((n) => pos.has(n.id))
    .sort((a, z) => (a.id === first ? -1 : z.id === first ? 1 : pos.get(z.id)!.r - pos.get(a.id)!.r));
  const circles: Box[] = order.map((n) => { const p = pos.get(n.id)!; return [p.x - p.r, p.y - p.r, p.x + p.r, p.y + p.r]; });
  const names: Box[] = [];
  const out: Placed[] = [];
  order.forEach((n, k) => {
    const p = pos.get(n.id)!;
    const text = n.label.length > 34 ? `${n.label.slice(0, 33)}…` : n.label;
    const w = text.length * CHAR_W * k, h = (LABEL_PX + 2) * k;
    const above = p.y - p.r - 5 * k, below = p.y + p.r + (LABEL_PX + 2) * k;
    const options: Placed[] = [
      { id: n.id, text, x: p.x + p.r + 4, y: p.y + 4 * k, anchor: 'start' },
      { id: n.id, text, x: p.x - p.r - 4, y: p.y + 4 * k, anchor: 'end' },
      { id: n.id, text, x: p.x, y: above, anchor: 'middle' },
      { id: n.id, text, x: p.x, y: below, anchor: 'middle' },
      { id: n.id, text, x: p.x + 2, y: above, anchor: 'start' },
      { id: n.id, text, x: p.x + 2, y: below, anchor: 'start' },
      { id: n.id, text, x: p.x - 2, y: above, anchor: 'end' },
      { id: n.id, text, x: p.x - 2, y: below, anchor: 'end' },
    ];
    const box = (o: Placed): Box => {
      const x0 = o.anchor === 'start' ? o.x : o.anchor === 'end' ? o.x - w : o.x - w / 2;
      return [x0, o.y - h + 3 * k, x0 + w, o.y + 3 * k];
    };
    const inside = (b: Box) => b[0] >= 2 && b[2] <= W - 2 && b[1] >= 2 && b[3] <= H - 2;
    // upTo: quanti cerchi contano, tutti quelli dei nodi con nome oppure solo quelli dei nodi più grandi di questo
    const free = (b: Box, upTo: number) => inside(b) && !names.some((o) => cross(b, o)) && !circles.some((o, m) => m !== k && m < upTo && cross(b, o));
    const pick = options.find((o) => free(box(o), circles.length)) || options.find((o) => free(box(o), k))
      || (n.id === first ? options.find((o) => inside(box(o))) || options[0] : null);
    if (!pick) return;
    names.push(box(pick));
    out.push(pick);
  });
  return out;
};

const NetworkView = ({ b }: { b: NetworkBlock }) => {
  const [sel, setSel] = useState<string | null>(null);
  const nodes = useMemo(() => (Array.isArray(b.nodes) ? b.nodes.filter((n) => finite(n.x) && finite(n.y)) : []), [b.nodes]);
  const edges = Array.isArray(b.edges) ? b.edges : [];
  const captions = Array.isArray(b.captions) ? b.captions.filter((c) => finite(c.x) && finite(c.y)) : [];
  const pos = useMemo(() => {
    // con molti nodi i cerchi sono più piccoli, così non si coprono
    const many = nodes.length > 120;
    const m = new Map<string, { x: number; y: number; r: number }>();
    nodes.forEach((n) => m.set(n.id, {
      x: PAD + n.x * (W - 2 * PAD), y: PAD + (1 - n.y) * (H - 2 * PAD),
      r: (many ? 2.5 : 3) + (many ? 9 : 11) * Math.sqrt(Math.max(0, Math.min(1, n.size ?? 0.2))),
    }));
    return m;
  }, [nodes]);
  // i cerchi grandi sono disegnati per primi, i piccoli sopra: nessun nodo resta nascosto
  const drawn = useMemo(() => [...nodes].sort((x, y) => (pos.get(y.id)?.r ?? 0) - (pos.get(x.id)?.r ?? 0)), [nodes, pos]);
  const near = useMemo(() => {
    if (!sel) return null;
    const s = new Set<string>([sel]);
    edges.forEach((e) => { if (e.s === sel) s.add(e.t); if (e.t === sel) s.add(e.s); });
    return s;
  }, [sel, edges]);
  const selected = sel ? nodes.find((n) => n.id === sel) : null;
  const marker = `arrow-${(b.id || b.title).replace(/[^a-zA-Z0-9]/g, '')}`;
  // con un nodo scelto si leggono i nomi dei vicini, ma solo se sono pochi
  const frame = useSize<HTMLDivElement>();
  const k = frame.width > 0 ? Math.max(1, W / Math.max(frame.width, MIN_W)) : 1;
  const labels = useMemo(() => {
    const wanted = nodes.filter((n) => (near ? near.has(n.id) && (n.id === sel || near.size <= 25 || n.show) : n.show));
    return placeLabels(wanted, pos, sel, k);
  }, [nodes, near, pos, sel, k]);

  if (nodes.length === 0) return <Panel title={b.title} icon={Share2} note={b.note || undefined}><Quiet>Nessun nodo da disegnare.</Quiet></Panel>;
  return (
    <Panel title={b.title} icon={Share2} note={b.note || undefined} meta={`${grouped(nodes.length)} nodi · ${grouped(edges.length)} archi`}>
      {/* su uno schermo stretto il disegno resta largo quanto basta a leggere i nomi, e scorre di lato */}
      <div ref={frame.ref} className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full min-w-[720px] select-none" role="img" aria-label={b.title} onClick={() => setSel(null)}>
        {b.directed && (
          <defs>
            <marker id={marker} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
              <path d="M0 0L10 5L0 10z" fill={C.line2} />
            </marker>
          </defs>
        )}
        <g>
          {edges.map((e, i) => {
            const a = pos.get(e.s), z = pos.get(e.t);
            if (!a || !z) return null;
            const w = Math.max(0, Math.min(1, e.w ?? 0.3));
            const on = !near || (sel !== null && (e.s === sel || e.t === sel));
            let x2 = z.x, y2 = z.y;
            if (b.directed) {
              const len = Math.hypot(z.x - a.x, z.y - a.y) || 1;
              x2 = z.x - ((z.x - a.x) / len) * (z.r + 2); y2 = z.y - ((z.y - a.y) / len) * (z.r + 2);
            }
            return <line key={i} x1={a.x} y1={a.y} x2={x2} y2={y2} stroke={on && near ? C.text2 : C.line2} strokeWidth={0.6 + 2.2 * w}
              opacity={near ? (on ? 0.9 : 0.06) : 0.2 + 0.5 * w} markerEnd={b.directed && (on || !near) ? `url(#${marker})` : undefined} />;
          })}
        </g>
        <g>
          {drawn.map((n) => {
            const p = pos.get(n.id)!;
            const on = !near || near.has(n.id);
            return (
              <circle key={n.id} cx={p.x} cy={p.y} r={p.r} fill={groupColor(n.group)} opacity={on ? 1 : 0.15} className="cursor-pointer"
                stroke={sel === n.id ? C.text : C.surface} strokeWidth={sel === n.id ? 2 : 1}
                onClick={(ev) => { ev.stopPropagation(); setSel(sel === n.id ? null : n.id); }}>
                <title>{n.title || n.label}</title>
              </circle>
            );
          })}
        </g>
        <g pointerEvents="none" className="num">
          {/* il nome di un gruppo è testo e si legge come testo: il colore del gruppo sta nel trattino sotto */}
          {captions.map((c, i) => {
            const x = PAD + c.x * (W - 2 * PAD), y = PAD + (1 - c.y) * (H - 2 * PAD);
            return (
              <g key={`c${i}`}>
                {/* con un nodo scelto i nomi dei gruppi passano in secondo piano, ma restano leggibili */}
                <text x={x} y={y} fontSize={CAPTION_PX * k} textAnchor="middle" fill={near ? C.muted : C.text2} stroke={C.surface} strokeWidth={3 * k} paintOrder="stroke">{c.text}</text>
                {finite(c.group) && <line x1={x - 9 * k} x2={x + 9 * k} y1={y + 5 * k} y2={y + 5 * k} stroke={groupColor(c.group)} strokeWidth={2 * k} strokeLinecap="round" opacity={near ? 0.35 : 1} />}
              </g>
            );
          })}
          {labels.map((l) => (
            <text key={l.id} x={l.x} y={l.y} fontSize={LABEL_PX * k} textAnchor={l.anchor}
              fill={C.text} fontWeight={l.id === sel ? 700 : 400} stroke={C.surface} strokeWidth={3.5 * k} paintOrder="stroke">{l.text}</text>
          ))}
        </g>
      </svg>
      </div>
      <div className="mt-1 min-h-[20px] text-14 text-t2" aria-live="polite">
        {selected ? (selected.title && selected.title.startsWith(selected.label)
          ? <><b className="font-semibold text-t1">{selected.label}</b>{selected.title.slice(selected.label.length)}</>
          : <><b className="font-semibold text-t1">{selected.label}</b>{selected.title ? ` · ${selected.title}` : ''}</>)
          : <span className="text-t3">Un nodo mostra i suoi collegamenti.<span className="md:hidden"> Il disegno scorre di lato.</span></span>}
      </div>
      {Array.isArray(b.legend) && b.legend.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {b.legend.map((k) => (
            <span key={`${k.group}-${k.label}`} className="inline-flex items-center gap-1.5 text-12 text-t2">
              <span aria-hidden className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: groupColor(k.group) }} />{k.label}
            </span>
          ))}
        </div>
      )}
    </Panel>
  );
};

// --------------------------------------------------------------------------------------------
export const Blocks = ({ blocks }: { blocks: Block[] | undefined }) => {
  const list = Array.isArray(blocks) ? blocks : [];
  if (list.length === 0) return <Notice tone="info" text="La scheda non contiene ancora risultati." />;
  return (
    <div className="flex flex-col gap-4">
      {list.map((b, i) => {
        switch (b?.type) {
          case 'kpis': return (
            <div key={i} className="grid grid-cols-4 gap-2 max-lg:grid-cols-2">
              {(b.items || []).map((k, j) => (
                // un valore scritto a parole è più piccolo di un numero e va a capo invece di essere troncato
                <Kpi key={j} label={k.label} text={typeof k.value === 'string' && k.value.length > 14}
                  value={finite(k.value) ? grouped(k.value, Number.isInteger(k.value) ? 0 : 2) : (k.value ?? ND)}
                  sub={k.sub || undefined} tone={k.tone ? TONE_KPI[k.tone] : undefined} />
              ))}
            </div>
          );
          case 'table': return <TableView key={`${i}-${b.id || b.title}`} b={b} />;
          case 'text': return (
            <Panel key={i} title={b.title || 'Nota'} icon={FileText}>
              <div className="max-w-[110ch] space-y-2 text-14 text-t2">
                {(b.paragraphs || []).map((p, j) => <p key={j}>{p}</p>)}
              </div>
            </Panel>
          );
          case 'notice': return <Notice key={i} tone={b.tone === 'error' ? 'error' : b.tone === 'warn' ? 'warn' : 'info'} text={b.text} />;
          case 'bars': return <BarsView key={i} b={b} />;
          case 'series': return <SeriesView key={i} b={b} />;
          case 'network': return <NetworkView key={`${i}-${b.id || b.title}`} b={b} />;
          default: return <Notice key={i} tone="warn" text={`Blocco di tipo sconosciuto (${String((b as { type?: unknown })?.type)}): va aggiornata la pagina.`} />;
        }
      })}
    </div>
  );
};
