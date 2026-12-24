import { clsx } from 'clsx';
import { GraduationCap } from 'lucide-react';
import { useJson, when, nextRun, day, type Load, type Summary, type PipelineStatus } from './data';
import { Notice, Loading, Tabs } from './ui';
import { Overview } from './Overview';
import { AssetView } from './AssetView';
import { ModelsView } from './ModelsView';
import { DecisionView } from './DecisionView';
import { JprView } from './JprView';
import { PbfView } from './PbfView';
import { SectionBoundary } from '../components/SectionBoundary';
import { NetSection, summaryLine, serviceStopped, isFailed, isWaiting } from './net/NetSection';
import { COURSES, courseOf } from './net/registry';
import type { NetStatus } from './net/types';

// Sezione Progetti d'esame: pagina separata dalla dashboard (#/esami/...). In testa i quattro corsi.
// Bayesian e PBF sono di sola lettura: #/esami/<progetto>/<scheda>[/<asset>], per esempio
// #/esami/bayesian/asset/BTC. Network Analysis e Social Media hanno più progetti per corso:
// #/esami/<na|smwa>/<numero>/<scheda>[/<elemento>], con i soli inserimenti descritti in net/Panels.

const REFRESH = 10 * 60 * 1000;          // i file cambiano una volta al giorno; la pagina può restare aperta

type Props = { route: string[]; go: (path: string) => void; phone?: boolean };

const PROJECTS = [
  { id: 'bayesian', name: 'Bayesian Econometrics' },
  { id: 'pbf', name: 'Predictive Business and Finance' },
] as const;

const TABS = [
  { id: 'panoramica', label: 'Panoramica' },
  { id: 'asset', label: 'Asset' },
  { id: 'modelli', label: 'Modelli' },
  { id: 'pac', label: 'Decisione PAC' },
  { id: 'jpr', label: 'Replica JPR' },
] as const;
type TabId = (typeof TABS)[number]['id'];

const ServiceStatus = ({ load }: { load: Load<PipelineStatus> }) => {
  if (load.state === 'loading') return null;
  if (load.state !== 'ok') {
    return <span className="text-[10px] text-[#ffb800]">{load.state === 'missing' ? 'nessuna esecuzione completata finora' : load.message}</span>;
  }
  const s = load.data;
  const next = nextRun(s.last_end);
  return (
    <div className="text-[10px] leading-relaxed text-[#8a8a8a] md:text-right">
      <span className="inline-flex items-center gap-1.5">
        <span className={clsx('h-1.5 w-1.5 rounded-full', s.ok ? 'bg-neoGreen' : 'bg-[#ff3e3e]')} />
        ultima esecuzione {when(s.last_end)} <b className={s.ok ? 'text-neoGreen' : 'text-[#ff3e3e]'}>{s.ok ? 'riuscita' : 'fallita'}</b>
      </span>
      {next && <div>prossima {when(next)}</div>}
    </div>
  );
};

// stato del servizio exam-networks, per i corsi con più progetti
const NetServiceStatus = ({ load }: { load: Load<NetStatus> }) => {
  if (load.state === 'loading') return null;
  if (load.state !== 'ok') {
    return <span className="text-[10px] text-[#ffb800]">{load.state === 'missing' ? 'nessuna esecuzione completata finora' : load.message}</span>;
  }
  const steps = Array.isArray(load.data.steps) ? load.data.steps : [];
  const failed = steps.filter(isFailed).length;
  const waiting = steps.filter(isWaiting).length;
  const done = steps.filter((s) => s.ok === true).length;
  const running = steps.filter((s) => s.running);
  const stopped = serviceStopped(load);
  const next = steps.map((s) => s.next).filter((x): x is string => !!x).sort()[0];
  return (
    <div className="text-[10px] leading-relaxed text-[#8a8a8a] md:text-right">
      <span className="inline-flex items-center gap-1.5">
        <span className={clsx('h-1.5 w-1.5 rounded-full', stopped || (waiting && !failed) ? 'bg-[#ffb800]' : failed ? 'bg-[#ff3e3e]' : 'bg-neoGreen')} />
        {stopped ? <span>servizio fermo dal {when(load.data.updated)}</span>
          : <span>passi riusciti <b className={failed ? 'text-[#ff3e3e]' : 'text-neoGreen'}>{done} su {steps.length}</b>{failed ? `, falliti ${failed}` : ''}{waiting ? `, in attesa ${waiting}` : ''}</span>}
      </span>
      <div>{running.length ? `in corso: ${running.map((s) => s.title).join(', ')}` : next ? `prossima esecuzione ${when(next)}` : ''}</div>
    </div>
  );
};

