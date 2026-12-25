import { useEffect, useState, type ReactNode } from 'react';
import { ArrowLeft, ChevronRight, LayoutGrid, TriangleAlert } from 'lucide-react';
import { Card, Empty, Failure, PageBar, cx } from '../components/ui';
import { SectionBoundary } from '../components/SectionBoundary';
import { dmHm, dmyHm } from '../lib/format';
import { useSystem } from '../lib/system';
import { useJson, nextRun, when, type Load, type PipelineStatus, type Summary } from './data';
import { clockOrDay, nextUpdate, projectRows, type ProjectRow } from './landing';
import { ProjectPage } from './Project';
import { Loading, Notice } from './ui';
import { Overview } from './Overview';
import { AssetView } from './AssetView';
import { ModelsView } from './ModelsView';
import { DecisionView } from './DecisionView';
import { JprView } from './JprView';
import { PbfView } from './PbfView';
import { NetProject } from './net/NetSection';
import { SINGLES, courseOf } from './net/registry';
import type { NetStatus } from './net/types';

// Sezione Esami. A sinistra l'elenco di tutti i progetti, corso per corso; a destra la pagina
// d'ingresso con l'ultimo risultato di ciascuno (#/esami) oppure la pagina di un progetto:
//   #/esami/bayesian/<scheda>[/<asset>]   #/esami/pbf
//   #/esami/<na|smwa>/<numero>/<scheda>[/<elemento>]
// Sul telefono l'elenco è la prima schermata e il progetto si apre sopra, con il ritorno in alto.
// Bayesian e PBF sono di sola lettura; nei progetti di rete i soli inserimenti sono quelli di
// net/Panels.

const MINUTE = 60 * 1000;
const REFRESH = 5 * MINUTE;              // i file cambiano una volta al giorno; la pagina può restare aperta

type Props = { route: string[]; go: (path: string) => void; phone?: boolean };

type Group = { course: string; rows: ProjectRow[] };

// ── barra laterale ───────────────────────────────────────────────────────────

const sideItem = 'flex min-h-[36px] items-center gap-2 rounded px-2.5 py-1.5 text-14 transition-colors';
const sideState = (on: boolean) => (on ? 'bg-accent-bg font-medium text-accent' : 'text-t2 hover:bg-s2 hover:text-t1');

function Sidebar({ groups, current }: { groups: Group[]; current: string | null }) {
  return (
    <nav aria-label="Progetti d'esame" className="flex w-[286px] shrink-0 flex-col gap-4 overflow-y-auto border-r border-line bg-bg p-2.5 max-[1099px]:hidden">
      <a href="#/esami" aria-current={current === null ? 'page' : undefined} className={cx(sideItem, sideState(current === null))}>
        <LayoutGrid size={16} className="shrink-0" aria-hidden />
        Tutti i progetti
      </a>
      {groups.map((g) => (
        <div key={g.course} className="flex flex-col gap-0.5">
          <h2 className="px-2.5 pb-1 text-12 font-semibold text-t1">{g.course}</h2>
          {g.rows.map((r) => (
            <a key={r.id} href={`#/esami/${r.path}`} aria-current={current === r.id ? 'page' : undefined} className={cx(sideItem, sideState(current === r.id))}>
              <span className="min-w-0 flex-1">{r.title}</span>
              {r.state === 'failed' || r.state === 'error' ? (
                <TriangleAlert size={16} className="shrink-0 text-warn" role="img" aria-label="Da controllare" />
              ) : r.state === 'none' ? (
                <span className="shrink-0 text-12 text-t3">in arrivo</span>
              ) : null}
            </a>
          ))}
        </div>
      ))}
    </nav>
  );
}

// ── pagina d'ingresso ────────────────────────────────────────────────────────

/** La riga "Ultimo risultato": in ambra con il triangolo se qualcosa è fallito, in grigio se non c'è ancora. */
function Result({ row, className, quiet }: { row: ProjectRow; className?: string; /** sotto un titolo: in grigio */ quiet?: boolean }) {
  const alert = row.state === 'failed' || row.state === 'error';
  return (
    <div className={cx('min-w-0', className)}>
      <p className={cx('flex items-start gap-2', alert ? 'text-warn' : row.state === 'ok' && !quiet ? 'text-t1' : row.state === 'ok' || row.state === 'waiting' ? 'text-t2' : 'text-t3')}>
        {alert ? <TriangleAlert size={16} className="mt-0.5 shrink-0" aria-hidden /> : null}
        <span className="min-w-0 break-words">{row.result}</span>
      </p>
      {row.aside ? <p className="text-12 text-t3">{row.aside}</p> : null}
    </div>
  );
}

