import { ChevronRight, ListOrdered, Table2 } from 'lucide-react';
import { cx } from '../components/ui';
import { day, dayShort, pct, num, signedPct, modelColor, type Summary, type AssetSummary } from './data';
import { Panel, Kpi, StatusBadge, T, TOUCH_INLINE, rowLink, TableBox } from './ui';

// Panoramica del progetto Bayesian: le previsioni del prossimo giorno per ogni asset e una mappa
// del progetto, parte per parte.

const modelOf = (a: AssetSummary, m: string) => a.models.find((x) => x.model === m);
const assetHref = (asset: string) => `#/esami/bayesian/asset/${encodeURIComponent(asset)}`;

const PARTS = [
  { n: 1, title: 'Regressione coniugata', text: 'Il logaritmo della varianza realizzata è regredito sui propri ritardi (HAR) e sui giorni della settimana, con prior Normale-Inversa Gamma aggiornata giorno per giorno.', tab: 'asset', link: 'Asset' },
  { n: 2, title: 'Bayes factor', text: 'Se il giorno della settimana conta, e se il VaR di ogni modello è violato con la frequenza giusta, con prior locale e non locale.', tab: 'modelli', link: 'Modelli' },
  { n: 3, title: 'Volatilità stocastica', text: "Replica dell'esperimento di Jacquier, Polson e Rossi (1994) e modelli SV e SV-t stimati sui nove asset.", tab: 'jpr', link: 'Replica JPR' },
  { n: 4, title: 'Confronto e media dei modelli', text: 'Log score fuori campione dal 2021 e pesi della media bayesiana dei modelli (BMA), da cui viene il VaR mostrato.', tab: 'modelli', link: 'Modelli' },
  { n: 5, title: 'Decisione', text: "Probabilità che la prossima settimana sia ad alta volatilità e regola di Bayes per l'acquisto settimanale del PAC.", tab: 'pac', link: 'Decisione PAC' },
];

/** La regola del PAC per un asset: "Ridurre" è un avviso, "Mantenere" no. `inline` la scrive minuscola, dentro una frase. */
export const PacAction = ({ reduce, inline }: { reduce: boolean; inline?: boolean }) => {
  const word = reduce ? 'Ridurre' : 'Mantenere';
  return <span className={cx('font-medium', reduce ? 'text-warn' : 'text-t2')}>{inline ? word.toLowerCase() : word}</span>;
};

/** Un numero con la sua barra, per confrontare a colpo d'occhio le righe di una colonna. */
const VolBar = ({ value, max }: { value: number | undefined; max: number }) => (
  <span className="flex items-center gap-2">
    <span className="num w-16 shrink-0 text-right font-medium text-t1">{pct(value)}</span>
    <span className="h-2 min-w-[3rem] flex-1 rounded-sm bg-s3">
      <span className="block h-full rounded-sm" style={{ width: `${((value || 0) / max) * 100}%`, background: modelColor('HAR') }} />
    </span>
  </span>
);

const Tone = ({ value }: { value: number }) => (
  <span className={value > 0 ? 'text-gain' : value < 0 ? 'text-loss' : 'text-t2'}>{signedPct(value)}</span>
);

