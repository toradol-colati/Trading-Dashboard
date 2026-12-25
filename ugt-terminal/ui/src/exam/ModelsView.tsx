import { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, Check, LineChart as LineIcon, List, PieChart, ShieldCheck, SlidersHorizontal, Table2 } from 'lucide-react';
import { cx } from '../components/ui';
import { useIsMobile } from '../hooks/useIsMobile';
import {
  useJson, day, num, pct, signed, LOG10, DAY_IT, MINUS, MODEL_INFO, modelColor, modelDash,
  type Summary, type AssetSummary, type AssetSeries, type ModelRow,
} from './data';
import { ScoreChart, greyedWords, scoreLines, type Row } from './charts';
import { Chips, HeatScale, Legend, Loading, Notice, Panel, Swatch, T, TOUCH_INLINE, heat, heatBound, rowLink, TableBox } from './ui';

// Confronto dei modelli sui nove asset (Parti 2 e 4): log score fuori campione rispetto a HAR,
// violazioni del VaR con l'esito del test, pesi finali della media dei modelli, parametri stimati.

const lsVsHar = (a: AssetSummary, m: ModelRow) => {
  if (typeof m.ls_vs_har === 'number') return m.ls_vs_har;
  const h = a.models.find((x) => x.model === 'HAR');
  return h ? (m.logscore - h.logscore) * m.days : NaN;
};

const assetHref = (asset: string) => `#/esami/bayesian/asset/${encodeURIComponent(asset)}`;
// il nome dell'asset in testa a una colonna: sul telefono l'area che si tocca arriva ai bordi della cella
const TOUCH_HEAD = cx(TOUCH_INLINE, 'max-md:-mx-2 max-md:px-2');

const LEVELS = [{ id: '1', label: 'VaR 1%' }, { id: '5', label: 'VaR 5%' }] as const;

// Esito del test di copertura accanto alla quota di violazioni: un segno, non un colore di fondo.
// L'ambra solo quando il VaR sbaglia; nessun segno quando l'evidenza non basta ancora.
const STATUS_MARK: Record<string, { icon: typeof Check; cls: string; label: string }> = {
  coverage_ok: { icon: Check, cls: 'text-t2', label: 'copertura confermata' },
  too_many_breaches: { icon: ArrowUp, cls: 'text-warn', label: 'troppe violazioni' },
  too_few_breaches: { icon: ArrowDown, cls: 'text-warn', label: 'troppo poche' },
};

// prima colonna (nome del modello) fissa durante lo scorrimento orizzontale
const firstCol = 'sticky left-0 z-10 bg-s1';
const assetTh = cx(T.th, 'text-right');

const ModelName = ({ m, i }: { m: string; i: number }) => (
  <span className="inline-flex items-center gap-2 whitespace-nowrap">
    <Swatch color={modelColor(m, i)} dash={modelDash(m)} />
    <span className="font-semibold text-t1">{m}</span>
  </span>
);

/** Log score cumulato di un asset su tutta la finestra: l'ultimo valore di ogni linea è la sua cella nella tabella. */
const AssetScore = ({ summary, models, asset, phone }: { summary: Summary; models: string[]; asset: string; phone: boolean }) => {
  const load = useJson<AssetSeries>(`/api/exam/bayesian/asset/${asset}?v=${encodeURIComponent(summary.generated)}`, { cached: true });
  const series = load.state === 'ok' ? load.data.series : null;
  const rows = useMemo<Row[]>(() => {
    if (!series) return [];
    const D = series.date as string[];
    return D.map((d, i) => {
      const row: Row = { date: d };
      models.forEach((m) => { const c = series[`cumls_${m}`]?.[i]; if (typeof c === 'number' && Number.isFinite(c)) row[`c_${m}`] = c; });
      return row;
    });
  }, [series, models.join()]);
  if (load.state === 'loading') return <Loading text={`Serie di ${asset}`} />;
  if (load.state === 'missing') return <Notice text={`Le serie di ${asset} non sono ancora state prodotte dal servizio.`} />;
  if (load.state === 'error') return <Notice tone="error" text={load.message} />;
  const { greyed } = scoreLines(rows, models, ['BMA', 'HAR']);
  return (
    <>
      <ScoreChart rows={rows} models={models} pinned={['BMA', 'HAR']} long phone={phone} />
      {greyed.length > 0 && <p className="mt-2 text-12 text-t3">{greyedWords(greyed.length)}: i più bassi a fine periodo.</p>}
    </>
  );
};

