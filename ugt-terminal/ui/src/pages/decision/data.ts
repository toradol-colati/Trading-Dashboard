import { compact, dayTime, isoDay, money, pct, signed, toNumber } from '../../lib/format';
import type { SourceRow } from '../../lib/system';
import { dueIn, nextPlan, overdue, type Plan } from '../pac/data';

// Decisione. Quattro riquadri e i segnali dei modelli, ognuno letto dalla propria fonte. Un
// riquadro senza fonte dice "Non collegato" e perché: nessun numero è scritto a mano. I segnali
// vengono dal riepilogo del progetto Bayesian (lo stesso file che legge la sezione Esami).

// ── riquadri ─────────────────────────────────────────────────────────────────

export type TileView = { value: string; note: string; muted: boolean; warn?: boolean };

const NOT_CONNECTED = 'Non collegato';
/** lo stato delle fonti non si è potuto leggere: non si sa se la fonte è attiva o no */
export const UNKNOWN_SOURCES = 'stato delle fonti non leggibile';
const STALE_MS = 48 * 3_600_000;

/** Perché un riquadro non ha dati, dallo stato delle fonti che lo alimentano. */
export function sourceNote(sources: SourceRow[]): string {
  if (sources.length === 0) return 'fonte non ancora attiva';
  const names = (rows: SourceRow[]) => rows.map((r) => r.name).join(', ');
  const errors = sources.filter((s) => s.state === 'error');
  if (errors.length) return `${names(errors)} in errore`;
  const silent = sources.filter((s) => s.state === 'nodata');
  if (silent.length) return `${names(silent)}: nessun dato ricevuto`;
  if (sources.some((s) => s.state === 'active')) return 'nessun dato registrato';
  return 'fonte non ancora attiva';
}

const pick = (sources: SourceRow[], names: string[]): SourceRow[] => sources.filter((s) => names.includes(s.name));

export type DivergenceRow = { time: string; ticker: string; z_crypto: string | number | null; z_tradfi: string | number | null };

/** Sentiment di mercato: media dei punteggi z dell'ora più recente, se la serie esiste. */
export function sentimentTile(rows: DivergenceRow[] | null, now: Date = new Date()): TileView {
  const list = rows ?? [];
  const newest = list.reduce<string | null>((best, r) => (!best || Date.parse(r.time) > Date.parse(best) ? r.time : best), null);
  const values: number[] = [];
  const tickers = new Set<string>();
  for (const r of list) {
    if (r.time !== newest) continue;
    for (const v of [toNumber(r.z_crypto), toNumber(r.z_tradfi)]) {
      if (v !== null) {
        values.push(v);
        tickers.add(r.ticker);
      }
    }
  }
  if (!newest || values.length === 0) return { value: NOT_CONNECTED, note: 'nessun servizio scrive ancora la serie del sentiment', muted: true };
  const mean = values.reduce((s, v) => s + v, 0) / values.length;
  const stale = now.getTime() - Date.parse(newest) > STALE_MS;
  return {
    value: signed(mean),
    note: `${stale ? 'fermo a' : 'punteggio z medio,'} ${tickers.size === 1 ? '1 ticker' : `${tickers.size} ticker`}, ${dayTime(newest, now)}`,
    muted: stale,
  };
}

const MACRO_SOURCES = ['FRED', 'Trading Economics', 'MacroMicro', 'Forex Factory'];

/** Scenario macro: le serie non hanno ancora una lettura, quindi il riquadro dice solo lo stato delle fonti. */
export function macroTile(sources: SourceRow[]): TileView {
  const mine = pick(sources, MACRO_SOURCES);
  const active = mine.filter((s) => s.state === 'active');
  if (active.length) {
    return { value: NOT_CONNECTED, note: `${active.map((s) => s.name).join(', ')}: dati raccolti, lettura non ancora collegata`, muted: true };
  }
  return { value: NOT_CONNECTED, note: sourceNote(mine), muted: true };
}

export type OnchainRow = { time: string; source: string; chain: string | null; metric: string; value: string | number | null };

/** Flussi on-chain: il valore totale bloccato nella DeFi (TVL) più recente, se DefiLlama lo ha scritto. */
export function onchainTile(rows: OnchainRow[] | null, sources: SourceRow[] | null, now: Date = new Date()): TileView {
  const row = (rows ?? [])[0];
  const value = row ? toNumber(row.value) : null;
  if (!row || value === null) return { value: NOT_CONNECTED, note: sources ? sourceNote(pick(sources, ['DefiLlama'])) : UNKNOWN_SOURCES, muted: true };
  const stale = now.getTime() - Date.parse(row.time) > STALE_MS;
  return { value: `${compact(value)}\u00a0$`, note: `${stale ? 'fermo a' : 'TVL della DeFi, DefiLlama,'} ${dayTime(row.time, now)}`, muted: stale };
}

