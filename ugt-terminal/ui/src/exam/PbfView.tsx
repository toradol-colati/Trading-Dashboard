import { CircleDashed, Table2 } from 'lucide-react';
import { cx } from '../components/ui';
import { day, num, pct, modelColor, modelDash, MINUS, type Load, type Summary } from './data';
import { Loading, Notice, Panel, Swatch, T, TableBox } from './ui';

// Progetto PBF (frequentista). Non ancora sviluppato: la scheda mostra lo stato reale del servizio.
// Quando esisterà pbf/output/ugt/summary.json, con lo stesso formato del progetto Bayesian (asset,
// data_through, models[] con sd, var1, var5, logscore, days), la tabella sotto lo mostra.

const Plan = () => (
  <Panel title="Progetto frequentista" icon={CircleDashed} meta="non ancora sviluppato">
    <div className="flex max-w-[90ch] flex-col gap-2 text-14 text-t2">
      <p>
        Il progetto non è ancora stato sviluppato: il servizio non ha prodotto risultati da mostrare. La proposta è prevedere
        la varianza realizzata giornaliera degli stessi nove asset, sulla stessa finestra e con le stesse misure di valutazione del progetto
        Bayesian (log score, CRPS, copertura del VaR), con i modelli del corso: benchmark, ETS, ARIMA, regressione con ritardi e giorni della
        settimana, modello a livello locale nello spazio degli stati.
      </p>
      <p className="text-12 text-t3">
        Quando il servizio scriverà <code className="num text-t2">pbf/output/ugt/summary.json</code> nel formato del progetto Bayesian, le
        previsioni compariranno qui senza altre modifiche alla pagina.
      </p>
    </div>
  </Panel>
);

export const PbfView = ({ load }: { load: Load<Summary> }) => {
  if (load.state === 'loading') return <Loading />;
  if (load.state === 'missing') return <Plan />;
  if (load.state === 'error') return <Notice tone="error" text={load.message} />;
  const A = Array.isArray(load.data.assets) ? load.data.assets : [];
  if (!A.length) return <Plan />;
  return (
    <Panel title="Previsioni del prossimo giorno" icon={Table2} meta="PBF"
      note={<>Vol: deviazione standard prevista del rendimento; VaR al 5% e all'1%; log score medio sulla finestra di valutazione. Valori in %. File generato il {day(load.data.generated)}.</>}>
      <TableBox>
        <table className={T.table}>
          <thead>
            <tr className={T.head}>
              <th className={T.th}>Asset</th>
              <th className={T.th}>Dati al</th>
              <th className={T.th}>Modello</th>
              <th className={cx(T.th, T.right)}>Vol</th>
              <th className={cx(T.th, T.right)}>VaR 5%</th>
              <th className={cx(T.th, T.right)}>VaR 1%</th>
              <th className={cx(T.th, T.right)}>Log score</th>
              <th className={cx(T.th, T.right)}>Giorni</th>
            </tr>
          </thead>
          <tbody>
            {A.flatMap((a) => (Array.isArray(a.models) ? a.models : []).map((m, i) => (
              <tr key={`${a.asset}-${m.model}`} className={T.row}>
                <td className={cx(T.first, 'num')}>{i === 0 ? a.asset : ''}</td>
                <td className={cx(T.td, 'num whitespace-nowrap')}>{i === 0 ? day(a.data_through) : ''}</td>
                <td className={cx(T.td, 'whitespace-nowrap')}>
                  <span className="inline-flex items-center gap-2"><Swatch color={modelColor(m.model, i)} dash={modelDash(m.model)} /><span className="font-medium text-t1">{m.model}</span></span>
                </td>
                <td className={T.n}>{pct(m.sd)}</td>
                <td className={T.n}>{pct(m.var5)}</td>
                <td className={T.n}>{pct(m.var1)}</td>
                <td className={T.n}>{num(m.logscore, 3)}</td>
                <td className={cx(T.n, 'text-t2')}>{m.days ?? MINUS}</td>
              </tr>
            )))}
          </tbody>
        </table>
      </TableBox>
    </Panel>
  );
};
