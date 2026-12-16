import { clsx } from 'clsx';
import { ChevronRight } from 'lucide-react';
import { day, dayShort, pct, num, type Summary, type AssetSummary } from './data';
import { Panel, Kpi, StatusBadge } from './ui';

// Panoramica del progetto Bayesian: le previsioni del prossimo giorno per i nove asset e una mappa
// del progetto, parte per parte.

const modelOf = (a: AssetSummary, m: string) => a.models.find((x) => x.model === m);

const PARTS = [
  { n: 1, title: 'Regressione coniugata', text: 'Il logaritmo della varianza realizzata è regredito sui propri ritardi (HAR) e sui giorni della settimana, con prior Normale-Inversa Gamma aggiornata giorno per giorno.', tab: 'asset', link: 'Asset' },
  { n: 2, title: 'Bayes factor', text: 'Se il giorno della settimana conta, e se il VaR di ogni modello è violato con la frequenza giusta, con prior locale e non locale.', tab: 'modelli', link: 'Modelli' },
  { n: 3, title: 'Volatilità stocastica', text: "Replica dell'esperimento di Jacquier, Polson e Rossi (1994) e modelli SV e SV-t stimati sui nove asset.", tab: 'jpr', link: 'Replica JPR' },
  { n: 4, title: 'Confronto e media dei modelli', text: 'Log score fuori campione dal 2021 e pesi della media bayesiana dei modelli (BMA), da cui viene il VaR mostrato.', tab: 'modelli', link: 'Modelli' },
  { n: 5, title: 'Decisione', text: "Probabilità che la prossima settimana sia ad alta volatilità e regola di Bayes per l'acquisto settimanale del PAC.", tab: 'pac', link: 'Decisione PAC' },
];

