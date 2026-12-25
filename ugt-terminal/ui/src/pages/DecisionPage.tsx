import { Check, Info, Maximize2, Target, TriangleAlert } from 'lucide-react';
import { Card, CardBar, Failure, IconLink, Loading, Notice, PageBar, Tile, cx } from '../components/ui';
import { useApi, type Loaded } from '../lib/api';
import { dmHm, localIsoDay } from '../lib/format';
import { useNow } from '../lib/prices';
import { explain, sourceRows, sourcesUnknown, useSystem, type Widget } from '../lib/system';
import { UNKNOWN_SOURCES, macroTile, modelsStale, onchainTile, pacTile, sentimentTile, signalsOf, type BayesSummary, type DivergenceRow, type OnchainRow, type Signal, type TileView } from './decision/data';
import { plansOf, type ApiPlan } from './pac/data';

// Decisione. Quattro riquadri e i segnali dei modelli. Ogni riquadro legge la propria fonte; se
// la fonte non c'è dice "Non collegato" e perché. Qui non c'è nessuna "posizione consigliata" e
// nessun tasto che non faccia niente: la pagina riporta numeri, non indicazioni di acquisto.

const REFRESH = 5 * 60_000;
const READING: TileView = { value: 'Lettura', note: '', muted: true };

/** Lo stato di un riquadro che dipende da una lettura dell'API: in lettura, errore, oppure il dato. */
function tileOf<T>(loaded: Loaded<T>, widget: Widget | null, view: (data: T) => TileView): TileView {
  if (loaded.error) return { value: 'Non disponibile', note: explain(loaded.error, widget).text, muted: true };
  if (loaded.data === null) return READING;
  return view(loaded.data);
}

function useDecision() {
  const system = useSystem();
  const now = useNow(60_000);
  const sentiment = useApi<DivergenceRow[]>('/api/sentiment/divergence', { refreshMs: REFRESH });
  const onchain = useApi<OnchainRow[]>('/api/onchain/tvl?protocol=defillama&chain=all&limit=1', { refreshMs: REFRESH });
  const plans = useApi<ApiPlan[]>('/api/pac/plans', { refreshMs: REFRESH });
  const models = useApi<BayesSummary>('/api/exam/bayesian/summary', { refreshMs: REFRESH });
  const sources = sourceRows(system.status.data);
  const widget = system.widget.data;
  const unknown = !!system.status.error || sourcesUnknown(system.status.data);
  const date = new Date(now);
  const tiles: { label: string; view: TileView }[] = [
    { label: 'Sentiment di mercato', view: tileOf(sentiment, widget, (rows) => sentimentTile(rows, date)) },
    // lo stato delle fonti si legge dal sistema: se non si legge, il riquadro lo dice
    { label: 'Scenario macro', view: unknown ? { value: 'Non collegato', note: UNKNOWN_SOURCES, muted: true } : system.status.data ? macroTile(sources) : READING },
    { label: 'Flussi on-chain', view: tileOf(onchain, widget, (rows) => onchainTile(rows, unknown ? null : sources, date)) },
    { label: 'Esecuzione PAC', view: tileOf(plans, widget, (rows) => pacTile(plansOf(rows), localIsoDay(date))) },
  ];
  return { tiles, models, now: date };
}

function Tiles({ tiles, wide }: { tiles: { label: string; view: TileView }[]; wide?: boolean }) {
  return (
    <div className={cx('grid shrink-0 gap-3', wide ? 'grid-cols-4' : 'grid-cols-2')}>
      {tiles.map((t) => <Tile key={t.label} label={t.label} value={t.view.value} note={t.view.note || undefined} muted={t.view.muted} warn={t.view.warn} />)}
    </div>
  );
}

// ── segnali dei modelli ──────────────────────────────────────────────────────

const SIGNAL_ICON = { warn: TriangleAlert, ok: Check, info: Info } as const;
const SIGNAL_LABEL = { warn: 'Avviso', ok: 'In regola', info: 'Informazione' } as const;