const projectLine = (load: Load<Summary>) => {
  if (load.state === 'loading') return { dot: 'bg-[#444]', text: 'caricamento' };
  if (load.state === 'missing') return { dot: 'bg-[#444]', text: 'nessun risultato ancora' };
  if (load.state === 'error') return { dot: 'bg-[#ff3e3e]', text: 'errore nel caricamento' };
  const a = load.data.assets;
  const last = a.map((x) => x.data_through).sort().pop();
  return { dot: 'bg-neoGreen', text: `${a.length} asset · dati al ${day(last)}` };
};

export default function ExamSection({ route, go }: Props) {
  const course = courseOf(route[0]);
  const project = route[0] === 'pbf' ? 'pbf' : 'bayesian';
  const bayes = useJson<Summary>('/api/exam/bayesian/summary', { refreshMs: REFRESH });
  const pbf = useJson<Summary>('/api/exam/pbf/summary', { refreshMs: REFRESH });
  const status = useJson<PipelineStatus>('/api/exam/status', { refreshMs: REFRESH });
  const net = useJson<NetStatus>('/api/exam/net/status', { refreshMs: course ? 15 * 1000 : REFRESH });
  const loads = { bayesian: bayes, pbf };

  const tab: TabId = (TABS.find((t) => t.id === route[1])?.id) || 'panoramica';
  const sub = (path: string) => go(`${project}/${path}`);

  return (
    <div className="font-mono text-white p-2 max-md:p-1 pb-8 space-y-4">
      <header className="flex items-start justify-between gap-4 max-md:flex-col max-md:gap-3 border-b border-white/5 pb-4">
        <div className="flex items-center gap-4 max-md:gap-3 min-w-0">
          <div className="p-3 max-md:p-2 bg-neoGreen/10 border border-neoGreen/30 shrink-0">
            <GraduationCap className="text-neoGreen" size={24} />
          </div>
          <div className="min-w-0">
            <h1 className="text-xl max-md:text-base font-bold tracking-tight text-white uppercase">Progetti d'esame</h1>
            <p className="text-[10px] text-[#606060] font-bold uppercase tracking-[0.2em] max-md:tracking-[0.1em]">
              {course ? 'Nessun ordine · dati aggiornati ogni notte' : 'Sola lettura · nessun ordine · modelli aggiornati ogni giorno'}
            </p>
          </div>
        </div>
        {course ? <NetServiceStatus load={net} /> : <ServiceStatus load={status} />}
      </header>

      {!course && status.state === 'ok' && !status.data.ok && (
        <Notice tone="error" text={<>L'ultima esecuzione del servizio exam-projects ({when(status.data.last_end)}) è fallita: i numeri sotto sono quelli
          dell'ultima esecuzione riuscita. Registro sul server: volume exam-data, file <code>{status.data.log}</code>.</>} />
      )}

      <nav className="grid grid-cols-4 max-xl:grid-cols-2 max-md:grid-cols-1 gap-2" aria-label="Corsi">
        {PROJECTS.map((p) => {
          const line = projectLine(loads[p.id]);
          const active = !course && project === p.id;
          return (
            <button key={p.id} type="button" onClick={() => go(p.id)} aria-current={active ? 'page' : undefined}
              className={clsx('text-left px-4 py-3 border transition-colors',
                active ? 'border-neoGreen/50 bg-neoGreen/[0.06]' : 'border-[#1a1a1a] bg-[#0d0d0d] hover:border-white/20')}>
              <div className={clsx('text-[11px] font-bold uppercase tracking-[0.18em]', active ? 'text-neoGreen' : 'text-[#bdbdbd]')}>{p.name}</div>
              <div className="mt-1 flex items-center gap-2 text-[10px] text-[#7a7a7a]">
                <span className={clsx('h-1.5 w-1.5 rounded-full', line.dot)} />{line.text}
              </div>
            </button>
          );
        })}
        {COURSES.map((c) => {
          const line = summaryLine(net, c.projects.map((p) => p.id));
          const active = course?.id === c.id;
          return (
            <button key={c.id} type="button" onClick={() => go(c.id)} aria-current={active ? 'page' : undefined}
              className={clsx('text-left px-4 py-3 border transition-colors',
                active ? 'border-neoGreen/50 bg-neoGreen/[0.06]' : 'border-[#1a1a1a] bg-[#0d0d0d] hover:border-white/20')}>
              <div className={clsx('text-[11px] font-bold uppercase tracking-[0.18em]', active ? 'text-neoGreen' : 'text-[#bdbdbd]')}>{c.name}</div>
              <div className="mt-1 flex items-center gap-2 text-[10px] text-[#7a7a7a]">
                <span className={clsx('h-1.5 w-1.5 rounded-full', line.dot)} />{line.text}
              </div>
            </button>
          );
        })}
      </nav>

      {course ? (
        <SectionBoundary name={course.name} resetKey={route.join('/')}>
          <NetSection course={course} route={route.slice(1)} go={(path) => go(`${course.id}/${path}`)} status={net} />
        </SectionBoundary>
      ) : project === 'pbf' ? <SectionBoundary name="Scheda PBF" resetKey={route.join('/')}><PbfView load={pbf} /></SectionBoundary> : (
        <>
          <Tabs tabs={TABS.map((t) => ({ id: t.id, label: t.label }))} active={tab}
            onChange={(t) => sub(t === 'asset' && route[2] ? `asset/${route[2]}` : t)} />
          {bayes.state === 'loading' && <Loading />}
          {bayes.state === 'missing' && (
            <Notice text={<>Il servizio exam-projects non ha ancora prodotto i risultati del progetto. Alla prima esecuzione ricostruisce lo
              storico e la valutazione fuori campione, che richiedono alcune ore; poi l'aggiornamento è giornaliero.</>} />
          )}
          {bayes.state === 'error' && <Notice tone="error" text={bayes.message} />}
          {bayes.state === 'ok' && !(Array.isArray(bayes.data.assets) && bayes.data.assets.length > 0) && (
            <Notice tone="error" text="Il file dei risultati (bayesian/output/ugt/summary.json) non contiene asset: va controllato il registro del servizio exam-projects." />
          )}
          {bayes.state === 'ok' && Array.isArray(bayes.data.assets) && bayes.data.assets.length > 0 && (
            // un errore in una scheda (per esempio un file scritto da una versione diversa del servizio)
            // resta nella scheda: intestazione, progetti e schede restano utilizzabili
            <SectionBoundary name={`Scheda ${TABS.find((t) => t.id === tab)?.label}`} resetKey={route.join('/')}>
              {tab === 'panoramica' && <Overview summary={bayes.data} open={(a) => sub(`asset/${a}`)} goTab={sub} />}
              {tab === 'asset' && <AssetView summary={bayes.data} asset={route[2]} select={(a) => sub(`asset/${a}`)} />}
              {tab === 'modelli' && <ModelsView summary={bayes.data} open={(a) => sub(`asset/${a}`)} />}
              {tab === 'pac' && <DecisionView summary={bayes.data} />}
              {tab === 'jpr' && <JprView jpr={bayes.data.jpr} />}
            </SectionBoundary>
          )}
        </>
      )}
    </div>
  );
}
