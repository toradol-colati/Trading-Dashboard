import type { ReactElement } from 'react';
import { Customized, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { MODEL_MUTED, dayShort, modelColor, modelDash, monthYear, signed } from './data';
import { C, Legend, axis, chartTooltip } from './ui';

// Pezzi comuni dei grafici del progetto Bayesian: il riquadro del grafico, le date dell'asse, e il
// log score cumulato dei modelli, che compare sia nel dettaglio di un asset sia nel confronto.

export type Row = Record<string, number | string | null>;

/** in uno stesso grafico al più sei modelli a colori: gli altri sono grigi, con il nome in fondo alla linea */
export const MAX_STRONG = 6;

/** margini di un grafico: a destra il posto per metà dell'ultima data dell'asse, che altrimenti viene tagliata */
export const MARGIN = { top: 8, right: 20, bottom: 0, left: 0 };

export const Chart = ({ height = 210, children }: { height?: number; children: ReactElement }) => (
  <div style={{ height }} className="num w-full"><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>
);

/**
 * Le date dell'asse: su un periodo lungo una tacca all'inizio di ogni anno, scritta "gen 2024";
 * su uno breve le tacche le sceglie il grafico, scritte "24/12".
 */
export const timeAxis = (rows: Row[], long: boolean): { ticks?: string[]; tickFormatter: (d: string) => string; minTickGap: number } => {
  if (!long) return { tickFormatter: dayShort, minTickGap: 36 };
  const ticks: string[] = [];
  let year = '';
  rows.forEach((r) => { const d = String(r.date); if (d.slice(0, 4) !== year) { year = d.slice(0, 4); ticks.push(d); } });
  return { ticks, tickFormatter: monthYear, minTickGap: 24 };
};

type Final = { m: string; v: number };

/** L'ultimo valore di ogni modello nel periodo mostrato, e quali modelli restano a colori. */
export const scoreLines = (rows: Row[], models: string[], pinned: string[]) => {
  const finals: Final[] = models.map((m) => {
    for (let i = rows.length - 1; i >= 0; i--) { const v = rows[i][`c_${m}`]; if (typeof v === 'number') return { m, v }; }
    return { m, v: NaN };
  }).filter((f) => Number.isFinite(f.v));
  const strong = new Set(pinned.filter((m) => models.includes(m)));
  [...finals].filter((f) => !strong.has(f.m)).sort((x, y) => y.v - x.v).forEach((f) => { if (strong.size < MAX_STRONG) strong.add(f.m); });
  const greyed = models.filter((m) => !strong.has(m));
  return { finals, strong, greyed };
};

/** "2 modelli in grigio", per la riga accanto al titolo */
export const greyedWords = (n: number) => (n === 1 ? '1 modello in grigio' : `${n} modelli in grigio`);

type EndItem = { key: string; name: string; value: number; color: string; muted: boolean };
type ChartState = { yAxisMap?: Record<string, { scale: (v: number) => number }>; offset?: { left: number; top: number; width: number; height: number } };

/** I nomi dei modelli in fondo alle linee, con l'ultimo valore: spostati quanto basta a non coprirsi. */
const EndLabels = ({ items, ...chart }: { items: EndItem[] } & ChartState) => {
  const y = Object.values(chart.yAxisMap || {})[0];
  const o = chart.offset;
  if (!y || !o) return null;
  const GAP = 14;
  const rows = items.map((it) => ({ ...it, at: y.scale(it.value), y: y.scale(it.value) })).filter((r) => Number.isFinite(r.at)).sort((a, b) => a.at - b.at);
  for (let i = 1; i < rows.length; i++) rows[i].y = Math.max(rows[i].y, rows[i - 1].y + GAP);
  const bottom = o.top + o.height;
  if (rows.length && rows[rows.length - 1].y > bottom) {
    rows[rows.length - 1].y = bottom;
    for (let i = rows.length - 2; i >= 0; i--) rows[i].y = Math.min(rows[i].y, rows[i + 1].y - GAP);
  }
  const x = o.left + o.width;
  return (
    <g>
      {rows.map((r) => (
        <g key={r.key}>
          <line x1={x + 2} y1={r.at} x2={x + 12} y2={r.y} stroke={r.color} strokeWidth={1} />
          <text x={x + 16} y={r.y} dy={4} fontSize={11} fill={r.muted ? C.muted : C.text}>{r.name} {signed(r.value, 1)}</text>
        </g>
      ))}
    </g>
  );
};

/**
 * Log score cumulato dei modelli rispetto a HAR. Le righe portano una chiave c_<modello> per ogni
 * modello. Su uno schermo largo il nome di ogni modello è in fondo alla sua linea, con l'ultimo
 * valore; sul telefono, dove non c'è posto, sotto il grafico c'è la legenda.
 */
export const ScoreChart = ({ rows, models, pinned, long, phone, height = 270 }: {
  rows: Row[]; models: string[]; pinned: string[]; long: boolean; phone: boolean; height?: number;
}) => {
  const { finals, strong } = scoreLines(rows, models, pinned);
  const lineOf = (m: string) => (strong.has(m) ? { color: modelColor(m, models.indexOf(m)), dash: modelDash(m) } : { color: MODEL_MUTED, dash: '1 3' });
  // i modelli in grigio sotto, quelli a colori sopra, la media dei modelli per ultima
  const order = [...models].sort((x, y) => Number(strong.has(x)) - Number(strong.has(y)) || Number(x === 'BMA') - Number(y === 'BMA'));
  return (
    <>
      <Chart height={height}>
        <LineChart data={rows} margin={{ top: 8, right: phone ? 20 : 132, bottom: 0, left: 0 }}>
          <XAxis dataKey="date" {...axis} {...timeAxis(rows, long)} />
          <YAxis {...axis} width={40} tickFormatter={(v: number) => signed(v, 0)} />
          <Tooltip {...chartTooltip} formatter={(v: number) => signed(v, 1)} />
          <ReferenceLine y={0} stroke={C.line} />
          {order.map((m) => {
            const l = lineOf(m);
            return <Line key={m} dataKey={`c_${m}`} name={m} stroke={l.color} strokeDasharray={l.dash} dot={false} strokeWidth={m === 'BMA' ? 2 : 1.5} isAnimationActive={false} />;
          })}
          {phone ? null : (
            <Customized component={<EndLabels items={finals.map((f) => ({ key: f.m, name: f.m, value: f.v, color: lineOf(f.m).color, muted: !strong.has(f.m) }))} />} />
          )}
        </LineChart>
      </Chart>
      {phone ? <Legend items={models.map((m) => ({ label: m, ...lineOf(m) }))} /> : null}
    </>
  );
};
