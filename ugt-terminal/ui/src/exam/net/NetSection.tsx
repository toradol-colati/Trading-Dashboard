import { useEffect, useMemo, useRef, useState } from 'react';
import { clsx } from 'clsx';
import { ChevronDown, ChevronRight, Loader2, Search } from 'lucide-react';
import { useJson, day, when, type Load } from '../data';
import { Notice, Loading, Tabs, Chips } from '../ui';
import { SectionBoundary } from '../../components/SectionBoundary';
import { Blocks } from './Blocks';
import { PositionsPanel, CandidatesPanel, ControlPanel, LinksPanel, ForecastsPanel, TokensPanel, type PanelProps } from './Panels';
import type { CourseDef, ProjectDef } from './registry';
import type { ItemFile, NetStatus, Picker, StepStatus, TabFile } from './types';

// Progetti di Network Analysis e di Social Media and Web Analytics: progetti del corso, schede,
// stato dei passi del servizio exam-networks. Le schede sono file scritti dal servizio; i soli
// inserimenti sono posizioni, ETF candidati, file degli emittenti, previsioni lette e token da seguire.

const REFRESH = 5 * 60 * 1000;
const STALE_MS = 5 * 60 * 1000;          // il servizio riscrive lo stato ogni minuto

export type Pending = { kind: string; version: number; since: number };

// --------------------------------------------------------------------------------------------
// stato
// --------------------------------------------------------------------------------------------
// I passi di un progetto, più i passi comuni che uno di essi segue (la lettura di notizie e posizioni
// dalla UGT): un loro guasto lascia il progetto sui dati vecchi, e va detto nella sua pagina.
export const stepsOf = (status: Load<NetStatus>, projects: readonly string[]) => {
  if (status.state !== 'ok' || !Array.isArray(status.data.steps)) return [];
  const all = status.data.steps;
  const followed = new Set(all.filter((s) => projects.includes(s.project))
    .flatMap((s) => (s.triggers || []).filter((t) => t.startsWith('step:')).map((t) => t.slice(5))));
  return all.filter((s) => projects.includes(s.project) || (s.project === 'common' && followed.has(s.name)));
};

// Un passo non riuscito è fallito, oppure è in attesa di qualcosa che non può procurarsi da solo
export const isWaiting = (s: StepStatus) => s.ok === false && s.waits === true;
export const isFailed = (s: StepStatus) => s.ok === false && s.waits !== true;

export const serviceStopped = (status: Load<NetStatus>) => {
  if (status.state !== 'ok') return false;
  const t = new Date(status.data.updated).getTime();
  return Number.isFinite(t) && Date.now() - t > STALE_MS;
};

export function summaryLine(status: Load<NetStatus>, projects: readonly string[]) {
  if (status.state === 'loading') return { dot: 'bg-[#444]', text: 'caricamento' };
  if (status.state === 'missing') return { dot: 'bg-[#444]', text: 'nessun risultato ancora' };
  if (status.state === 'error') return { dot: 'bg-[#ff3e3e]', text: 'stato non leggibile' };
  const steps = stepsOf(status, projects);
  const failed = steps.filter(isFailed);
  const waiting = steps.filter(isWaiting);
  // «aggiornato» vale per i passi dei progetti: la sola lettura comune di notizie e posizioni non è un risultato
  const done = steps.filter((s) => s.last_ok && projects.includes(s.project)).map((s) => s.last_ok as string).sort();
  if (serviceStopped(status)) return { dot: 'bg-[#ffb800]', text: `servizio fermo dal ${when(status.data.updated)}` };
  if (failed.length) return { dot: 'bg-[#ff3e3e]', text: `${failed.length} ${failed.length === 1 ? 'passo fallito' : 'passi falliti'} su ${steps.length}` };
  if (steps.some((s) => s.running)) return { dot: 'bg-cyberBlue animate-pulse', text: 'aggiornamento in corso' };
  if (waiting.length) return { dot: 'bg-[#ffb800]', text: `${waiting.length} ${waiting.length === 1 ? 'passo in attesa' : 'passi in attesa'} su ${steps.length}` };
  if (!done.length) return { dot: 'bg-[#444]', text: 'nessun risultato ancora' };
  return { dot: 'bg-neoGreen', text: `${projects.length} progetti · aggiornato ${when(done[done.length - 1])}` };
}

