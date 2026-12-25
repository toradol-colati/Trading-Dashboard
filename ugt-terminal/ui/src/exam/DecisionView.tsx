import { useMemo, useState } from 'react';
import { Gauge, LineChart as LineIcon, Scale, Table2 } from 'lucide-react';
import { ComposedChart, Line, ReferenceLine, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import { cx } from '../components/ui';
import { day, num, decisionRecord, MINUS, MODEL_MUTED, type Summary, type AssetSummary } from './data';
import { Chart, MARGIN, timeAxis } from './charts';
import { PacAction } from './Overview';
import { C, Chips, Legend, Notice, Panel, T, axis, chartTooltip, TableBox } from './ui';

// Parte 5: decisione settimanale sul PAC. P(settimana alta) dal posterior predictive della
// regressione della Parte 1; regola di Bayes con perdite l1 (mantenere in una settimana alta) e
// l2 (ridurre in una settimana normale): ridurre se P > l2/(l1 + l2). La soglia si sceglie qui.

const ratio = (k: number) => {
  if (Math.abs(k - 0.5) < 1e-9) return 'ridurre senza motivo costa quanto mantenere in una settimana alta';
  return k < 0.5
    ? `mantenere in una settimana alta costa ${num((1 - k) / k, 1)} volte ridurre senza motivo`
    : `ridurre senza motivo costa ${num(k / (1 - k), 1)} volte mantenere in una settimana alta`;
};

// colori dei due grafici della scheda
const P_COLOR = 'var(--series-1)';
const HIGH_COLOR = 'var(--series-2)';

/** La probabilità come barra, con la tacca della soglia: ambra quando la supera, cioè quando la regola riduce. */
const ProbBar = ({ p, k }: { p: number; k: number }) => (
  <span className="relative block h-2 w-full min-w-[4rem] rounded-sm bg-s3">
    <span className="absolute inset-y-0 left-0 rounded-sm" style={{ width: `${p * 100}%`, background: p > k ? C.warn : P_COLOR }} />
    <span className="absolute -inset-y-0.5 w-0.5 bg-t1" style={{ left: `${k * 100}%` }} title={`soglia ${num(k, 2)}`} />
  </span>
);

const BINS = [0, 0.2, 0.4, 0.6, 0.8, 1.0001];

export const DecisionView = ({ summary }: { summary: Summary }) => {
  const A = summary.assets;
  const [k, setK] = useState(0.5);
  const [asset, setAsset] = useState(A[0]?.asset);
  const a: AssetSummary = A.find((x) => x.asset === asset) || A[0];
  const hasHistory = A.some((x) => x.decisions && x.decisions.date.length > 0);
  const recs = new Map(A.map((x) => [x.asset, decisionRecord(x.decisions, k)]));

  const rows = useMemo(() => {
    const d = a.decisions;
    if (!d) return [];
    return d.date.map((date, i) => ({
      date, p: d.p_high[i],
      high: d.high[i] === 1 ? d.p_high[i] : null,
      normal: d.high[i] === 0 ? d.p_high[i] : null,
    }));
  }, [a]);

  // calibrazione: tutte le settimane già osservate di tutti gli asset, per classi di probabilità
  const calib = useMemo(() => {
    const out = BINS.slice(0, -1).map((lo, j) => ({ lo, hi: Math.min(BINS[j + 1], 1), n: 0, sp: 0, sh: 0 }));
    A.forEach((x) => x.decisions?.date.forEach((_, i) => {
      const h = x.decisions!.high[i]; const p = x.decisions!.p_high[i];
      if (h === null || h === undefined) return;
      const b = out.find((o, j) => p >= BINS[j] && p < BINS[j + 1]);
      if (b) { b.n += 1; b.sp += p; b.sh += h; }
    }));
    return out;
  }, [A]);

  const bin = (b: { lo: number; hi: number }) => `${num(b.lo, 1)}–${num(b.hi, 1)}`;

  return (
    <div className="flex flex-col gap-4">
      <Panel title="Regola di decisione" icon={Scale}>
        <div className="grid grid-cols-[1fr_22rem] items-start gap-6 max-lg:grid-cols-1">
          <p className="max-w-[90ch] text-14 text-t2">
            Ogni settimana, l'ultimo giorno di borsa prima del lunedì (domenica per le cripto, venerdì per gli altri), la regressione della
            Parte 1 simula la varianza realizzata dei giorni successivi dal suo posterior predictive. Ne viene la probabilità che la settimana sia
            <b className="font-semibold text-t1"> alta</b>, cioè con varianza realizzata sopra l'80° percentile delle settimane passate. Le azioni sono due:
            mantenere l'acquisto del PAC o ridurlo. La perdita è ℓ1 se si mantiene e la settimana è alta, ℓ2 se si riduce e la settimana è
            normale, zero altrimenti; la regola di Bayes riduce quando <b className="font-semibold text-t1">P(alta) &gt; ℓ2/(ℓ1 + ℓ2)</b>.
          </p>
          <div className="rounded-sm bg-s2 p-3">
            <div className="flex items-baseline justify-between gap-3">
              <label htmlFor="soglia-pac" className="text-12 text-t2">Soglia ℓ2/(ℓ1 + ℓ2)</label>
              <span className="num text-20 font-semibold text-t1">{num(k, 2)}</span>
            </div>
            <input id="soglia-pac" type="range" min={0.05} max={0.95} step={0.05} value={k} onChange={(e) => setK(Number(e.target.value))}
              className="mt-2 h-6 w-full accent-accent" />
            <div className="flex justify-between text-12 text-t3">
              <span>riduce spesso</span><span>riduce di rado</span>
            </div>
            <p className="mt-2 text-12 text-t2">Con questa soglia {ratio(k)}.</p>
          </div>
        </div>
      </Panel>

      <Panel title="Questa settimana e storico della regola" icon={Table2}
        note={<>P(alta): la barra è ambra quando supera la soglia (la tacca chiara). Storico: settimane già osservate dal 2021; quota di settimane alte;
          Brier, errore quadratico medio delle probabilità, contro quello di una probabilità fissa di 0,2 (in grassetto se più basso); perdita media per
          settimana con ℓ1 + ℓ2 = 1 della regola di Bayes e delle due regole fisse (in grassetto la più bassa). Una riga sceglie l'asset del grafico sotto.</>}>
        {!hasHistory && <div className="mb-3"><Notice tone="info" text="Lo storico delle decisioni compare dopo la prossima esecuzione del servizio." /></div>}
        <TableBox className="max-md:hidden">
          <table className={T.table}>
            <thead>
              <tr className={T.head}>
                <th className={T.th}>Asset</th>
                <th className={T.th}>Settimana dal</th>
                <th className={cx(T.th, 'min-w-[10rem]')}>P(alta)</th>
                <th className={T.th}>Azione</th>
                <th className={cx(T.th, T.right)}>Settimane</th>
                <th className={cx(T.th, T.right)}>Alte</th>
                <th className={cx(T.th, T.right)}>Brier</th>
                <th className={cx(T.th, T.right)}>Regola di Bayes</th>
                <th className={cx(T.th, T.right)}>Sempre mantenere</th>
                <th className={cx(T.th, T.right)}>Sempre ridurre</th>
              </tr>
            </thead>
            <tbody>
              {A.map((x) => {
                const r = recs.get(x.asset); const p = x.decision.p_high;
                const minLoss = r ? Math.min(r.lossBayes, r.lossKeep, r.lossReduce) : NaN;
                const loss = (v: number | undefined) => (
                  <td className={cx(T.n, typeof v === 'number' && Math.abs(v - minLoss) < 1e-12 ? 'font-semibold' : 'text-t2')}>{typeof v === 'number' ? num(v, 3) : MINUS}</td>
                );
                const on = x.asset === a.asset;
                return (
                  <tr key={x.asset} onClick={() => setAsset(x.asset)} className={cx(T.row, 'cursor-pointer hover:bg-s2', on && 'bg-s2')}>
                    <td className={T.first}>
                      <button type="button" aria-pressed={on} onClick={() => setAsset(x.asset)} className="num rounded-sm hover:underline">{x.asset}</button>
                    </td>
                    <td className={cx(T.td, 'num whitespace-nowrap')}>{day(x.decision.week_from)}</td>
                    <td className="py-2 pr-4"><div className="flex items-center gap-2"><span className="num w-10 shrink-0 text-right text-t1">{num(p * 100, 0)}%</span><ProbBar p={p} k={k} /></div></td>
                    <td className="py-2 pr-4"><PacAction reduce={p > k} /></td>
                    <td className={cx(T.n, 'text-t2')}>{r ? r.weeks : MINUS}</td>
                    <td className={cx(T.n, 'text-t2')}>{r ? `${num(r.highShare * 100, 0)}%` : MINUS}</td>
                    <td className={T.n}>
                      {r ? <><span className={r.brier < r.brierClim ? 'font-semibold' : 'text-t2'}>{num(r.brier, 3)}</span> <span className="text-t3">/ {num(r.brierClim, 3)}</span></> : MINUS}
                    </td>
                    {loss(r?.lossBayes)}
                    {loss(r?.lossKeep)}
                    {loss(r?.lossReduce)}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableBox>
        <div className="grid gap-2 md:hidden">
          {A.map((x) => {
            const r = recs.get(x.asset); const p = x.decision.p_high; const on = x.asset === a.asset;
            return (
              <button key={x.asset} type="button" aria-pressed={on} onClick={() => setAsset(x.asset)}
                className={cx('rounded border p-3 text-left', on ? 'border-accent bg-s2' : 'border-line bg-s1')}>
                <div className="flex items-baseline justify-between gap-2">
                  <span className="num text-16 font-semibold text-t1">{x.asset}</span>
                  <PacAction reduce={p > k} />
                </div>
                <div className="mt-2 flex items-center gap-2 text-12">
                  <span className="shrink-0 text-t2">P(alta) <span className="num text-t1">{num(p * 100, 0)}%</span></span><ProbBar p={p} k={k} />
                </div>
                {r && (
                  <div className="mt-2 text-12 text-t2">
                    {r.weeks} settimane · perdita media: Bayes {num(r.lossBayes, 3)}, sempre mantenere {num(r.lossKeep, 3)}, sempre ridurre {num(r.lossReduce, 3)}
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </Panel>

      {hasHistory && (
        <div className="grid grid-cols-[2fr_1fr] gap-4 max-xl:grid-cols-1">
          <Panel title={<>Probabilità di settimana alta: <span className="num">{a.asset}</span></>} icon={LineIcon}
            meta={rows[0] ? <>dal <span className="num">{day(rows[0].date)}</span></> : undefined}
            note="Ogni punto è una decisione: arancio se la settimana poi è stata alta, grigio se normale. La linea tratteggiata è la soglia scelta sopra: i punti sopra la linea sono settimane in cui la regola riduce.">
            <div className="mb-3"><Chips label="Asset del grafico" items={A.map((x) => ({ id: x.asset, label: <span className="num">{x.asset}</span> }))} active={a.asset} onChange={setAsset} /></div>
            <Chart height={220}>
              <ComposedChart data={rows} margin={MARGIN}>
                <XAxis dataKey="date" {...axis} {...timeAxis(rows, true)} />
                <YAxis {...axis} width={34} domain={[0, 1]} ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]} tickFormatter={(v: number) => num(v, 1)} />
                <Tooltip {...chartTooltip} labelFormatter={(d: string) => `decisione del ${day(d)}`} formatter={(v: number) => num(v, 2)} />
                <ReferenceLine y={k} stroke={C.text2} strokeDasharray="4 3" />
                <Line dataKey="p" name="P(alta)" stroke={P_COLOR} strokeOpacity={0.6} dot={false} strokeWidth={1} isAnimationActive={false} />
                <Scatter dataKey="normal" name="settimana normale" fill={MODEL_MUTED} isAnimationActive={false} />
                <Scatter dataKey="high" name="settimana alta" fill={HIGH_COLOR} isAnimationActive={false} />
              </ComposedChart>
            </Chart>
            <Legend items={[{ label: 'P(alta)', color: P_COLOR }, { label: 'settimana alta', color: HIGH_COLOR, square: true },
              { label: 'settimana normale', color: MODEL_MUTED, square: true }, { label: 'soglia', color: C.text2, dash: '4 3' }]} />
          </Panel>

          <Panel title="Calibrazione delle probabilità" icon={Gauge}
            note="Tutti gli asset insieme, settimane già osservate. Se le probabilità sono calibrate, in ogni classe la quota di settimane alte è vicina alla probabilità media prevista.">
            <table className={T.table}>
              <thead>
                <tr className={T.head}>
                  <th className={T.th}>P(alta)</th>
                  <th className={cx(T.th, T.right)}>Sett.</th>
                  <th className={cx(T.th, T.right)}>Prevista</th>
                  <th className={cx(T.th, T.right, 'pr-0')}>Osservata</th>
                </tr>
              </thead>
              <tbody>
                {calib.map((b) => {
                  const mp = b.n ? b.sp / b.n : NaN, f = b.n ? b.sh / b.n : NaN;
                  return (
                    <tr key={b.lo} className={T.row}>
                      <td className={cx(T.td, 'num whitespace-nowrap')}>{bin(b)}</td>
                      <td className={cx(T.n, 'text-t2')}>{b.n}</td>
                      <td className={cx(T.n, 'text-t2')}>{b.n ? `${num(mp * 100, 0)}%` : MINUS}</td>
                      <td className={cx(T.n, 'pr-0')}>{b.n ? `${num(f * 100, 0)}%` : MINUS}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="mt-3 flex flex-col gap-1">
              {calib.filter((b) => b.n > 0).map((b) => (
                <div key={b.lo} className="grid grid-cols-[4rem_1fr] items-center gap-2 text-12 text-t2">
                  <span className="num">{bin(b)}</span>
                  <span className="relative h-2.5 rounded-sm bg-s3">
                    <span className="absolute inset-y-0 left-0 rounded-sm" style={{ width: `${(b.sh / b.n) * 100}%`, background: MODEL_MUTED }} />
                    <span className="absolute -inset-y-0.5 w-0.5" style={{ left: `${(b.sp / b.n) * 100}%`, background: P_COLOR }} />
                  </span>
                </div>
              ))}
              <Legend items={[{ label: 'osservata', color: MODEL_MUTED, square: true }, { label: 'prevista', color: P_COLOR }]} />
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
};
