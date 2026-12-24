import type { Load } from '../data';
import type { NetStatus, StepStatus } from './types';

// Lettura dello stato scritto dal servizio exam-networks: quali passi riguardano un progetto, quali
// sono falliti, quali aspettano qualcosa, e se il servizio ha smesso di scrivere.

/** il servizio riscrive lo stato ogni minuto: oltre questo tempo senza una riscrittura è fermo */
const STALE_MS = 5 * 60 * 1000;

// I passi di un progetto, più i passi comuni che uno di essi segue (la lettura di notizie e posizioni
// dalla UGT): un loro guasto lascia il progetto sui dati vecchi, e va detto nella sua pagina.
export const stepsOf = (status: Load<NetStatus>, projects: readonly string[]): StepStatus[] => {
  if (status.state !== 'ok' || !Array.isArray(status.data.steps)) return [];
  const all = status.data.steps;
  const followed = new Set(all.filter((s) => projects.includes(s.project))
    .flatMap((s) => (s.triggers || []).filter((t) => t.startsWith('step:')).map((t) => t.slice(5))));
  return all.filter((s) => projects.includes(s.project) || (s.project === 'common' && followed.has(s.name)));
};

// Un passo non riuscito è fallito, oppure è in attesa di qualcosa che non può procurarsi da solo
export const isWaiting = (s: StepStatus) => s.ok === false && s.waits === true;
export const isFailed = (s: StepStatus) => s.ok === false && s.waits !== true;

export const serviceStopped = (status: Load<NetStatus>, now: number = Date.now()) => {
  if (status.state !== 'ok') return false;
  const t = new Date(status.data.updated).getTime();
  return Number.isFinite(t) && now - t > STALE_MS;
};

/** Quanti passi di un progetto sono riusciti, falliti, in attesa, e l'ultimo risultato valido. */
export function tally(steps: StepStatus[], project: string) {
  const own = steps.filter((s) => s.project === project);
  return {
    total: steps.length,
    done: steps.filter((s) => s.ok === true).length,
    failed: steps.filter((s) => isFailed(s) && !s.running).length,
    waiting: steps.filter((s) => isWaiting(s) && !s.running).length,
    running: steps.filter((s) => s.running),
    // «aggiornato» vale per i passi del progetto: la sola lettura comune di notizie e posizioni non è un risultato
    lastOk: own.map((s) => s.last_ok).filter((x): x is string => !!x).sort().pop() ?? null,
  };
}
