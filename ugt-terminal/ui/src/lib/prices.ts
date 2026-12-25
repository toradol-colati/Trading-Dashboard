import { useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { ApiError, checkServer, onReach, useApi } from './api';
import { hm } from './format';
import { link, type LinkState } from './live';

// Prezzi dal vivo. Due fonti, la stessa memoria:
//  - /api/prices/recent dà subito un punto al minuto, gli ultimi scambi e il libro degli ordini,
//    come l'API li ha letti dal flusso da quando è partita;
//  - il collegamento dal vivo aggiunge ogni nuovo scambio e ogni nuovo libro.
// Lo stato della scheda (in diretta, in ritardo, non raggiungibile, nessun prezzo) nasce da quanto
// è vecchio l'ultimo segno ricevuto per la coppia, non da un'etichetta fissa.

export type Tick = { time: number; symbol: string; price: number; volume: number | null; side: string | null; venue: string | null };
export type Level = [number, number];
export type Book = { time: number; symbol: string; bids: Level[]; asks: Level[] };
export type MinutePoint = { time: number; price: number };
export type Feed = { state: 'off' | 'starting' | 'ok' | 'error'; error: string | null };
export type Recent = {
  symbol: string;
  symbols: string[];
  since: string;
  now: string;
  points: MinutePoint[];
  last: Tick | null;
  seen: number | null;
  trades: Tick[];
  book: Book | null;
  feed: Feed;
};

export type SymbolState = {
  points: MinutePoint[];
  trades: Tick[];
  last: Tick | null;
  book: Book | null;
  /** ora di questo dispositivo dell'ultimo segno ricevuto per la coppia */
  seenLocal: number | null;
};

const MINUTE = 60_000;
const KEEP_POINTS = 24 * 60;
const KEEP_TRADES = 30;
/** oltre questo silenzio il prezzo è "in ritardo": il libro degli ordini arriva ogni secondo */
export const LATE_MS = 20_000;

export const EMPTY: SymbolState = { points: [], trades: [], last: null, book: null, seenLocal: null };

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

function validTick(t: unknown): t is Tick {
  const x = t as Tick;
  return !!x && typeof x.symbol === 'string' && num(x.price) !== null && x.price > 0 && num(x.time) !== null;
}

function validBook(b: unknown): b is Book {
  const x = b as Book;
  return !!x && typeof x.symbol === 'string' && num(x.time) !== null && Array.isArray(x.bids) && Array.isArray(x.asks);
}

/** Aggiunge uno scambio: l'ultimo prezzo del suo minuto, e mai un minuto già chiuso riscritto. */
export function withTick(state: SymbolState, tick: Tick, now: number): SymbolState {
  const bucket = Math.floor(tick.time / MINUTE) * MINUTE;
  let points = state.points;
  const tail = points[points.length - 1];
  if (!tail || bucket > tail.time) points = [...points, { time: bucket, price: tick.price }];
  else if (bucket === tail.time && (!state.last || tick.time >= state.last.time)) points = [...points.slice(0, -1), { time: bucket, price: tick.price }];
  if (points.length > KEEP_POINTS) points = points.slice(points.length - KEEP_POINTS);
  const newer = !state.last || tick.time >= state.last.time;
  return {
    points,
    trades: newer ? [tick, ...state.trades].slice(0, KEEP_TRADES) : state.trades,
    last: newer ? tick : state.last,
    book: state.book,
    seenLocal: now,
  };
}

export function withBook(state: SymbolState, book: Book, now: number): SymbolState {
  if (state.book && book.time < state.book.time) return { ...state, seenLocal: now };
  return { ...state, book, seenLocal: now };
}

/** Mette in memoria la risposta di /api/prices/recent senza perdere ciò che è arrivato dopo dal vivo. */
export function withRecent(state: SymbolState, recent: Recent, now: number): SymbolState {
  const serverNow = Date.parse(recent.now);
  const age = recent.seen !== null && Number.isFinite(serverNow) ? Math.max(0, serverNow - recent.seen) : null;
  const seenFromServer = age === null ? null : now - age;
  let next: SymbolState = {
    points: recent.points.filter((p) => num(p.time) !== null && num(p.price) !== null),
    trades: recent.trades.filter(validTick).slice(0, KEEP_TRADES),
    last: validTick(recent.last) ? recent.last : null,
    book: validBook(recent.book) ? recent.book : null,
    seenLocal: seenFromServer,
  };
  // quello che il collegamento dal vivo ha portato dopo la risposta resta
  if (state.last && (!next.last || state.last.time > next.last.time)) {
    const fresh = state.trades.filter((t) => !next.last || t.time > next.last.time).reverse();
    for (const t of fresh) next = withTick(next, t, now);
  }
  if (state.book && (!next.book || state.book.time > next.book.time)) next = { ...next, book: state.book };
  const seen = Math.max(state.seenLocal ?? 0, seenFromServer ?? 0);
  return { ...next, seenLocal: seen > 0 ? seen : null };
}

export type PriceStatus =
  | { kind: 'loading' }
  | { kind: 'unreachable'; message: string }
  | { kind: 'empty'; reason: string }
  | { kind: 'live'; at: number }
  | { kind: 'late'; at: number; lateMs: number; reason: string | null };

type StatusInput = {
  now: number;
  state: SymbolState;
  /** l'ultima lettura di /api/prices/recent è fallita */
  httpError: ApiError | null;
  /** è arrivata almeno una risposta di /api/prices/recent */
  loaded: boolean;
  link: LinkState;
  feed: Feed | null;
  since: string | null;
};

export function priceStatus({ now, state, httpError, loaded, link: linkState, feed, since }: StatusInput): PriceStatus {
  // né la lettura né il collegamento dal vivo: nessun numero resta sullo schermo
  if (httpError && linkState !== 'open') return { kind: 'unreachable', message: httpError.message };
  if (!state.last) {
    if (!loaded && !httpError) return { kind: 'loading' };
    if (httpError) return { kind: 'unreachable', message: httpError.message };
    if (feed?.state === 'off') return { kind: 'empty', reason: "L'API lavora senza database e non legge i prezzi." };
    if (feed?.state === 'starting') return { kind: 'empty', reason: "L'API sta aprendo il flusso dei prezzi." };
    if (feed?.state === 'error') return { kind: 'empty', reason: `L'API non riesce a leggere il flusso dei prezzi${feed.error ? `: ${feed.error}` : '.'}` };
    return { kind: 'empty', reason: `Nessun prezzo ricevuto per questa coppia da quando l'API è partita${since ? `, alle ${hm(since)}` : ''}.` };
  }
  const at = Math.max(state.last.time, state.book?.time ?? 0);
  const silent = state.seenLocal === null ? Infinity : now - state.seenLocal;
  if (silent >= LATE_MS) {
    const reason = feed?.state === 'error' ? "L'API non riesce a leggere il flusso dei prezzi." : null;
    return { kind: 'late', at, lateMs: Number.isFinite(silent) ? silent : now - at, reason };
  }
  return { kind: 'live', at };
}

export type Change = { abs: number; frac: number; whole: boolean; from: number };

/**
 * Variazione sull'intervallo chiesto. `whole` dice se la memoria copre tutto l'intervallo (allora
 * si scrive "nell'ultima ora"); altrimenti la variazione parte dal primo punto che c'è ("dalle hh:mm").
 */
export function changeOver(points: MinutePoint[], last: number, now: number, windowMs: number): Change | null {
  if (!points.length) return null;
  const start = now - windowMs;
  let ref: MinutePoint | null = null;
  let whole = false;
  for (const p of points) {
    if (p.time <= start) ref = p;
    else break;
  }
  // un punto più vecchio dell'intervallo vale come inizio solo se è vicino: non un prezzo di ore prima
  if (ref && start - ref.time <= 5 * MINUTE) whole = true;
  else ref = points.find((p) => p.time > start) ?? null;
  if (!ref || ref.price <= 0) return null;
  if (!whole && now - ref.time < 2 * MINUTE) return null;
  return { abs: last - ref.price, frac: last / ref.price - 1, whole, from: ref.time };
}

/** I punti da disegnare: quelli dell'intervallo, più l'ultimo prezzo come punto finale. */
export function chartPoints(state: SymbolState, now: number, windowMs: number): MinutePoint[] {
  const start = now - windowMs;
  const points = state.points.filter((p) => p.time >= start);
  if (state.last && state.last.time >= start) {
    const tail = points[points.length - 1];
    const bucket = Math.floor(state.last.time / MINUTE) * MINUTE;
    if (tail && tail.time === bucket) points[points.length - 1] = { time: state.last.time, price: state.last.price };
    else if (!tail || state.last.time > tail.time) points.push({ time: state.last.time, price: state.last.price });
  }
  return points;
}

export const spread = (book: Book | null): number | null => {
  const bid = book?.bids[0]?.[0];
  const ask = book?.asks[0]?.[0];
  return typeof bid === 'number' && typeof ask === 'number' ? ask - bid : null;
};

// ── memoria condivisa ────────────────────────────────────────────────────────

const states = new Map<string, SymbolState>();
const listeners = new Set<() => void>();
let lastTickAt: number | null = null;
let wired = false;

const emit = () => {
  for (const fn of [...listeners]) fn();
};

function wire(): void {
  if (wired) return;
  wired = true;
  // il server è appena tornato a rispondere: il collegamento dal vivo si riapre subito, senza aspettare il suo passo
  onReach((r) => {
    if (r === 'up' && link.state() !== 'open') link.restart();
  });
  // il collegamento dal vivo è caduto (può essere il server che non c'è più) o si è riaperto (può
  // essere tornato): lo si chiede subito al server, senza aspettare che una scheda rilegga
  link.watch(() => {
    const now = link.state();
    if (now === 'closed') checkServer('lost');
    else if (now === 'open') checkServer('found');
  });
  link.on('prices', (data) => {
    if (!Array.isArray(data)) return;
    const now = Date.now();
    let changed = false;
    for (const t of data) {
      if (!validTick(t)) continue;
      const key = t.symbol.toUpperCase();
      states.set(key, withTick(states.get(key) ?? EMPTY, t, now));
      if (lastTickAt === null || t.time > lastTickAt) lastTickAt = t.time;
      changed = true;
    }
    if (changed) emit();
  });
  link.on('book', (data) => {
    if (!Array.isArray(data)) return;
    const now = Date.now();
    let changed = false;
    for (const b of data) {
      if (!validBook(b)) continue;
      const key = b.symbol.toUpperCase();
      states.set(key, withBook(states.get(key) ?? EMPTY, b, now));
      changed = true;
    }
    if (changed) emit();
  });
}

const subscribe = (fn: () => void) => {
  wire();
  listeners.add(fn);
  return () => listeners.delete(fn);
};

/** Stato del collegamento dal vivo. */
export function useLink(): LinkState {
  return useSyncExternalStore(link.watch, link.state, link.state);
}

/** Ora dell'ultimo scambio arrivato dal vivo, di qualunque coppia (per il piè di pagina). */
export function useLastTickAt(): number | null {
  return useSyncExternalStore(subscribe, () => lastTickAt, () => lastTickAt);
}

/** Un orologio che batte ogni secondo: lo stato "in ritardo" dipende dal tempo che passa. */
export function useNow(stepMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), stepMs);
    return () => window.clearInterval(id);
  }, [stepMs]);
  return now;
}

