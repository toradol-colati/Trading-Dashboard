import { useMemo, useState, type ReactNode } from 'react';
import { clsx } from 'clsx';
import { ChevronDown, ChevronRight, ChevronUp, Search } from 'lucide-react';
import { Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { day, when } from '../data';
import { Panel, Notice, Kpi, Legend, chartTooltip, axis } from '../ui';
import type {
  Block, BarsBlock, Column, NetNode, NetworkBlock, Row, SeriesBlock, TableBlock, Tone,
} from './types';

// Disegno dei blocchi di una scheda (numeri, tabelle, testi, barre, serie, reti) nello stile delle
// card di UGT. I dati arrivano già calcolati dal servizio: qui non si calcola nulla, si ordina e
// si filtra soltanto ciò che è nel file.

const SP = '\u202f';
const finite = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x);
// I numeri si scrivono come nelle frasi calcolate dal servizio: punto decimale, segno meno
// tipografico, nessun segno davanti a uno zero.
const MINUS = '\u2212';
export const fixed = (x: number, d = 0) => {
  const t = Math.abs(x).toFixed(d);
  return `${x < 0 && Number(t) !== 0 ? MINUS : ''}${t}`;
};
export const grouped = (x: number, d = 0) => {
  const t = fixed(x, d);
  const [i, f] = t.replace(MINUS, '').split('.');
  return `${t.startsWith(MINUS) ? MINUS : ''}${i.replace(/\B(?=(\d{3})+(?!\d))/g, SP)}${f ? `.${f}` : ''}`;
};
export const compact = (x: number) => {
  const a = Math.abs(x);
  if (a >= 1e9) return `${fixed(x / 1e9, 2)} mld`;
  if (a >= 1e6) return `${fixed(x / 1e6, 1)} mln`;
  if (a >= 1e4) return `${fixed(x / 1e3, 0)} mila`;
  return grouped(x, a < 10 ? 2 : 0);
};

const TONE_TEXT: Record<Tone, string> = {
  good: 'text-neoGreen', warn: 'text-[#ffb800]', bad: 'text-[#ff3e3e]', info: 'text-cyberBlue', muted: 'text-[#8a8a8a]',
};
const TONE_BORDER: Record<Tone, string> = {
  good: 'text-neoGreen border-neoGreen/40', warn: 'text-[#ffb800] border-[#ffb800]/50', bad: 'text-[#ff3e3e] border-[#ff3e3e]/50',
  info: 'text-cyberBlue border-cyberBlue/40', muted: 'text-[#888] border-white/10',
};
const TONE_HEX: Record<Tone, string> = { good: '#00ff41', warn: '#ffb800', bad: '#ff3e3e', info: '#00d4ff', muted: '#8a8a8a' };
export const GROUP_COLORS = ['#00d4ff', '#00ff41', '#ffb800', '#ff7ad9', '#9b6bff', '#ff3e3e', '#7fd1b9', '#c9b458', '#8ab4f8', '#ff9f43'];
const groupColor = (g: number | undefined) => (finite(g) && g >= 0 ? GROUP_COLORS[g % GROUP_COLORS.length] : '#666');

