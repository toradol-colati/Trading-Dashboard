import { useEffect, useState } from 'react';
import { ApiError, UNREACHABLE, onReach, request } from '../lib/api';
import { MINUS, ND, dmHm, isoDay, num as itNum, signed as itSigned } from '../lib/format';

// Dati della sezione Progetti d'esame. I file sono scritti ogni giorno dal servizio exam-projects
// (export_ugt.R) e letti dall'API /api/exam/*. Nessun dato di ripiego: se un file manca, la
// pagina lo dice. I campi segnati come opzionali mancano nei file scritti prima del 16/12/2026.

export type Interval = { mean: number; lo: number; hi: number };
export type Status = 'coverage_ok' | 'inconclusive' | 'too_many_breaches' | 'too_few_breaches' | string;

export type ModelRow = {
  model: string; weight: number | null; sd: number; var1: number; var5: number;
  logscore: number; crps: number; days: number; ls_vs_har?: number | null;
  hit1: number; lbf1_local: number; lbf1_nonlocal: number; status1: Status;
  hit5: number; lbf5_local: number; lbf5_nonlocal: number; status5: Status;
};

export type Decisions = { date: string[]; p_high: number[]; high: (number | null)[] };

export type AssetSummary = {
  asset: string; data_through: string; next_date: string; last_return: number; last_realized_vol: number;
  models: ModelRow[]; best_model: string;
  posterior: {
    persistence: Interval; sv_delta: Interval; sv_sigv: Interval; sv_nu: Interval; hart_nu?: Interval;
    sv_estimated_on: string;
  };
  decision: {
    date: string; week_from: string; p_high: number; threshold_weekly_rv: number;
    forecast_median_weekly_rv: number; action_equal_losses: 'keep' | 'reduce'; realized_high: number | null;
  };
  window_from?: string;
  har?: { lag1: number; week: number; month: number };
  day_effects?: Record<string, number>;
  dummies_lbf?: number;
  decisions?: Decisions;
};

export type JprRows = {
  CV: number[]; delta: number[]; par: string[]; method: string[]; true: number[];
  mean: number[]; rmse: number[]; mae: number[]; cover: (number | null)[]; width: (number | null)[];
};
export type Jpr = { source: string; rows: JprRows; published: { CV: number[]; delta: number[]; mean_delta: number[] } | null };

export type Summary = { project: string; generated: string; assets: AssetSummary[]; jpr?: Jpr | null };
export type PipelineStatus = { last_start: string; last_end: string; ok: boolean; log: string };
export type AssetSeries = {
  asset: string;
  series: Record<string, (number | string | null)[]>;
  decisions: { date: string[]; p_high: number[]; threshold: number[]; realized: (number | null)[]; high: (number | null)[] };
};

// --------------------------------------------------------------------------------------------
// Caricamento. 'missing': il servizio non ha ancora prodotto il file (404 not_available).
// --------------------------------------------------------------------------------------------
export type Load<T> =
  | { state: 'loading' }
  | { state: 'ok'; data: T }
  | { state: 'missing'; message: string }
  | { state: 'error'; message: string; unreachable?: boolean };

/** dopo un errore si riprova da soli con questo passo */
const RETRY_MS = 15_000;

type Failed = { missing: boolean; message: string; unreachable: boolean };

async function fetchJson(url: string): Promise<unknown> {
  try {
    return await request<unknown>(url);
  } catch (e) {
    if (e instanceof ApiError) {
      // 404 con un corpo JSON: se dice not_available il file non è ancora stato prodotto, altrimenti manca la rotta
      const missing = e.status === 404 && e.code === 'not_available';
      const message = missing ? (e.detail || e.message)
        : e.status === 404 && e.kind === 'http'
          ? "L'API in esecuzione non ha le rotte dei progetti d'esame: va aggiornato il servizio api."
          : e.message;
      throw { missing, message, unreachable: e.kind === 'unreachable' } satisfies Failed;
    }
    throw { missing: false, message: e instanceof Error ? e.message : String(e), unreachable: false } satisfies Failed;
  }
}

// Le serie di un asset pesano qualche centinaio di kB e cambiano una volta al giorno: restano in
// memoria, con la data di generazione del riepilogo nella chiave.
const cache = new Map<string, Promise<unknown>>();

/**
 * Legge un file dei progetti e lo rilegge a intervalli. Come nel resto di UGT, una rilettura
 * fallita toglie quello che c'era: un numero che non si riesce più a confermare non resta in vista
 * come se fosse attuale. Dopo un errore si riprova da soli.
 */