const count = (groups: Group[]) => groups.reduce((n, g) => n + g.rows.length, 0);
const COLS = 'grid grid-cols-[minmax(0,5fr)_minmax(0,4fr)_64px_16px] items-center gap-x-5';

function Landing({ groups, next }: { groups: Group[]; next: string | null }) {
  return (
    <div className="flex flex-col gap-3 px-5 pb-6 pt-4">
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-1">
        <div>
          <h1 className="text-20 font-semibold text-t1">Progetti d'esame</h1>
          <p className="text-14 text-t2">{count(groups)} progetti in {groups.length} corsi, con l'ultimo risultato di ciascuno</p>
        </div>
        {next ? <p className="text-12 text-t3">prossimo aggiornamento <span className="num text-t2">{dmHm(next)}</span></p> : null}
      </header>
      <Card>
        {groups.map((g, i) => (
          <section key={g.course} aria-label={g.course}>
            <div className={cx(COLS, 'min-h-[36px] border-b border-line bg-s2 px-4 py-1.5', i > 0 && 'border-t-0')}>
              <h2 className="text-14 font-semibold text-t1">{g.course}</h2>
              {i === 0 ? <span className="text-12 text-t3">Ultimo risultato</span> : <span />}
              {i === 0 ? <span className="text-right text-12 text-t3">Aggiornato</span> : <span />}
              <span />
            </div>
            {g.rows.map((r) => (
              <a key={r.id} href={`#/esami/${r.path}`} className={cx(COLS, 'focus-inset min-h-[65px] border-b border-line px-4 py-2.5 transition-colors last:border-b-0 hover:bg-s2')}>
                <div className="min-w-0">
                  <p className="text-14 font-semibold text-t1">{r.title}</p>
                  {/* al più due righe: la domanda per intero è nella pagina del progetto */}
                  <p className="line-clamp-2 text-12 text-t2" title={r.question}>{r.question}</p>
                </div>
                <Result row={r} className="text-14" />
                <span className="num text-right text-12 text-t2">{clockOrDay(r.updated) ?? <span aria-label="nessun risultato">–</span>}</span>
                <ChevronRight size={16} className="text-t3" aria-hidden />
              </a>
            ))}
          </section>
        ))}
      </Card>
    </div>
  );
}

function PhoneList({ groups }: { groups: Group[] }) {
  return (
    <div className="flex flex-col">
      <h1 className="sr-only">Progetti d'esame</h1>
      {groups.map((g) => (
        <section key={g.course} aria-label={g.course}>
          <h2 className="border-b border-line bg-s2 px-4 py-2 text-12 font-semibold text-t2">{g.course}</h2>
          {g.rows.map((r) => (
            <a key={r.id} href={`#/esami/${r.path}`} className="focus-inset flex min-h-[64px] items-center gap-3 border-b border-line px-4 py-3">
              <div className="min-w-0 flex-1">
                <p className="text-16 font-semibold text-t1">{r.title}</p>
                <Result row={r} className="text-14" quiet />
              </div>
              <ChevronRight size={20} className="shrink-0 text-t3" aria-hidden />
            </a>
          ))}
        </section>
      ))}
    </div>
  );
}

// ── Bayesian e PBF ───────────────────────────────────────────────────────────

/** Lo stato del servizio exam-projects in una riga, e ciò che la riga apre. */
function pipelineLine(status: Load<PipelineStatus>): { line: string | null; warn: boolean } {
  if (status.state === 'loading') return { line: null, warn: false };
  if (status.state === 'missing') return { line: 'nessuna esecuzione completata finora', warn: false };
  if (status.state === 'error') return { line: status.message, warn: true };
  return status.data.ok ? { line: 'ultima esecuzione riuscita', warn: false } : { line: 'ultima esecuzione fallita', warn: true };
}