export const ModelsView = ({ summary }: { summary: Summary }) => {
  const A = summary.assets;
  const phone = useIsMobile();
  const models = [...new Set(A.flatMap((a) => a.models.map((m) => m.model)))];
  const [level, setLevel] = useState<'1' | '5'>('1');
  const [picked, setPicked] = useState(A[0]?.asset || '');
  const shown = A.some((a) => a.asset === picked) ? picked : A[0]?.asset || '';
  const get = (a: AssetSummary, m: string) => a.models.find((x) => x.model === m);

  // modello con il log score più alto su ogni asset
  const best = new Map(A.map((a) => {
    const s = a.models.map((m) => [m.model, lsVsHar(a, m)] as const).filter(([, v]) => Number.isFinite(v));
    return [a.asset, s.length ? s.reduce((x, y) => (y[1] > x[1] ? y : x))[0] : ''];
  }));
  const wins = (m: string) => A.filter((a) => best.get(a.asset) === m).length;
  const bound = heatBound(A.flatMap((a) => a.models.map((m) => lsVsHar(a, m))));
  const from = A.map((a) => a.window_from).filter((d): d is string => !!d).sort()[0];

  const head = (
    <tr className={T.head}>
      <th className={cx(T.th, firstCol)}>Modello</th>
      {A.map((a) => (
        <th key={a.asset} className={assetTh}>
          <a href={assetHref(a.asset)} className={cx('num rounded-sm hover:text-t1 hover:underline', TOUCH_HEAD)}>{a.asset}</a>
        </th>
      ))}
    </tr>
  );

  return (
    <div className="flex flex-col gap-4">
      <Panel title="Log score rispetto a HAR" icon={Table2} meta={from ? `previsione fuori campione, dal ${day(from)}` : 'previsione fuori campione'}
        note={<>Somma, sui giorni della finestra di valutazione, del log score del modello meno quello di HAR: è il log Bayes factor predittivo del
          modello contro HAR. Positivo prevede meglio di HAR, negativo peggio; oltre ±2,3 l'evidenza è forte. Il nome di un asset apre il suo dettaglio.</>}>
        <TableBox>
          <table className="w-full border-separate border-spacing-0.5 text-14">
            <thead>
              <tr className="text-left text-12 text-t3">
                <th className={cx('whitespace-nowrap py-1.5 pr-4 font-medium', firstCol)}>Modello</th>
                {A.map((a) => (
                  <th key={a.asset} className="whitespace-nowrap px-2.5 py-1.5 text-right font-medium">
                    <a href={assetHref(a.asset)} className={cx('num rounded-sm hover:text-t1 hover:underline', TOUCH_HEAD)}>{a.asset}</a>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {models.map((m, i) => (
                <tr key={m} title={MODEL_INFO[m]?.text}>
                  <td className={cx('py-1.5 pr-4', firstCol)}>
                    <span className="inline-flex items-center gap-2 whitespace-nowrap">
                      <ModelName m={m} i={i} />
                      {wins(m) > 0 && <span className="text-12 text-t3 max-md:hidden">· migliore su {wins(m)}</span>}
                    </span>
                  </td>
                  {A.map((a) => {
                    const r = get(a, m); const v = r ? lsVsHar(a, r) : NaN; const top = best.get(a.asset) === m;
                    return (
                      <td key={a.asset}
                        className={cx('num whitespace-nowrap rounded-sm px-2.5 py-1.5 text-right text-t1', top && 'font-semibold ring-2 ring-inset ring-t1')}
                        style={{ background: m === 'HAR' || !r ? undefined : heat(v, bound) }}>
                        {!r ? MINUS : m === 'HAR' ? num(0, 1) : signed(v, 1)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-12 text-t2">
          <HeatScale bound={bound} lo={signed(-bound, 0)} hi={signed(bound, 0)} />
          <span>Blu prevede peggio di HAR, arancio meglio. Il bordo chiaro segna il migliore di ogni asset.</span>
        </div>
      </Panel>

      <Panel title={<>Log score cumulato, <span className="num">{shown}</span></>} icon={LineIcon}
        note="Le stesse somme della tabella, giorno per giorno dall'inizio della finestra: l'ultimo valore di ogni linea è la cella dell'asset scelto. Una linea che sale indica un modello che prevede meglio di HAR.">
        <div className="mb-3">
          <Chips label="Asset del grafico" items={A.map((a) => ({ id: a.asset, label: <span className="num">{a.asset}</span> }))} active={shown} onChange={setPicked} />
        </div>
        {shown ? <AssetScore key={shown} summary={summary} models={models} asset={shown} phone={phone} /> : null}
      </Panel>

      <Panel title="Violazioni del VaR" icon={ShieldCheck} right={<Chips label="Livello del VaR" items={LEVELS} active={level} onChange={setLevel} />}
        note={<>Quota dei giorni con il rendimento sotto il VaR previsto il giorno prima; un VaR corretto è violato nell'{level}% dei giorni. Il segno accanto
          alla quota è l'esito del Bayes factor con prior non locale; senza segno l'evidenza non basta ancora. Il valore di log BF è nel suggerimento della cella.</>}>
        <TableBox>
          <table className={T.table}>
            <thead>{head}</thead>
            <tbody>
              {models.map((m, i) => (
                <tr key={m} className={T.row}>
                  <td className={cx('py-2 pr-4', firstCol)}><ModelName m={m} i={i} /></td>
                  {A.map((a) => {
                    const r = get(a, m);
                    if (!r) return <td key={a.asset} className={T.n}>{MINUS}</td>;
                    const hit = level === '1' ? r.hit1 : r.hit5, st = level === '1' ? r.status1 : r.status5;
                    const lbf = level === '1' ? [r.lbf1_local, r.lbf1_nonlocal] : [r.lbf5_local, r.lbf5_nonlocal];
                    const mark = STATUS_MARK[st];
                    return (
                      <td key={a.asset} className={T.n}
                        title={`${mark ? `${mark.label}: ` : 'evidenza insufficiente: '}log BF non locale ${num(lbf[1], 1)}, locale ${num(lbf[0], 1)} (${r.days} giorni)`}>
                        <span className="inline-flex items-center justify-end gap-1">
                          {pct(hit * 100, level === '1' ? 2 : 1)}
                          <span className="inline-flex w-3.5 justify-center">
                            {mark ? <mark.icon size={14} className={mark.cls} aria-label={mark.label} /> : null}
                          </span>
                        </span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-12 text-t2">
          {Object.values(STATUS_MARK).map((s) => (
            <span key={s.label} className="inline-flex items-center gap-1"><s.icon size={14} className={s.cls} aria-hidden /> {s.label}</span>
          ))}
          <span>nessun segno: evidenza insufficiente</span>
        </div>
      </Panel>

      <div className="grid grid-cols-2 items-start gap-4 max-2xl:grid-cols-1">
        <Panel title="Pesi della media dei modelli all'ultimo giorno" icon={PieChart}
          note="Probabilità a posteriori di ogni modello dati tutti i giorni della finestra (prior uniforme sui modelli). Il VaR mostrato nella panoramica è quello di questa media.">
          <div className="flex flex-col">
            {A.map((a) => {
              const w = a.models.filter((m) => typeof m.weight === 'number' && m.weight > 0);
              const top = w.reduce<ModelRow | null>((x, y) => (!x || (y.weight || 0) > (x.weight || 0) ? y : x), null);
              return (
                <a key={a.asset} href={assetHref(a.asset)}
                  className="group grid grid-cols-[5rem_1fr_9rem] items-center gap-3 rounded-sm py-1.5 text-14 hover:bg-s2 max-sm:grid-cols-[4.5rem_1fr_7.5rem] max-sm:gap-2">
                  <span className="num font-semibold text-t1 group-hover:underline">{a.asset}</span>
                  <span className="flex h-3 w-full overflow-hidden rounded-sm bg-s3">
                    {w.map((m) => (
                      <span key={m.model} className="h-full" title={`${m.model}: ${num(m.weight, 3)}`}
                        style={{ width: `${(m.weight || 0) * 100}%`, background: modelColor(m.model, models.indexOf(m.model)) }} />
                    ))}
                  </span>
                  <span className="inline-flex min-w-0 items-center gap-1.5 text-12 text-t2">
                    {top ? <><Swatch square color={modelColor(top.model, models.indexOf(top.model))} /><span className="truncate">{top.model} <span className="num text-t1">{num(top.weight, 2)}</span></span></> : MINUS}
                  </span>
                </a>
              );
            })}
          </div>
          <Legend items={models.filter((m) => m !== 'BMA').map((m) => ({ label: m, color: modelColor(m, models.indexOf(m)), square: true }))} />
        </Panel>

        <Panel title="Parametri stimati all'ultimo giorno" icon={SlidersHorizontal}
          note={<>Persistenza: somma dei coefficienti HAR, con intervallo al 95%. Giorno della settimana: log Bayes factor del modello con le dummy
            contro quello senza (positivo a favore delle dummy, in grassetto oltre ±2,3; vicino a zero il verdetto può dipendere dalla scala della prior) e giorno con
            l'effetto più forte, come rapporto della varianza realizzata rispetto al lunedì. δ e ν: modello SV-t.</>}>
          <TableBox>
            <table className={T.table}>
              <thead>
                <tr className={T.head}>
                  <th className={T.th}>Asset</th>
                  <th className={cx(T.th, T.right)}>Persistenza</th>
                  <th className={cx(T.th, T.right)}>log BF giorno</th>
                  <th className={cx(T.th, T.right)}>Effetto più forte</th>
                  <th className={cx(T.th, T.right)}>δ SV-t</th>
                  <th className={cx(T.th, T.right)}>ν SV-t</th>
                </tr>
              </thead>
              <tbody>
                {A.map((a) => {
                  const p = a.posterior;
                  const eff = a.day_effects ? Object.entries(a.day_effects).reduce<[string, number] | null>((x, y) => (!x || Math.abs(y[1]) > Math.abs(x[1]) ? y : x), null) : null;
                  const lbf = a.dummies_lbf;
                  return (
                    <tr key={a.asset} {...rowLink(assetHref(a.asset))} className={cx(T.row, 'cursor-pointer hover:bg-s2')}>
                      <td className={T.first}><a href={assetHref(a.asset)} className={cx('num rounded-sm hover:underline', TOUCH_INLINE)}>{a.asset}</a></td>
                      <td className={T.n}>{num(p.persistence.mean, 3)} <span className="text-t3">[{num(p.persistence.lo, 2)}; {num(p.persistence.hi, 2)}]</span></td>
                      <td className={cx(T.n, typeof lbf !== 'number' ? 'text-t3' : Math.abs(lbf) > LOG10 ? 'font-semibold' : 'text-t2')}>{signed(lbf, 1)}</td>
                      <td className={cx(T.td, 'whitespace-nowrap text-right')}>{eff ? <>{DAY_IT[eff[0]] || eff[0]} <span className="num text-t1">×{num(Math.exp(eff[1]), 2)}</span></> : MINUS}</td>
                      <td className={T.n}>{num(p.sv_delta.mean, 3)}</td>
                      <td className={T.n}>{num(p.sv_nu.mean, 1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </TableBox>
        </Panel>
      </div>

      <Panel title="I modelli" icon={List}>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-14 text-t2 max-lg:grid-cols-1">
          {models.map((m, i) => MODEL_INFO[m] && (
            <div key={m} className="flex gap-2">
              <dt className="shrink-0 pt-px"><ModelName m={m} i={i} /></dt>
              <dd>{MODEL_INFO[m].text}.</dd>
            </div>
          ))}
        </dl>
      </Panel>
    </div>
  );
};