const StepDot = ({ s }: { s: StepStatus }) => (
  <span className={clsx('block h-1.5 w-1.5 rounded-full shrink-0', s.running ? 'bg-cyberBlue animate-pulse' : isWaiting(s) ? 'bg-[#ffb800]' : s.ok === false ? 'bg-[#ff3e3e]' : s.last_ok ? 'bg-neoGreen' : 'bg-[#444]')} />
);

const StepList = ({ steps, all }: { steps: StepStatus[]; all: StepStatus[] }) => {
  const [open, setOpen] = useState(false);
  if (!steps.length) return null;
  // un passo senza un orario suo riparte quando cambia il passo che segue: lo si dice con il nome di quello
  const follows = (s: StepStatus) => (s.triggers || []).filter((t) => t.startsWith('step:'))
    .map((t) => all.find((x) => x.name === t.slice(5))?.title).filter((x): x is string => !!x);
  return (
    <div className="text-[10px] text-[#8a8a8a]">
      <button type="button" onClick={() => setOpen(!open)} className="inline-flex items-center gap-1.5 uppercase tracking-[0.15em] font-bold hover:text-white">
        {open ? <ChevronDown size={11} /> : <ChevronRight size={11} />} Stato dei passi
        <span className="inline-flex items-center gap-1 ml-1">{steps.map((s) => <StepDot key={s.name} s={s} />)}</span>
      </button>
      {open && (
        <ul className="mt-2 space-y-1.5 leading-relaxed">
          {steps.map((s) => (
            <li key={s.name} className="flex gap-2 items-start">
              <span className="mt-[5px] shrink-0"><StepDot s={s} /></span>
              <span className="min-w-0">
                <b className="text-[#c9c9c9]">{s.title}</b>{' '}
                {s.running ? <span className="text-cyberBlue">in corso dal {when(s.start)}</span>
                  : isWaiting(s) ? <span className="text-[#e8cf8a]">in attesa dal {when(s.end)}: {s.message}{s.last_ok ? ` · ultimo risultato valido del ${when(s.last_ok)}` : ''}</span>
                  : s.ok === false ? <span className="text-[#ff8a8a]">fallito il {when(s.end)}: {s.message}{s.last_ok ? ` · ultimo risultato valido del ${when(s.last_ok)}` : ' · nessun risultato valido finora'}</span>
                    : s.last_ok ? <span>{s.message} · {when(s.last_ok)}{s.data_through ? ` · dati al ${day(s.data_through)}` : ''}</span>
                      : <span>mai eseguito</span>}
                {!s.running && !isWaiting(s) && s.next && <span className="text-[#606060]"> · {s.ok === false ? `nuovo tentativo ${when(s.next)}`
                  : `prossimo ${when(s.next)}${s.period === 'weekly' ? ' (settimanale)' : ''}`}</span>}
                {!s.running && s.period === 'after' && follows(s).length > 0 && (
                  <span className="text-[#606060]"> · riparte dopo {follows(s).map((x) => `«${x}»`).join(', ')}</span>)}
                {s.ok === false && !s.running && (s.warnings || []).length > 0 && <span className="block text-[#606060]">Avvisi dell'ultimo risultato valido:</span>}
                {(s.warnings || []).map((w, i) => <span key={i} className="block text-[#e8cf8a]">{w}</span>)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

// --------------------------------------------------------------------------------------------
// scelta di un elemento
// --------------------------------------------------------------------------------------------
const PickerBox = ({ picker, value, onPick }: { picker: Picker; value: string | null; onPick: (id: string) => void }) => {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const items = Array.isArray(picker.items) ? picker.items : [];
  const current = items.find((i) => i.id === value);
  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    const m = q ? items.filter((i) => i.id.toLowerCase().includes(q) || i.label.toLowerCase().includes(q)) : items;
    return m.slice(0, 60);
  }, [items, query]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);
  return (
    <div ref={box} className="relative w-[28rem] max-w-full">
      <label className="text-[9px] font-bold uppercase tracking-[0.2em] text-[#606060]">{picker.label}</label>
      <div className="mt-1 flex items-center gap-2 border border-white/10 bg-black/40 px-2 py-1.5 focus-within:border-neoGreen/50">
        <Search size={12} className="text-[#606060] shrink-0" />
        <input value={open ? query : (current?.label ?? '')} placeholder={picker.placeholder || 'Cerca'}
          onFocus={() => { setOpen(true); setQuery(''); }} onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
          onKeyDown={(e) => { if (e.key === 'Enter' && matches[0]) { onPick(matches[0].id); setOpen(false); (e.target as HTMLInputElement).blur(); } if (e.key === 'Escape') setOpen(false); }}
          className="bg-transparent outline-none text-[12px] text-white placeholder:text-[#555] w-full min-w-0" />
        <span className="text-[9px] text-[#606060] whitespace-nowrap">{items.length}</span>
      </div>
      {open && (
        <ul className="absolute z-20 mt-1 max-h-72 w-full overflow-y-auto border border-white/15 bg-[#0a0a0a] shadow-xl">
          {matches.length === 0 && <li className="px-3 py-2 text-[11px] text-[#8a8a8a]">{picker.empty || 'Nessun risultato.'}</li>}
          {matches.map((i) => (
            <li key={i.id}>
              <button type="button" onClick={() => { onPick(i.id); setOpen(false); }}
                className={clsx('w-full text-left px-3 py-1.5 text-[11px] hover:bg-white/[0.06] flex justify-between gap-3', i.id === value ? 'text-neoGreen' : 'text-[#c9c9c9]')}>
                <span className="truncate">{i.label}</span>
                {i.sub && <span className="text-[#707070] whitespace-nowrap">{i.sub}</span>}
              </button>
            </li>
          ))}
          {items.length > matches.length && <li className="px-3 py-1.5 text-[10px] text-[#606060]">Scrivere per restringere l'elenco.</li>}
        </ul>
      )}
    </div>
  );
};

const ItemView = ({ project, prefix, id, version }: { project: string; prefix: string; id: string; version: string }) => {
  const load = useJson<ItemFile>(`/api/exam/net/${project}/${encodeURIComponent(prefix + id)}?v=${encodeURIComponent(version)}`);
  const [variant, setVariant] = useState<string | null>(null);
  if (load.state === 'loading') return <Loading />;
  if (load.state === 'missing') return <Notice text="Il dettaglio di questo elemento non è stato prodotto: riprovare dopo il prossimo aggiornamento." />;
  if (load.state === 'error') return <Notice tone="error" text={load.message} />;
  const variants = Array.isArray(load.data.variants) ? load.data.variants : [];
  if (variants.length) {
    const active = variants.find((v) => v.id === variant) || variants.find((v) => v.id === load.data.default_variant) || variants[0];
    return (
      <div className="space-y-4">
        {Array.isArray(load.data.blocks) && load.data.blocks.length > 0 && <Blocks blocks={load.data.blocks} />}
        <div className="flex flex-wrap items-center gap-3">
          {load.data.variant_label && <span className="text-[9px] font-bold uppercase tracking-[0.2em] text-[#606060]">{load.data.variant_label}</span>}
          <Chips items={variants.map((v) => ({ id: v.id, label: v.label }))} active={active.id} onChange={setVariant} />
        </div>
        <Blocks blocks={active.blocks} />
      </div>
    );
  }
  return <Blocks blocks={load.data.blocks} />;
};

// --------------------------------------------------------------------------------------------
// una scheda
// --------------------------------------------------------------------------------------------
const PANELS: Record<string, (p: PanelProps) => JSX.Element> = {
  'na1/portafoglio': PositionsPanel,
  'na1/versamento': CandidatesPanel,
  'na1/controllo': ControlPanel,
  'na2/legami': LinksPanel,
  'smwa1/registro': ForecastsPanel,
  'smwa3/cerca': TokensPanel,
};

const TabView = ({ project, tab, arg, pick, reloadKey, onChanged, secContact, started }: {
  project: ProjectDef; tab: string; arg?: string; pick: (id: string) => void; reloadKey: number;
  onChanged: (kind: string, version: number) => void; secContact: boolean | null; started: boolean;
}) => {
  const load = useJson<TabFile>(`/api/exam/net/${project.id}/tab-${tab}?k=${reloadKey}`, { refreshMs: REFRESH });
  const InputPanel = PANELS[`${project.id}/${tab}`];
  const body = (() => {
    if (load.state === 'loading') return <Loading />;
    if (load.state === 'missing') {
      return started
        ? <Notice text="Il servizio exam-networks non ha ancora prodotto questa scheda. Alla prima esecuzione alcuni passi scaricano lo storico e richiedono da minuti a ore; lo stato dei passi è qui sopra." />
        : <Notice text="Il servizio exam-networks non ha ancora scritto nulla: non è ancora partito, oppure non è in funzione. Alla prima esecuzione lo stato dei passi compare qui sopra." />;
    }
    if (load.state === 'error') return <Notice tone="error" text={load.message} />;
    const t = load.data;
    const picker = t.picker && Array.isArray(t.picker.items) ? t.picker : null;
    const chosen = picker ? (picker.items.some((i) => i.id === arg) ? arg! : (picker.default && picker.items.some((i) => i.id === picker.default) ? picker.default : null)) : null;
    return (
      <div className="space-y-4">
        <Blocks blocks={t.blocks} />
        {picker && (
          <>
            <PickerBox picker={picker} value={chosen} onPick={pick} />
            {arg && !picker.items.some((i) => i.id === arg) && <Notice text={`«${arg}» non è nell'elenco.`} />}
            {chosen ? <ItemView key={chosen} project={project.id} prefix={picker.prefix} id={chosen} version={t.generated} />
              : picker.items.length === 0 ? <Notice tone="info" text={picker.empty || 'Elenco vuoto.'} /> : null}
          </>
        )}
        <div className="text-[10px] text-[#606060]">
          {t.data_through ? `Dati al ${day(t.data_through)} · ` : ''}calcolato {when(t.generated)}
        </div>
      </div>
    );
  })();
  return (
    <div className="space-y-4">
      {InputPanel && <InputPanel onChanged={onChanged} secContact={secContact} />}
      {body}
    </div>
  );
};

// --------------------------------------------------------------------------------------------
// corso
// --------------------------------------------------------------------------------------------
export const NetSection = ({ course, route, go, status }: {
  course: CourseDef; route: string[]; go: (path: string) => void; status: Load<NetStatus>;
}) => {
  const project = course.projects.find((p) => String(p.n) === route[0]) || course.projects[0];
  const tab = project.tabs.find((t) => t.id === route[1])?.id || project.tabs[0].id;
  const steps = stepsOf(status, [project.id]);
  const [reloadKey, setReloadKey] = useState(0);
  const [pending, setPending] = useState<Pending | null>(null);

  // dopo un inserimento: quando i passi del progetto hanno letto la nuova versione, la scheda si ricarica
  useEffect(() => {
    if (!pending || status.state !== 'ok') return;
    const mine = stepsOf(status, [project.id]).filter((s) => s.seen && pending.kind in s.seen);
    const done = mine.length > 0 && mine.every((s) => !s.running && (s.seen?.[pending.kind] ?? 0) >= pending.version
      && new Date(s.end || 0).getTime() >= new Date(s.start || 0).getTime());
    if (done) { setPending(null); setReloadKey((k) => k + 1); }
  }, [pending, status, project.id]);
  useEffect(() => { setPending(null); }, [project.id]);
  const runningNow = steps.filter((s) => s.running).map((s) => `«${s.title}»`);
  // in ritardo solo se nessun passo sta lavorando: la prima lettura dei fondi dalla SEC dura minuti
  const late = pending !== null && runningNow.length === 0 && Date.now() - pending.since > 10 * 60 * 1000;
  const failed = steps.filter((s) => isFailed(s) && !s.running);
  // i passi in attesa della stessa cosa (l'indirizzo per la SEC) sono detti una volta sola
  const waitingFor = [...steps.filter((s) => isWaiting(s) && !s.running).reduce((m, s) => {
    const key = s.message || 'manca qualcosa che il passo non può procurarsi';
    return m.set(key, [...(m.get(key) || []), s]);
  }, new Map<string, StepStatus[]>())];

  return (
    <div className="space-y-4">
      <nav className="flex flex-wrap gap-1" aria-label={`Progetti di ${course.name}`}>
        {course.projects.map((p) => {
          const active = p.id === project.id;
          const line = summaryLine(status, [p.id]);
          return (
            <button key={p.id} type="button" onClick={() => go(String(p.n))} aria-current={active ? 'page' : undefined}
              className={clsx('flex items-center gap-2 px-3 py-2 border text-left transition-colors max-md:w-full',
                active ? 'border-neoGreen/50 bg-neoGreen/[0.06]' : 'border-[#1a1a1a] bg-[#0d0d0d] hover:border-white/20')}>
              <span className={clsx('h-1.5 w-1.5 rounded-full shrink-0', line.dot)} />
              <span className={clsx('text-[10px] font-bold uppercase tracking-[0.12em]', active ? 'text-neoGreen' : 'text-[#bdbdbd]')}>
                {course.id.toUpperCase()} {p.n} · {p.title}
              </span>
            </button>
          );
        })}
      </nav>

      <div className="border border-[#1a1a1a] bg-[#0d0d0d] px-4 py-3 space-y-2">
        <p className="text-[12px] leading-relaxed text-[#a8a8a8] max-w-5xl">{project.question}</p>
        <StepList steps={steps} all={status.state === 'ok' && Array.isArray(status.data.steps) ? status.data.steps : []} />
      </div>

      {serviceStopped(status) && status.state === 'ok' && (
        <Notice tone="error" text={`Il servizio exam-networks non aggiorna il proprio stato dal ${when(status.data.updated)}: i numeri sotto sono gli ultimi prodotti.`} />
      )}
      {failed.map((s) => (
        <Notice key={s.name} tone="error" text={<>Il passo «{s.title}» è fallito il {when(s.end)}: {s.message}.{' '}
          {s.project !== project.id
            ? (s.last_ok ? `Il progetto lavora sui dati della sua ultima esecuzione riuscita, del ${when(s.last_ok)}.` : 'Non è ancora riuscito una volta: i dati che fornisce al progetto mancano.')
            : s.last_ok ? `Le schede mostrano il risultato valido del ${when(s.last_ok)}.` : 'Non c\'è ancora un risultato valido.'}</>} />
      ))}
      {waitingFor.map(([message, group]) => (
        <Notice key={message} text={`${group.length === 1 ? 'Il passo' : 'I passi'} ${group.map((s) => `«${s.title}»`).join(' e ')} ${group.length === 1 ? 'è' : 'sono'} in attesa: ${message}.`} />
      ))}
      {pending && (
        <div className="flex items-center gap-2 border border-cyberBlue/30 bg-cyberBlue/5 px-4 py-2 text-[11px] text-[#9fdcec]">
          <Loader2 size={12} className={late ? '' : 'animate-spin'} />
          {late ? 'Il ricalcolo non è ancora arrivato: controllare lo stato dei passi.'
            : runningNow.length ? `In corso: ${runningNow.join(', ')}. La scheda si aggiorna da sola.`
              : 'Ricalcolo in corso: la scheda si aggiorna da sola.'}
        </div>
      )}

      <Tabs tabs={project.tabs.map((t) => ({ id: t.id, label: t.label }))} active={tab} onChange={(t) => go(`${project.n}/${t}`)} />
      <SectionBoundary name={`Scheda ${project.tabs.find((t) => t.id === tab)?.label}`} resetKey={`${project.id}/${route.join('/')}/${reloadKey}`}>
        <TabView key={`${project.id}/${tab}`} project={project} tab={tab} arg={route[2]} reloadKey={reloadKey}
          pick={(id) => go(`${project.n}/${tab}/${encodeURIComponent(id)}`)}
          secContact={status.state === 'ok' ? Boolean(status.data.sec_contact) : null} started={steps.length > 0}
          onChanged={(kind, version) => setPending({ kind, version, since: Date.now() })} />
      </SectionBoundary>
    </div>
  );
};
