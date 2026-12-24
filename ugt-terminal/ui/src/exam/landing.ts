import { nextRun, num, type Load, type PipelineStatus, type Summary } from './data';
import { dm, dmHm, hm, isoDay, toDate } from '../lib/format';
import { CATALOG, DAILY_STEP, type Entry } from './net/registry';
import { isFailed, isWaiting, serviceStopped, stepsOf } from './net/status';
import type { NetStatus } from './net/types';

// L'elenco dei progetti con l'ultimo risultato di ciascuno: è ciò che mostrano la pagina d'ingresso,
// l'elenco sul telefono e i segni della barra laterale. Qui non si legge niente dall'API: si mette
// in una riga quello che i file dei progetti e lo stato dei servizi già dicono.

export type RowState = 'loading' | 'error' | 'none' | 'ok' | 'waiting' | 'failed';

export type ProjectRow = Entry & {
  state: RowState;
  /** la riga "Ultimo risultato" */
  result: string;
  /** una seconda riga breve: passi in attesa, aggiornamento in corso */
  aside: string | null;
  /** quando è stato scritto l'ultimo risultato valido */
  updated: string | null;
};

export type Loads = {
  bayes: Load<Summary>;
  pbf: Load<Summary>;
  status: Load<PipelineStatus>;
  net: Load<NetStatus>;
};

export const NONE = 'In preparazione, nessun risultato ancora';

const sameDay = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** L'ora se è di oggi, altrimenti il giorno: 00:41 oppure 22/12 */
export function clockOrDay(iso: string | null | undefined, now: Date = new Date()): string | null {
  const d = toDate(iso);
  if (!d) return null;
  return sameDay(d, now) ? hm(d) : dm(d);
}