function PipelineDetails({ status, generated }: { status: Load<PipelineStatus>; generated: string | null }) {
  if (status.state !== 'ok') return null;
  const s = status.data;
  const next = nextRun(new Date().toISOString());
  const rows: [string, ReactNode][] = [
    ['Ultima esecuzione', <>iniziata il {when(s.last_start)}, finita il {when(s.last_end)}: {s.ok ? 'riuscita' : 'fallita'}</>],
    ['File dei risultati', generated ? <>scritto il {dmyHm(generated)}</> : 'non ancora scritto'],
    ['Prossima esecuzione', next ? when(next) : 'non in programma'],
    ['Registro sul server', <>volume exam-data, file <code className="num text-t1">{s.log}</code></>],
  ];
  return (
    <Card className="px-3 py-2">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-14">
        {rows.map(([k, v]) => [<dt key={`${k}k`} className="text-t3">{k}</dt>, <dd key={`${k}v`} className="text-t2">{v}</dd>])}
      </dl>
    </Card>
  );
}

function BayesProject({ route, go, phone, bayes, status }: Props & { bayes: Load<Summary>; status: Load<PipelineStatus> }) {
  const def = SINGLES[0];
  const tab = def.tabs.find((t) => t.id === route[1])?.id || 'panoramica';
  const sub = (path: string) => go(`bayesian/${path}`);
  const asset = route[1] === 'asset' ? route[2] : undefined;
  // la scheda Asset ricorda l'asset aperto: tornandoci dalle altre schede si ritrova quello
  const [kept, setKept] = useState(asset);
  useEffect(() => { if (asset) setKept(asset); }, [asset]);
  const { line, warn } = pipelineLine(status);
  const data = bayes.state === 'ok' ? bayes.data : null;
  const hasAssets = !!data && Array.isArray(data.assets) && data.assets.length > 0;
  return (
    <ProjectPage course={def.course} title={def.title} question={def.question} phone={phone}
      updated={data?.generated ?? null} line={line} warn={warn}
      details={<PipelineDetails status={status} generated={data?.generated ?? null} />}
      tabs={def.tabs.map((t) => ({ ...t, href: `#/esami/bayesian/${t.id === 'asset' && kept ? `asset/${encodeURIComponent(kept)}` : t.id}` }))} tab={tab}>
      {status.state === 'ok' && !status.data.ok && (
        <Notice text={<>L'ultima esecuzione del servizio exam-projects ({when(status.data.last_end)}) è fallita: i numeri sotto sono quelli
          dell'ultima esecuzione riuscita. Registro sul server: volume exam-data, file <code className="num">{status.data.log}</code>.</>} />
      )}
      {bayes.state === 'loading' && <Loading />}
      {bayes.state === 'missing' && (
        <Notice text={<>Il servizio exam-projects non ha ancora prodotto i risultati del progetto. Alla prima esecuzione ricostruisce lo
          storico e la valutazione fuori campione, che richiedono alcune ore; poi l'aggiornamento è giornaliero.</>} />
      )}
      {bayes.state === 'error' && <Notice tone="error" text={bayes.message} />}
      {data && !hasAssets && (
        <Notice tone="error" text="Il file dei risultati (bayesian/output/ugt/summary.json) non contiene asset: va controllato il registro del servizio exam-projects." />
      )}
      {data && hasAssets && (
        // un errore in una scheda (per esempio un file scritto da una versione diversa del servizio)
        // resta nella scheda: l'elenco dei progetti e le altre schede restano utilizzabili
        <SectionBoundary name={`Scheda ${def.tabs.find((t) => t.id === tab)?.label}`} resetKey={route.join('/')}>
          {tab === 'panoramica' && <Overview summary={data} />}
          {tab === 'asset' && <AssetView summary={data} asset={asset} select={(a) => sub(`asset/${a}`)} />}
          {tab === 'modelli' && <ModelsView summary={data} />}
          {tab === 'pac' && <DecisionView summary={data} />}
          {tab === 'jpr' && <JprView jpr={data.jpr} />}
        </SectionBoundary>
      )}
    </ProjectPage>
  );
}

function PbfProject({ phone, pbf }: { phone?: boolean; pbf: Load<Summary> }) {
  const def = SINGLES[1];
  return (
    <ProjectPage course={def.course} title={def.title} question={def.question} phone={phone}
      updated={pbf.state === 'ok' ? pbf.data.generated : null}>
      <SectionBoundary name="Scheda PBF" resetKey="pbf"><PbfView load={pbf} /></SectionBoundary>
    </ProjectPage>
  );
}

// ── sezione ──────────────────────────────────────────────────────────────────

export default function ExamSection({ route, go, phone }: Props) {
  const course = courseOf(route[0]);
  const bayes = useJson<Summary>('/api/exam/bayesian/summary', { refreshMs: REFRESH });
  const pbf = useJson<Summary>('/api/exam/pbf/summary', { refreshMs: REFRESH });
  const status = useJson<PipelineStatus>('/api/exam/status', { refreshMs: MINUTE });
  // dentro un progetto di rete lo stato dei passi si rilegge spesso: dopo un inserimento parte un ricalcolo
  const net = useJson<NetStatus>('/api/exam/net/status', { refreshMs: course ? 15 * 1000 : MINUTE });
  const { widget } = useSystem();

  const groups = projectRows({ bayes, pbf, status, net });
  const netProject = course ? (course.projects.find((p) => String(p.n) === route[1]) || course.projects[0]) : null;
  const current = route.length === 0 ? null : netProject ? netProject.id : route[0] === 'pbf' ? 'pbf' : route[0] === 'bayesian' ? 'bayesian' : '';

  // con il server che non risponde nessun numero letto prima resta in vista: al posto della pagina c'è l'errore
  const down = widget.error?.kind === 'unreachable' || [bayes, pbf, status, net].some((l) => l.state === 'error' && l.unreachable);

  let page: ReactNode;
  if (down) {
    page = <Failure error={widget.error} message="Il server non risponde: i risultati dei progetti non si possono leggere." onRetry={widget.reload} />;
  } else if (route.length === 0) {
    page = phone ? <PhoneList groups={groups} /> : <Landing groups={groups} next={nextUpdate(net)} />;
  } else if (course && netProject) {
    page = (
      <SectionBoundary name={course.name} resetKey={route.join('/')}>
        <NetProject course={course} project={netProject} route={route.slice(2)} phone={phone}
          go={(path) => go(`${course.id}/${netProject.n}${path ? `/${path}` : ''}`)} status={net} />
      </SectionBoundary>
    );
  } else if (route[0] === 'pbf') {
    page = <PbfProject phone={phone} pbf={pbf} />;
  } else if (route[0] === 'bayesian') {
    page = <BayesProject route={route} go={go} phone={phone} bayes={bayes} status={status} />;
  } else {
    page = (
      <Empty title="Progetto non trovato">
        A questo indirizzo non c'è nessun progetto. <a href="#/esami" className="text-accent underline">Tutti i progetti</a>.
      </Empty>
    );
  }

  if (phone) {
    // le pagine dei progetti hanno la loro barra con il ritorno; qui la si aggiunge a ciò che le sostituisce
    const bare = route.length > 0 && (down || current === '');
    return (
      <div className="flex flex-col">
        {bare ? <PageBar phone back="#/esami" backLabel="Esami" title="Esami" /> : null}
        {page}
      </div>
    );
  }
  // Tra il telefono e i 1100 px la barra laterale toglierebbe alle tabelle un terzo della larghezza: lì
  // non c'è, e sopra il progetto sta il ritorno all'elenco, come sul telefono.
  return (
    <div className="flex min-h-0 flex-1">
      <Sidebar groups={down ? groups.map((g) => ({ ...g, rows: g.rows.map((r) => ({ ...r, state: 'loading' as const })) })) : groups} current={current} />
      <div className="flex min-w-0 flex-1 flex-col overflow-y-auto">
        {route.length > 0 ? (
          <a href="#/esami" className="mx-5 mt-3 inline-flex h-8 w-fit shrink-0 items-center gap-2 rounded pr-2 text-14 font-medium text-t1 hover:text-accent min-[1100px]:hidden">
            <ArrowLeft size={16} aria-hidden />
            Tutti i progetti
          </a>
        ) : null}
        {page}
      </div>
    </div>
  );
}