const safeHref = (href: unknown) => (typeof href === 'string' && /^https?:\/\//i.test(href) ? href : null);
const ExtLink = ({ href, children }: { href: unknown; children: ReactNode }) => {
  const h = safeHref(href);
  if (!h) return <>{children}</>;
  return <a href={h} target="_blank" rel="noopener noreferrer" className="text-cyberBlue hover:text-white underline decoration-white/20 underline-offset-2">{children}</a>;
};

const Badge = ({ label, tone }: { label: ReactNode; tone?: Tone | null }) => (
  <span className={clsx('inline-block text-[9px] font-bold px-1.5 py-0.5 border leading-none whitespace-nowrap', TONE_BORDER[tone || 'muted'])}>{label}</span>
);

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
  if (v === null || v === undefined || v === '') return <span className="text-[#444]">—</span>;
  switch (c.kind) {
    case 'int': return <>{finite(v) ? grouped(v, 0) : plain(v)}</>;
    case 'num': return <>{finite(v) ? fixed(v, c.digits ?? 2) : plain(v)}</>;
    case 'pct': return <>{finite(v) ? `${fixed(v, c.digits ?? 1)}%` : plain(v)}</>;
    case 'eur': return <>{finite(v) ? `${grouped(v, c.digits ?? 0)}${SP}€` : plain(v)}</>;
    case 'usd': return <>{finite(v) ? `${compact(v)}${SP}$` : plain(v)}</>;
    case 'date': return <>{day(plain(v))}</>;
    case 'when': return <>{when(plain(v))}</>;
    case 'mono': return <span className="tabular-nums">{plain(v)}</span>;
    case 'link': {
      const o = v as { href?: unknown; label?: unknown };
      return <ExtLink href={o.href}>{plain(o.label ?? o.href)}</ExtLink>;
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
        <span className="flex items-center gap-2 min-w-[7rem]">
          <span className="w-14 text-right font-bold text-cyberBlue tabular-nums shrink-0">{fixed(v, c.digits ?? 1)}%</span>
          <span className="flex-1 h-1.5 bg-white/5"><span className="block h-full bg-cyberBlue/60" style={{ width: `${share * 100}%` }} /></span>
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
  const tools = (b.search || f) ? (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
      {b.search && (
        <label className="flex items-center gap-2 border border-white/10 bg-black/40 px-2 py-1 min-w-0 w-64 max-md:w-full focus-within:border-neoGreen/50">
          <Search size={12} className="text-[#606060] shrink-0" />
          <input value={query} onChange={(e) => { setQuery(e.target.value); setOpen(null); }} placeholder="Cerca"
            className="bg-transparent outline-none text-[11px] text-white placeholder:text-[#555] w-full min-w-0" />
        </label>
      )}
      {f && (
        <label className="flex items-center gap-2 text-[10px] text-[#8a8a8a] uppercase tracking-widest">
          {f.label}
          <input type="range" min={f.min} max={f.max} step={f.step} value={min} onChange={(e) => { setMin(Number(e.target.value)); setOpen(null); }}
            className="accent-[#00ff41] w-32" />
          <span className="text-white tabular-nums normal-case">{min}{f.unit ?? ''}</span>
        </label>
      )}
      <span className="text-[10px] text-[#606060]">{rows.length === all.length ? `${all.length} righe` : `${rows.length} righe su ${all.length}`}</span>
    </div>
  ) : null;

  return (
    <Panel title={b.title} note={b.note || undefined}>
      {tools}
      {rows.length === 0 ? (
        <div className="text-[11px] text-[#8a8a8a] py-2">{all.length === 0 ? (b.empty || 'Nessuna riga.') : 'Nessuna riga con questi filtri.'}</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[9px] text-[#606060] uppercase tracking-widest text-left border-b border-white/5">
                {hasDetail && <th className="w-4" />}
                {columns.map((c) => {
                  const right = (c.align ?? (NUMERIC.has(c.kind) && c.kind !== 'bar' ? 'right' : 'left')) === 'right';
                  const active = sort.key === c.key;
                  const canSort = b.sortable !== false;
                  return (
                    // su uno schermo stretto un'intestazione lunga va a capo: la tabella resta nella pagina
                    <th key={c.key} title={c.help} className={clsx('py-2 pr-3 font-bold md:whitespace-nowrap align-bottom', right && 'text-right', c.hide_mobile && 'max-md:hidden')}>
                      {canSort ? (
                        <button type="button" onClick={() => { setSort({ key: c.key, desc: active ? !sort.desc : NUMERIC.has(c.kind) }); setOpen(null); }}
                          className={clsx('uppercase tracking-widest inline-flex items-center gap-1 hover:text-white', right ? 'text-right' : 'text-left', active && 'text-neoGreen')}>
                          {c.label}{active && (sort.desc ? <ChevronDown size={10} /> : <ChevronUp size={10} />)}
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
                    className={clsx('border-b border-white/[0.04] align-top', detail.length && 'cursor-pointer hover:bg-white/[0.03]', isOpen && 'bg-white/[0.03]')}>
                    {hasDetail && <td className="py-1.5 pr-1 text-[#555]">{detail.length ? (isOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />) : null}</td>}
                    {columns.map((c, j) => {
                      const right = (c.align ?? (NUMERIC.has(c.kind) && c.kind !== 'bar' ? 'right' : 'left')) === 'right';
                      return (
                        <td key={c.key} className={clsx('py-1.5 pr-3', right && 'text-right tabular-nums whitespace-nowrap', c.hide_mobile && 'max-md:hidden',
                          j === 0 ? clsx('font-bold', row._tone ? TONE_TEXT[row._tone] : 'text-white') : 'text-[#c9c9c9]',
                          (c.kind === 'date' || c.kind === 'when' || c.kind === 'mono') && 'whitespace-nowrap')}>
                          <Cell c={c} v={row[c.key]} max={maxOf[c.key] ?? 0} />
                        </td>
                      );
                    })}
                  </tr>,
                  isOpen && (
                    <tr key={`${i}-d`} className="border-b border-white/[0.04] bg-white/[0.02]">
                      <td colSpan={columns.length + 1} className="px-3 py-2">
                        <ul className="space-y-1.5 text-[11px] leading-relaxed text-[#a8a8a8] max-w-5xl">
                          {detail.map((d, k) => (
                            <li key={k}>
                              {d.label && <span className="text-[9px] font-bold uppercase tracking-[0.15em] text-[#707070] mr-2">{d.label}</span>}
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
        </div>
      )}
      {shown > 0 && rows.length > shown && (
        <div className="mt-3 flex gap-2">
          <button type="button" onClick={() => setShown(shown + (b.page || 20))}
            className="border border-white/15 px-3 py-1 text-[10px] font-bold uppercase tracking-widest text-[#bdbdbd] hover:border-neoGreen hover:text-neoGreen">
            Altre {Math.min(b.page || 20, rows.length - shown)}
          </button>
          <button type="button" onClick={() => setShown(0)}
            className="border border-white/15 px-3 py-1 text-[10px] font-bold uppercase tracking-widest text-[#8a8a8a] hover:border-white/40 hover:text-white">
            Tutte ({rows.length})
          </button>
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
    <Panel title={b.title} note={b.note || undefined}>
      {rows.length === 0 ? <div className="text-[11px] text-[#8a8a8a]">Nessun dato.</div> : (
        <div className="space-y-1.5">
          {rows.map((r, i) => (
            <div key={i} className="grid grid-cols-[minmax(6rem,14rem)_1fr_auto] items-center gap-3 text-[11px]">
              <span className="truncate text-[#c9c9c9]" title={r.label}>{r.label}{r.sub && <span className="text-[#606060]"> · {r.sub}</span>}</span>
              <span className="h-2 bg-white/5">
                <span className="block h-full" style={{ width: `${finite(r.value) ? Math.min(100, (Math.abs(r.value) / max) * 100) : 0}%`, backgroundColor: TONE_HEX[r.tone || 'info'], opacity: 0.7 }} />
              </span>
              <span className={clsx('tabular-nums font-bold text-right w-20', TONE_TEXT[r.tone || 'info'])}>
                {finite(r.value) ? `${fixed(r.value, b.digits ?? 1)}${b.unit ?? ''}` : '—'}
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
  const color = (k: number) => (lines[k].tone ? TONE_HEX[lines[k].tone as Tone] : GROUP_COLORS[k % GROUP_COLORS.length]);
  const d = b.digits ?? 2;
  return (
    <Panel title={b.title} note={b.note || undefined}>
      {data.length === 0 ? <div className="text-[11px] text-[#8a8a8a]">Nessun dato.</div> : (
        <>
          <div style={{ height: 220 }} className="w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                <XAxis dataKey="x" {...axis} minTickGap={40} />
                <YAxis {...axis} width={46} tickFormatter={(v: number) => `${fixed(Number(v), Math.min(d, 2))}${b.unit ?? ''}`} domain={['auto', 'auto']} />
                {b.zero_line && <ReferenceLine y={0} stroke="#444" strokeDasharray="3 3" />}
                <Tooltip {...chartTooltip} formatter={(v: number, name: string) => [`${fixed(Number(v), d)}${b.unit ?? ''}`, name]} />
                {lines.map((ln, k) => (
                  <Line key={k} type="linear" dataKey={`s${k}`} name={ln.name} stroke={color(k)} strokeWidth={1.5} dot={data.length <= 40 ? { r: 2 } : false}
                    isAnimationActive={false} connectNulls={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <Legend items={lines.map((ln, k) => ({ label: ln.name, color: color(k) }))} />
        </>
      )}
    </Panel>
  );
};

// --------------------------------------------------------------------------------------------
// rete: coordinate calcolate in R (igraph), qui solo il disegno
// --------------------------------------------------------------------------------------------
const W = 1000, H = 600, PAD = 36;

// Posto dei nomi: a destra del nodo, altrimenti a sinistra, sopra o sotto (al centro, poi di lato), nel primo
// punto in cui il nome non esce dal disegno e non copre un altro nome né il cerchio di un nodo con nome. I nodi più
// grandi scelgono per primi. Dove i nodi sono fitti un nome può coprire il cerchio di un nodo più piccolo, mai
// quello di uno più grande; un nome che non trova posto nemmeno così non viene scritto (resta nel riquadro che
// compare sul nodo), tranne quello del nodo scelto.
const LABEL_PX = 12, CHAR_W = 7.3;
type Placed = { id: string; text: string; x: number; y: number; anchor: 'start' | 'end' | 'middle' };
type Box = [number, number, number, number];
const cross = (a: Box, o: Box) => a[0] < o[2] && o[0] < a[2] && a[1] < o[3] && o[1] < a[3];
const placeLabels = (wanted: NetNode[], pos: Map<string, { x: number; y: number; r: number }>, first: string | null): Placed[] => {
  const order = [...wanted].filter((n) => pos.has(n.id))
    .sort((a, z) => (a.id === first ? -1 : z.id === first ? 1 : pos.get(z.id)!.r - pos.get(a.id)!.r));
  const circles: Box[] = order.map((n) => { const p = pos.get(n.id)!; return [p.x - p.r, p.y - p.r, p.x + p.r, p.y + p.r]; });
  const names: Box[] = [];
  const out: Placed[] = [];
  order.forEach((n, k) => {
    const p = pos.get(n.id)!;
    const text = n.label.length > 34 ? `${n.label.slice(0, 33)}…` : n.label;
    const w = text.length * CHAR_W, h = LABEL_PX + 2;
    const above = p.y - p.r - 5, below = p.y + p.r + LABEL_PX + 2;
    const options: Placed[] = [
      { id: n.id, text, x: p.x + p.r + 4, y: p.y + 4, anchor: 'start' },
      { id: n.id, text, x: p.x - p.r - 4, y: p.y + 4, anchor: 'end' },
      { id: n.id, text, x: p.x, y: above, anchor: 'middle' },
      { id: n.id, text, x: p.x, y: below, anchor: 'middle' },
      { id: n.id, text, x: p.x + 2, y: above, anchor: 'start' },
      { id: n.id, text, x: p.x + 2, y: below, anchor: 'start' },
      { id: n.id, text, x: p.x - 2, y: above, anchor: 'end' },
      { id: n.id, text, x: p.x - 2, y: below, anchor: 'end' },
    ];
    const box = (o: Placed): Box => {
      const x0 = o.anchor === 'start' ? o.x : o.anchor === 'end' ? o.x - w : o.x - w / 2;
      return [x0, o.y - h + 3, x0 + w, o.y + 3];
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
  const labels = useMemo(() => {
    const wanted = nodes.filter((n) => (near ? near.has(n.id) && (n.id === sel || near.size <= 25 || n.show) : n.show));
    return placeLabels(wanted, pos, sel);
  }, [nodes, near, pos, sel]);

  if (nodes.length === 0) return <Panel title={b.title} note={b.note || undefined}><div className="text-[11px] text-[#8a8a8a]">Nessun nodo da disegnare.</div></Panel>;
  return (
    <Panel title={b.title} note={b.note || undefined}
      right={<span className="text-[9px] text-[#606060] uppercase tracking-widest">{nodes.length} nodi · {edges.length} archi</span>}>
      {/* su uno schermo stretto il disegno resta largo quanto basta a leggere i nomi, e scorre di lato */}
      <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full min-w-[720px] h-auto select-none" role="img" aria-label={b.title} onClick={() => setSel(null)}>
        {b.directed && (
          <defs>
            <marker id={marker} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
              <path d="M0 0L10 5L0 10z" fill="#666" />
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
            return <line key={i} x1={a.x} y1={a.y} x2={x2} y2={y2} stroke={on && near ? '#9a9a9a' : '#4a4a4a'} strokeWidth={0.6 + 2.2 * w}
              opacity={near ? (on ? 0.9 : 0.05) : 0.14 + 0.5 * w} markerEnd={b.directed && (on || !near) ? `url(#${marker})` : undefined} />;
          })}
        </g>
        <g>
          {drawn.map((n) => {
            const p = pos.get(n.id)!;
            const on = !near || near.has(n.id);
            return (
              <circle key={n.id} cx={p.x} cy={p.y} r={p.r} fill={groupColor(n.group)} fillOpacity={0.85} opacity={on ? 1 : 0.15} className="cursor-pointer"
                stroke={sel === n.id ? '#fff' : '#0d0d0d'} strokeWidth={sel === n.id ? 2 : 1}
                onClick={(ev) => { ev.stopPropagation(); setSel(sel === n.id ? null : n.id); }}>
                <title>{n.title || n.label}</title>
              </circle>
            );
          })}
        </g>
        <g pointerEvents="none" fontFamily="JetBrains Mono, monospace">
          {captions.map((c, i) => (
            <text key={`c${i}`} x={PAD + c.x * (W - 2 * PAD)} y={PAD + (1 - c.y) * (H - 2 * PAD)} fontSize={11} textAnchor="middle"
              fill={finite(c.group) ? groupColor(c.group) : '#9a9a9a'} stroke="#0d0d0d" strokeWidth={3} paintOrder="stroke" opacity={near ? 0.35 : 1}>{c.text}</text>
          ))}
          {labels.map((l) => (
            <text key={l.id} x={l.x} y={l.y} fontSize={LABEL_PX} textAnchor={l.anchor}
              fill={l.id === sel ? '#fff' : '#d0d0d0'} stroke="#0d0d0d" strokeWidth={3.5} paintOrder="stroke">{l.text}</text>
          ))}
        </g>
      </svg>
      </div>
      <div className="mt-1 min-h-[1.25rem] text-[11px] text-[#a8a8a8]">
        {selected ? (selected.title && selected.title.startsWith(selected.label)
          ? <><b className="text-white">{selected.label}</b>{selected.title.slice(selected.label.length)}</>
          : <><b className="text-white">{selected.label}</b>{selected.title ? ` · ${selected.title}` : ''}</>)
          : <span className="text-[#606060]">Un nodo mostra i suoi collegamenti.<span className="md:hidden"> Il disegno scorre di lato.</span></span>}
      </div>
      {Array.isArray(b.legend) && b.legend.length > 0 && (
        <div className="flex flex-wrap gap-x-3 gap-y-1 mt-2">
          {b.legend.map((k) => (
            <span key={`${k.group}-${k.label}`} className="text-[9px] font-bold uppercase tracking-wider inline-flex items-center gap-1.5 text-[#9a9a9a]">
              <span className="inline-block w-2 h-2 rounded-full" style={{ backgroundColor: groupColor(k.group) }} />{k.label}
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
    <div className="space-y-4">
      {list.map((b, i) => {
        switch (b?.type) {
          case 'kpis': return (
            <div key={i} className="grid grid-cols-4 max-lg:grid-cols-2 gap-2">
              {(b.items || []).map((k, j) => (
                <Kpi key={j} label={k.label} value={finite(k.value) ? grouped(k.value, Number.isInteger(k.value) ? 0 : 2)
                  // un valore lungo scritto a parole va a capo nei riquadri stretti invece di essere troncato
                  : typeof k.value === 'string' && k.value.length > 14 ? <span className="block max-lg:whitespace-normal max-lg:text-[13px] max-lg:leading-snug">{k.value}</span>
                  : (k.value ?? '—')}
                  sub={k.sub || undefined} tone={k.tone ? TONE_TEXT[k.tone] : undefined} />
              ))}
            </div>
          );
          case 'table': return <TableView key={`${i}-${b.id || b.title}`} b={b} />;
          case 'text': return (
            <Panel key={i} title={b.title || 'Nota'}>
              <div className="space-y-2 text-[12px] leading-relaxed text-[#a8a8a8] max-w-5xl">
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
