import { useState, type ReactNode } from 'react';
import { clsx } from 'clsx';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { num, type Jpr } from './data';
import { Panel, Notice, Chips, Legend, G, chartTooltip, axis } from './ui';

// Parte 3: replica dell'esperimento di campionamento di Jacquier, Polson e Rossi (1994).
// Modello SV: log h_t = alpha + delta log h_{t-1} + sigv v_t. Per ogni combinazione di
// persistenza delta e coefficiente di variazione CV = Var(h)/E(h)^2, campioni simulati di 500
// giorni; media a posteriori (Gibbs) contro quasi-massima verosimiglianza (QML).

type Par = 'delta' | 'sigv' | 'alpha';
const PARS: { id: Par; label: ReactNode }[] = [
  { id: 'delta', label: <><G>δ</G> persistenza</> },
  { id: 'sigv', label: <><G>σv</G> vol della volatilità</> },
  { id: 'alpha', label: <><G>α</G> costante</> },
];

type Cell = {
  key: string; CV: number; delta: number; truth: number;
  bayes?: { mean: number; rmse: number; mae: number; cover: number | null; width: number | null };
  qml?: { mean: number; rmse: number; mae: number };
  published?: number;
};

const BAYES = '#00ff41', QML = '#ffb800', JPR = '#00d4ff';

const cellsOf = (jpr: Jpr, par: Par): Cell[] => {
  const R = jpr.rows; const out = new Map<string, Cell>();
  R.CV.forEach((cv, i) => {
    if (R.par[i] !== par) return;
    const key = `${cv}|${R.delta[i]}`;
    const c = out.get(key) || { key, CV: cv, delta: R.delta[i], truth: R.true[i] };
    if (R.method[i] === 'Bayes') c.bayes = { mean: R.mean[i], rmse: R.rmse[i], mae: R.mae[i], cover: R.cover[i], width: R.width[i] };
    else c.qml = { mean: R.mean[i], rmse: R.rmse[i], mae: R.mae[i] };
    out.set(key, c);
  });
  const P = jpr.published;
  if (P && par === 'delta') out.forEach((c) => {
    const j = P.CV.findIndex((cv, i) => cv === c.CV && Math.abs(P.delta[i] - c.delta) < 1e-9);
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
    <span title={`${title}: ${num(x, 3)}`} className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-black"
      style={{ left: pos(x), background: color }} />
  ) : null);
  return (
    <div className="space-y-1.5">
      {cells.map((c) => (
        <div key={c.key} className="grid grid-cols-[6.5rem_1fr] gap-2 items-center text-[10px]">
          <span className="text-[#8a8a8a] whitespace-nowrap">CV {c.CV} · δ {num(c.delta, 2)}</span>
          <span className="relative h-4 bg-white/[0.03] border-y border-white/[0.04]">
            <span className="absolute inset-y-0 w-0.5 bg-white" style={{ left: pos(c.truth) }} title={`vero: ${num(c.truth, 3)}`} />
            <Dot x={c.qml?.mean} color={QML} title="QML" />
            <Dot x={c.published} color={JPR} title="JPR (1994)" />
            <Dot x={c.bayes?.mean} color={BAYES} title="Bayes" />
          </span>
        </div>
      ))}
      <div className="grid grid-cols-[6.5rem_1fr] gap-2 text-[9px] text-[#555]">
        <span />
        <span className="flex justify-between"><span>{num(lo, 2)}</span><span>{num(hi, 2)}</span></span>
      </div>
    </div>
  );
};

