import { describe, expect, it } from 'vitest';
import { ApiError } from './api';
import {
  EMPTY, LATE_MS, chartPoints, changeOver, priceStatus, spread, withBook, withRecent, withTick,
  type Book, type Recent, type SymbolState, type Tick,
} from './prices';

const M = 60_000;
const T0 = Date.UTC(2026, 0, 5, 10, 0, 0);
const tick = (price: number, at: number, symbol = 'BTCEUR'): Tick => ({ time: at, symbol, price, volume: 0.1, side: 'buy', venue: 'test' });
const book = (at: number, bid: number, ask: number): Book => ({ time: at, symbol: 'BTCEUR', bids: [[bid, 1]], asks: [[ask, 1]] });
const recent = (over: Partial<Recent>): Recent => ({
  symbol: 'BTCEUR', symbols: ['BTCEUR'], since: new Date(T0 - 3600_000).toISOString(), now: new Date(T0).toISOString(),
  points: [], last: null, seen: null, trades: [], book: null, feed: { state: 'ok', error: null }, ...over,
});
const fill = (ticks: Tick[], now = T0): SymbolState => ticks.reduce((s, t) => withTick(s, t, now), EMPTY);

describe('withTick', () => {
  it('tiene l\'ultimo prezzo di ogni minuto', () => {
    const s = fill([tick(100, T0 + 1000), tick(101, T0 + 30_000), tick(102, T0 + 61_000)]);
    expect(s.points).toEqual([{ time: T0, price: 101 }, { time: T0 + M, price: 102 }]);
    expect(s.last?.price).toBe(102);
    expect(s.trades.map((t) => t.price)).toEqual([102, 101, 100]);
  });
  it('uno scambio arrivato tardi non riscrive un minuto chiuso né l\'ultimo prezzo', () => {
    const s = fill([tick(100, T0 + 1000), tick(105, T0 + 70_000), tick(90, T0 + 2000)]);
    expect(s.points).toEqual([{ time: T0, price: 100 }, { time: T0 + M, price: 105 }]);
    expect(s.last?.price).toBe(105);
    expect(s.trades.map((t) => t.price)).toEqual([105, 100]);
  });
  it('non cresce senza fine', () => {
    let s = EMPTY;
    for (let m = 0; m < 1600; m++) s = withTick(s, tick(1 + m, T0 + m * M), T0);
    expect(s.points).toHaveLength(1440);
    expect(s.trades).toHaveLength(30);
  });
  it('non cambia lo stato che riceve', () => {
    const a = fill([tick(100, T0)]);
    const copy = JSON.stringify(a);
    withTick(a, tick(101, T0 + 10), T0);
    expect(JSON.stringify(a)).toBe(copy);
  });
});