export const Overview = ({ summary }: { summary: Summary }) => {
  const A = summary.assets;
  const maxSd = Math.max(...A.map((a) => modelOf(a, 'HAR')?.sd || 0), 1e-9);
  const last = A.map((a) => a.data_through).sort().pop();
  const best = new Map<string, number>();
  A.forEach((a) => best.set(a.best_model, (best.get(a.best_model) || 0) + 1));
  const [topModel, topCount] = [...best.entries()].sort((x, y) => y[1] - x[1])[0] || ['n.d.', 0];
  const tests = A.flatMap((a) => { const b = modelOf(a, 'BMA'); return b ? [b.status1, b.status5] : []; });
  const okTests = tests.filter((s) => s === 'coverage_ok').length;
  const badTests = tests.filter((s) => s === 'too_many_breaches' || s === 'too_few_breaches').length;
  const reduce = A.filter((a) => a.decision.action_equal_losses === 'reduce');

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-4 gap-2 max-lg:grid-cols-2">
        <Kpi label="Dati al" value={day(last)} sub="previsioni per il giorno di borsa successivo" />
        <Kpi label="Modello con più peso" value={topModel} sub={`su ${topCount} asset su ${A.length}`} />
        <Kpi label="VaR della media (BMA)" value={`${okTests}/${tests.length}`}
          sub={badTests ? `test confermati, ${badTests} con copertura sbagliata` : 'test di copertura confermati (1% e 5%)'}
          tone={badTests ? 'warn' : undefined} />
        <Kpi label="PAC questa settimana" text value={reduce.length ? `Ridurre su ${reduce.length}` : 'Mantenere'}
          sub={reduce.length ? reduce.map((a) => a.asset).join(', ') : 'su tutti gli asset (perdite uguali)'}
          tone={reduce.length ? 'warn' : undefined} />
      </div>

      <Panel title="Previsioni del prossimo giorno" icon={Table2}
        note={<>
          <b className="font-semibold text-t1">Vol</b>: deviazione standard del rendimento giornaliero prevista dalla regressione HAR.{' '}
          <b className="font-semibold text-t1">VaR 5% e 1%</b>: rendimento sotto cui si scende in un giorno su 20 e in uno su 100, secondo la media dei
          modelli. <b className="font-semibold text-t1">Test</b>: Bayes factor sulla frequenza delle violazioni del VaR all'1% e al 5% (OK = copertura
          confermata). <b className="font-semibold text-t1">P(alta)</b>: probabilità che la prossima settimana abbia una varianza realizzata sopra
          l'80° percentile storico. Tutti i valori in %. Un asset apre il dettaglio.
        </>}>
        <TableBox className="max-md:hidden">
          <table className={T.table}>
            <thead>
              <tr className={T.head}>
                <th className={T.th}>Asset</th>
                <th className={T.th}>Per il</th>
                <th className={cx(T.th, T.right)}>Ultimo rend.</th>
                <th className={cx(T.th, T.right)}>Vol realizzata</th>
                <th className={cx(T.th, 'min-w-[8rem]')}>Vol prevista</th>
                <th className={cx(T.th, T.right)}>VaR 5%</th>
                <th className={cx(T.th, T.right)}>VaR 1%</th>
                <th className={T.th}>Test 1% · 5%</th>
                <th className={T.th}>Modello con più peso</th>
                <th className={cx(T.th, T.right)}>P(alta)</th>
                <th className={T.th}>PAC</th>
                <th className="w-5" />
              </tr>
            </thead>
            <tbody>
              {A.map((a) => {
                const har = modelOf(a, 'HAR'), bma = modelOf(a, 'BMA'), top = modelOf(a, a.best_model);
                return (
                  <tr key={a.asset} {...rowLink(assetHref(a.asset))} className={cx(T.row, 'group cursor-pointer hover:bg-s2')}>
                    <td className={T.first}><a href={assetHref(a.asset)} className={cx('num rounded-sm hover:underline', TOUCH_INLINE)}>{a.asset}</a></td>
                    <td className={cx(T.td, 'num')}>{dayShort(a.next_date)}</td>
                    <td className={T.n}><Tone value={a.last_return} /></td>
                    <td className={T.n}>{pct(a.last_realized_vol)}</td>
                    <td className="py-2 pr-4"><VolBar value={har?.sd} max={maxSd} /></td>
                    <td className={T.n}>{pct(bma?.var5)}</td>
                    <td className={T.n}>{pct(bma?.var1)}</td>
                    <td className="py-2 pr-4">{bma && <span className="inline-flex gap-1"><StatusBadge status={bma.status1} /><StatusBadge status={bma.status5} /></span>}</td>
                    <td className={T.td}>{a.best_model} <span className="num text-t3">{num(top?.weight, 2)}</span></td>
                    <td className={T.n}>{num(a.decision.p_high * 100, 0)}%</td>
                    <td className="py-2 pr-2"><PacAction reduce={a.decision.action_equal_losses === 'reduce'} /></td>
                    <td className="py-2 text-t3 group-hover:text-t1"><ChevronRight size={16} aria-hidden /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableBox>
        <div className="grid gap-2 md:hidden">
          {A.map((a) => {
            const har = modelOf(a, 'HAR'), bma = modelOf(a, 'BMA');
            return (
              <a key={a.asset} href={assetHref(a.asset)} className="flex flex-col gap-2 rounded-sm bg-s2 p-3">
                <span className="flex items-baseline justify-between">
                  <span className="num text-16 font-semibold text-t1">{a.asset}</span>
                  <span className="text-12 text-t3">per il <span className="num">{dayShort(a.next_date)}</span></span>
                </span>
                <span className="flex items-center gap-2 text-14">
                  <span className="shrink-0 text-t2">Vol prevista</span>
                  <span className="min-w-0 flex-1"><VolBar value={har?.sd} max={maxSd} /></span>
                </span>
                <span className="flex gap-4 text-14 text-t2">
                  <span>VaR 5% <span className="num text-t1">{pct(bma?.var5)}</span></span>
                  <span>VaR 1% <span className="num text-t1">{pct(bma?.var1)}</span></span>
                </span>
                <span className="flex flex-wrap items-center justify-between gap-2">
                  {bma && <span className="inline-flex gap-1"><StatusBadge status={bma.status1} /><StatusBadge status={bma.status5} /></span>}
                  <span className="text-14 text-t2">
                    PAC <PacAction reduce={a.decision.action_equal_losses === 'reduce'} /> · <span className="num">{num(a.decision.p_high * 100, 0)}%</span>
                  </span>
                </span>
              </a>
            );
          })}
        </div>
      </Panel>

      <Panel title="Il progetto in cinque parti" icon={ListOrdered}>
        <ol className="grid grid-cols-5 gap-2 max-xl:grid-cols-3 max-md:grid-cols-1">
          {PARTS.map((p) => (
            <li key={p.n} className="flex flex-col gap-1 rounded-sm bg-s2 p-3">
              <span className="text-12 text-t3">Parte {p.n}</span>
              <span className="text-14 font-semibold text-t1">{p.title}</span>
              <p className="flex-1 text-14 text-t2">{p.text}</p>
              <a href={`#/esami/bayesian/${p.tab}`} className="mt-1 inline-flex items-center gap-1 self-start rounded text-14 font-medium text-accent hover:underline max-md:min-h-11">
                {p.link} <ChevronRight size={14} aria-hidden />
              </a>
            </li>
          ))}
        </ol>
      </Panel>
    </div>
  );
};