export const JprView = ({ jpr }: { jpr?: Jpr | null }) => {
  const [par, setPar] = useState<Par>('delta');
  if (!jpr) {
    return <Notice text="La tabella dell'esperimento non è nei file del servizio (manca bayesian/results/jpr_sim_table.csv nell'immagine exam-projects)." />;
  }
  const cells = cellsOf(jpr, par);
  const bars = cells.map((c) => ({ name: `${c.CV}·${num(c.delta, 2)}`, Bayes: c.bayes?.rmse, QML: c.qml?.rmse }));
  const showPub = par === 'delta' && cells.some((c) => typeof c.published === 'number');
  // per ogni CV, scarto massimo tra la media a posteriori di delta e la media pubblicata da JPR
  const gaps = [10, 1, 0.1].map((cv) => {
    const d = cellsOf(jpr, 'delta').filter((c) => c.CV === cv && typeof c.published === 'number' && c.bayes);
    return { cv, gap: d.length ? Math.max(...d.map((c) => Math.abs(c.bayes!.mean - c.published!))) : NaN };
  }).filter((g) => Number.isFinite(g.gap));

  return (
    <div className="space-y-4">
      <Panel title="L'esperimento">
        <div className="space-y-2 text-[12px] leading-relaxed text-[#a8a8a8] max-w-5xl">
          <p>
            Si simulano serie di 500 rendimenti dal modello a volatilità stocastica con parametri noti, log h<sub>t</sub> = α + δ log h<sub>t−1</sub> + σv v<sub>t</sub>,
            in nove celle: persistenza δ pari a 0.90, 0.95 o 0.98 e coefficiente di variazione della volatilità CV = Var(h)/E(h)² pari a 10, 1 o 0.1,
            con E(h) = 0.0009 come nell'articolo. Su ogni campione si calcolano la media a posteriori con il campionatore di Gibbs e la stima di
            quasi-massima verosimiglianza (QML). Per cella si riportano la media, l'errore quadratico medio (RMSE) e l'errore assoluto mediano delle
            stime, e la quota di campioni in cui l'intervallo di credibilità al 95% contiene il valore vero.
          </p>
          <p>
            Con CV = 0.1 la volatilità varia pochissimo e i dati dicono poco su δ: la posterior resta vicina alla prior e la sua media si allontana
            dal valore vero. Le verifiche di 3c_jpr_checks.R (posterior su griglia con la verosimiglianza del filtro particellare, catene lunghe,
            partenza dal valore vero) confermano che con questa prior la posterior è davvero così larga. In quelle celle le medie pubblicate da JPR
            sono più alte; la prior dell'esperimento del 1994 non è stata verificata sull'articolo originale.
          </p>
        </div>
        {gaps.length > 0 && (
          <div className="grid grid-cols-3 max-sm:grid-cols-1 gap-2 mt-3 max-w-3xl">
            {gaps.map((g) => (
              <div key={g.cv} className="bg-white/[0.02] border border-white/5 px-3 py-2">
                <div className="text-[9px] font-bold uppercase tracking-[0.2em] text-[#606060]">CV {g.cv}</div>
                <div className={clsx('text-lg font-bold mt-0.5', g.gap < 0.05 ? 'text-neoGreen' : g.gap < 0.15 ? 'text-[#ffb800]' : 'text-[#ff3e3e]')}>{num(g.gap, 3)}</div>
                <div className="text-[10px] text-[#6f6f6f]">scarto massimo dalle medie di δ pubblicate</div>
              </div>
            ))}
          </div>
        )}
      </Panel>

      <Chips items={PARS} active={par} onChange={setPar} />

      <div className="grid gap-4 grid-cols-2 max-xl:grid-cols-1">
        <Panel title="Media delle stime contro valore vero"
          note={<>Linea bianca: valore vero della cella. Punti: media sui campioni della media a posteriori (Bayes), della stima QML{showPub ? ' e della media a posteriori pubblicata da JPR' : ''}.</>}>
          <DotPlot cells={cells} par={par} />
          <Legend items={[{ label: 'vero', color: '#ffffff' }, { label: 'Bayes', color: BAYES }, { label: 'QML', color: QML },
            ...(showPub ? [{ label: 'JPR (1994)', color: JPR }] : [])]} />
        </Panel>

        <Panel title="Errore quadratico medio (RMSE)" note="Per cella (CV · δ vero). Più basso è meglio.">
          <div className="h-[230px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bars} barGap={1}>
                <XAxis dataKey="name" {...axis} interval={0} tick={{ ...axis.tick, fontSize: 8 }} />
                <YAxis {...axis} width={34} />
                <Tooltip {...chartTooltip} formatter={(v: number) => num(v, 3)} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
                <Bar dataKey="Bayes" fill={BAYES} fillOpacity={0.75} isAnimationActive={false} />
                <Bar dataKey="QML" fill={QML} fillOpacity={0.75} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <Legend items={[{ label: 'Bayes', color: BAYES }, { label: 'QML', color: QML }]} />
        </Panel>
      </div>

      <Panel title={<>Tabella: {PARS.find((p) => p.id === par)?.label}</>}
        note={<>Copertura: quota di campioni con il valore vero nell'intervallo di credibilità al 95% (attesa 0.95). {jpr.source === 'results'
          ? "Tabella prodotta da 3a_jpr_simulation.R e conservata nel repository: l'esperimento richiede ore e il servizio giornaliero non lo ripete."
          : 'Tabella prodotta da 3a_jpr_simulation.R su questa macchina.'}{showPub && ' Medie JPR: Tabella 7 dell\'articolo, come riportata da Sandmann e Koopman (1997, LSE FMG Discussion Paper 248, Tabella 2).'}</>}>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[9px] text-[#606060] uppercase tracking-widest border-b border-white/5">
                <th colSpan={3} />
                <th colSpan={5} className="py-1 px-2 text-center font-bold border-l border-white/5" style={{ color: BAYES }}>Bayes</th>
                <th colSpan={3} className="py-1 px-2 text-center font-bold border-l border-white/5" style={{ color: QML }}>QML</th>
                {showPub && <th className="py-1 px-2 text-center font-bold border-l border-white/5" style={{ color: JPR }}>JPR</th>}
              </tr>
              <tr className="text-[9px] text-[#606060] uppercase tracking-widest border-b border-white/5 text-right">
                <th className="py-2 pr-2 font-bold text-left">CV</th>
                <th className="py-2 px-2 font-bold"><G>δ</G></th>
                <th className="py-2 px-2 font-bold">Vero</th>
                <th className="py-2 px-2 font-bold border-l border-white/5">Media</th>
                <th className="py-2 px-2 font-bold">RMSE</th>
                <th className="py-2 px-2 font-bold">Err. med.</th>
                <th className="py-2 px-2 font-bold">Copertura</th>
                <th className="py-2 px-2 font-bold">Ampiezza</th>
                <th className="py-2 px-2 font-bold border-l border-white/5">Media</th>
                <th className="py-2 px-2 font-bold">RMSE</th>
                <th className="py-2 px-2 font-bold">Err. med.</th>
                {showPub && <th className="py-2 px-2 font-bold border-l border-white/5">Media</th>}
              </tr>
            </thead>
            <tbody>
              {cells.map((c) => {
                const better = c.bayes && c.qml ? c.bayes.rmse < c.qml.rmse : null;
                const cov = c.bayes?.cover;
                return (
                  <tr key={c.key} className={clsx('border-b border-white/[0.04] text-right tabular-nums', c.CV === 0.1 && 'text-[#9a9a9a]')}>
                    <td className="py-1.5 pr-2 text-left text-[#8a8a8a]">{c.CV}</td>
                    <td className="py-1.5 px-2 text-[#8a8a8a]">{num(c.delta, 2)}</td>
                    <td className="py-1.5 px-2 text-white">{num(c.truth, 3)}</td>
                    <td className="py-1.5 px-2 border-l border-white/5">{num(c.bayes?.mean, 3)}</td>
                    <td className={clsx('py-1.5 px-2', better === true && 'text-neoGreen')}>{num(c.bayes?.rmse, 3)}</td>
                    <td className="py-1.5 px-2">{num(c.bayes?.mae, 3)}</td>
                    <td className={clsx('py-1.5 px-2', typeof cov === 'number' && (cov < 0.85 ? 'text-[#ff6b6b]' : 'text-[#c9c9c9]'))}>{num(cov, 3)}</td>
                    <td className="py-1.5 px-2">{num(c.bayes?.width, 3)}</td>
                    <td className="py-1.5 px-2 border-l border-white/5">{num(c.qml?.mean, 3)}</td>
                    <td className={clsx('py-1.5 px-2', better === false && 'text-neoGreen')}>{num(c.qml?.rmse, 3)}</td>
                    <td className="py-1.5 px-2">{num(c.qml?.mae, 3)}</td>
                    {showPub && <td className="py-1.5 px-2 border-l border-white/5" style={{ color: JPR }}>{num(c.published, 3)}</td>}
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