describe('withRecent', () => {
  it('prende i punti dall\'API e l\'età del segno dall\'orologio del server', () => {
    const now = T0 + 999_000; // l'orologio del dispositivo è avanti: non conta
    const s = withRecent(EMPTY, recent({
      points: [{ time: T0 - M, price: 99 }], last: tick(99.5, T0 - 4000), seen: T0 - 4000, trades: [tick(99.5, T0 - 4000)],
    }), now);
    expect(s.points).toEqual([{ time: T0 - M, price: 99 }]);
    expect(s.last?.price).toBe(99.5);
    expect(s.seenLocal).toBe(now - 4000);
  });
  it('non perde gli scambi arrivati dal vivo dopo la risposta', () => {
    const live = fill([tick(100, T0 - 10_000), tick(103, T0 + 5000), tick(104, T0 + 65_000)], T0 + 65_000);
    const s = withRecent(live, recent({ points: [{ time: T0 - M, price: 100 }], last: tick(100, T0 - 10_000), seen: T0 - 10_000, trades: [tick(100, T0 - 10_000)] }), T0 + 66_000);
    expect(s.last?.price).toBe(104);
    expect(s.points).toEqual([{ time: T0 - M, price: 100 }, { time: T0, price: 103 }, { time: T0 + M, price: 104 }]);
    expect(s.trades.map((t) => t.price)).toEqual([104, 103, 100]);
    // il segno più recente resta quello arrivato dal vivo, non quello (più vecchio) della risposta
    expect(s.seenLocal).toBe(T0 + 65_000);
  });
  it('senza prezzi resta vuoto, e scarta righe che non sono numeri', () => {
    expect(withRecent(EMPTY, recent({}), T0)).toEqual(EMPTY);
    const s = withRecent(EMPTY, recent({ points: [{ time: T0, price: 1 }, { time: T0, price: null } as never], trades: [{ symbol: 'X' } as never] }), T0);
    expect(s.points).toHaveLength(1);
    expect(s.trades).toHaveLength(0);
  });
  it('tiene il libro più recente', () => {
    const live = withBook(EMPTY, book(T0 + 10, 10, 11), T0 + 10);
    expect(withRecent(live, recent({ book: book(T0 - 10, 9, 12) }), T0 + 20).book?.bids[0][0]).toBe(10);
    expect(withRecent(live, recent({ book: book(T0 + 30, 9, 12), seen: T0 + 30, now: new Date(T0 + 30).toISOString() }), T0 + 40).book?.bids[0][0]).toBe(9);
  });
});

describe('priceStatus', () => {
  const base = { now: T0, httpError: null, loaded: true, link: 'open' as const, feed: { state: 'ok' as const, error: null }, since: null };
  const withPrice = { ...fill([tick(100, T0 - 2000)]), seenLocal: T0 - 2000 };
  const down = new ApiError('unreachable', 'Il server non risponde.');

  it('in diretta finché i segni arrivano', () => {
    expect(priceStatus({ ...base, state: withPrice })).toEqual({ kind: 'live', at: T0 - 2000 });
  });
  it('in ritardo quando il flusso tace, con da quanto', () => {
    const st = priceStatus({ ...base, now: T0 + 6 * M, state: withPrice });
    expect(st).toMatchObject({ kind: 'late', at: T0 - 2000, lateMs: 6 * M + 2000, reason: null });
    expect(priceStatus({ ...base, now: T0 - 2000 + LATE_MS - 1, state: withPrice }).kind).toBe('live');
    expect(priceStatus({ ...base, now: T0 - 2000 + LATE_MS, state: withPrice }).kind).toBe('late');
  });
  it('il libro degli ordini che arriva tiene il prezzo in diretta anche senza scambi', () => {
    const s = withBook(withPrice, book(T0 + 5 * M, 99, 101), T0 + 5 * M);
    expect(priceStatus({ ...base, now: T0 + 5 * M + 1000, state: s })).toEqual({ kind: 'live', at: T0 + 5 * M });
  });
  it('non raggiungibile quando né la lettura né il collegamento rispondono, anche con un prezzo in memoria', () => {
    for (const l of ['closed', 'connecting', 'idle'] as const) {
      expect(priceStatus({ ...base, state: withPrice, httpError: down, link: l })).toEqual({ kind: 'unreachable', message: 'Il server non risponde.' });
    }
    expect(priceStatus({ ...base, state: EMPTY, httpError: down, loaded: false, link: 'closed' }).kind).toBe('unreachable');
  });
  it('se la lettura fallisce ma il collegamento porta prezzi, i prezzi restano', () => {
    expect(priceStatus({ ...base, state: withPrice, httpError: down, link: 'open' }).kind).toBe('live');
    expect(priceStatus({ ...base, state: EMPTY, httpError: down, link: 'open' }).kind).toBe('unreachable');
  });
  it('nessun prezzo: dice perché', () => {
    expect(priceStatus({ ...base, state: EMPTY, loaded: false }).kind).toBe('loading');
    const reason = (feed: { state: 'off' | 'starting' | 'ok' | 'error'; error: string | null }) => {
      const st = priceStatus({ ...base, state: EMPTY, feed, since: new Date(2026, 0, 5, 9, 30).toISOString() });
      return st.kind === 'empty' ? st.reason : st.kind;
    };
    expect(reason({ state: 'off', error: null })).toContain('senza database');
    expect(reason({ state: 'starting', error: null })).toContain('sta aprendo');
    expect(reason({ state: 'error', error: 'ECONNREFUSED' })).toContain('ECONNREFUSED');
    expect(reason({ state: 'ok', error: null })).toContain('alle 09:30');
  });
  it('in ritardo perché l\'API non legge più: lo dice', () => {
    const st = priceStatus({ ...base, now: T0 + M, state: withPrice, feed: { state: 'error', error: 'x' } });
    expect(st.kind === 'late' && st.reason).toContain('non riesce a leggere');
  });
});