/** In una frase: "alle 00:56" se è di oggi, altrimenti "il 22/12 alle 00:56" */
export function atWords(iso: string | null | undefined, now: Date = new Date()): string {
  const d = toDate(iso);
  if (!d) return 'in un momento non registrato';
  return sameDay(d, now) ? `alle ${hm(d)}` : `il ${dm(d)} alle ${hm(d)}`;
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const list = (names: string[]) => (names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} e ${names[names.length - 1]}`);

const row = (entry: Entry, state: RowState, result: string, updated: string | null = null, aside: string | null = null): ProjectRow =>
  ({ ...entry, state, result, updated, aside });

/** La regola settimanale del PAC in una riga, dal riepilogo del progetto Bayesian. */
export function pacLine(summary: Summary): string | null {
  const A = (Array.isArray(summary.assets) ? summary.assets : []).filter((a) => typeof a?.decision?.p_high === 'number');
  if (!A.length) return null;
  const reduce = A.filter((a) => a.decision.action_equal_losses === 'reduce');
  const top = Math.max(...A.map((a) => a.decision.p_high));
  const p = `${num(top * 100, 0)}%`;
  if (!reduce.length) {
    return `PAC: mantenere su ${A.length === 1 ? A[0].asset : `tutti i ${A.length} asset`}; probabilità di una settimana ad alta volatilità al più ${p}`;
  }
  const where = reduce.length <= 3 ? list(reduce.map((a) => a.asset)) : `${reduce.length} asset su ${A.length}`;
  return `PAC: ridurre su ${where}; probabilità di una settimana ad alta volatilità fino al ${p}`;
}

export function bayesRow(entry: Entry, bayes: Load<Summary>, status: Load<PipelineStatus>, now: Date = new Date()): ProjectRow {
  if (bayes.state === 'loading') return row(entry, 'loading', 'Caricamento');
  if (bayes.state === 'error') return row(entry, 'error', bayes.message);
  if (bayes.state === 'missing') return row(entry, 'none', NONE);
  const generated = bayes.data.generated || null;
  const line = pacLine(bayes.data);
  if (!line) return row(entry, 'failed', 'Il file dei risultati non contiene asset', generated);
  if (status.state === 'ok' && status.data.ok === false) {
    return row(entry, 'failed', `Ultima esecuzione fallita ${atWords(status.data.last_end, now)}, dati fermi al ${dm(generated)}`, generated);
  }
  return row(entry, 'ok', line, generated);
}

export function pbfRow(entry: Entry, pbf: Load<Summary>): ProjectRow {
  if (pbf.state === 'loading') return row(entry, 'loading', 'Caricamento');
  if (pbf.state === 'error') return row(entry, 'error', pbf.message);
  if (pbf.state === 'missing') return row(entry, 'none', NONE);
  const A = Array.isArray(pbf.data.assets) ? pbf.data.assets : [];
  if (!A.length) return row(entry, 'none', NONE);
  const last = A.map((a) => a.data_through).filter(Boolean).sort().pop();
  return row(entry, 'ok', `Previsioni per ${A.length} asset, dati al ${isoDay(last, true)}`, pbf.data.generated || null);
}

export function netRow(entry: Entry, net: Load<NetStatus>, now: Date = new Date()): ProjectRow {
  if (net.state === 'loading') return row(entry, 'loading', 'Caricamento');
  if (net.state === 'error') return row(entry, 'error', net.message);
  if (net.state === 'missing') return row(entry, 'none', NONE);
  const steps = stepsOf(net, [entry.id]);
  const daily = steps.find((s) => s.name === DAILY_STEP[entry.id]) ?? null;
  const shown = daily?.last_ok ?? null;
  if (serviceStopped(net, now.getTime())) return row(entry, 'failed', `Servizio fermo dal ${dmHm(net.data.updated)}`, shown);

  const failed = steps.filter((s) => isFailed(s) && !s.running);
  if (failed.length === 1) {
    const f = failed[0];
    return row(entry, 'failed', `Passo fallito ${atWords(f.end, now)}, ${f.last_ok ? `dati fermi al ${dm(f.last_ok)}` : 'mai riuscito finora'}`, shown);
  }
  if (failed.length > 1) return row(entry, 'failed', `${failed.length} passi falliti su ${steps.length}`, shown);

  const running = steps.some((s) => s.running);
  const waiting = steps.filter((s) => isWaiting(s) && !s.running);
  if (!daily || !shown) {
    if (running) return row(entry, 'none', 'Primo calcolo in corso');
    const blocked = daily && isWaiting(daily) ? daily : waiting[0];
    if (blocked) return row(entry, 'waiting', `In attesa: ${blocked.message || 'manca qualcosa che il passo non può procurarsi'}`);
    return row(entry, 'none', NONE);
  }
  const aside = running ? 'aggiornamento in corso'
    : waiting.length ? `${waiting.length} ${waiting.length === 1 ? 'passo in attesa' : 'passi in attesa'}` : null;
  if (isWaiting(daily)) return row(entry, 'waiting', `In attesa: ${daily.message || 'manca qualcosa che il passo non può procurarsi'}`, shown, aside);
  return row(entry, 'ok', cap(daily.message || 'Aggiornato'), shown, aside);
}

/** Tutti i progetti, corso per corso, ciascuno con il suo ultimo risultato. */
export function projectRows(loads: Loads, now: Date = new Date()): { course: string; rows: ProjectRow[] }[] {
  return CATALOG.map((group) => ({
    course: group.course,
    rows: group.projects.map((entry) => (
      entry.id === 'bayesian' ? bayesRow(entry, loads.bayes, loads.status, now)
        : entry.id === 'pbf' ? pbfRow(entry, loads.pbf)
          : netRow(entry, loads.net, now)
    )),
  }));
}

/** Il prossimo aggiornamento in programma: il primo tra i passi di exam-networks e la corsa notturna di Bayesian. */
export function nextUpdate(net: Load<NetStatus>, now: Date = new Date()): string | null {
  const times: number[] = [];
  if (net.state === 'ok' && Array.isArray(net.data.steps) && !serviceStopped(net, now.getTime())) {
    for (const s of net.data.steps) {
      const t = s.next ? Date.parse(s.next) : NaN;
      if (Number.isFinite(t) && t > now.getTime()) times.push(t);
    }
  }
  const nightly = nextRun(now.toISOString());
  if (nightly) times.push(Date.parse(nightly));
  return times.length ? new Date(Math.min(...times)).toISOString() : null;
}
