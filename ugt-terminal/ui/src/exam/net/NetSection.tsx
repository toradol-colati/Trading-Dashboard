import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { Check, Clock, Loader, Minus, Search, TriangleAlert } from 'lucide-react';
import { Card, cx } from '../../components/ui';
import { SectionBoundary } from '../../components/SectionBoundary';
import { useJson, day, when, type Load } from '../data';
import { ProjectPage } from '../Project';
import { Notice, Loading, Chips } from '../ui';
import { Blocks } from './Blocks';
import { PositionsPanel, CandidatesPanel, ControlPanel, LinksPanel, ForecastsPanel, TokensPanel, type PanelProps } from './Panels';
import type { CourseDef, ProjectDef } from './registry';
import { isFailed, isWaiting, serviceStopped, stepsOf, tally } from './status';
import type { ItemFile, NetStatus, Picker, StepStatus, TabFile } from './types';

// Pagina di un progetto di Network Analysis o di Social Media and Web Analytics: stato dei passi
// del servizio exam-networks, schede, inserimenti. Le schede sono file scritti dal servizio; i soli
// inserimenti sono posizioni, ETF candidati, file degli emittenti, previsioni lette e token da seguire.

const REFRESH = 5 * 60 * 1000;

export type Pending = { kind: string; version: number; since: number };

// --------------------------------------------------------------------------------------------
// stato dei passi
// --------------------------------------------------------------------------------------------
/** Lo stato dei passi di un progetto in una riga: "3 passi su 3 riusciti", e se è un avviso. */
export function stepsLine(status: Load<NetStatus>, steps: StepStatus[], project: string): { line: string | null; warn: boolean } {
  if (status.state === 'loading') return { line: null, warn: false };
  if (status.state === 'missing') return { line: 'il servizio non ha ancora scritto il suo stato', warn: false };
  if (status.state === 'error') return { line: status.message, warn: true };
  if (serviceStopped(status)) return { line: `servizio fermo dal ${when(status.data.updated)}`, warn: true };
  if (!steps.length) return { line: 'nessun passo eseguito finora', warn: false };
  const t = tally(steps, project);
  const parts = [`${t.done} ${t.total === 1 ? 'passo' : 'passi'} su ${t.total} riusciti`];
  if (t.failed) parts.push(`${t.failed} ${t.failed === 1 ? 'fallito' : 'falliti'}`);
  if (t.waiting) parts.push(`${t.waiting} in attesa`);
  if (t.running.length) parts.push(`${t.running.length} in corso`);
  return { line: parts.join(', '), warn: t.failed > 0 };
}

const StepIcon = ({ s }: { s: StepStatus }) => {
  if (s.running) return <Loader size={16} className="animate-spin text-t2" aria-hidden />;
  if (isWaiting(s)) return <Clock size={16} className="text-t2" aria-hidden />;
  if (s.ok === false) return <TriangleAlert size={16} className="text-warn" aria-hidden />;
  if (s.last_ok) return <Check size={16} className="text-t2" aria-hidden />;
  return <Minus size={16} className="text-t3" aria-hidden />;
};

