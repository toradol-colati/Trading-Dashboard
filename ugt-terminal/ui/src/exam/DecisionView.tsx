import { useMemo, useState } from 'react';
import { clsx } from 'clsx';
import { ComposedChart, Line, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import { day, dayShort, num, decisionRecord, type Summary, type AssetSummary } from './data';
import { Panel, Notice, Chips, Legend, chartTooltip, axis } from './ui';

// Parte 5: decisione settimanale sul PAC. P(settimana alta) dal posterior predictive della
// regressione della Parte 1; regola di Bayes con perdite l1 (mantenere in una settimana alta) e
// l2 (ridurre in una settimana normale): ridurre se P > l2/(l1 + l2). La soglia si sceglie qui.

const ratio = (k: number) => {
  if (Math.abs(k - 0.5) < 1e-9) return 'ridurre senza motivo costa quanto mantenere in una settimana alta';
  return k < 0.5
    ? `mantenere in una settimana alta costa ${num((1 - k) / k, 1)} volte ridurre senza motivo`
    : `ridurre senza motivo costa ${num(k / (1 - k), 1)} volte mantenere in una settimana alta`;
};

const ProbBar = ({ p, k }: { p: number; k: number }) => (
  <span className="relative block h-2 w-full min-w-[4rem] bg-white/5">
    <span className={clsx('absolute inset-y-0 left-0', p > k ? 'bg-[#ffb800]/70' : 'bg-cyberBlue/50')} style={{ width: `${p * 100}%` }} />
    <span className="absolute -inset-y-0.5 w-px bg-white/70" style={{ left: `${k * 100}%` }} title={`soglia ${num(k, 2)}`} />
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

  const tick = (d: string) => `${d.slice(5, 7)}/${d.slice(2, 4)}`;

  return (
    <div className="space-y-4">
      <Panel title="Regola di decisione">
        <div className="grid grid-cols-[1fr_22rem] max-lg:grid-cols-1 gap-6 items-start">
          <p className="text-[12px] leading-relaxed text-[#a8a8a8]">
            Ogni settimana, l'ultimo giorno di borsa prima del lunedì (domenica per le cripto, venerdì per gli altri), la regressione della
            Parte 1 simula la varianza realizzata dei giorni successivi dal suo posterior predictive. Ne viene la probabilità che la settimana sia
            <b className="text-white"> alta</b>, cioè con varianza realizzata sopra l'80° percentile delle settimane passate. Le azioni sono due:
            mantenere l'acquisto del PAC o ridurlo. La perdita è ℓ1 se si mantiene e la settimana è alta, ℓ2 se si riduce e la settimana è
            normale, zero altrimenti; la regola di Bayes riduce quando <b className="text-white">P(alta) &gt; ℓ2/(ℓ1 + ℓ2)</b>.
          </p>
          <div className="border border-white/10 bg-white/[0.02] p-3">
            <div className="flex items-baseline justify-between">
              <span className="text-[9px] font-bold uppercase tracking-[0.2em] text-[#606060]">Soglia ℓ2/(ℓ1 + ℓ2)</span>
              <span className="text-xl font-bold text-neoGreen tabular-nums">{num(k, 2)}</span>
            </div>
            <input type="range" min={0.05} max={0.95} step={0.05} value={k} onChange={(e) => setK(Number(e.target.value))}
              aria-label="Soglia della regola di decisione" className="w-full mt-2" style={{ accentColor: '#00ff41' }} />
            <div className="flex justify-between text-[9px] text-[#606060] uppercase tracking-wider">
              <span>riduce spesso</span><span>riduce di rado</span>
            </div>
            <p className="mt-2 text-[11px] leading-snug text-[#9a9a9a]">Con questa soglia {ratio(k)}.</p>
          </div>
        </div>
      </Panel>

      <Panel title="Questa settimana e storico della regola"
        note={<>P(alta): la barra è gialla quando supera la soglia (linea bianca). Storico: settimane già osservate dal 2021; quota di settimane alte;
          Brier, errore quadratico medio delle probabilità, contro quello di una probabilità fissa di 0.2; perdita media per settimana con
          ℓ1 + ℓ2 = 1 della regola di Bayes e delle due regole fisse (in verde la più bassa).</>}>
        {!hasHistory && <div className="mb-3"><Notice tone="info" text="Lo storico delle decisioni compare dopo la prossima esecuzione del servizio." /></div>}
        <div className="overflow-x-auto max-md:hidden">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[9px] text-[#606060] uppercase tracking-widest text-left border-b border-white/5">
                <th className="py-2 pr-3 font-bold">Asset</th>
                <th className="py-2 pr-3 font-bold">Settimana dal</th>
                <th className="py-2 pr-3 font-bold min-w-[10rem]">P(alta)</th>
                <th className="py-2 pr-3 font-bold">Azione</th>
                <th className="py-2 pr-3 font-bold text-right">Settimane</th>
                <th className="py-2 pr-3 font-bold text-right">Alte</th>
                <th className="py-2 pr-3 font-bold text-right">Brier</th>
                <th className="py-2 pr-3 font-bold text-right">Regola di Bayes</th>
                <th className="py-2 pr-3 font-bold text-right">Sempre mantenere</th>
                <th className="py-2 pr-1 font-bold text-right">Sempre ridurre</th>
              </tr>
            </thead>
            <tbody>
              {A.map((x) => {
                const r = recs.get(x.asset); const p = x.decision.p_high; const red = p > k;
                const minLoss = r ? Math.min(r.lossBayes, r.lossKeep, r.lossReduce) : NaN;
                const cls = (v: number) => clsx('py-2 pr-3 text-right tabular-nums', Math.abs(v - minLoss) < 1e-12 ? 'text-neoGreen font-bold' : 'text-[#9a9a9a]');
                return (
                  <tr key={x.asset} onClick={() => setAsset(x.asset)}
                    className={clsx('border-b border-white/[0.04] cursor-pointer hover:bg-white/[0.03]', x.asset === a.asset && 'bg-white/[0.03]')}>
                    <td className="py-2 pr-3 font-bold text-white">{x.asset}</td>
                    <td className="py-2 pr-3 text-[#8a8a8a]">{day(x.decision.week_from)}</td>
                    <td className="py-2 pr-3"><div className="flex items-center gap-2"><span className="w-9 text-right tabular-nums">{num(p * 100, 0)}%</span><ProbBar p={p} k={k} /></div></td>
                    <td className={clsx('py-2 pr-3 font-bold text-[10px]', red ? 'text-[#ffb800]' : 'text-neoGreen')}>{red ? 'RIDURRE' : 'MANTENERE'}</td>
                    <td className="py-2 pr-3 text-right tabular-nums text-[#9a9a9a]">{r ? r.weeks : '—'}</td>
                    <td className="py-2 pr-3 text-right tabular-nums text-[#9a9a9a]">{r ? `${num(r.highShare * 100, 0)}%` : '—'}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {r ? <><span className={r.brier < r.brierClim ? 'text-neoGreen' : 'text-[#ff6b6b]'}>{num(r.brier, 3)}</span> <span className="text-[#606060]">/ {num(r.brierClim, 3)}</span></> : '—'}
                    </td>
                    <td className={cls(r?.lossBayes ?? NaN)}>{r ? num(r.lossBayes, 3) : '—'}</td>
                    <td className={cls(r?.lossKeep ?? NaN)}>{r ? num(r.lossKeep, 3) : '—'}</td>
                    <td className={clsx(cls(r?.lossReduce ?? NaN), 'pr-1')}>{r ? num(r.lossReduce, 3) : '—'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="md:hidden grid gap-2">
          {A.map((x) => {
            const r = recs.get(x.asset); const p = x.decision.p_high; const red = p > k;
            return (
              <button key={x.asset} type="button" onClick={() => setAsset(x.asset)}
                className={clsx('text-left border p-3', x.asset === a.asset ? 'border-neoGreen/40 bg-white/[0.03]' : 'border-white/5 bg-white/[0.02]')}>
                <div className="flex items-baseline justify-between">
                  <span className="font-bold text-white">{x.asset}</span>
                  <span className={clsx('text-[10px] font-bold', red ? 'text-[#ffb800]' : 'text-neoGreen')}>{red ? 'RIDURRE' : 'MANTENERE'}</span>
                </div>
                <div className="mt-2 flex items-center gap-2 text-[11px]">
                  <span className="text-[#6f6f6f] shrink-0">P(alta) {num(p * 100, 0)}%</span><ProbBar p={p} k={k} />
                </div>
                {r && (
                  <div className="mt-2 text-[10px] text-[#8a8a8a] leading-relaxed">
                    {r.weeks} settimane · perdita media: Bayes {num(r.lossBayes, 3)}, sempre mantenere {num(r.lossKeep, 3)}, sempre ridurre {num(r.lossReduce, 3)}
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </Panel>

      {hasHistory && (
        <div className="grid gap-4 grid-cols-[2fr_1fr] max-xl:grid-cols-1">
          <Panel title={`Probabilità di settimana alta: ${a.asset}`}
            right={<span className="text-[9px] uppercase tracking-widest text-[#606060] max-sm:hidden">dal {day(rows[0]?.date)}</span>}
            note="Ogni punto è una decisione: rosso se la settimana poi è stata alta, grigio se normale. La linea tratteggiata è la soglia scelta sopra: i punti sopra la linea sono settimane in cui la regola riduce.">
            <div className="mb-2"><Chips items={A.map((x) => ({ id: x.asset, label: x.asset }))} active={a.asset} onChange={setAsset} /></div>
            <div className="h-[220px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={rows}>
                  <XAxis dataKey="date" {...axis} tickFormatter={tick} minTickGap={40} />
                  <YAxis {...axis} width={30} domain={[0, 1]} ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]} />
                  <Tooltip {...chartTooltip} labelFormatter={(d: string) => `decisione del ${dayShort(d)}/${d.slice(2, 4)}`} formatter={(v: number) => num(v, 2)} />
                  <ReferenceLine y={k} stroke="#ffb800" strokeDasharray="4 3" />
                  <Line dataKey="p" name="P(alta)" stroke="#00d4ff" strokeOpacity={0.5} dot={false} strokeWidth={1} isAnimationActive={false} />
                  <Scatter dataKey="normal" name="settimana normale" fill="#6a6a6a" isAnimationActive={false} />
                  <Scatter dataKey="high" name="settimana alta" fill="#ff3e3e" isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <Legend items={[{ label: 'P(alta)', color: '#00d4ff' }, { label: 'settimana alta', color: '#ff3e3e' },
              { label: 'settimana normale', color: '#8a8a8a' }, { label: 'soglia', color: '#ffb800', dashed: true }]} />
          </Panel>

          <Panel title="Calibrazione delle probabilità"
            note="Tutti gli asset insieme, settimane già osservate. Se le probabilità sono calibrate, in ogni classe la quota di settimane alte è vicina alla probabilità media prevista.">
            <table className="w-full text-[11px]">
              <thead>
                <tr className="text-[9px] text-[#606060] uppercase tracking-widest text-left border-b border-white/5">
                  <th className="py-2 pr-2 font-bold">P(alta)</th>
                  <th className="py-2 pr-2 font-bold text-right">Sett.</th>
                  <th className="py-2 pr-2 font-bold text-right">Prevista</th>
                  <th className="py-2 font-bold text-right">Osservata</th>
                </tr>
              </thead>
              <tbody>
                {calib.map((b) => {
                  const mp = b.n ? b.sp / b.n : NaN, f = b.n ? b.sh / b.n : NaN;
                  return (
                    <tr key={b.lo} className="border-b border-white/[0.04]">
                      <td className="py-1.5 pr-2 text-[#9a9a9a] whitespace-nowrap">{num(b.lo, 1)}–{num(b.hi, 1)}</td>
                      <td className="py-1.5 pr-2 text-right tabular-nums text-[#9a9a9a]">{b.n}</td>
                      <td className="py-1.5 pr-2 text-right tabular-nums text-cyberBlue">{b.n ? `${num(mp * 100, 0)}%` : '—'}</td>
                      <td className="py-1.5 text-right tabular-nums text-white">{b.n ? `${num(f * 100, 0)}%` : '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="mt-3 space-y-1">
              {calib.filter((b) => b.n > 0).map((b) => (
                <div key={b.lo} className="grid grid-cols-[3.2rem_1fr] gap-2 items-center text-[9px] text-[#6f6f6f]">
                  <span>{num(b.lo, 1)}–{num(b.hi, 1)}</span>
                  <span className="relative h-2.5 bg-white/5">
                    <span className="absolute inset-y-0 left-0 bg-white/40" style={{ width: `${(b.sh / b.n) * 100}%` }} />
                    <span className="absolute -inset-y-0.5 w-0.5 bg-cyberBlue" style={{ left: `${(b.sp / b.n) * 100}%` }} />
                  </span>
                </div>
              ))}
              <Legend items={[{ label: 'osservata', color: '#9a9a9a' }, { label: 'prevista', color: '#00d4ff' }]} />
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
};