describe('changeOver', () => {
  const hour = 60 * M;
  const series = (from: number, n: number) => Array.from({ length: n }, (_, i) => ({ time: from + i * M, price: 100 + i }));
  it('sull\'ora intera quando la memoria la copre', () => {
    const pts = series(T0 - 90 * M, 91);
    const c = changeOver(pts, 200, T0, hour)!;
    expect(c.whole).toBe(true);
    expect(c.from).toBe(T0 - hour);
    expect(c.abs).toBe(200 - 130);
    expect(c.frac).toBeCloseTo(200 / 130 - 1, 12);
  });
  it('dal primo punto quando la memoria è più corta', () => {
    const pts = series(T0 - 20 * M, 21);
    const c = changeOver(pts, 110, T0, hour)!;
    expect(c.whole).toBe(false);
    expect(c.from).toBe(T0 - 20 * M);
    expect(c.abs).toBe(10);
  });
  it('un prezzo di ore prima non passa per l\'inizio dell\'ora', () => {
    const pts = [{ time: T0 - 5 * hour, price: 50 }, ...series(T0 - 10 * M, 11)];
    const c = changeOver(pts, 110, T0, hour)!;
    expect(c.whole).toBe(false);
    expect(c.from).toBe(T0 - 10 * M);
  });
  it('niente variazione senza storia', () => {
    expect(changeOver([], 100, T0, hour)).toBeNull();
    expect(changeOver([{ time: T0 - 30_000, price: 100 }], 101, T0, hour)).toBeNull();
    expect(changeOver([{ time: T0 - 5 * hour, price: 100 }], 101, T0, hour)).toBeNull();
  });
});

describe('chartPoints e spread', () => {
  it('chiude la linea sull\'ultimo prezzo', () => {
    const s = fill([tick(100, T0 - 2 * M), tick(101, T0 - M), tick(102, T0 - 20_000), tick(103, T0 - 5000)]);
    const pts = chartPoints(s, T0, 60 * M);
    expect(pts).toEqual([{ time: T0 - 2 * M, price: 100 }, { time: T0 - M, price: 103 }].slice(0, 1).concat([{ time: T0 - 5000, price: 103 }]));
  });
  it('lascia fuori ciò che è più vecchio dell\'intervallo', () => {
    const s = fill([tick(100, T0 - 3 * 60 * M), tick(101, T0 - 10 * M), tick(102, T0 - 5 * M)]);
    expect(chartPoints(s, T0, 60 * M).map((p) => p.price)).toEqual([101, 102]);
    expect(chartPoints(EMPTY, T0, 60 * M)).toEqual([]);
  });
  it('lo spread è lettera meno denaro, e manca se manca un lato', () => {
    expect(spread(book(T0, 99.5, 100.5))).toBe(1);
    expect(spread({ time: T0, symbol: 'X', bids: [], asks: [[1, 1]] })).toBeNull();
    expect(spread(null)).toBeNull();
  });
});
