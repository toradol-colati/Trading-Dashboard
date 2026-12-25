import { useState, type ReactNode } from 'react';
import { BarChart3, FlaskConical, Table2, Target } from 'lucide-react';
import { Bar, BarChart, Tooltip, XAxis, YAxis } from 'recharts';
import { cx } from '../components/ui';
import { num, type Jpr } from './data';
import { Chart } from './charts';
import { C, Chips, Kpi, Legend, Notice, Panel, Swatch, T, axis, chartTooltip, TableBox } from './ui';

// Parte 3: replica dell'esperimento di campionamento di Jacquier, Polson e Rossi (1994).
// Modello SV: log h_t = alpha + delta log h_{t-1} + sigv v_t. Per ogni combinazione di
// persistenza delta e coefficiente di variazione CV = Var(h)/E(h)^2, campioni simulati di 500
// giorni; media a posteriori (Gibbs) contro quasi-massima verosimiglianza (QML).

type Par = 'delta' | 'sigv' | 'alpha';
const PARS: { id: Par; label: ReactNode }[] = [
  { id: 'delta', label: 'δ persistenza' },
  { id: 'sigv', label: 'σv vol della volatilità' },
  { id: 'alpha', label: 'α costante' },
];

type Cell = {
  key: string; CV: number; delta: number; truth: number;
  bayes?: { mean: number; rmse: number; mae: number; cover: number | null; width: number | null };
  qml?: { mean: number; rmse: number; mae: number };
  published?: number;
};

const BAYES = 'var(--series-1)', QML = 'var(--series-2)', JPR = 'var(--series-3)';

/** il coefficiente di variazione di una cella: 10, 1 oppure 0,1 */
const cv = (x: number) => (Number.isInteger(x) ? String(x) : num(x, 1));

const cellsOf = (jpr: Jpr, par: Par): Cell[] => {
  const R = jpr.rows; const out = new Map<string, Cell>();
  R.CV.forEach((v, i) => {
    if (R.par[i] !== par) return;
    const key = `${v}|${R.delta[i]}`;
    const c = out.get(key) || { key, CV: v, delta: R.delta[i], truth: R.true[i] };
    if (R.method[i] === 'Bayes') c.bayes = { mean: R.mean[i], rmse: R.rmse[i], mae: R.mae[i], cover: R.cover[i], width: R.width[i] };
    else c.qml = { mean: R.mean[i], rmse: R.rmse[i], mae: R.mae[i] };
    out.set(key, c);
  });
  const P = jpr.published;
  if (P && par === 'delta') out.forEach((c) => {
    const j = P.CV.findIndex((v, i) => v === c.CV && Math.abs(P.delta[i] - c.delta) < 1e-9);
    if (j >= 0) c.published = P.mean_delta[j];
  });
  return [...out.values()];
};

// Valori stimati e valore vero su un asse comune, cella per cella
const DotPlot = ({ cells, par }: { cells: Cell[]; par: Par }) => {
  const xs = cells.flatMap((c) => [c.truth, c.bayes?.mean, c.qml?.mean, c.published]).filter((x): x is number => typeof x === 'number' && Number.isFinite(x));
  let lo = Math.min(...xs), hi = Math.max(...xs);
  if (par === 'delta') { lo = Math.min(lo, 0); hi = 1; }
  const pad = (hi - lo) * 0.04 || 0.05; lo -= pad; hi += pad;
  const pos = (x: number | undefined) => (typeof x === 'number' ? `${((x - lo) / (hi - lo)) * 100}%` : undefined);
  const Dot = ({ x, color, title }: { x?: number; color: string; title: string }) => (typeof x === 'number' ? (
    <span title={`${title}: ${num(x, 3)}`} className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-bg"
      style={{ left: pos(x), background: color }} />
  ) : null);
  return (
    <div className="flex flex-col gap-1.5">
      {cells.map((c) => (
        <div key={c.key} className="grid grid-cols-[8.5rem_1fr] items-center gap-2 text-12">
          <span className="whitespace-nowrap text-t2">CV <span className="num">{cv(c.CV)}</span> · δ <span className="num">{num(c.delta, 2)}</span></span>
          <span className="relative h-4 rounded-sm bg-s2">
            <span className="absolute inset-y-0 w-0.5 bg-t1" style={{ left: pos(c.truth) }} title={`vero: ${num(c.truth, 3)}`} />
            <Dot x={c.qml?.mean} color={QML} title="QML" />
            <Dot x={c.published} color={JPR} title="JPR (1994)" />
            <Dot x={c.bayes?.mean} color={BAYES} title="Bayes" />
          </span>
        </div>
      ))}
      <div className="grid grid-cols-[8.5rem_1fr] gap-2 text-12 text-t3">
        <span />
        <span className="num flex justify-between"><span>{num(lo, 2)}</span><span>{num(hi, 2)}</span></span>
      </div>
    </div>
  );
};