const StepList = ({ steps, all }: { steps: StepStatus[]; all: StepStatus[] }) => {
  if (!steps.length) return null;
  // un passo senza un orario suo riparte quando cambia il passo che segue: lo si dice con il nome di quello
  const follows = (s: StepStatus) => (s.triggers || []).filter((t) => t.startsWith('step:'))
    .map((t) => all.find((x) => x.name === t.slice(5))?.title).filter((x): x is string => !!x);
  return (
    <Card className="px-3 py-2">
      <h2 className="sr-only">Stato dei passi</h2>
      <ul className="flex flex-col gap-2 text-14">
        {steps.map((s) => (
          <li key={s.name} className="flex items-start gap-2">
            <span className="mt-0.5 shrink-0"><StepIcon s={s} /></span>
            <span className="min-w-0 text-t2">
              <b className="font-semibold text-t1">{s.title}</b>{' '}
              {s.running ? <span>in corso dal {when(s.start)}</span>
                : isWaiting(s) ? <span>in attesa dal {when(s.end)}: {s.message}{s.last_ok ? ` · ultimo risultato valido del ${when(s.last_ok)}` : ''}</span>
                : s.ok === false ? <span className="text-warn">fallito il {when(s.end)}: {s.message}{s.last_ok ? ` · ultimo risultato valido del ${when(s.last_ok)}` : ' · nessun risultato valido finora'}</span>
                  : s.last_ok ? <span>{s.message} · {when(s.last_ok)}{s.data_through ? ` · dati al ${day(s.data_through)}` : ''}</span>
                    : <span>mai eseguito</span>}
              {!s.running && !isWaiting(s) && s.next && <span className="text-t3"> · {s.ok === false ? `nuovo tentativo ${when(s.next)}`
                : `prossimo ${when(s.next)}${s.period === 'weekly' ? ' (settimanale)' : ''}`}</span>}
              {!s.running && s.period === 'after' && follows(s).length > 0 && (
                <span className="text-t3"> · riparte dopo {follows(s).map((x) => `«${x}»`).join(', ')}</span>)}
              {s.ok === false && !s.running && (s.warnings || []).length > 0 && <span className="block text-t3">Avvisi dell'ultimo risultato valido:</span>}
              {(s.warnings || []).map((w, i) => <span key={i} className="block text-warn">{w}</span>)}
            </span>
          </li>
        ))}
      </ul>
    </Card>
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
  const listId = useId();
  useEffect(() => {
    // l'elenco si chiude quando il mouse o il fuoco della tastiera vanno altrove
    const close = (e: Event) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('focusin', close);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('focusin', close); };
  }, []);
  // frecce per scorrere le voci, Esc per chiudere restando sul campo
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    const field = box.current?.querySelector('input');
    if (e.key === 'Escape') {
      if (!open) return;
      e.stopPropagation();
      field?.focus();
      setOpen(false);
      return;
    }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const options = Array.from(box.current?.querySelectorAll<HTMLButtonElement>('[role="option"] button') ?? []);
    if (!options.length) return;
    e.preventDefault();
    const at = options.indexOf(document.activeElement as HTMLButtonElement);
    const next = e.key === 'ArrowDown' ? Math.min(at + 1, options.length - 1) : at - 1;
    if (next < 0) field?.focus(); else options[next].focus();
  };
  return (
    <div ref={box} className="relative w-[28rem] max-w-full" onKeyDown={keys}>
      <label className="flex flex-col gap-1">
        <span className="text-12 text-t2">{picker.label}</span>
        <span className="flex h-9 items-center gap-2 rounded border border-line bg-bg px-2 focus-within:border-accent max-md:h-11">
          <Search size={14} className="shrink-0 text-t3" aria-hidden />
          <input value={open ? query : (current?.label ?? '')} placeholder={picker.placeholder || 'Cerca'}
            role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list"
            onFocus={() => { setOpen(true); setQuery(''); }} onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
            onKeyDown={(e) => { if (e.key === 'Enter' && matches[0]) { onPick(matches[0].id); setOpen(false); (e.target as HTMLInputElement).blur(); } }}
            className="focus-inset w-full min-w-0 bg-transparent text-14 text-t1 placeholder:text-t3" />
          <span className="num whitespace-nowrap text-12 text-t3">{items.length}</span>
        </span>
      </label>
      {open && (
        <ul id={listId} role="listbox" aria-label={picker.label} className="absolute z-20 mt-1 max-h-72 w-full overflow-y-auto rounded border border-line2 bg-s3">
          {matches.length === 0 && <li className="px-3 py-2 text-14 text-t2">{picker.empty || 'Nessun risultato.'}</li>}
          {matches.map((i) => (
            <li key={i.id} role="option" aria-selected={i.id === value}>
              <button type="button" onClick={() => { onPick(i.id); setOpen(false); }}
                className={cx('focus-inset flex w-full justify-between gap-3 px-3 py-2 text-left text-14 hover:bg-s2', i.id === value ? 'bg-accent-bg text-accent' : 'text-t1')}>
                <span className="truncate">{i.label}</span>
                {i.sub && <span className="whitespace-nowrap text-t3">{i.sub}</span>}
              </button>
            </li>
          ))}
          {items.length > matches.length && <li className="px-3 py-1.5 text-12 text-t3">Scrivere per restringere l'elenco.</li>}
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
      <div className="flex flex-col gap-4">
        {Array.isArray(load.data.blocks) && load.data.blocks.length > 0 && <Blocks blocks={load.data.blocks} />}
        <div className="flex flex-wrap items-center gap-3">
          {load.data.variant_label && <span className="text-12 text-t2">{load.data.variant_label}</span>}
          <Chips label={load.data.variant_label || 'Variante'} items={variants.map((v) => ({ id: v.id, label: v.label }))} active={active.id} onChange={setVariant} />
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
        ? <Notice text="Il servizio exam-networks non ha ancora prodotto questa scheda. Alla prima esecuzione alcuni passi scaricano lo storico e richiedono da minuti a ore; lo stato dei passi si apre dalla riga in alto." />
        : <Notice text="Il servizio exam-networks non ha ancora scritto nulla: non è ancora partito, oppure non è in funzione. Alla prima esecuzione lo stato dei passi compare nella riga in alto." />;
    }
    if (load.state === 'error') return <Notice tone="error" text={load.message} />;
    const t = load.data;
    const picker = t.picker && Array.isArray(t.picker.items) ? t.picker : null;
    const chosen = picker ? (picker.items.some((i) => i.id === arg) ? arg! : (picker.default && picker.items.some((i) => i.id === picker.default) ? picker.default : null)) : null;
    return (
      <div className="flex flex-col gap-4">
        <Blocks blocks={t.blocks} />
        {picker && (
          <>
            <PickerBox picker={picker} value={chosen} onPick={pick} />
            {arg && !picker.items.some((i) => i.id === arg) && <Notice text={`«${arg}» non è nell'elenco.`} />}
            {chosen ? <ItemView key={chosen} project={project.id} prefix={picker.prefix} id={chosen} version={t.generated} />
              : picker.items.length === 0 ? <Notice tone="info" text={picker.empty || 'Elenco vuoto.'} /> : null}
          </>
        )}
        <p className="text-12 text-t3">
          {t.data_through ? `Dati al ${day(t.data_through)} · ` : ''}calcolato {when(t.generated)}
        </p>
      </div>
    );
  })();
  return (
    <div className="flex flex-col gap-4">
      {InputPanel && <InputPanel onChanged={onChanged} secContact={secContact} />}
      {body}
    </div>
  );
};

// --------------------------------------------------------------------------------------------
// progetto
// --------------------------------------------------------------------------------------------
export const NetProject = ({ course, project, route, go, status, phone }: {
  course: CourseDef; project: ProjectDef; route: string[]; go: (path: string) => void; status: Load<NetStatus>; phone?: boolean;
}) => {
  const tab = project.tabs.find((t) => t.id === route[0])?.id || project.tabs[0].id;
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
  const { line, warn } = stepsLine(status, steps, project.id);

  return (
    <ProjectPage course={course.name} title={project.title} question={project.question} phone={phone}
      updated={tally(steps, project.id).lastOk} line={line} warn={warn}
      details={<StepList steps={steps} all={status.state === 'ok' && Array.isArray(status.data.steps) ? status.data.steps : []} />}
      tabs={project.tabs.map((t) => ({ ...t, href: `#/esami/${course.id}/${project.n}/${t.id}` }))} tab={tab}>
      {/* avvisi in ambra: un servizio fermo, un passo fallito o in attesa lasciano dati vecchi o mancanti, ma la pagina si legge.
          Il rosso resta agli errori di lettura (TabView). */}
      {serviceStopped(status) && status.state === 'ok' && (
        <Notice text={`Il servizio exam-networks non aggiorna il proprio stato dal ${when(status.data.updated)}: i numeri sotto sono gli ultimi prodotti.`} />
      )}
      {failed.map((s) => (
        <Notice key={s.name} text={<>Il passo «{s.title}» è fallito il {when(s.end)}: {s.message}.{' '}
          {s.project !== project.id
            ? (s.last_ok ? `Il progetto lavora sui dati della sua ultima esecuzione riuscita, del ${when(s.last_ok)}.` : 'Non è ancora riuscito una volta: i dati che fornisce al progetto mancano.')
            : s.last_ok ? `Le schede mostrano il risultato valido del ${when(s.last_ok)}.` : 'Non c\'è ancora un risultato valido.'}</>} />
      ))}
      {waitingFor.map(([message, group]) => (
        <Notice key={message} text={`${group.length === 1 ? 'Il passo' : 'I passi'} ${group.map((s) => `«${s.title}»`).join(' e ')} ${group.length === 1 ? 'è' : 'sono'} in attesa: ${message}.`} />
      ))}
      {pending && (
        <div role="status" className="flex items-center gap-2 rounded border border-line bg-s1 px-3 py-2 text-14 text-t2">
          <Loader size={16} className={cx('shrink-0', !late && 'animate-spin')} aria-hidden />
          {late ? 'Il ricalcolo non è ancora arrivato: controllare lo stato dei passi.'
            : runningNow.length ? `In corso: ${runningNow.join(', ')}. La scheda si aggiorna da sola.`
              : 'Ricalcolo in corso: la scheda si aggiorna da sola.'}
        </div>
      )}
      <SectionBoundary name={`Scheda ${project.tabs.find((t) => t.id === tab)?.label}`} resetKey={`${project.id}/${route.join('/')}/${reloadKey}`}>
        <TabView key={`${project.id}/${tab}`} project={project} tab={tab} arg={route[1]} reloadKey={reloadKey}
          pick={(id) => go(`${tab}/${encodeURIComponent(id)}`)}
          secContact={status.state === 'ok' ? Boolean(status.data.sec_contact) : null} started={steps.length > 0}
          onChanged={(kind, version) => setPending({ kind, version, since: Date.now() })} />
      </SectionBoundary>
    </ProjectPage>
  );
};
