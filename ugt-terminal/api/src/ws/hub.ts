// Live data kept in memory by the API: what the page needs to draw the price card without a
// database table behind it (worker-broker writes ticks and order book snapshots only to the Redis
// stream stream:prices). Nothing here is made up: a symbol exists only after a message carried it,
// and the history starts when this process started reading.

export type Tick = { time: number; symbol: string; price: number; volume: number | null; side: string | null; venue: string | null };
export type Level = [price: number, quantity: number];
export type Book = { time: number; symbol: string; bids: Level[]; asks: Level[] };
export type MinutePoint = { time: number; price: number };

const MINUTE = 60_000;
const KEEP_MINUTES = 24 * 60;          // per-minute closes kept for a day
const KEEP_TRADES = 60;

const num = (x: unknown): number | null => {
  const n = typeof x === 'string' && x.trim() !== '' ? Number(x) : x;
  return typeof n === 'number' && Number.isFinite(n) ? n : null;
};
const symbolOf = (x: unknown): string | null =>
  (typeof x === 'string' && /^[A-Za-z0-9]{2,20}$/.test(x) ? x.toUpperCase() : null);

/** A trade tick as worker-broker writes it, or null when a field that matters is missing. */
export function parseTick(raw: unknown, fallbackTime: number): Tick | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  const symbol = symbolOf(r.symbol);
  const price = num(r.price);
  if (!symbol || price === null || price <= 0) return null;
  const time = num(r.time);
  return {
    time: time !== null && time > 0 ? Math.round(time) : fallbackTime,
    symbol,
    price,
    volume: num(r.volume),
    side: typeof r.side === 'string' ? r.side : null,
    venue: typeof r.venue === 'string' ? r.venue : null,
  };
}

const levels = (x: unknown): Level[] => {
  if (!Array.isArray(x)) return [];
  const out: Level[] = [];
  for (const l of x) {
    if (!Array.isArray(l)) continue;
    const p = num(l[0]);
    const q = num(l[1]);
    if (p !== null && q !== null && p > 0 && q >= 0) out.push([p, q]);
  }
  return out;
};

/** An order book snapshot (five levels a side), or null when it has no usable level. */
export function parseBook(raw: unknown, fallbackTime: number): Book | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  const symbol = symbolOf(r.symbol);
  if (!symbol) return null;
  // best price first on both sides, whatever order the venue used
  const bids = levels(r.bids).sort((a, b) => b[0] - a[0]).slice(0, 5);
  const asks = levels(r.asks).sort((a, b) => a[0] - b[0]).slice(0, 5);
  if (!bids.length && !asks.length) return null;
  const time = num(r.time);
  return { time: time !== null && time > 0 ? Math.round(time) : fallbackTime, symbol, bids, asks };
}

type SymbolState = {
  minutes: MinutePoint[];              // one point a minute: the last price of that minute, oldest first
  trades: Tick[];                      // newest first
  last: Tick | null;
  book: Book | null;
  seen: number;                        // time of the last message of any kind
};

export class PriceStore {
  private bySymbol = new Map<string, SymbolState>();
  readonly startedAt: number;

  constructor(now: number = Date.now()) {
    this.startedAt = now;
  }

  private state(symbol: string): SymbolState {
    let s = this.bySymbol.get(symbol);
    if (!s) {
      s = { minutes: [], trades: [], last: null, book: null, seen: 0 };
      this.bySymbol.set(symbol, s);
    }
    return s;
  }

  addTick(t: Tick): void {
    const s = this.state(t.symbol);
    s.seen = Math.max(s.seen, t.time);
    // ticks of two venues can arrive slightly out of order: the newest one stays the last price
    if (!s.last || t.time >= s.last.time) s.last = t;
    s.trades.unshift(t);
    if (s.trades.length > KEEP_TRADES) s.trades.length = KEEP_TRADES;
    const bucket = Math.floor(t.time / MINUTE) * MINUTE;
    const tail = s.minutes[s.minutes.length - 1];
    if (tail && tail.time === bucket) tail.price = t.price;
    else if (!tail || bucket > tail.time) {
      s.minutes.push({ time: bucket, price: t.price });
      if (s.minutes.length > KEEP_MINUTES) s.minutes.splice(0, s.minutes.length - KEEP_MINUTES);
    }
    // a tick older than the last closed minute does not rewrite history
  }

