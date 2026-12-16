import { useEffect, useMemo, useState } from 'react';
import { clsx } from 'clsx';
import { AlertTriangle, GraduationCap } from 'lucide-react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import { TerminalCard } from '../components/Shared';

// Progetti d'esame (Bayesian Econometrics, PBF): pagina di sola lettura. I dati sono
// prodotti ogni giorno dal servizio exam-projects e letti dall'API /api/exam/*.
// Nessun dato di ripiego: se i file non ci sono, la pagina lo dice.

type ModelRow = {
  model: string; weight: number | null; sd: number; var1: number; var5: number;
  logscore: number; crps: number; days: number;
  hit1: number; lbf1_local: number; lbf1_nonlocal: number; status1: string;
  hit5: number; lbf5_local: number; lbf5_nonlocal: number; status5: string;
};
type Interval = { mean: number; lo: number; hi: number };
type AssetSummary = {
  asset: string; data_through: string; next_date: string; last_return: number; last_realized_vol: number;
  models: ModelRow[]; best_model: string;
  posterior: { persistence: Interval; sv_delta: Interval; sv_sigv: Interval; sv_nu: Interval; hart_nu?: Interval; sv_estimated_on: string };
  decision: {
    date: string; week_from: string; p_high: number; threshold_weekly_rv: number;
    forecast_median_weekly_rv: number; action_equal_losses: 'keep' | 'reduce'; realized_high: number | null;
  };
};
type Summary = { project: string; generated: string; assets: AssetSummary[] };
// esito dell'ultima esecuzione giornaliera del servizio (scritto da run_daily.sh)
type PipelineStatus = { last_start: string; last_end: string; ok: boolean; log: string };
type Series = {
  asset: string;
  series: Record<string, (number | string | null)[]>;
  decisions: { date: string[]; p_high: number[]; threshold: number[]; realized: (number | null)[]; high: (number | null)[] };
};

const PROJECTS = [
  { id: 'bayesian', label: 'BAYESIAN', course: 'Bayesian Econometrics' },
  { id: 'pbf', label: 'PBF', course: 'Predictive Business and Finance' },
];
const MODEL_COLORS: Record<string, string> = {
  BMA: '#00ff41', HAR: '#00d4ff', 'HAR-nodum': '#5b7cff', 'HAR-roll250': '#9b6bff', 'HAR-roll60': '#c77dff', 'HAR-t': '#ff7ad9',
  SV: '#ffb800', 'SV-t': '#ff3e3e',
};
const STATUS: Record<string, { label: string; cls: string }> = {
  coverage_ok: { label: 'OK', cls: 'text-neoGreen border-neoGreen/40' },
  inconclusive: { label: 'IN CORSO', cls: 'text-[#888] border-white/10' },
  too_many_breaches: { label: 'TROPPE VIOLAZIONI', cls: 'text-[#ff3e3e] border-[#ff3e3e]/50' },
  too_few_breaches: { label: 'TROPPO PRUDENTE', cls: 'text-[#ffb800] border-[#ffb800]/50' },
};

const pct = (x: number | null | undefined, d = 2) => (x === null || x === undefined || !isFinite(x) ? '—' : `${x.toFixed(d)}%`);
const num = (x: number | null | undefined, d = 2) => (x === null || x === undefined || !isFinite(x) ? '—' : x.toFixed(d));

function useJson<T>(url: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!url) return;
    let alive = true;
    setData(null); setError(null);
    fetch(url)
      .then(async (res) => {
        const body = await res.json().catch(() => null);
        if (!res.ok) throw new Error(body?.message || `HTTP ${res.status}`);
        return body as T;
      })
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(String(e.message || e)));
    return () => { alive = false; };
  }, [url]);
  return { data, error };
}

const Notice = ({ text }: { text: string }) => (
  <div className="p-6 text-center border border-dashed border-white/10 bg-white/[0.02]">
    <AlertTriangle size={14} className="inline text-[#ffb800] mr-2" />
    <span className="text-[10px] text-[#888] font-bold uppercase tracking-widest">{text}</span>
  </div>
);

const StatusBadge = ({ status }: { status: string }) => {
  const s = STATUS[status] || { label: status, cls: 'text-[#888] border-white/10' };
  return <span className={clsx('text-[9px] font-bold px-1.5 py-0.5 border leading-none whitespace-nowrap', s.cls)}>{s.label}</span>;
};

