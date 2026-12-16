import { useMemo, useState, type ReactElement, type ReactNode } from 'react';
import { clsx } from 'clsx';
import {
  Area, AreaChart, Bar, ComposedChart, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis,
} from 'recharts';
import {
  useJson, day, dayShort, pct, num, signed, lbfLocal, lbfNonlocal, LOG10, DAY_IT, MODEL_INFO, STATUS_INFO, modelColor,
  type Summary, type AssetSummary, type AssetSeries, type Interval,
} from './data';
import { Panel, Notice, Loading, Chips, Kpi, Legend, StatusBadge, G, chartTooltip, axis } from './ui';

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
type Row = Record<string, number | string | null>;
const val = (x: unknown) => (typeof x === 'number' && Number.isFinite(x) ? x : null);

const PostCard = ({ label, v, d = 3, hint }: { label: ReactNode; v?: Interval; d?: number; hint?: string }) => (
  <div className="bg-white/[0.02] border border-white/5 p-2.5" title={hint}>
    <div className="text-[9px] font-bold uppercase tracking-[0.15em] text-[#606060]">{label}</div>
    <div className="text-base font-bold text-white mt-0.5">{num(v?.mean, d)}</div>
    <div className="text-[10px] text-[#6f6f6f]">95%: [{num(v?.lo, d)}, {num(v?.hi, d)}]</div>
  </div>
);

const Chart = ({ height = 210, children }: { height?: number; children: ReactElement }) => (
  <div style={{ height }} className="w-full"><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>
);