export type PriceView = {
  symbol: string | null;
  /** coppie che l'API ha visto nel flusso */
  symbols: string[];
  status: PriceStatus;
  state: SymbolState;
  points: MinutePoint[];
  change: Change | null;
  retry: () => void;
};

// La coppia mostrata quando nessuna è stata scelta: è quella che l'API ha indicato l'ultima volta. Resta
// scritta nella scheda anche quando l'API smette di rispondere (il prezzo no: quello sparisce).
let lastDefault: string | null = null;

/**
 * Tutto quello che serve a una scheda del prezzo. `symbol` nullo: la prima coppia che l'API ha
 * visto nel flusso.
 */
export function usePrice(symbol: string | null, minutes = 60): PriceView {
  const linkState = useLink();
  const now = useNow();
  const query = `/api/prices/recent?minutes=${minutes}${symbol ? `&symbol=${encodeURIComponent(symbol)}` : ''}`;
  // con il collegamento dal vivo aperto la lettura serve solo a riallineare i minuti; senza, fa da flusso
  const recent = useApi<Recent>(query, { refreshMs: linkState === 'open' ? 30_000 : 5_000, retryMs: 5_000 });
  const key = (symbol || recent.data?.symbol || lastDefault || '').toUpperCase() || null;

  useEffect(() => {
    const r = recent.data;
    if (!r) return;
    const k = r.symbol.toUpperCase();
    if (!symbol) lastDefault = k;
    states.set(k, withRecent(states.get(k) ?? EMPTY, r, Date.now()));
    emit();
  }, [recent.data, symbol]);

  // il collegamento è aperto ma muto, mentre l'API dice che i prezzi arrivano: è rimasto appeso
  useEffect(() => {
    const r = recent.data;
    if (!r || linkState !== 'open' || r.seen === null) return;
    const serverAge = Date.parse(r.now) - r.seen;
    if (serverAge < 5_000 && link.quietFor(Date.now()) > LATE_MS) link.restart();
  }, [recent.data, linkState]);

  const state = useSyncExternalStore(
    subscribe,
    () => (key ? states.get(key) ?? EMPTY : EMPTY),
    () => EMPTY,
  );

  const status = priceStatus({
    now,
    state,
    httpError: recent.error,
    loaded: recent.data !== null,
    link: linkState,
    feed: recent.data?.feed ?? null,
    since: recent.data?.since ?? null,
  });
  const windowMs = minutes * MINUTE;
  const shown = status.kind === 'live' || status.kind === 'late';
  const points = useMemo(() => (shown ? chartPoints(state, now, windowMs) : []), [shown, state, now, windowMs]);
  const change = shown && state.last ? changeOver(state.points, state.last.price, now, windowMs) : null;
  const retry = () => {
    recent.reload();
    link.restart();
  };
  return { symbol: key, symbols: recent.data?.symbols ?? [], status, state: shown ? state : EMPTY, points, change, retry };
}