export function useJson<T>(url: string | null, opts: { refreshMs?: number; cached?: boolean } = {}): Load<T> {
  const { refreshMs, cached } = opts;
  const [load, setLoad] = useState<Load<T>>({ state: 'loading' });
  useEffect(() => {
    if (!url) return;
    let alive = true;
    let timer: number | undefined;
    let failed = false;
    // ogni lettura ha il suo numero: la risposta di una lettura superata da un'altra non viene usata
    let turn = 0;
    setLoad({ state: 'loading' });
    const run = () => {
      const mine = ++turn;
      if (timer) window.clearTimeout(timer);
      timer = undefined;
      let p: Promise<unknown>;
      if (cached) {
        if (!cache.has(url)) cache.set(url, fetchJson(url).catch((e) => { cache.delete(url); throw e; }));
        p = cache.get(url)!;
      } else p = fetchJson(url);
      p.then((data) => {
        if (!alive || mine !== turn) return;
        failed = false;
        setLoad({ state: 'ok', data: data as T });
        if (refreshMs) timer = window.setTimeout(run, refreshMs);
      }).catch((e: Failed) => {
        if (!alive || mine !== turn) return;
        if (e.missing) {
          failed = false;
          setLoad({ state: 'missing', message: e.message });
          // un file non ancora prodotto si ricontrolla con il passo della scheda, se ne ha uno
          if (refreshMs) timer = window.setTimeout(run, refreshMs);
        } else {
          failed = true;
          setLoad({ state: 'error', message: e.message, unreachable: e.unreachable });
          timer = window.setTimeout(run, RETRY_MS);
        }
      });
    };
    run();
    // il server ha appena smesso di rispondere: quello che c'è viene tolto subito; è appena tornato: chi era in
    // errore riprova subito; database o Redis hanno cambiato stato: si rilegge subito
    const off = onReach((signal) => {
      if (signal === 'down') {
        if (failed) return;
        failed = true;
        turn += 1;
        if (timer) window.clearTimeout(timer);
        setLoad({ state: 'error', message: UNREACHABLE, unreachable: true });
        timer = window.setTimeout(run, RETRY_MS);
      } else if (signal === 'reread' || failed) run();
    });
    return () => { alive = false; off(); if (timer) window.clearTimeout(timer); };
  }, [url, refreshMs, cached]);
  return load;
}

// --------------------------------------------------------------------------------------------
// Formati
// --------------------------------------------------------------------------------------------
// I numeri sono scritti come nel resto di UGT (lib/format): virgola dei decimali, punto delle
// migliaia, segno meno tipografico, "n.d." per un valore che manca. Qui cambia solo l'unità: i file
// del progetto Bayesian danno già rendimenti, volatilità e VaR in punti percentuali.
export { MINUS, ND };
export const num = (x: number | null | undefined, d = 2) => itNum(x, d);
/** da un valore già in punti percentuali: 2.31 diventa 2,31% */
export const pct = (x: number | null | undefined, d = 2) => (typeof x === 'number' && Number.isFinite(x) ? `${itNum(x, d)}%` : ND);
export const signed = (x: number | null | undefined, d = 1) => itSigned(x, d);
/** da un valore già in punti percentuali, con il segno: +1,23% e −0,80% */
export const signedPct = (x: number | null | undefined, d = 2) => (typeof x === 'number' && Number.isFinite(x) ? `${itSigned(x, d)}%` : ND);
// date di calendario 'AAAA-MM-GG' (senza fuso): solo riordinate, mai convertite
export const day = (iso: string | null | undefined) => isoDay(iso, true);
export const dayShort = (iso: string | null | undefined) => isoDay(iso, false);
const MONTHS = ['gen', 'feb', 'mar', 'apr', 'mag', 'giu', 'lug', 'ago', 'set', 'ott', 'nov', 'dic'];
/** il mese di una data di calendario, per gli assi dei grafici lunghi: 2024-01-02 diventa "gen 2024" */
export const monthYear = (iso: string | null | undefined) => {
  const m = typeof iso === 'string' ? /^(\d{4})-(\d{2})/.exec(iso) : null;
  const name = m ? MONTHS[Number(m[2]) - 1] : undefined;
  return m && name ? `${name} ${m[1]}` : ND;
};
// istanti UTC mostrati nell'ora del dispositivo: 24/12, 01:30
export const when = (iso: string | null | undefined) => dmHm(iso);
// prossima esecuzione del servizio: ogni giorno alle 00:30 UTC
export const nextRun = (after: string | null | undefined) => {
  const t = after ? new Date(after) : new Date();
  if (Number.isNaN(t.getTime())) return null;
  const n = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), t.getUTCDate(), 0, 30));
  if (n.getTime() <= t.getTime()) n.setUTCDate(n.getUTCDate() + 1);
  return n.toISOString();
};

export const DAY_IT: Record<string, string> = { Mon: 'Lun', Tue: 'Mar', Wed: 'Mer', Thu: 'Gio', Fri: 'Ven', Sat: 'Sab', Sun: 'Dom' };

