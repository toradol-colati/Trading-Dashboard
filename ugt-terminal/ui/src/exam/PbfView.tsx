import { day, num, pct, modelColor, type Load, type Summary } from './data';
import { Panel, Notice, Loading } from './ui';

// Progetto PBF (frequentista). Non ancora sviluppato: la scheda mostra lo stato reale del servizio.
// Quando esisterà pbf/output/ugt/summary.json, con lo stesso formato del progetto Bayesian (asset,
// data_through, models[] con sd, var1, var5, logscore, days), la tabella sotto lo mostra.

const Plan = () => (
  <Panel title="Predictive Business and Finance · progetto frequentista">
    <div className="space-y-2 text-[12px] leading-relaxed text-[#a8a8a8] max-w-4xl">
      <p>
        Il progetto non è ancora stato sviluppato: il servizio non ha prodotto risultati da mostrare. La proposta è prevedere
        la varianza realizzata giornaliera degli stessi nove asset, sulla stessa finestra e con le stesse misure di valutazione del progetto
        Bayesian (log score, CRPS, copertura del VaR), con i modelli del corso: benchmark, ETS, ARIMA, regressione con ritardi e giorni della
        settimana, modello a livello locale nello spazio degli stati.
      </p>
      <p className="text-[11px] text-[#6f6f6f]">
        Quando il servizio scriverà <code className="text-[#9a9a9a]">pbf/output/ugt/summary.json</code> nel formato del progetto Bayesian, le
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
    <Panel title="Previsioni del prossimo giorno · PBF"
      note={<>Vol: deviazione standard prevista del rendimento; VaR al 5% e all'1%; log score medio sulla finestra di valutazione. Valori in %. File generato il {day(load.data.generated)}.</>}>
      <div className="overflow-x-auto">
        <table className="w-full text-[11px]">
          <thead>
            <tr className="text-[9px] text-[#606060] uppercase tracking-widest text-left border-b border-white/5">
              <th className="py-2 pr-3 font-bold">Asset</th>
              <th className="py-2 pr-3 font-bold">Dati al</th>
              <th className="py-2 pr-3 font-bold">Modello</th>
              <th className="py-2 pr-3 font-bold text-right">Vol</th>
              <th className="py-2 pr-3 font-bold text-right">VaR 5%</th>
              <th className="py-2 pr-3 font-bold text-right">VaR 1%</th>
              <th className="py-2 pr-3 font-bold text-right">Log score</th>
              <th className="py-2 font-bold text-right">Giorni</th>
            </tr>
          </thead>
          <tbody>
            {A.flatMap((a) => (Array.isArray(a.models) ? a.models : []).map((m, i) => (
              <tr key={`${a.asset}-${m.model}`} className="border-b border-white/[0.04]">
                <td className="py-1.5 pr-3 font-bold text-white">{i === 0 ? a.asset : ''}</td>
                <td className="py-1.5 pr-3 text-[#8a8a8a]">{i === 0 ? day(a.data_through) : ''}</td>
                <td className="py-1.5 pr-3 font-bold" style={{ color: modelColor(m.model, i) }}>{m.model}</td>
                <td className="py-1.5 pr-3 text-right text-cyberBlue">{pct(m.sd)}</td>
                <td className="py-1.5 pr-3 text-right text-[#ffb800]">{pct(m.var5)}</td>
                <td className="py-1.5 pr-3 text-right text-[#ff3e3e]">{pct(m.var1)}</td>
                <td className="py-1.5 pr-3 text-right">{num(m.logscore, 3)}</td>
                <td className="py-1.5 text-right text-[#8a8a8a]">{m.days ?? '—'}</td>
              </tr>
            )))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
};