const AssetTable = ({ assets, selected, onSelect, compact }: {
  assets: AssetSummary[]; selected: string | null; onSelect: (a: string) => void; compact: boolean;
}) => (
  <div className="overflow-x-auto">
    <table className="w-full text-[10px] font-bold">
      <thead>
        <tr className="text-[#606060] uppercase tracking-widest text-left border-b border-white/5">
          <th className="py-2 pr-3">Asset</th>
          <th className="py-2 pr-3 text-right">Vol 1g (HAR)</th>
          <th className="py-2 pr-3 text-right">VaR 5%</th>
          {!compact && <th className="py-2 pr-3 text-right">VaR 1%</th>}
          {!compact && <th className="py-2 pr-3">Modello top</th>}
          <th className="py-2 pr-3">Test VaR 1% · 5%</th>
          <th className="py-2 pr-3 text-right">P(sett. alta)</th>
          <th className="py-2">PAC</th>
        </tr>
      </thead>
      <tbody>
        {assets.map((a) => {
          const bma = a.models.find((m) => m.model === 'BMA');
          const har = a.models.find((m) => m.model === 'HAR');
          return (
            <tr key={a.asset} onClick={() => onSelect(a.asset)}
              className={clsx('border-b border-white/[0.03] cursor-pointer hover:bg-white/[0.03]', selected === a.asset && 'bg-neoGreen/5')}>
              <td className="py-2 pr-3 text-white">{a.asset}</td>
              <td className="py-2 pr-3 text-right text-neoGreen">{pct(har?.sd)}</td>
              <td className="py-2 pr-3 text-right text-[#ff3e3e]">{pct(bma?.var5)}</td>
              {!compact && <td className="py-2 pr-3 text-right text-[#ff3e3e]">{pct(bma?.var1)}</td>}
              {!compact && <td className="py-2 pr-3 text-cyberBlue">{a.best_model}</td>}
              <td className="py-2 pr-3">
                {bma && <span className="inline-flex gap-1"><StatusBadge status={bma.status1} /><StatusBadge status={bma.status5} /></span>}
              </td>
              <td className="py-2 pr-3 text-right">{num(a.decision.p_high * 100, 0)}%</td>
              <td className={clsx('py-2', a.decision.action_equal_losses === 'reduce' ? 'text-[#ffb800]' : 'text-neoGreen')}>
                {a.decision.action_equal_losses === 'reduce' ? 'RIDURRE' : 'MANTENERE'}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  </div>
);

const chartTooltip = {
  contentStyle: { backgroundColor: '#0a0a0a', border: '1px solid #1a1a1a', borderRadius: 0, padding: 8 },
  itemStyle: { fontSize: 10 }, labelStyle: { color: '#888', fontSize: 10 },
};

const SeriesChart = ({ data, keys, height = 180, unit }: {
  data: Record<string, number | string | null>[]; keys: { key: string; label: string; color: string }[]; height?: number; unit?: string;
}) => (
  <div style={{ height }}>
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data}>
        <XAxis dataKey="date" tick={{ fill: '#444', fontSize: 9 }} minTickGap={40} />
        <YAxis tick={{ fill: '#444', fontSize: 9 }} width={36} unit={unit} />
        <Tooltip {...chartTooltip} />
        {keys.map((k) => (
          <Line key={k.key} dataKey={k.key} name={k.label} stroke={k.color} dot={false} strokeWidth={1.2} isAnimationActive={false} connectNulls />
        ))}
      </LineChart>
    </ResponsiveContainer>
    <div className="flex flex-wrap gap-3 mt-1">
      {keys.map((k) => (
        <span key={k.key} className="text-[9px] font-bold uppercase" style={{ color: k.color }}>■ {k.label}</span>
      ))}
    </div>
  </div>
);

const AssetDetail = ({ project, asset }: { project: string; asset: AssetSummary }) => {
  const { data, error } = useJson<Series>(`/api/exam/${project}/asset/${asset.asset}`);
  const rows = useMemo(() => {
    if (!data) return [];
    const s = data.series; const n = (s.date || []).length; const from = Math.max(0, n - 250);
    const out: Record<string, number | string | null>[] = [];
    for (let i = from; i < n; i++) {
      const r: Record<string, number | string | null> = {};
      for (const k of Object.keys(s)) r[k] = s[k][i];
      out.push(r);
    }
    return out;
  }, [data]);
  const weightKeys = data ? Object.keys(data.series).filter((k) => k.startsWith('w_')) : [];
  const p = asset.posterior;
  return (
    <div className="grid gap-4 grid-cols-1 lg:grid-cols-2 mt-4">
      <TerminalCard title={`${asset.asset} · VOLATILITA_PREVISTA_HAR_VS_REALIZZATA (ULTIMI 250 GIORNI, %)`}>
        {error && <Notice text={error} />}
        {data && (
          <SeriesChart data={rows} unit="" keys={[
            { key: 'realized_vol', label: 'realizzata √RV', color: '#555' },
            { key: 'sd_HAR', label: 'HAR, deviazione standard prevista', color: MODEL_COLORS.HAR },
          ]} />
        )}
      </TerminalCard>
      <TerminalCard title={`${asset.asset} · RENDIMENTO E VaR 5% (BMA)`}>
        {data && (
          <SeriesChart data={rows} keys={[
            { key: 'r', label: 'rendimento', color: '#888' },
            { key: 'var5_BMA', label: 'VaR 5%', color: '#ff3e3e' },
            { key: 'var1_BMA', label: 'VaR 1%', color: '#ffb800' },
          ]} />
        )}
      </TerminalCard>
      <TerminalCard title="MONITOR_VaR · BAYES FACTOR SULLA FREQUENZA DI VIOLAZIONE">
        <div className="overflow-x-auto">
          <table className="w-full text-[10px] font-bold">
            <thead>
              <tr className="text-[#606060] uppercase text-left border-b border-white/5">
                <th className="py-1 pr-2">Modello</th><th className="py-1 pr-2 text-right">Peso</th>
                <th className="py-1 pr-2 text-right">Viol. 5%</th><th className="py-1 pr-2 text-right">log BF</th><th className="py-1 pr-2">Esito 5%</th>
                <th className="py-1 pr-2 text-right">Viol. 1%</th><th className="py-1 pr-2">Esito 1%</th>
              </tr>
            </thead>
            <tbody>
              {asset.models.map((m) => (
                <tr key={m.model} className="border-b border-white/[0.03]">
                  <td className="py-1 pr-2" style={{ color: MODEL_COLORS[m.model] || '#ccc' }}>{m.model}</td>
                  <td className="py-1 pr-2 text-right">{m.weight === null ? '—' : num(m.weight, 2)}</td>
                  <td className="py-1 pr-2 text-right">{pct(m.hit5 * 100, 1)}</td>
                  <td className="py-1 pr-2 text-right">{num(m.lbf5_local, 1)} / {num(m.lbf5_nonlocal, 1)}</td>
                  <td className="py-1 pr-2"><StatusBadge status={m.status5} /></td>
                  <td className="py-1 pr-2 text-right">{pct(m.hit1 * 100, 1)}</td>
                  <td className="py-1 pr-2"><StatusBadge status={m.status1} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[9px] text-[#555] leading-snug">
          H0: frequenza di violazione uguale al livello nominale. log BF di H1 contro H0 con prior locale / non locale
          (Parte 2). Oltre +2.3: evidenza forte di copertura sbagliata; sotto −2.3: copertura confermata. L'esito usa la
          prior non locale, che conferma una copertura corretta molto prima di quella locale.
          Dal {String(data?.series.date?.[0] ?? '')} su {asset.models[0]?.days} giorni.
        </p>
      </TerminalCard>
      <TerminalCard title="PESI_DEL_MODEL_AVERAGING (BMA)">
        {data && (
          <SeriesChart data={rows} keys={weightKeys.map((k) => ({ key: k, label: k.slice(2), color: MODEL_COLORS[k.slice(2)] || '#ccc' }))} />
        )}
      </TerminalCard>
      <TerminalCard title="POSTERIOR">
        <div className="grid grid-cols-2 gap-3 text-[10px] font-bold">
          {[
            { l: 'Persistenza log RV (HAR)', v: p.persistence },
            { l: 'δ (SV-t)', v: p.sv_delta },
            { l: 'σv (SV-t)', v: p.sv_sigv },
            { l: 'ν (SV-t)', v: p.sv_nu },
            ...(p.hart_nu ? [{ l: 'ν (HAR-t, rendimento)', v: p.hart_nu }] : []),
          ].map((x) => (
            <div key={x.l} className="bg-white/[0.03] border border-white/5 p-2">
              <div className="text-[#606060] text-[9px]">{x.l}</div>
              <div className="text-white text-sm">{num(x.v.mean, 3)}</div>
              <div className="text-[#555]">95%: [{num(x.v.lo, 3)}, {num(x.v.hi, 3)}]</div>
            </div>
          ))}
        </div>
        <p className="mt-2 text-[9px] text-[#555]">SV-t stimato sui dati fino al {p.sv_estimated_on}; rivalutato ogni 250 giorni.</p>
      </TerminalCard>
      <TerminalCard title="PAC · DECISIONE SETTIMANALE (REGOLA DI BAYES, ℓ1 = ℓ2)">
        <div className="text-[10px] font-bold space-y-2">
          <div className="flex justify-between"><span className="text-[#606060]">Settimana dal</span><span>{asset.decision.week_from}</span></div>
          <div className="flex justify-between"><span className="text-[#606060]">P(settimana ad alta volatilità)</span><span>{num(asset.decision.p_high * 100, 0)}%</span></div>
          <div className="flex justify-between"><span className="text-[#606060]">Suggerimento</span>
            <span className={asset.decision.action_equal_losses === 'reduce' ? 'text-[#ffb800]' : 'text-neoGreen'}>
              {asset.decision.action_equal_losses === 'reduce' ? 'RIDURRE L\'ACQUISTO' : 'MANTENERE L\'ACQUISTO'}
            </span></div>
          {data && (
            <div className="border-t border-white/5 pt-2">
              {data.decisions.date.slice(-8).reverse().map((d, i) => {
                const k = data.decisions.date.length - 1 - i;
                const high = data.decisions.high[k];
                return (
                  <div key={d} className="flex justify-between text-[9px] text-[#888]">
                    <span>{d}</span><span>P = {num(data.decisions.p_high[k] * 100, 0)}%</span>
                    <span>{high === null ? 'in corso' : high === 1 ? 'alta' : 'normale'}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </TerminalCard>
    </div>
  );
};

export const ExamPage = ({ isWidget }: { isWidget?: boolean }) => {
  const [project, setProject] = useState('bayesian');
  const [selected, setSelected] = useState<string | null>(null);
  const { data, error } = useJson<Summary>(`/api/exam/${project}/summary`);
  const { data: run } = useJson<PipelineStatus>('/api/exam/status');
  const utc = (t: string) => `${t.slice(0, 16).replace('T', ' ')} UTC`;
  const current = data?.assets.find((a) => a.asset === selected) || null;
  const info = PROJECTS.find((p) => p.id === project)!;

  return (
    <div className={clsx('h-full overflow-y-auto custom-scrollbar bg-black/20 font-mono', isWidget ? 'p-2' : 'p-6 max-md:p-3')}>
      {!isWidget && (
        <header className="flex items-center gap-6 max-md:gap-4 border-b border-white/5 pb-6 mb-6">
          <div className="p-4 bg-neoGreen/10 border border-neoGreen/30 rounded-sm">
            <GraduationCap className="text-neoGreen" size={28} />
          </div>
          <div>
            <h1 className="text-2xl max-md:text-base font-bold tracking-tighter text-white uppercase">PROGETTI_D_ESAME</h1>
            <span className="text-[10px] text-[#606060] tracking-[0.3em] max-md:tracking-[0.12em] font-bold uppercase">
              Solo visualizzazione · nessun ordine
            </span>
          </div>
        </header>
      )}
      <div className="flex gap-2 mb-3">
        {PROJECTS.map((p) => (
          <button key={p.id} type="button" onMouseDown={(e) => e.stopPropagation()}
            onClick={() => { setProject(p.id); setSelected(null); }}
            className={clsx('px-3 py-1 text-[10px] font-bold uppercase tracking-widest border',
              project === p.id ? 'bg-neoGreen text-black border-neoGreen' : 'text-[#606060] border-white/10 hover:text-white')}>
            {p.label}
          </button>
        ))}
        {data && <span className="ml-auto text-[9px] text-[#444] font-bold self-center uppercase">agg. {utc(data.generated)}</span>}
        {run && (
          <span className={clsx('text-[9px] font-bold self-center uppercase', run.ok ? 'text-[#444]' : 'text-[#ff3e3e]')}>
            · esecuzione {utc(run.last_end)} {run.ok ? 'ok' : 'fallita'}
          </span>
        )}
      </div>
      {run && !run.ok && (
        <Notice text={`Ultima esecuzione del servizio fallita (${utc(run.last_end)}): i dati mostrati sono dell'ultima riuscita. Log: ${run.log}`} />
      )}
      {error && <Notice text={`${info.course}: ${error}`} />}
      {!error && !data && <Notice text="Caricamento..." />}
      {data && (
        <>
          <AssetTable assets={data.assets} selected={selected} onSelect={setSelected} compact={!!isWidget} />
          {!isWidget && !current && (
            <p className="mt-3 text-[9px] text-[#555]">
              Previsioni per il prossimo giorno di borsa. Vol: deviazione standard del rendimento giornaliero prevista dalla
              regressione HAR (sulle crypto i modelli a code spesse hanno quantili corretti ma una deviazione standard gonfiata
              dalle code; sull'oro HAR la sottostima di circa il 10%). VaR: quantili dalla media bayesiana dei modelli (BMA). Test VaR: Bayes factor
              sulla frequenza di violazione all'1% e al 5%. PAC: probabilità che la prossima settimana sia ad alta volatilità e
              azione di Bayes con perdite uguali. Seleziona un asset per il dettaglio.
            </p>
          )}
          {!isWidget && current && <AssetDetail project={project} asset={current} />}
        </>
      )}
    </div>
  );
};