export const AssetView = ({ summary, asset, select }: { summary: Summary; asset?: string; select: (a: string) => void }) => {
  const A = summary.assets;
  const a: AssetSummary = A.find((x) => x.asset === asset) || A[0];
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

  const tick = (d: string) => (range === '3M' || range === '1A' ? dayShort(d) : `${d.slice(5, 7)}/${d.slice(2, 4)}`);
  const har = a.models.find((m) => m.model === 'HAR'), bma = a.models.find((m) => m.model === 'BMA');
  const weightModels = models.filter((m) => series && Array.isArray(series[`w_${m}`]));
  const viols = rows.filter((x) => x.viol5 !== null || x.viol1 !== null).length;
  const effects = a.day_effects ? Object.entries(a.day_effects) : [];
  const lsVsHar = (m: (typeof a.models)[number]) => m.ls_vs_har ?? (m.logscore - (har?.logscore ?? NaN)) * m.days;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Chips items={A.map((x) => ({ id: x.asset, label: x.asset }))} active={a.asset} onChange={select} />
        <Chips items={RANGES.map((x) => ({ id: x.id, label: x.label }))} active={range} onChange={setRange} />
      </div>

      <div className="border border-[#1a1a1a] bg-[#0d0d0d] p-4">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h2 className="text-2xl font-bold text-white tracking-tight">{a.asset}</h2>
          <span className="text-[10px] uppercase tracking-[0.2em] text-[#606060]">dati al {day(a.data_through)} · previsione per il {day(a.next_date)}</span>
        </div>
        <p className="mt-2 text-[12px] leading-relaxed text-[#a8a8a8] max-w-4xl">
          Per il {day(a.next_date)} la deviazione standard prevista del rendimento è <b className="text-cyberBlue">{pct(har?.sd)}</b> (HAR).
          Con la media dei modelli il rendimento scende sotto <b className="text-[#ffb800]">{pct(bma?.var5)}</b> in un giorno su 20 e
          sotto <b className="text-[#ff3e3e]">{pct(bma?.var1)}</b> in uno su 100.
          {bma && <> Il test di copertura di questo VaR dice: 1% {STATUS_INFO[bma.status1]?.text || bma.status1},
            5% {STATUS_INFO[bma.status5]?.text || bma.status5} ({bma.days} giorni dal {day(a.window_from || (series?.date?.[0] as string))}).</>}
        </p>
        <div className="grid grid-cols-6 max-xl:grid-cols-3 max-sm:grid-cols-2 gap-2 mt-3">
          <Kpi label="Vol prevista (HAR)" value={pct(har?.sd)} tone="text-cyberBlue" />
          <Kpi label="VaR 5% (BMA)" value={pct(bma?.var5)} tone="text-[#ffb800]" />
          <Kpi label="VaR 1% (BMA)" value={pct(bma?.var1)} tone="text-[#ff3e3e]" />
          <Kpi label="Ultimo rendimento" value={pct(a.last_return)} sub={day(a.data_through)} tone={a.last_return >= 0 ? 'text-neoGreen' : 'text-[#ff3e3e]'} />
          <Kpi label="Vol realizzata" value={pct(a.last_realized_vol)} sub="√RV dell'ultimo giorno" />
          <Kpi label="P(settimana alta)" value={`${num(a.decision.p_high * 100, 0)}%`}
            sub={a.decision.action_equal_losses === 'reduce' ? 'PAC: ridurre' : 'PAC: mantenere'}
            tone={a.decision.action_equal_losses === 'reduce' ? 'text-[#ffb800]' : 'text-neoGreen'} />
        </div>
      </div>

      {load.state === 'loading' && <Loading text={`Serie di ${a.asset}`} />}
      {load.state === 'missing' && <Notice text={`Le serie di ${a.asset} non sono ancora state prodotte dal servizio.`} />}
      {load.state === 'error' && <Notice tone="error" text={load.message} />}

      {series && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-[10px] uppercase tracking-[0.2em] text-[#606060]">
            Modello per VaR e test:
            <Chips items={models.map((m) => ({ id: m, label: m }))} active={sel} onChange={setChosen} color={(m) => modelColor(m)} />
          </div>
          <div className="grid gap-4 grid-cols-2 max-lg:grid-cols-1">
            <Panel title="Volatilità prevista e realizzata (%)"
              note="Deviazione standard del rendimento prevista il giorno prima, contro la volatilità realizzata √RV (somma dei rendimenti a 5 minuti al quadrato).">
              <Chart>
                <LineChart data={rows}>
                  <XAxis dataKey="date" {...axis} tickFormatter={tick} minTickGap={36} />
                  <YAxis {...axis} width={34} />
                  <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 2)} />
                  <Line dataKey="rv" name="realizzata √RV" stroke="#4d4d4d" dot={false} strokeWidth={1} isAnimationActive={false} />
                  <Line dataKey="sdHAR" name="HAR" stroke={modelColor('HAR')} dot={false} strokeWidth={1.4} isAnimationActive={false} />
                  {sel !== 'HAR' && <Line dataKey="sdSel" name={sel} stroke={modelColor(sel)} dot={false} strokeWidth={1.2} strokeDasharray="4 3" isAnimationActive={false} />}
                </LineChart>
              </Chart>
              <Legend items={[{ label: 'realizzata √RV', color: '#6a6a6a' }, { label: 'HAR', color: modelColor('HAR') },
                ...(sel !== 'HAR' ? [{ label: sel, color: modelColor(sel), dashed: true }] : [])]} />
            </Panel>

            <Panel title={`Rendimento e VaR di ${sel} (%)`}
              note={<>Punti rossi: giorni con il rendimento sotto il VaR del 5% (più scuri sotto l'1%). Nel periodo mostrato: {viols} su {rows.length} giorni.</>}>
              <Chart>
                <ComposedChart data={rows}>
                  <XAxis dataKey="date" {...axis} tickFormatter={tick} minTickGap={36} />
                  <YAxis {...axis} width={34} />
                  <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 2)} />
                  <ReferenceLine y={0} stroke="#222" />
                  <Bar dataKey="r" name="rendimento" fill="#5a5a5a" isAnimationActive={false} />
                  <Line dataKey="v5" name="VaR 5%" stroke="#ffb800" dot={false} strokeWidth={1.2} isAnimationActive={false} />
                  <Line dataKey="v1" name="VaR 1%" stroke="#ff3e3e" dot={false} strokeWidth={1.2} isAnimationActive={false} />
                  <Scatter dataKey="viol5" name="sotto il VaR 5%" fill="#ff6b6b" isAnimationActive={false} />
                  <Scatter dataKey="viol1" name="sotto il VaR 1%" fill="#b30000" isAnimationActive={false} />
                </ComposedChart>
              </Chart>
              <Legend items={[{ label: 'rendimento', color: '#7a7a7a' }, { label: 'VaR 5%', color: '#ffb800' }, { label: 'VaR 1%', color: '#ff3e3e' }]} />
            </Panel>

            <Panel title={`Test di copertura del VaR di ${sel}: log Bayes factor`}
              note={<>log BF di H1 (frequenza di violazione sbagliata) contro H0 (giusta), cumulato dall'inizio della finestra. Sopra +2.3: evidenza forte
                che il VaR sbaglia; sotto −2.3: copertura confermata. La prior non locale (linee piene) conferma una copertura corretta molto prima
                della prior locale (tratteggiate).</>}>
              {hasHits ? (
                <>
                  <Chart>
                    <LineChart data={rows}>
                      <XAxis dataKey="date" {...axis} tickFormatter={tick} minTickGap={36} />
                      <YAxis {...axis} width={34} />
                      <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 2)} />
                      <ReferenceLine y={LOG10} stroke="#ff3e3e" strokeDasharray="2 3" />
                      <ReferenceLine y={-LOG10} stroke="#00ff41" strokeDasharray="2 3" />
                      <ReferenceLine y={0} stroke="#222" />
                      <Line dataKey="l5N" name="5% non locale" stroke="#ffb800" dot={false} strokeWidth={1.4} isAnimationActive={false} />
                      <Line dataKey="l5L" name="5% locale" stroke="#ffb800" dot={false} strokeWidth={1} strokeDasharray="4 3" isAnimationActive={false} />
                      <Line dataKey="l1N" name="1% non locale" stroke="#ff3e3e" dot={false} strokeWidth={1.4} isAnimationActive={false} />
                      <Line dataKey="l1L" name="1% locale" stroke="#ff3e3e" dot={false} strokeWidth={1} strokeDasharray="4 3" isAnimationActive={false} />
                    </LineChart>
                  </Chart>
                  <Legend items={[{ label: '5% non locale', color: '#ffb800' }, { label: '5% locale', color: '#ffb800', dashed: true },
                    { label: '1% non locale', color: '#ff3e3e' }, { label: '1% locale', color: '#ff3e3e', dashed: true }]} />
                </>
              ) : <Notice tone="info" text="Il percorso del test compare dopo la prossima esecuzione del servizio (i file attuali non hanno ancora le violazioni giorno per giorno)." />}
            </Panel>

            <Panel title="Pesi della media dei modelli (BMA)"
              note="Probabilità a posteriori di ogni modello dati i rendimenti già osservati: i pesi crescono con la verosimiglianza predittiva dei giorni passati.">
              <Chart>
                <AreaChart data={rows} stackOffset="none">
                  <XAxis dataKey="date" {...axis} tickFormatter={tick} minTickGap={36} />
                  <YAxis {...axis} width={34} domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} />
                  <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 3)} />
                  {weightModels.map((m, i) => (
                    <Area key={m} dataKey={`w_${m}`} name={m} stackId="w" stroke={modelColor(m, i)} fill={modelColor(m, i)} fillOpacity={0.35}
                      strokeWidth={0.8} isAnimationActive={false} />
                  ))}
                </AreaChart>
              </Chart>
              <Legend items={weightModels.map((m, i) => ({ label: m, color: modelColor(m, i) }))} />
            </Panel>

            <Panel title="Log score cumulato rispetto a HAR" className="col-span-2 max-lg:col-span-1"
              note="Somma dei log score giornalieri del modello meno quella di HAR, dall'inizio del periodo mostrato: è il log Bayes factor predittivo contro HAR. Una linea che sale indica un modello che prevede meglio di HAR.">
              <Chart height={250}>
                <LineChart data={rows}>
                  <XAxis dataKey="date" {...axis} tickFormatter={tick} minTickGap={36} />
                  <YAxis {...axis} width={34} />
                  <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 1)} />
                  <ReferenceLine y={0} stroke="#333" />
                  {models.map((m, i) => (
                    <Line key={m} dataKey={`c_${m}`} name={m} stroke={modelColor(m, i)} dot={false} strokeWidth={m === 'BMA' ? 1.8 : 1.1} isAnimationActive={false} />
                  ))}
                </LineChart>
              </Chart>
              <Legend items={models.map((m, i) => ({ label: m, color: modelColor(m, i) }))} />
            </Panel>

            <Panel title="Posterior all'ultimo giorno" className="col-span-2 max-lg:col-span-1"
              note={<>Persistenza: somma dei tre coefficienti HAR (giorno, settimana, mese). δ, σv, ν: modello SV-t, stimato sui dati fino al {day(a.posterior.sv_estimated_on)} e
                rivalutato ogni 250 giorni. Intervalli di credibilità al 95%.</>}>
              <div className="grid grid-cols-2 max-lg:grid-cols-1 gap-x-6 gap-y-4 items-start">
              <div className="grid grid-cols-3 max-sm:grid-cols-2 gap-2">
                <PostCard label="Persistenza log RV" v={a.posterior.persistence} />
                <PostCard label={<><G>δ</G> (SV-t)</>} v={a.posterior.sv_delta} />
                <PostCard label={<><G>σv</G> (SV-t)</>} v={a.posterior.sv_sigv} />
                <PostCard label={<><G>ν</G> (SV-t)</>} v={a.posterior.sv_nu} d={1} />
                {a.posterior.hart_nu && <PostCard label={<><G>ν</G> (HAR-t)</>} v={a.posterior.hart_nu} d={1} />}
              </div>
              <div>
              {a.har && (
                <div>
                  <div className="text-[9px] font-bold uppercase tracking-[0.15em] text-[#606060] mb-1">Da dove viene la persistenza</div>
                  <div className="flex h-3 w-full bg-white/5">
                    {([['lag1', 'giorno prima', '#00d4ff'], ['week', 'ultima settimana', '#5b7cff'], ['month', 'ultimo mese', '#9b6bff']] as const).map(([k, l, c]) => (
                      <span key={k} title={`${l}: ${num(a.har![k], 2)}`} style={{ width: `${Math.max(0, a.har![k]) * 100}%`, background: c }} className="h-full" />
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-x-3 mt-1 text-[10px] text-[#8a8a8a]">
                    <span><span className="text-cyberBlue">■</span> giorno prima {num(a.har.lag1, 2)}</span>
                    <span><span className="text-[#5b7cff]">■</span> ultima settimana {num(a.har.week, 2)}</span>
                    <span><span className="text-[#9b6bff]">■</span> ultimo mese {num(a.har.month, 2)}</span>
                  </div>
                </div>
              )}
              {effects.length > 0 && (
                <div className="mt-3">
                  <div className="text-[9px] font-bold uppercase tracking-[0.15em] text-[#606060] mb-1">
                    Varianza realizzata rispetto al lunedì {a.dummies_lbf !== undefined && <span className="normal-case tracking-normal text-[#8a8a8a]">· log BF del giorno della settimana {num(a.dummies_lbf, 1)}</span>}
                  </div>
                  <div className="grid grid-cols-[3rem_1fr_3.5rem] gap-x-2 gap-y-1 items-center text-[10px]">
                    {[['Mon', 0] as [string, number], ...effects].map(([d, c]) => {
                      const x = Math.exp(c);
                      return [
                        <span key={`${d}l`} className="text-[#8a8a8a]">{DAY_IT[d] || d}</span>,
                        <span key={`${d}b`} className="h-2 bg-white/5 relative"><span className="absolute inset-y-0 left-0 bg-cyberBlue/50" style={{ width: `${Math.min(1, x / 1.5) * 100}%` }} /></span>,
                        <span key={`${d}v`} className="text-right text-[#c9c9c9]">×{num(x, 2)}</span>,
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

      <Panel title={`Modelli per ${a.asset}`}
        note={<>Peso: probabilità del modello nella media (BMA). Log score: rispetto a HAR, somma sui {a.models[0]?.days} giorni della finestra (log Bayes factor
          predittivo; oltre ±2.3 l'evidenza è forte). Violazioni: quota di giorni sotto il VaR, con l'esito del test con prior non locale. Il nome di un modello ne mostra la descrizione.</>}>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[9px] text-[#606060] uppercase tracking-widest text-left border-b border-white/5 whitespace-nowrap">
                <th className="py-2 pr-3 font-bold">Modello</th>
                <th className="py-2 pr-3 font-bold text-right">Peso</th>
                <th className="py-2 pr-3 font-bold text-right">Vol prevista</th>
                <th className="py-2 pr-3 font-bold text-right">VaR 5%</th>
                <th className="py-2 pr-3 font-bold text-right">VaR 1%</th>
                <th className="py-2 pr-3 font-bold text-right">Log score vs HAR</th>
                <th className="py-2 pr-3 font-bold text-right">Viol. 5%</th>
                <th className="py-2 pr-3 font-bold">Esito</th>
                <th className="py-2 pr-3 font-bold text-right">Viol. 1%</th>
                <th className="py-2 pr-3 font-bold">Esito</th>
              </tr>
            </thead>
            <tbody>
              {a.models.map((m, i) => {
                const ls = lsVsHar(m);
                return (
                  <tr key={m.model} className="border-b border-white/[0.04]" title={MODEL_INFO[m.model]?.text}>
                    <td className="py-1.5 pr-3 font-bold whitespace-nowrap" style={{ color: modelColor(m.model, i) }}>{m.model}</td>
                    <td className="py-1.5 pr-3 text-right">{m.weight === null ? '—' : num(m.weight, 3)}</td>
                    <td className="py-1.5 pr-3 text-right text-cyberBlue">{pct(m.sd)}</td>
                    <td className="py-1.5 pr-3 text-right text-[#ffb800]">{pct(m.var5)}</td>
                    <td className="py-1.5 pr-3 text-right text-[#ff3e3e]">{pct(m.var1)}</td>
                    <td className={clsx('py-1.5 pr-3 text-right', ls > LOG10 ? 'text-neoGreen' : ls < -LOG10 ? 'text-[#ff6b6b]' : 'text-[#9a9a9a]')}>{m.model === 'HAR' ? '0' : signed(ls, 1)}</td>
                    <td className="py-1.5 pr-3 text-right">{pct(m.hit5 * 100, 1)}</td>
                    <td className="py-1.5 pr-3"><StatusBadge status={m.status5} title={`log BF locale ${num(m.lbf5_local, 1)}, non locale ${num(m.lbf5_nonlocal, 1)}`} /></td>
                    <td className="py-1.5 pr-3 text-right">{pct(m.hit1 * 100, 1)}</td>
                    <td className="py-1.5 pr-3"><StatusBadge status={m.status1} title={`log BF locale ${num(m.lbf1_local, 1)}, non locale ${num(m.lbf1_nonlocal, 1)}`} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
};