/** Esecuzione PAC: che cosa dicono le date dei piani. UGT non esegue i versamenti. */
export function pacTile(plans: Plan[] | null, today: string): TileView {
  if (!plans || plans.length === 0) return { value: 'Nessun piano', note: 'nessun piano di accumulo registrato', muted: true };
  const late = overdue(plans, today);
  if (late.length) {
    const first = late[0];
    return {
      value: 'Data passata',
      note: late.length === 1 ? `${first.label}, dal ${isoDay(first.day, false)}` : `${late.length} piani, il primo dal ${isoDay(first.day, false)}`,
      muted: false,
      warn: true,
    };
  }
  const next = nextPlan(plans, today);
  if (!next) return { value: 'Nessuna data', note: 'nessun piano attivo con una data', muted: true };
  const days = dueIn(next, today) ?? 0;
  const amount = next.amount === null ? '' : `, ${money(next.amount, next.currency, Number.isInteger(next.amount) ? 0 : 2)}`;
  return { value: days === 0 ? 'Oggi' : isoDay(next.day, false), note: `prossimo versamento: ${next.label}${amount}`, muted: false };
}

// ── segnali dei modelli ──────────────────────────────────────────────────────

export type BayesModel = { model: string; var5?: number | null; status5?: string | null };
export type BayesAsset = {
  asset: string;
  data_through?: string | null;
  next_date?: string | null;
  models?: BayesModel[] | null;
  decision?: { week_from?: string | null; p_high?: number | null; action_equal_losses?: string | null } | null;
};
export type BayesSummary = { generated?: string | null; assets?: BayesAsset[] | null };

export type Signal = {
  id: string;
  kind: 'warn' | 'ok' | 'info';
  text: string;
  /** il modello da cui viene il segnale */
  tag: string;
  /** la pagina della sezione Esami che lo spiega */
  href: string;
};

const COVERAGE: Record<string, { kind: Signal['kind']; text: string }> = {
  coverage_ok: { kind: 'ok', text: 'copertura confermata' },
  inconclusive: { kind: 'info', text: 'evidenza sulla copertura non ancora sufficiente' },
  too_many_breaches: { kind: 'warn', text: 'troppe violazioni finora' },
  too_few_breaches: { kind: 'info', text: 'troppo poche violazioni finora' },
};

const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const assetHref = (asset: string): string => `#/esami/bayesian/asset/${encodeURIComponent(asset)}`;

/** Il VaR è già in punti percentuali: −3,02 diventa −3,0% */
const varText = (v: number): string => `${signed(v, 1)}%`;

/**
 * I segnali, in ordine: prima gli avvisi (regola del PAC che dice di ridurre, VaR violato troppo
 * spesso), poi il VaR di ogni asset, in fondo una riga sola per gli asset su cui la regola dice
 * di mantenere.
 */
export function signalsOf(summary: BayesSummary | null): Signal[] {
  const assets = summary?.assets ?? [];
  const warns: Signal[] = [];
  const rest: Signal[] = [];
  const keep: BayesAsset[] = [];
  for (const a of assets) {
    if (!a?.asset) continue;
    const d = a.decision;
    if (d && finite(d.p_high)) {
      if (d.action_equal_losses === 'reduce') {
        warns.push({
          id: `pac-${a.asset}`,
          kind: 'warn',
          text: `${a.asset}: ${pct(d.p_high, 0)} di probabilità di una settimana ad alta volatilità dal ${isoDay(d.week_from, false)}, regola del PAC: ridurre`,
          tag: 'HAR',
          href: assetHref(a.asset),
        });
      } else if (d.action_equal_losses === 'keep') {
        keep.push(a);
      }
    }
    const bma = (a.models ?? []).find((m) => m.model === 'BMA');
    if (bma && finite(bma.var5)) {
      const c = COVERAGE[String(bma.status5)] ?? { kind: 'info' as const, text: 'copertura non valutata' };
      const row: Signal = {
        id: `var-${a.asset}`,
        kind: c.kind,
        text: `${a.asset}: VaR al 5% per il ${isoDay(a.next_date, false)} ${varText(bma.var5)}, ${c.text}`,
        tag: 'BMA',
        href: assetHref(a.asset),
      };
      (c.kind === 'warn' ? warns : rest).push(row);
    }
  }
  if (keep.length) {
    const most = Math.max(...keep.map((a) => a.decision?.p_high ?? 0));
    rest.push({
      id: 'pac-keep',
      kind: 'info',
      text: `Regola del PAC: mantenere su ${keep.length === 1 ? keep[0].asset : `${keep.length} asset`}, probabilità di una settimana ad alta volatilità ${keep.length === 1 ? '' : 'al più '}${pct(most, 0)}`,
      tag: 'HAR',
      href: '#/esami/bayesian/pac',
    });
  }
  return [...warns, ...rest];
}

/** I risultati dei modelli sono vecchi: la corsa notturna non ne ha prodotti di nuovi da più di un giorno e mezzo. */
export function modelsStale(summary: BayesSummary | null, now: Date = new Date()): boolean {
  const at = summary?.generated ? Date.parse(summary.generated) : NaN;
  return Number.isFinite(at) && now.getTime() - at > 36 * 3_600_000;
}

