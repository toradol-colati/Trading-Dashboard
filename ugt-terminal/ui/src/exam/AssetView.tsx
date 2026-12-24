import { useMemo, useState, type ReactNode } from 'react';
import { Activity, AreaChart as AreaIcon, LineChart as LineIcon, ShieldCheck, Sigma, Table2 } from 'lucide-react';
import { Area, AreaChart, Bar, ComposedChart, Line, LineChart, ReferenceLine, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import { cx } from '../components/ui';
import { useIsMobile } from '../hooks/useIsMobile';
import {
  useJson, day, pct, num, signed, signedPct, lbfLocal, lbfNonlocal, LOG10, DAY_IT, MODEL_INFO, MODEL_MUTED, STATUS_INFO, modelColor, modelDash,
  type Summary, type AssetSummary, type AssetSeries, type Interval,
} from './data';
import { Chart, MARGIN, ScoreChart, greyedWords, scoreLines, timeAxis, type Row } from './charts';
import { PacAction } from './Overview';
import { C, Chips, Kpi, Legend, Loading, Notice, Panel, StatusBadge, Swatch, T, axis, chartTooltip, TableBox } from './ui';

// Dettaglio di un asset: previsione del prossimo giorno, grafici sulla finestra di valutazione
// (dal 2021), modelli, posterior e decisioni settimanali.

const RANGES = [
  { id: '3M', label: '3 mesi', days: 92 },
  { id: '1A', label: '1 anno', days: 366 },
  { id: '3A', label: '3 anni', days: 1096 },
  { id: 'ALL', label: 'Dal 2021', days: 0 },
] as const;
type RangeId = (typeof RANGES)[number]['id'];

const minusDays = (iso: string, n: number) => {
  const t = new Date(`${iso}T00:00:00Z`); t.setUTCDate(t.getUTCDate() - n); return t.toISOString().slice(0, 10);
};
const val = (x: unknown) => (typeof x === 'number' && Number.isFinite(x) ? x : null);

const PostCard = ({ label, v, d = 3, hint }: { label: ReactNode; v?: Interval; d?: number; hint?: string }) => (
  <div className="flex flex-col gap-0.5 rounded-sm bg-s2 p-2.5" title={hint}>
    <span className="text-12 text-t2">{label}</span>
    <span className="num text-16 font-semibold text-t1">{num(v?.mean, d)}</span>
    <span className="num text-12 text-t3">95%: [{num(v?.lo, d)}; {num(v?.hi, d)}]</span>
  </div>
);

// Il nome di una delle due zone del test, scritto dalla sua parte della soglia: sopra +2,3 il VaR
// sbaglia, sotto −2,3 la copertura è confermata. Il contorno del colore del riquadro lo tiene
// leggibile anche quando una linea gli passa dietro.
const ZoneLabel = ({ text, above, viewBox }: { text: string; above?: boolean; viewBox?: { x: number; y: number } }) => (
  viewBox ? (
    <text x={viewBox.x + 6} y={viewBox.y + (above ? -6 : 15)} fontSize={11} fill={C.text2} className="font-sans"
      style={{ paintOrder: 'stroke', stroke: C.surface, strokeWidth: 4, strokeLinejoin: 'round' }}>{text}</text>
  ) : null
);

// Giorni con il rendimento sotto il VaR: un cerchio vuoto sotto il 5%, pieno sotto l'1%
const dot = (filled: boolean) => (p: { cx?: number; cy?: number }) => (
  Number.isFinite(p.cx) && Number.isFinite(p.cy)
    ? <circle cx={p.cx} cy={p.cy} r={3} fill={filled ? C.warn : C.surface} stroke={C.warn} strokeWidth={1.5} />
    : <g />
);

export const AssetView = ({ summary, asset, select }: { summary: Summary; asset?: string; select: (a: string) => void }) => {
  const A = summary.assets;
  const a: AssetSummary = A.find((x) => x.asset === asset) || A[0];
  const phone = useIsMobile();
  const [range, setRange] = useState<RangeId>('1A');
  const models = a.models.map((m) => m.model);
  const [chosen, setChosen] = useState('BMA');
  const sel = models.includes(chosen) ? chosen : models[models.length - 1];
  const load = useJson<AssetSeries>(`/api/exam/bayesian/asset/${a.asset}?v=${encodeURIComponent(summary.generated)}`, { cached: true });
  const series = load.state === 'ok' ? load.data.series : null;
  const hasHits = !!series && Array.isArray(series[`hit1_${sel}`]);

  const rows = useMemo<Row[]>(() => {
    if (!series) return [];
    const D = series.date as string[]; const n = D.length;
    const r = series.r, rv = series.realized_vol;
    const cut = RANGES.find((x) => x.id === range)!.days;
    const from = cut ? D.findIndex((d) => d > minusDays(D[n - 1], cut)) : 0;
    // test di copertura cumulato dall'inizio della finestra (Parte 2), per il modello scelto
    const h1 = series[`hit1_${sel}`], h5 = series[`hit5_${sel}`];
    let S1 = 0, S5 = 0;
    const lbf: [number, number, number, number][] = [];
    for (let i = 0; i < n; i++) {
      if (h1 && h5) { S1 += Number(h1[i]) || 0; S5 += Number(h5[i]) || 0; }
      lbf.push(h1 && h5 ? [lbfLocal(S1, i + 1, .01), lbfNonlocal(S1, i + 1, .01), lbfLocal(S5, i + 1, .05), lbfNonlocal(S5, i + 1, .05)] : [NaN, NaN, NaN, NaN]);
    }
    const base: Record<string, number> = {};
    models.forEach((m) => { base[m] = val(series[`cumls_${m}`]?.[Math.max(from - 1, 0)]) ?? 0; if (from === 0) base[m] = 0; });
    const out: Row[] = [];
    for (let i = Math.max(from, 0); i < n; i++) {
      const ri = val(r[i]), v5 = val(series[`var5_${sel}`]?.[i]), v1 = val(series[`var1_${sel}`]?.[i]);
      const row: Row = {
        date: D[i], r: ri, rv: val(rv[i]), sdHAR: val(series.sd_HAR?.[i]), sdSel: val(series[`sd_${sel}`]?.[i]), v5, v1,
        viol5: ri !== null && v5 !== null && ri < v5 && !(v1 !== null && ri < v1) ? ri : null,
        viol1: ri !== null && v1 !== null && ri < v1 ? ri : null,
        l1L: lbf[i][0], l1N: lbf[i][1], l5L: lbf[i][2], l5N: lbf[i][3],
      };
      models.forEach((m) => {
        const w = val(series[`w_${m}`]?.[i]); if (w !== null) row[`w_${m}`] = w;
        const c = val(series[`cumls_${m}`]?.[i]); if (c !== null) row[`c_${m}`] = c - base[m];
      });
      out.push(row);
    }
    return out;
  }, [series, range, sel, models.join()]);

  const long = range === '3A' || range === 'ALL';
  const time = timeAxis(rows, long);
  const har = a.models.find((m) => m.model === 'HAR'), bma = a.models.find((m) => m.model === 'BMA');
  const weightModels = models.filter((m) => series && Array.isArray(series[`w_${m}`]));
  const viols = rows.filter((x) => x.viol5 !== null || x.viol1 !== null).length;
  const effects = a.day_effects ? Object.entries(a.day_effects) : [];
  const lsVsHar = (m: (typeof a.models)[number]) => m.ls_vs_har ?? (m.logscore - (har?.logscore ?? NaN)) * m.days;
  const selColor = modelColor(sel, models.indexOf(sel));

  const { greyed } = scoreLines(rows, models, ['BMA', 'HAR', sel]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Chips label="Asset" items={A.map((x) => ({ id: x.asset, label: <span className="num">{x.asset}</span> }))} active={a.asset} onChange={select} />
        <Chips label="Periodo dei grafici" items={RANGES.map((x) => ({ id: x.id, label: x.label }))} active={range} onChange={setRange} />
      </div>

      <section className="flex flex-col gap-3 rounded border border-line bg-s1 p-4" aria-label={`Previsione per ${a.asset}`}>
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h2 className="num text-24 font-semibold text-t1">{a.asset}</h2>
          <span className="text-12 text-t3">dati al <span className="num">{day(a.data_through)}</span> · previsione per il <span className="num">{day(a.next_date)}</span></span>
        </div>
        <p className="max-w-[100ch] text-14 text-t2">
          Per il {day(a.next_date)} la deviazione standard prevista del rendimento è <b className="num font-semibold text-t1">{pct(har?.sd)}</b> (HAR).
          Con la media dei modelli il rendimento scende sotto <b className="num font-semibold text-t1">{pct(bma?.var5)}</b> in un giorno su 20 e
          sotto <b className="num font-semibold text-t1">{pct(bma?.var1)}</b> in uno su 100.
          {bma && <> Il test di copertura di questo VaR dice: 1% {STATUS_INFO[bma.status1]?.text || bma.status1},
            5% {STATUS_INFO[bma.status5]?.text || bma.status5} ({bma.days} giorni dal {day(a.window_from || (series?.date?.[0] as string))}).</>}
        </p>
        <div className="grid grid-cols-6 gap-2 max-xl:grid-cols-3 max-sm:grid-cols-2">
          <Kpi label="Vol prevista (HAR)" value={pct(har?.sd)} />
          <Kpi label="VaR 5% (BMA)" value={pct(bma?.var5)} />
          <Kpi label="VaR 1% (BMA)" value={pct(bma?.var1)} />
          <Kpi label="Ultimo rendimento" value={signedPct(a.last_return)} sub={day(a.data_through)} tone={a.last_return > 0 ? 'gain' : a.last_return < 0 ? 'loss' : undefined} />
          <Kpi label="Vol realizzata" value={pct(a.last_realized_vol)} sub="√RV dell'ultimo giorno" />
          <Kpi label="P(settimana alta)" value={`${num(a.decision.p_high * 100, 0)}%`}
            sub={<>PAC: <PacAction reduce={a.decision.action_equal_losses === 'reduce'} className="lowercase" /></>}
            tone={a.decision.action_equal_losses === 'reduce' ? 'warn' : undefined} />
        </div>
      </section>

      {load.state === 'loading' && <Loading text={`Serie di ${a.asset}`} />}
      {load.state === 'missing' && <Notice text={`Le serie di ${a.asset} non sono ancora state prodotte dal servizio.`} />}
      {load.state === 'error' && <Notice tone="error" text={load.message} />}

      {series && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-14 text-t2">
            Modello per VaR e test:
            <Chips label="Modello per VaR e test" items={models.map((m) => ({ id: m, label: m }))} active={sel} onChange={setChosen}
              mark={(m) => ({ color: modelColor(m, models.indexOf(m)), dash: modelDash(m) })} />
          </div>
          <div className="grid grid-cols-2 gap-4 max-lg:grid-cols-1">
            <Panel title="Volatilità prevista e realizzata (%)" icon={Activity}
              note="Deviazione standard del rendimento prevista il giorno prima, contro la volatilità realizzata √RV (somma dei rendimenti a 5 minuti al quadrato).">
              <Chart>
                <LineChart data={rows} margin={MARGIN}>
                  <XAxis dataKey="date" {...axis} {...time} />
                  <YAxis {...axis} width={40} tickFormatter={(v: number) => num(v, 1)} />
                  <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 2)} />
                  <Line dataKey="rv" name="realizzata √RV" stroke={C.muted} dot={false} strokeWidth={1} isAnimationActive={false} />
                  <Line dataKey="sdHAR" name="HAR" stroke={modelColor('HAR')} dot={false} strokeWidth={1.5} isAnimationActive={false} />
                  {sel !== 'HAR' && <Line dataKey="sdSel" name={sel} stroke={selColor} dot={false} strokeWidth={1.5} strokeDasharray="5 3" isAnimationActive={false} />}
                </LineChart>
              </Chart>
              <Legend items={[{ label: 'realizzata √RV', color: C.muted }, { label: 'HAR', color: modelColor('HAR') },
                ...(sel !== 'HAR' ? [{ label: sel, color: selColor, dash: '5 3' }] : [])]} />
            </Panel>

            <Panel title={`Rendimento e VaR di ${sel} (%)`} icon={Activity}
              note={<>Cerchi: giorni con il rendimento sotto il VaR del 5%, pieni se anche sotto l'1%. Nel periodo mostrato: {viols} su {rows.length} giorni.</>}>
              <Chart>
                <ComposedChart data={rows} margin={MARGIN}>
                  <XAxis dataKey="date" {...axis} {...time} />
                  <YAxis {...axis} width={40} tickFormatter={(v: number) => num(v, 1)} />
                  <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 2)} />
                  <ReferenceLine y={0} stroke={C.line} />
                  <Bar dataKey="r" name="rendimento" fill={MODEL_MUTED} isAnimationActive={false} />
                  <Line dataKey="v5" name="VaR 5%" stroke={selColor} dot={false} strokeWidth={1.5} isAnimationActive={false} />
                  <Line dataKey="v1" name="VaR 1%" stroke={selColor} dot={false} strokeWidth={1.5} strokeDasharray="5 3" isAnimationActive={false} />
                  <Scatter dataKey="viol5" name="sotto il VaR 5%" shape={dot(false)} isAnimationActive={false} />
                  <Scatter dataKey="viol1" name="sotto il VaR 1%" shape={dot(true)} isAnimationActive={false} />
                </ComposedChart>
              </Chart>
              <Legend items={[{ label: 'rendimento', color: MODEL_MUTED, square: true }, { label: 'VaR 5%', color: selColor }, { label: 'VaR 1%', color: selColor, dash: '5 3' }]} />
            </Panel>

            <Panel title={`Test di copertura del VaR di ${sel}: log Bayes factor`} icon={ShieldCheck}
              note={<>log BF di H1 (frequenza di violazione sbagliata) contro H0 (giusta), cumulato dall'inizio della finestra. Sopra +2,3: evidenza forte
                che il VaR sbaglia; sotto −2,3: copertura confermata. La prior non locale (linee piene) conferma una copertura corretta molto prima
                della prior locale (tratteggiate).</>}>
              {hasHits ? (
                <>
                  <Chart>
                    <LineChart data={rows} margin={MARGIN}>
                      <XAxis dataKey="date" {...axis} {...time} />
                      <YAxis {...axis} width={40} tickFormatter={(v: number) => num(v, 1)} />
                      <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 2)} />
                      <ReferenceLine y={LOG10} stroke={C.line2} strokeDasharray="2 3" label={<ZoneLabel text="sopra: il VaR sbaglia" above />} />
                      <ReferenceLine y={-LOG10} stroke={C.line2} strokeDasharray="2 3" label={<ZoneLabel text="sotto: copertura confermata" />} />
                      <ReferenceLine y={0} stroke={C.line} />
                      <Line dataKey="l5N" name="5% non locale" stroke="var(--series-1)" dot={false} strokeWidth={1.5} isAnimationActive={false} />
                      <Line dataKey="l5L" name="5% locale" stroke="var(--series-1)" dot={false} strokeWidth={1} strokeDasharray="5 3" isAnimationActive={false} />
                      <Line dataKey="l1N" name="1% non locale" stroke="var(--series-2)" dot={false} strokeWidth={1.5} isAnimationActive={false} />
                      <Line dataKey="l1L" name="1% locale" stroke="var(--series-2)" dot={false} strokeWidth={1} strokeDasharray="5 3" isAnimationActive={false} />
                    </LineChart>
                  </Chart>
                  <Legend items={[{ label: '5% non locale', color: 'var(--series-1)' }, { label: '5% locale', color: 'var(--series-1)', dash: '5 3' },
                    { label: '1% non locale', color: 'var(--series-2)' }, { label: '1% locale', color: 'var(--series-2)', dash: '5 3' }]} />
                </>
              ) : <Notice tone="info" text="Il percorso del test compare dopo la prossima esecuzione del servizio (i file attuali non hanno ancora le violazioni giorno per giorno)." />}
            </Panel>

            <Panel title="Pesi della media dei modelli (BMA)" icon={AreaIcon}
              note="Probabilità a posteriori di ogni modello dati i rendimenti già osservati: i pesi crescono con la verosimiglianza predittiva dei giorni passati.">
              <Chart>
                <AreaChart data={rows} stackOffset="none" margin={MARGIN}>
                  <XAxis dataKey="date" {...axis} {...time} />
                  <YAxis {...axis} width={40} domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v: number) => num(v, 2)} />
                  <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 3)} />
                  {weightModels.map((m) => (
                    <Area key={m} dataKey={`w_${m}`} name={m} stackId="w" stroke={C.surface} fill={modelColor(m, models.indexOf(m))} fillOpacity={0.9}
                      strokeWidth={0.5} isAnimationActive={false} />
                  ))}
                </AreaChart>
              </Chart>
              <Legend items={weightModels.map((m) => ({ label: m, color: modelColor(m, models.indexOf(m)), square: true }))} />
            </Panel>

            <Panel title="Log score cumulato rispetto a HAR" icon={LineIcon} className="col-span-2 max-lg:col-span-1"
              meta={greyed.length ? `${greyedWords(greyed.length)}: i più bassi tra quelli non scelti` : undefined}
              note="Somma dei log score giornalieri del modello meno quella di HAR, dall'inizio del periodo mostrato: è il log Bayes factor predittivo contro HAR. Una linea che sale indica un modello che prevede meglio di HAR.">
              <ScoreChart rows={rows} models={models} pinned={['BMA', 'HAR', sel]} long={long} phone={phone} />
            </Panel>

            <Panel title="Posterior all'ultimo giorno" icon={Sigma} className="col-span-2 max-lg:col-span-1"
              note={<>Persistenza: somma dei tre coefficienti HAR (giorno, settimana, mese). δ, σv, ν: modello SV-t, stimato sui dati fino al {day(a.posterior.sv_estimated_on)} e
                rivalutato ogni 250 giorni. Intervalli di credibilità al 95%.</>}>
              <div className="grid grid-cols-2 items-start gap-x-6 gap-y-4 max-lg:grid-cols-1">
                <div className="grid grid-cols-3 gap-2 max-sm:grid-cols-2">
                  <PostCard label="Persistenza log RV" v={a.posterior.persistence} />
                  <PostCard label="δ (SV-t)" v={a.posterior.sv_delta} />
                  <PostCard label="σv (SV-t)" v={a.posterior.sv_sigv} />
                  <PostCard label="ν (SV-t)" v={a.posterior.sv_nu} d={1} />
                  {a.posterior.hart_nu && <PostCard label="ν (HAR-t)" v={a.posterior.hart_nu} d={1} />}
                </div>
                <div className="flex flex-col gap-4">
                  {a.har && (
                    <div>
                      <p className="mb-1 text-12 text-t2">Da dove viene la persistenza</p>
                      <div className="flex h-3 w-full overflow-hidden rounded-sm bg-s3">
                        {([['lag1', 'giorno prima', 'var(--series-1)'], ['week', 'ultima settimana', 'var(--series-2)'], ['month', 'ultimo mese', 'var(--series-3)']] as const).map(([k, l, c]) => (
                          <span key={k} title={`${l}: ${num(a.har![k], 2)}`} style={{ width: `${Math.max(0, a.har![k]) * 100}%`, background: c }} className="h-full" />
                        ))}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-12 text-t2">
                        <span className="inline-flex items-center gap-1.5"><Swatch square color="var(--series-1)" /> giorno prima <span className="num text-t1">{num(a.har.lag1, 2)}</span></span>
                        <span className="inline-flex items-center gap-1.5"><Swatch square color="var(--series-2)" /> ultima settimana <span className="num text-t1">{num(a.har.week, 2)}</span></span>
                        <span className="inline-flex items-center gap-1.5"><Swatch square color="var(--series-3)" /> ultimo mese <span className="num text-t1">{num(a.har.month, 2)}</span></span>
                      </div>
                    </div>
                  )}
                  {effects.length > 0 && (
                    <div>
                      <p className="mb-1 text-12 text-t2">
                        Varianza realizzata rispetto al lunedì{a.dummies_lbf !== undefined && <span className="text-t3"> · log BF del giorno della settimana <span className="num">{num(a.dummies_lbf, 1)}</span></span>}
                      </p>
                      <div className="grid grid-cols-[3rem_1fr_4rem] items-center gap-x-2 gap-y-1 text-12">
                        {[['Mon', 0] as [string, number], ...effects].map(([d, c]) => {
                          const x = Math.exp(c);
                          return [
                            <span key={`${d}l`} className="text-t2">{DAY_IT[d] || d}</span>,
                            <span key={`${d}b`} className="relative h-2 rounded-sm bg-s3"><span className="absolute inset-y-0 left-0 rounded-sm" style={{ width: `${Math.min(1, x / 1.5) * 100}%`, background: 'var(--series-1)' }} /></span>,
                            <span key={`${d}v`} className="num text-right text-t1">×{num(x, 2)}</span>,
                          ];
                        })}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </Panel>
          </div>
        </>
      )}

      <Panel title={`Modelli per ${a.asset}`} icon={Table2}
        note={<>Peso: probabilità del modello nella media (BMA). Log score: rispetto a HAR, somma sui {a.models[0]?.days} giorni della finestra (log Bayes factor
          predittivo; oltre ±2,3 l'evidenza è forte, e il numero è in grassetto). Violazioni: quota di giorni sotto il VaR, con l'esito del test con prior non locale. Il nome di un modello ne mostra la descrizione.</>}>
        <TableBox>
          <table className={T.table}>
            <thead>
              <tr className={T.head}>
                <th className={T.th}>Modello</th>
                <th className={cx(T.th, T.right)}>Peso</th>
                <th className={cx(T.th, T.right)}>Vol prevista</th>
                <th className={cx(T.th, T.right)}>VaR 5%</th>
                <th className={cx(T.th, T.right)}>VaR 1%</th>
                <th className={cx(T.th, T.right)}>Log score vs HAR</th>
                <th className={cx(T.th, T.right)}>Viol. 5%</th>
                <th className={T.th}>Esito</th>
                <th className={cx(T.th, T.right)}>Viol. 1%</th>
                <th className={T.th}>Esito</th>
              </tr>
            </thead>
            <tbody>
              {a.models.map((m, i) => {
                const ls = lsVsHar(m);
                return (
                  <tr key={m.model} className={T.row} title={MODEL_INFO[m.model]?.text}>
                    <td className={cx(T.first, 'whitespace-nowrap')}>
                      <span className="inline-flex items-center gap-2"><Swatch color={modelColor(m.model, i)} dash={modelDash(m.model)} />{m.model}</span>
                    </td>
                    <td className={T.n}>{m.weight === null ? <span className="text-t3">n.d.</span> : num(m.weight, 3)}</td>
                    <td className={T.n}>{pct(m.sd)}</td>
                    <td className={T.n}>{pct(m.var5)}</td>
                    <td className={T.n}>{pct(m.var1)}</td>
                    <td className={cx(T.n, Math.abs(ls) > LOG10 ? 'font-semibold' : 'text-t2')}>{m.model === 'HAR' ? num(0, 1) : signed(ls, 1)}</td>
                    <td className={T.n}>{pct(m.hit5 * 100, 1)}</td>
                    <td className="py-2 pr-4"><StatusBadge status={m.status5} title={`log BF locale ${num(m.lbf5_local, 1)}, non locale ${num(m.lbf5_nonlocal, 1)}`} /></td>
                    <td className={T.n}>{pct(m.hit1 * 100, 1)}</td>
                    <td className="py-2 pr-4"><StatusBadge status={m.status1} title={`log BF locale ${num(m.lbf1_local, 1)}, non locale ${num(m.lbf1_nonlocal, 1)}`} /></td>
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