// Etichetta di una cella sotto le barre, su due righe: la persistenza vera e, sotto, il CV
const CellTick = ({ x, y, payload }: { x?: number; y?: number; payload?: { value: string } }) => {
  const [c, d] = String(payload?.value ?? '').split('|');
  return (
    <g transform={`translate(${x},${y})`} fontSize={11} textAnchor="middle">
      <text dy={12} fill={C.text2}>{d}</text>
      <text dy={26} fill={C.muted}>{c}</text>
    </g>
  );
};

export const JprView = ({ jpr }: { jpr?: Jpr | null }) => {
  const [par, setPar] = useState<Par>('delta');
  if (!jpr) {
    return <Notice text="La tabella dell'esperimento non è nei file del servizio (manca bayesian/results/jpr_sim_table.csv nell'immagine exam-projects)." />;
  }
  const cells = cellsOf(jpr, par);
  const bars = cells.map((c) => ({ name: `${cv(c.CV)}|${num(c.delta, 2)}`, Bayes: c.bayes?.rmse, QML: c.qml?.rmse }));
  const showPub = par === 'delta' && cells.some((c) => typeof c.published === 'number');
  // per ogni CV, scarto massimo tra la media a posteriori di delta e la media pubblicata da JPR
  const gaps = [10, 1, 0.1].map((v) => {
    const d = cellsOf(jpr, 'delta').filter((c) => c.CV === v && typeof c.published === 'number' && c.bayes);
    return { cv: v, gap: d.length ? Math.max(...d.map((c) => Math.abs(c.bayes!.mean - c.published!))) : NaN };
  }).filter((g) => Number.isFinite(g.gap));
  const group = 'border-l border-line pl-4';

  return (
    <div className="flex flex-col gap-4">
      <Panel title="L'esperimento" icon={FlaskConical}>
        <div className="flex max-w-[100ch] flex-col gap-2 text-14 text-t2">
          <p>
            Si simulano serie di 500 rendimenti dal modello a volatilità stocastica con parametri noti, log h<sub>t</sub> = α + δ log h<sub>t−1</sub> + σv v<sub>t</sub>,
            in nove celle: persistenza δ pari a 0,90, 0,95 o 0,98 e coefficiente di variazione della volatilità CV = Var(h)/E(h)² pari a 10, 1 o 0,1,
            con E(h) = 0,0009 come nell'articolo. Su ogni campione si calcolano la media a posteriori con il campionatore di Gibbs e la stima di
            quasi-massima verosimiglianza (QML). Per cella si riportano la media, l'errore quadratico medio (RMSE) e l'errore assoluto mediano delle
            stime, e la quota di campioni in cui l'intervallo di credibilità al 95% contiene il valore vero.
          </p>
          <p>
            Con CV = 0,1 la volatilità varia pochissimo e i dati dicono poco su δ: la posterior resta vicina alla prior e la sua media si allontana
            dal valore vero. Le verifiche di 3c_jpr_checks.R (posterior su griglia con la verosimiglianza del filtro particellare, catene lunghe,
            partenza dal valore vero) confermano che con questa prior la posterior è davvero così larga. In quelle celle le medie pubblicate da JPR
            sono più alte; la prior dell'esperimento del 1994 non è stata verificata sull'articolo originale.
          </p>
        </div>
        {gaps.length > 0 && (
          <div className="mt-3 grid max-w-3xl grid-cols-3 gap-2 max-sm:grid-cols-1">
            {gaps.map((g) => (
              <Kpi key={g.cv} label={<>CV <span className="num">{cv(g.cv)}</span></>} value={num(g.gap, 3)} sub="scarto massimo dalle medie di δ pubblicate"
                tone={g.gap >= 0.15 ? 'warn' : undefined} />
            ))}
          </div>
        )}
      </Panel>

      <Chips label="Parametro" items={PARS} active={par} onChange={setPar} />

      <div className="grid grid-cols-2 gap-4 max-xl:grid-cols-1">
        <Panel title="Media delle stime contro valore vero" icon={Target}
          note={<>Tacca chiara: valore vero della cella. Punti: media sui campioni della media a posteriori (Bayes), della stima QML{showPub ? ' e della media a posteriori pubblicata da JPR' : ''}.</>}>
          <DotPlot cells={cells} par={par} />
          <Legend items={[{ label: 'vero', color: C.text }, { label: 'Bayes', color: BAYES, square: true }, { label: 'QML', color: QML, square: true },
            ...(showPub ? [{ label: 'JPR (1994)', color: JPR, square: true }] : [])]} />
        </Panel>

        <Panel title="Errore quadratico medio (RMSE)" icon={BarChart3} note="Per cella: sopra il δ vero, sotto il CV. Più basso è meglio.">
          <Chart height={240}>
            <BarChart data={bars} barGap={1}>
              <XAxis dataKey="name" {...axis} interval={0} height={36} tick={<CellTick />} />
              <YAxis {...axis} width={40} tickFormatter={(v: number) => num(v, 2)} />
              <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 3)} cursor={{ fill: 'var(--surface-2)' }}
                labelFormatter={(n: string) => { const [c, d] = String(n).split('|'); return `CV ${c} · δ ${d}`; }} />
              <Bar dataKey="Bayes" fill={BAYES} isAnimationActive={false} />
              <Bar dataKey="QML" fill={QML} isAnimationActive={false} />
            </BarChart>
          </Chart>
          <Legend items={[{ label: 'Bayes', color: BAYES, square: true }, { label: 'QML', color: QML, square: true }]} />
        </Panel>
      </div>

      <Panel title={<>Tabella: {PARS.find((p) => p.id === par)?.label}</>} icon={Table2}
        note={<>Copertura: quota di campioni con il valore vero nell'intervallo di credibilità al 95% (attesa 0,95; in ambra sotto 0,85). In grassetto il
          RMSE più basso tra Bayes e QML. {jpr.source === 'results'
          ? "Tabella prodotta da 3a_jpr_simulation.R e conservata nel repository: l'esperimento richiede ore e il servizio giornaliero non lo ripete."
          : 'Tabella prodotta da 3a_jpr_simulation.R su questa macchina.'}{showPub && ' Medie JPR: Tabella 7 dell\'articolo, come riportata da Sandmann e Koopman (1997, LSE FMG Discussion Paper 248, Tabella 2).'}</>}>
        <TableBox>
          <table className={T.table}>
            <thead>
              <tr className="text-12 text-t2">
                <th colSpan={3} />
                <th colSpan={5} className={cx('py-1.5 pr-4 text-left font-medium', group)}><span className="inline-flex items-center gap-1.5"><Swatch square color={BAYES} /> Bayes</span></th>
                <th colSpan={3} className={cx('py-1.5 pr-4 text-left font-medium', group)}><span className="inline-flex items-center gap-1.5"><Swatch square color={QML} /> QML</span></th>
                {showPub && <th className={cx('py-1.5 pr-4 text-left font-medium', group)}><span className="inline-flex items-center gap-1.5"><Swatch square color={JPR} /> JPR</span></th>}
              </tr>
              <tr className={cx(T.head, 'text-right')}>
                <th className={cx(T.th, 'text-left')}>CV</th>
                <th className={T.th}>δ</th>
                <th className={T.th}>Vero</th>
                <th className={cx(T.th, group)}>Media</th>
                <th className={T.th}>RMSE</th>
                <th className={T.th}>Err. med.</th>
                <th className={T.th}>Copertura</th>
                <th className={T.th}>Ampiezza</th>
                <th className={cx(T.th, group)}>Media</th>
                <th className={T.th}>RMSE</th>
                <th className={T.th}>Err. med.</th>
                {showPub && <th className={cx(T.th, group)}>Media</th>}
              </tr>
            </thead>
            <tbody>
              {cells.map((c) => {
                const better = c.bayes && c.qml ? c.bayes.rmse < c.qml.rmse : null;
                const cov = c.bayes?.cover;
                const n = 'num whitespace-nowrap py-2 pr-4 text-right text-t2';
                return (
                  <tr key={c.key} className={T.row}>
                    <td className="num py-2 pr-4 text-left text-t2">{cv(c.CV)}</td>
                    <td className={n}>{num(c.delta, 2)}</td>
                    <td className={T.n}>{num(c.truth, 3)}</td>
                    <td className={cx(n, group)}>{num(c.bayes?.mean, 3)}</td>
                    <td className={cx(n, better === true && 'font-semibold text-t1')}>{num(c.bayes?.rmse, 3)}</td>
                    <td className={n}>{num(c.bayes?.mae, 3)}</td>
                    <td className={cx(n, typeof cov === 'number' && cov < 0.85 && 'text-warn')}>{num(cov, 3)}</td>
                    <td className={n}>{num(c.bayes?.width, 3)}</td>
                    <td className={cx(n, group)}>{num(c.qml?.mean, 3)}</td>
                    <td className={cx(n, better === false && 'font-semibold text-t1')}>{num(c.qml?.rmse, 3)}</td>
                    <td className={n}>{num(c.qml?.mae, 3)}</td>
                    {showPub && <td className={cx(n, group)}>{num(c.published, 3)}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableBox>
      </Panel>
    </div>
  );
};