export const Overview = ({ summary, open, goTab }: { summary: Summary; open: (asset: string) => void; goTab: (tab: string) => void }) => {
  const A = summary.assets;
  const maxSd = Math.max(...A.map((a) => modelOf(a, 'HAR')?.sd || 0), 1e-9);
  const last = A.map((a) => a.data_through).sort().pop();
  const best = new Map<string, number>();
  A.forEach((a) => best.set(a.best_model, (best.get(a.best_model) || 0) + 1));
  const [topModel, topCount] = [...best.entries()].sort((x, y) => y[1] - x[1])[0] || ['—', 0];
  const tests = A.flatMap((a) => { const b = modelOf(a, 'BMA'); return b ? [b.status1, b.status5] : []; });
  const okTests = tests.filter((s) => s === 'coverage_ok').length;
  const badTests = tests.filter((s) => s === 'too_many_breaches' || s === 'too_few_breaches').length;
  const reduce = A.filter((a) => a.decision.action_equal_losses === 'reduce');

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 max-lg:grid-cols-2 gap-2">
        <Kpi label="Dati al" value={day(last)} sub="previsioni per il giorno di borsa successivo" />
        <Kpi label="Modello con più peso" value={topModel} sub={`su ${topCount} asset su ${A.length}`} tone="text-[#ff7ad9]" />
        <Kpi label="VaR della media (BMA)" value={`${okTests}/${tests.length}`}
          sub={badTests ? `test confermati, ${badTests} con copertura sbagliata` : 'test di copertura confermati (1% e 5%)'}
          tone={badTests ? 'text-[#ff3e3e]' : 'text-neoGreen'} />
        <Kpi label="PAC questa settimana" value={reduce.length ? `ridurre su ${reduce.length}` : 'mantenere'}
          sub={reduce.length ? reduce.map((a) => a.asset).join(', ') : 'su tutti gli asset (perdite uguali)'}
          tone={reduce.length ? 'text-[#ffb800]' : 'text-neoGreen'} />
      </div>

      <Panel title="Previsioni del prossimo giorno"
        note={<>
          <b className="text-[#9a9a9a]">Vol</b>: deviazione standard del rendimento giornaliero prevista dalla regressione HAR.{' '}
          <b className="text-[#9a9a9a]">VaR 5% e 1%</b>: rendimento sotto cui si scende in un giorno su 20 e in uno su 100, secondo la media dei
          modelli. <b className="text-[#9a9a9a]">Test</b>: Bayes factor sulla frequenza delle violazioni del VaR all'1% e al 5% (OK = copertura
          confermata). <b className="text-[#9a9a9a]">P(alta)</b>: probabilità che la prossima settimana abbia una varianza realizzata sopra
          l'80° percentile storico. Tutti i valori in %. Un asset apre il dettaglio.
        </>}>
        <div className="overflow-x-auto max-md:hidden">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[9px] text-[#606060] uppercase tracking-widest text-left border-b border-white/5">
                <th className="py-2 pr-3 font-bold">Asset</th>
                <th className="py-2 pr-3 font-bold">Per il</th>
                <th className="py-2 pr-3 font-bold text-right">Ultimo rend.</th>
                <th className="py-2 pr-3 font-bold text-right">Vol realizzata</th>
                <th className="py-2 pr-3 font-bold min-w-[9rem]">Vol prevista</th>
                <th className="py-2 pr-3 font-bold text-right">VaR 5%</th>
                <th className="py-2 pr-3 font-bold text-right">VaR 1%</th>
                <th className="py-2 pr-3 font-bold">Test 1% · 5%</th>
                <th className="py-2 pr-3 font-bold">Modello con più peso</th>
                <th className="py-2 pr-3 font-bold text-right">P(alta)</th>
                <th className="py-2 pr-1 font-bold">PAC</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {A.map((a) => {
                const har = modelOf(a, 'HAR'), bma = modelOf(a, 'BMA'), top = modelOf(a, a.best_model);
                const red = a.decision.action_equal_losses === 'reduce';
                return (
                  <tr key={a.asset} onClick={() => open(a.asset)} className="border-b border-white/[0.04] cursor-pointer hover:bg-white/[0.03] group">
                    <td className="py-2 pr-3 font-bold text-white group-hover:text-neoGreen">{a.asset}</td>
                    <td className="py-2 pr-3 text-[#8a8a8a]">{dayShort(a.next_date)}</td>
                    <td className={clsx('py-2 pr-3 text-right', a.last_return >= 0 ? 'text-neoGreen/80' : 'text-[#ff3e3e]/90')}>{pct(a.last_return)}</td>
                    <td className="py-2 pr-3 text-right text-[#9a9a9a]">{pct(a.last_realized_vol)}</td>
                    <td className="py-2 pr-3">
                      <div className="flex items-center gap-2">
                        <span className="w-12 text-right text-cyberBlue font-bold">{pct(har?.sd)}</span>
                        <span className="flex-1 h-1.5 bg-white/5 min-w-[3rem]">
                          <span className="block h-full bg-cyberBlue/60" style={{ width: `${((har?.sd || 0) / maxSd) * 100}%` }} />
                        </span>
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-right text-[#ffb800]">{pct(bma?.var5)}</td>
                    <td className="py-2 pr-3 text-right text-[#ff3e3e]">{pct(bma?.var1)}</td>
                    <td className="py-2 pr-3">{bma && <span className="inline-flex gap-1"><StatusBadge status={bma.status1} /><StatusBadge status={bma.status5} /></span>}</td>
                    <td className="py-2 pr-3 text-[#c9c9c9]">{a.best_model} <span className="text-[#606060]">{num(top?.weight, 2)}</span></td>
                    <td className="py-2 pr-3 text-right">{num(a.decision.p_high * 100, 0)}%</td>
                    <td className={clsx('py-2 pr-1 font-bold text-[10px]', red ? 'text-[#ffb800]' : 'text-neoGreen')}>{red ? 'RIDURRE' : 'MANTENERE'}</td>
                    <td className="py-2 text-[#333] group-hover:text-neoGreen"><ChevronRight size={12} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="md:hidden grid gap-2">
          {A.map((a) => {
            const har = modelOf(a, 'HAR'), bma = modelOf(a, 'BMA');
            const red = a.decision.action_equal_losses === 'reduce';
            return (
              <button key={a.asset} type="button" onClick={() => open(a.asset)} className="text-left border border-white/5 bg-white/[0.02] p-3 active:bg-white/[0.05]">
                <div className="flex items-baseline justify-between">
                  <span className="font-bold text-white">{a.asset}</span>
                  <span className="text-[10px] text-[#6f6f6f]">per il {dayShort(a.next_date)}</span>
                </div>
                <div className="mt-2 flex items-center gap-2 text-[11px]">
                  <span className="text-[#6f6f6f] w-20 shrink-0">Vol prevista</span>
                  <span className="text-cyberBlue font-bold w-14 shrink-0">{pct(har?.sd)}</span>
                  <span className="flex-1 h-1.5 bg-white/5"><span className="block h-full bg-cyberBlue/60" style={{ width: `${((har?.sd || 0) / maxSd) * 100}%` }} /></span>
                </div>
                <div className="mt-1 flex gap-4 text-[11px]">
                  <span><span className="text-[#6f6f6f]">VaR 5% </span><span className="text-[#ffb800]">{pct(bma?.var5)}</span></span>
                  <span><span className="text-[#6f6f6f]">VaR 1% </span><span className="text-[#ff3e3e]">{pct(bma?.var1)}</span></span>
                </div>
                <div className="mt-2 flex items-center justify-between gap-2">
                  {bma && <span className="inline-flex gap-1"><StatusBadge status={bma.status1} /><StatusBadge status={bma.status5} /></span>}
                  <span className={clsx('text-[10px] font-bold', red ? 'text-[#ffb800]' : 'text-neoGreen')}>
                    PAC {red ? 'RIDURRE' : 'MANTENERE'} · {num(a.decision.p_high * 100, 0)}%
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </Panel>

      <Panel title="Il progetto in cinque parti">
        <ol className="grid grid-cols-5 max-xl:grid-cols-3 max-md:grid-cols-1 gap-2">
          {PARTS.map((p) => (
            <li key={p.n} className="border border-white/5 bg-white/[0.02] p-3 flex flex-col">
              <div className="text-[9px] font-bold uppercase tracking-[0.2em] text-neoGreen/70">Parte {p.n}</div>
              <div className="text-[12px] font-bold text-white mt-1">{p.title}</div>
              <p className="text-[11px] leading-relaxed text-[#8a8a8a] mt-1 flex-1">{p.text}</p>
              <button type="button" onClick={() => goTab(p.tab)} className="mt-2 self-start text-[10px] font-bold uppercase tracking-widest text-cyberBlue hover:text-white inline-flex items-center gap-1">
                {p.link} <ChevronRight size={11} />
              </button>
            </li>
          ))}
        </ol>
      </Panel>
    </div>
  );
};
