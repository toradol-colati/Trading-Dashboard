import { useState } from 'react';
import { clsx } from 'clsx';
import { num, pct, signed, LOG10, DAY_IT, MODEL_INFO, modelColor, type Summary, type AssetSummary, type ModelRow } from './data';
import { Panel, Chips, Legend, G, heat } from './ui';

// Confronto dei modelli sui nove asset (Parti 2 e 4): log score fuori campione rispetto a HAR,
// violazioni del VaR con l'esito del test, pesi finali della media dei modelli, parametri stimati.

const lsVsHar = (a: AssetSummary, m: ModelRow) => {
  if (typeof m.ls_vs_har === 'number') return m.ls_vs_har;
  const h = a.models.find((x) => x.model === 'HAR');
  return h ? (m.logscore - h.logscore) * m.days : NaN;
};

const STATUS_BG: Record<string, string> = {
  coverage_ok: 'rgba(0,255,65,0.14)', too_many_breaches: 'rgba(255,62,62,0.22)', too_few_breaches: 'rgba(255,184,0,0.18)',
};

const LEVELS = [{ id: '1', label: 'VaR 1%' }, { id: '5', label: 'VaR 5%' }] as const;

const th = 'py-2 px-2 font-bold text-right whitespace-nowrap';
const td = 'py-1.5 px-2 text-right whitespace-nowrap tabular-nums';
// prima colonna (nome del modello) fissa durante lo scorrimento orizzontale
const thFirst = 'py-2 pl-0 pr-3 font-bold text-left whitespace-nowrap sticky left-0 z-10 bg-[#0d0d0d]';
const tdFirst = 'py-1.5 pl-0 pr-3 text-left whitespace-nowrap font-bold sticky left-0 z-10 bg-[#0d0d0d]';