function SignalRow({ signal }: { signal: Signal }) {
  const Icon = SIGNAL_ICON[signal.kind];
  return (
    <li className="border-t border-line">
      <a href={signal.href} className="focus-inset flex items-start gap-3 py-2.5 pr-1 text-14 text-t1 hover:bg-s2">
        <Icon size={16} className={cx('mt-0.5 shrink-0', signal.kind === 'warn' ? 'text-warn' : 'text-t2')} aria-label={SIGNAL_LABEL[signal.kind]} />
        <span className="min-w-0 flex-1">{signal.text}</span>
        <span className="num shrink-0 text-12 text-t2">{signal.tag}</span>
      </a>
    </li>
  );
}

function Signals({ models, now }: { models: Loaded<BayesSummary>; now: Date }) {
  const head = <h3 className="mb-2 text-14 font-semibold text-t1">Segnali dei modelli</h3>;
  if (models.error) {
    // 404: il progetto non ha ancora scritto i suoi risultati; non è un guasto
    if (models.error.status === 404) {
      return <section>{head}<Notice>I modelli non hanno ancora prodotto risultati: i segnali compaiono dopo la prima corsa notturna.</Notice></section>;
    }
    return <section>{head}<Failure compact error={models.error} onRetry={models.reload} /></section>;
  }
  if (!models.data) return <section>{head}<Loading compact what="Lettura dei modelli" /></section>;
  const signals = signalsOf(models.data);
  const stale = modelsStale(models.data, now);
  return (
    <section>
      {head}
      {stale ? (
        <Notice tone="warn" className="mb-2">
          Risultati fermi al {dmHm(models.data.generated)}: la corsa notturna non ne ha prodotti di nuovi.
        </Notice>
      ) : null}
      {signals.length === 0 ? (
        <Notice>Il riepilogo dei modelli non contiene segnali.</Notice>
      ) : (
        <ul className="border-b border-line">{signals.map((s) => <SignalRow key={s.id} signal={s} />)}</ul>
      )}
    </section>
  );
}

const modelsMeta = (models: Loaded<BayesSummary>) =>
  models.data?.generated ? <span>modelli del <span className="num">{dmHm(models.data.generated)}</span></span> : null;

// ── scheda della dashboard ───────────────────────────────────────────────────

export function DecisionCard({ draggable, phone }: { draggable?: boolean; phone?: boolean }) {
  const { tiles, models, now } = useDecision();
  return (
    <Card label="Decisione" className={phone ? undefined : 'h-full'}>
      <CardBar icon={Target} title="Decisione" draggable={draggable} meta={modelsMeta(models)}
        action={<IconLink icon={Maximize2} label="Apri la decisione a tutta pagina" href="#/decisione" />} />
      <div className={cx('flex min-h-0 flex-1 flex-col gap-4 p-3', !phone && 'overflow-y-auto')}>
        <Tiles tiles={tiles} />
        <Signals models={models} now={now} />
      </div>
    </Card>
  );
}

// ── pagina ───────────────────────────────────────────────────────────────────

export function DecisionPage({ phone }: { phone: boolean }) {
  const { tiles, models, now } = useDecision();
  return (
    <div className="flex h-full flex-col">
      <PageBar phone={phone} back={phone ? '#/portafoglio' : '#/'} backLabel={phone ? 'Portafoglio' : 'Dashboard'} title="Decisione"
        right={phone ? null : <span className="text-14 text-t2">{modelsMeta(models)}</span>} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-[1100px] flex-col gap-4 p-3">
          <Tiles tiles={tiles} wide={!phone} />
          <Card label="Segnali dei modelli">
            <div className="p-4"><Signals models={models} now={now} /></div>
          </Card>
          <Notice>
            I segnali riportano i numeri dei modelli del progetto Bayesian, con il modello da cui vengono. Ogni riga apre la pagina
            che li spiega nella sezione Esami.
          </Notice>
        </div>
      </div>
    </div>
  );
}