// --------------------------------------------------------------------------------------------
// Modelli
// --------------------------------------------------------------------------------------------
// I colori dei modelli sono in design/tokens.css. Con molti modelli nello stesso grafico alcuni sono
// tratteggiati: il colore non è l'unico segno che li distingue.
export const MODEL_INFO: Record<string, { color: string; text: string; dash?: string }> = {
  HAR: { color: 'var(--model-har)', text: 'Regressione coniugata di log RV su ritardi (HAR) e giorni della settimana, finestra crescente; rendimento normale data la varianza realizzata' },
  'HAR-nodum': { color: 'var(--model-har-nodum)', dash: '5 3', text: 'Come HAR, senza le dummy del giorno della settimana' },
  'HAR-roll250': { color: 'var(--model-har-roll250)', text: 'Come HAR, stimata solo sugli ultimi 250 giorni' },
  'HAR-roll60': { color: 'var(--model-har-roll60)', dash: '5 3', text: 'Come HAR, stimata solo sugli ultimi 60 giorni' },
  'HAR-t': { color: 'var(--model-har-t)', text: 'Rendimento t di Student con scala data dalla previsione di HAR; scala c e gradi di libertà ν stimati su una griglia' },
  SV: { color: 'var(--model-sv)', text: 'Volatilità stocastica di Jacquier, Polson e Rossi (1994), errori normali; previsione con filtro particellare' },
  'SV-t': { color: 'var(--model-sv-t)', dash: '5 3', text: 'Volatilità stocastica con errori t di Student (Jacquier, Polson e Rossi, 2004)' },
  BMA: { color: 'var(--model-bma)', text: 'Media bayesiana dei modelli: pesi proporzionali alla verosimiglianza predittiva dei giorni passati' },
};
const SPARE = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)'];
export const modelColor = (m: string, i = 0) => MODEL_INFO[m]?.color || SPARE[i % SPARE.length];
export const modelDash = (m: string) => MODEL_INFO[m]?.dash;
export const MODEL_MUTED = 'var(--model-muted)';

// Esito del test di copertura del VaR. `alert`: il VaR sbaglia, ed è un avviso.
export const STATUS_INFO: Record<string, { label: string; alert: boolean; text: string }> = {
  coverage_ok: { label: 'OK', alert: false, text: 'copertura confermata' },
  inconclusive: { label: 'In corso', alert: false, text: 'evidenza non ancora sufficiente' },
  too_many_breaches: { label: 'Troppe violazioni', alert: true, text: 'troppe violazioni' },
  too_few_breaches: { label: 'Troppo prudente', alert: true, text: 'troppo poche violazioni' },
};

// --------------------------------------------------------------------------------------------
// Bayes factor della copertura del VaR (Parte 2), come in functions.R: S violazioni in n giorni,
// H0: theta = th0 contro H1 con prior locale Be(th0 phi, (1-th0) phi) o non locale (momento).
// --------------------------------------------------------------------------------------------
const LANCZOS = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313,
  -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
export function lgamma(x: number): number {
  if (x < 0.5) return Math.log(Math.PI / Math.abs(Math.sin(Math.PI * x))) - lgamma(1 - x);
  x -= 1;
  let a = LANCZOS[0];
  const t = x + 7.5;
  for (let i = 1; i < 9; i++) a += LANCZOS[i] / (x + i);
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
}
const lbeta = (a: number, b: number) => lgamma(a) + lgamma(b) - lgamma(a + b);
export function lbfLocal(S: number, n: number, th0: number, phi = 20) {
  const A = th0 * phi, B = (1 - th0) * phi;
  return lbeta(S + A, n - S + B) - lbeta(A, B) - S * Math.log(th0) - (n - S) * Math.log(1 - th0);
}
export function lbfNonlocal(S: number, n: number, th0: number, phi = 20) {
  const A = th0 * phi, B = (1 - th0) * phi;
  const m2 = (a: number, b: number) => {
    const e1 = a / (a + b), e2 = (a * (a + 1)) / ((a + b) * (a + b + 1));
    return e2 - 2 * th0 * e1 + th0 * th0;
  };
  return lbfLocal(S, n, th0, phi) + Math.log(m2(S + A, n - S + B)) - Math.log(m2(A, B));
}
export const LOG10 = Math.log(10);

// --------------------------------------------------------------------------------------------
// Decisione settimanale (Parte 5): perdite realizzate per una soglia k = l2/(l1+l2), l1 + l2 = 1,
// come la Tabella 9 di 5_decision.R
// --------------------------------------------------------------------------------------------
export function decisionRecord(d: Decisions | undefined, k: number) {
  if (!d) return null;
  const p: number[] = [], h: number[] = [];
  d.date.forEach((_, i) => { const hi = d.high[i]; if (hi !== null && hi !== undefined) { p.push(d.p_high[i]); h.push(hi); } });
  const n = p.length;
  if (!n) return null;
  const mean = (f: (i: number) => number) => p.reduce((s, _, i) => s + f(i), 0) / n;
  const red = (i: number) => (p[i] > k ? 1 : 0);
  return {
    weeks: n,
    highShare: mean((i) => h[i]),
    reduceShare: mean(red),
    lossBayes: mean((i) => (1 - k) * (1 - red(i)) * h[i] + k * red(i) * (1 - h[i])),
    lossKeep: mean((i) => (1 - k) * h[i]),
    lossReduce: mean((i) => k * (1 - h[i])),
    brier: mean((i) => (p[i] - h[i]) ** 2),
    brierClim: mean((i) => (0.2 - h[i]) ** 2),
  };
}