  addBook(b: Book): void {
    const s = this.state(b.symbol);
    s.seen = Math.max(s.seen, b.time);
    if (!s.book || b.time >= s.book.time) s.book = b;
  }

  symbols(): string[] {
    return [...this.bySymbol.keys()].sort();
  }

  /** What the page needs for one symbol: a point a minute for the last `minutes`, last trades, last book. */
  recent(symbol: string, minutes: number, now: number = Date.now()) {
    const s = this.bySymbol.get(symbol.toUpperCase());
    const from = now - minutes * MINUTE;
    return {
      symbol: symbol.toUpperCase(),
      symbols: this.symbols(),
      since: new Date(this.startedAt).toISOString(),
      now: new Date(now).toISOString(),
      points: s ? s.minutes.filter((p) => p.time >= from) : [],
      last: s?.last ?? null,
      seen: s && s.seen ? s.seen : null,
      trades: s ? s.trades.slice(0, 30) : [],
      book: s?.book ?? null,
    };
  }
}

// --------------------------------------------------------------------------------------------
// Fan-out: every open socket gets every message of the channels it asked for. Trade ticks and
// order books arrive many times a second, so only the newest per symbol is sent, at a fixed pace.
// --------------------------------------------------------------------------------------------
export type Send = (text: string) => void;
type Client = { send: Send; channels: Set<string> };

export class Hub {
  private clients = new Set<Client>();
  private ticks = new Map<string, Tick>();
  private books = new Map<string, Book>();

  add(send: Send): Client {
    const c: Client = { send, channels: new Set() };
    this.clients.add(c);
    return c;
  }

  remove(c: Client): void {
    this.clients.delete(c);
  }

  get size(): number {
    return this.clients.size;
  }

  publish(channel: string, data: unknown): void {
    if (!this.clients.size) return;
    let text: string | null = null;
    for (const c of this.clients) {
      if (!c.channels.has(channel)) continue;
      text ??= JSON.stringify({ channel, data });
      try { c.send(text); } catch { /* a socket that is closing: its close event removes it */ }
    }
  }

  queueTick(t: Tick): void {
    this.ticks.set(t.symbol, t);
  }

  queueBook(b: Book): void {
    this.books.set(b.symbol, b);
  }

  flushTicks(): void {
    if (!this.ticks.size) return;
    const data = [...this.ticks.values()];
    this.ticks.clear();
    this.publish('prices', data);
  }

  flushBooks(): void {
    if (!this.books.size) return;
    const data = [...this.books.values()];
    this.books.clear();
    this.publish('book', data);
  }
}

/** Fields of a Redis stream entry ([k, v, k, v, …]) as an object. */
export function fieldsOf(fields: string[]): Record<string, string> {
  const o: Record<string, string> = {};
  for (let i = 0; i + 1 < fields.length; i += 2) o[fields[i]] = fields[i + 1];
  return o;
}

/** Milliseconds in a Redis stream id ("1798070400000-0"). */
export const idTime = (id: string): number => {
  const ms = Number(String(id).split('-')[0]);
  return Number.isFinite(ms) ? ms : Date.now();
};

/**
 * One entry of a stream, routed: ticks and books of stream:prices go to the store and to the paced
 * queues, every other stream is relayed as it is on the channel named after it.
 */
export function route(store: PriceStore, hub: Hub | null, stream: string, id: string, fields: string[]): void {
  const f = fieldsOf(fields);
  let data: unknown;
  try { data = JSON.parse(f.data); } catch { return; }
  const at = idTime(id);
  if (stream === 'stream:prices') {
    if (f.channel === 'book') {
      const b = parseBook(data, at);
      if (b) { store.addBook(b); hub?.queueBook(b); }
    } else {
      const t = parseTick(data, at);
      if (t) { store.addTick(t); hub?.queueTick(t); }
    }
    return;
  }
  hub?.publish(stream.split(':')[1] ?? stream, data);
}