export const ModelsView = ({ summary, open }: { summary: Summary; open: (asset: string) => void }) => {
  const A = summary.assets;
  const models = [...new Set(A.flatMap((a) => a.models.map((m) => m.model)))];
  const [level, setLevel] = useState<'1' | '5'>('1');
  const get = (a: AssetSummary, m: string) => a.models.find((x) => x.model === m);

  // modello con il log score più alto su ogni asset
  const best = new Map(A.map((a) => {
    const s = a.models.map((m) => [m.model, lsVsHar(a, m)] as const).filter(([, v]) => Number.isFinite(v));
    return [a.asset, s.length ? s.reduce((x, y) => (y[1] > x[1] ? y : x))[0] : ''];
  }));
  const wins = (m: string) => A.filter((a) => best.get(a.asset) === m).length;
  const head = (
    <tr className="text-[9px] text-[#606060] uppercase tracking-widest border-b border-white/5">
      <th className={thFirst}>Modello</th>
      {A.map((a) => (
        <th key={a.asset} className={th}>
          <button type="button" onClick={() => open(a.asset)} className="uppercase tracking-widest hover:text-neoGreen">{a.asset}</button>
        </th>
      ))}
    </tr>
  );

  return (
    <div className="space-y-4">
      <Panel title="Previsione fuori campione: log score rispetto a HAR"
        note={<>Somma, sui giorni della finestra di valutazione, del log score del modello meno quello di HAR: è il log Bayes factor predittivo del
          modello contro HAR. Positivo (verde) prevede meglio di HAR, negativo (rosso) peggio; oltre ±2.3 l'evidenza è forte. Il valore più alto di
          ogni asset è bordato. Il nome di un asset apre il suo dettaglio.</>}>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>{head}</thead>
            <tbody>
              {models.map((m, i) => (
                <tr key={m} className="border-b border-white/[0.04]" title={MODEL_INFO[m]?.text}>
                  <td className={tdFirst} style={{ color: modelColor(m, i) }}>
                    {m} {wins(m) > 0 && <span className="text-[9px] text-[#8a8a8a] font-normal">· migliore su {wins(m)}</span>}
                  </td>
                  {A.map((a) => {
                    const r = get(a, m); const v = r ? lsVsHar(a, r) : NaN; const top = best.get(a.asset) === m;
                    return (
                      <td key={a.asset} className={clsx(td, top ? 'text-white font-bold outline outline-1 -outline-offset-1 outline-neoGreen/70' : 'text-[#c9c9c9]')}
                        style={{ background: m === 'HAR' ? 'transparent' : heat(v) }}>
                        {!r ? '—' : m === 'HAR' ? '0' : signed(v, 1)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <Panel title="Violazioni del VaR" right={<Chips items={LEVELS} active={level} onChange={setLevel} />}
        note={<>Quota dei giorni con il rendimento sotto il VaR previsto il giorno prima; un VaR corretto è violato nell'{level}% dei giorni. Colore: esito del
          Bayes factor con prior non locale (verde copertura confermata, rosso troppe violazioni, ambra troppo poche, nessun colore evidenza
          insufficiente). Il valore di log BF è nel suggerimento della cella.</>}>
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>{head}</thead>
            <tbody>
              {models.map((m, i) => (
                <tr key={m} className="border-b border-white/[0.04]">
                  <td className={tdFirst} style={{ color: modelColor(m, i) }}>{m}</td>
                  {A.map((a) => {
                    const r = get(a, m);
                    if (!r) return <td key={a.asset} className={td}>—</td>;
                    const hit = level === '1' ? r.hit1 : r.hit5, st = level === '1' ? r.status1 : r.status5;
                    const lbf = level === '1' ? [r.lbf1_local, r.lbf1_nonlocal] : [r.lbf5_local, r.lbf5_nonlocal];
                    return (
                      <td key={a.asset} className={clsx(td, 'text-[#d9d9d9]')} style={{ background: STATUS_BG[st] || 'transparent' }}
                        title={`log BF non locale ${num(lbf[1], 1)}, locale ${num(lbf[0], 1)} (${r.days} giorni)`}>
                        {pct(hit * 100, level === '1' ? 2 : 1)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Legend items={[{ label: 'copertura confermata', color: '#00ff41' }, { label: 'troppe violazioni', color: '#ff3e3e' },
          { label: 'troppo poche', color: '#ffb800' }, { label: 'evidenza insufficiente', color: '#6a6a6a' }]} />
      </Panel>

      <div className="grid gap-4 grid-cols-2 max-xl:grid-cols-1 items-start">
        <Panel title="Pesi della media dei modelli all'ultimo giorno"
          note="Probabilità a posteriori di ogni modello dati tutti i giorni della finestra (prior uniforme sui modelli). Il VaR mostrato nella panoramica è quello di questa media.">
          <div className="space-y-2.5">
            {A.map((a) => {
              const w = a.models.filter((m) => typeof m.weight === 'number' && m.weight > 0);
              const top = w.reduce<ModelRow | null>((x, y) => (!x || (y.weight || 0) > (x.weight || 0) ? y : x), null);
              return (
                <button key={a.asset} type="button" onClick={() => open(a.asset)} className="w-full grid grid-cols-[4rem_1fr_7.5rem] max-sm:grid-cols-[3.5rem_1fr_6rem] gap-2 items-center text-[10px] group">
                  <span className="text-left font-bold text-[#c9c9c9] group-hover:text-neoGreen">{a.asset}</span>
                  <span className="flex h-4 w-full bg-white/5 overflow-hidden">
                    {w.map((m) => (
                      <span key={m.model} className="h-full" title={`${m.model}: ${num(m.weight, 3)}`}
                        style={{ width: `${(m.weight || 0) * 100}%`, background: modelColor(m.model, models.indexOf(m.model)) }} />
                    ))}
                  </span>
                  <span className="text-left truncate" style={{ color: top ? modelColor(top.model, models.indexOf(top.model)) : undefined }}>
                    {top ? `${top.model} ${num(top.weight, 2)}` : '—'}
                  </span>
                </button>
              );
            })}
          </div>
          <Legend items={models.filter((m) => m !== 'BMA').map((m, i) => ({ label: m, color: modelColor(m, i) }))} />
        </Panel>

        <Panel title="Parametri stimati all'ultimo giorno"
          note={<>Persistenza: somma dei coefficienti HAR, con intervallo al 95%. Giorno della settimana: log Bayes factor del modello con le dummy
            contro quello senza (positivo a favore delle dummy; vicino a zero il verdetto può dipendere dalla scala della prior) e giorno con
            l'effetto più forte, come rapporto della varianza realizzata rispetto al lunedì. δ e ν: modello SV-t.</>}>
          <div className="overflow-x-auto">
            <table className="w-full text-[11px]">
              <thead>
                <tr className="text-[9px] text-[#606060] uppercase tracking-widest border-b border-white/5">
                  <th className={clsx(th, '!text-left pl-0')}>Asset</th>
                  <th className={th}>Persistenza</th>
                  <th className={th}>log BF giorno</th>
                  <th className={th}>Effetto più forte</th>
                  <th className={th}><G>δ</G> SV-t</th>
                  <th className={th}><G>ν</G> SV-t</th>
                </tr>
              </thead>
              <tbody>
                {A.map((a) => {
                  const p = a.posterior;
                  const eff = a.day_effects ? Object.entries(a.day_effects).reduce<[string, number] | null>((x, y) => (!x || Math.abs(y[1]) > Math.abs(x[1]) ? y : x), null) : null;
                  const lbf = a.dummies_lbf;
                  return (
                    <tr key={a.asset} onClick={() => open(a.asset)} className="border-b border-white/[0.04] cursor-pointer hover:bg-white/[0.03] group">
                      <td className={clsx(td, '!text-left pl-0 font-bold text-white group-hover:text-neoGreen')}>{a.asset}</td>
                      <td className={td}>{num(p.persistence.mean, 3)} <span className="text-[#606060]">[{num(p.persistence.lo, 2)}, {num(p.persistence.hi, 2)}]</span></td>
                      <td className={clsx(td, typeof lbf !== 'number' ? 'text-[#606060]' : lbf > LOG10 ? 'text-neoGreen' : lbf < -LOG10 ? 'text-[#ff6b6b]' : 'text-[#9a9a9a]')}>{signed(lbf, 1)}</td>
                      <td className={td}>{eff ? <>{DAY_IT[eff[0]] || eff[0]} ×{num(Math.exp(eff[1]), 2)}</> : '—'}</td>
                      <td className={td}>{num(p.sv_delta.mean, 3)}</td>
                      <td className={td}>{num(p.sv_nu.mean, 1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>

      <Panel title="I modelli">
        <div className="grid grid-cols-2 max-lg:grid-cols-1 gap-x-6 gap-y-1.5 text-[11px] leading-relaxed text-[#8a8a8a]">
          {models.map((m, i) => MODEL_INFO[m] && (
            <div key={m}><b style={{ color: modelColor(m, i) }}>{m}</b>: {MODEL_INFO[m].text}.</div>
          ))}
        </div>
      </Panel>
    </div>
  );
};
