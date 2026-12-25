import { describe, expect, it } from 'vitest';
import { Hub, PriceStore, fieldsOf, idTime, parseBook, parseTick, route } from './hub.js';

const T0 = Date.UTC(2026, 0, 5, 10, 0, 0);     // a fixed moment: no test depends on the clock
const tick = (symbol: string, price: number, at: number, volume = 0.5) => ({ time: at, venue: 'binance', symbol, price, volume, side: 'buy' });
const entry = (channel: string, data: unknown) => ['channel', channel, 'data', JSON.stringify(data)];

describe('parseTick', () => {
  it('reads a tick as worker-broker writes it', () => {
    expect(parseTick(tick('BTCEUR', 100.5, T0 + 0.4), 1)).toEqual({ time: T0, symbol: 'BTCEUR', price: 100.5, volume: 0.5, side: 'buy', venue: 'binance' });
  });
  it('accepts numbers written as text and a lower-case symbol', () => {
    expect(parseTick({ symbol: 'etheur', price: '2500.10', volume: '1' }, T0)).toMatchObject({ symbol: 'ETHEUR', price: 2500.1, volume: 1, time: T0 });
  });
  it('refuses what has no price or no symbol', () => {
    expect(parseTick({ symbol: 'BTCEUR' }, T0)).toBeNull();
    expect(parseTick({ symbol: 'BTCEUR', price: 0 }, T0)).toBeNull();
    expect(parseTick({ symbol: 'BTC/EUR', price: 1 }, T0)).toBeNull();
    expect(parseTick({ price: 10 }, T0)).toBeNull();
    expect(parseTick(null, T0)).toBeNull();
  });
});

describe('parseBook', () => {
  it('puts the best price first on both sides and keeps five levels', () => {
    const b = parseBook({
      symbol: 'BTCEUR', time: T0,
      bids: [['99', '1'], ['100', '2'], ['98', '1'], ['97', '1'], ['96', '1'], ['95', '1']],
      asks: [['103', '1'], ['101', '3'], ['102', '1']],
    }, 1);
    expect(b?.bids.map((l) => l[0])).toEqual([100, 99, 98, 97, 96]);
    expect(b?.asks.map((l) => l[0])).toEqual([101, 102, 103]);
    expect(b?.bids[0]).toEqual([100, 2]);
  });
  it('refuses a snapshot without levels', () => {
    expect(parseBook({ symbol: 'BTCEUR', bids: [], asks: [] }, T0)).toBeNull();
    expect(parseBook({ symbol: 'BTCEUR', bids: [['x', 'y']] }, T0)).toBeNull();
  });
});

describe('PriceStore', () => {
  it('keeps one point a minute, the last price of that minute', () => {
    const s = new PriceStore(T0);
    s.addTick(parseTick(tick('BTCEUR', 100, T0 + 1_000), 0)!);
    s.addTick(parseTick(tick('BTCEUR', 101, T0 + 30_000), 0)!);
    s.addTick(parseTick(tick('BTCEUR', 102, T0 + 61_000), 0)!);
    const r = s.recent('btceur', 60, T0 + 120_000);
    expect(r.points).toEqual([{ time: T0, price: 101 }, { time: T0 + 60_000, price: 102 }]);
    expect(r.last?.price).toBe(102);
    expect(r.trades.map((t) => t.price)).toEqual([102, 101, 100]);
  });
  it('does not rewrite a closed minute with a late tick, and keeps the newest as last price', () => {
    const s = new PriceStore(T0);
    s.addTick(parseTick(tick('BTCEUR', 100, T0 + 1_000), 0)!);
    s.addTick(parseTick(tick('BTCEUR', 105, T0 + 70_000), 0)!);
    s.addTick(parseTick(tick('BTCEUR', 90, T0 + 2_000), 0)!);
    const r = s.recent('BTCEUR', 60, T0 + 120_000);
    expect(r.points).toEqual([{ time: T0, price: 100 }, { time: T0 + 60_000, price: 105 }]);
    expect(r.last?.price).toBe(105);
  });
  it('answers only the minutes asked for, and nothing for a symbol never seen', () => {
    const s = new PriceStore(T0);
    for (let m = 0; m < 90; m++) s.addTick(parseTick(tick('BTCEUR', 100 + m, T0 + m * 60_000), 0)!);
    const now = T0 + 90 * 60_000;
    expect(s.recent('BTCEUR', 60, now).points).toHaveLength(60);
    expect(s.recent('BTCEUR', 60, now).points[0].price).toBe(130);
    const none = s.recent('SOLEUR', 60, now);
    expect(none.points).toEqual([]);
    expect(none.last).toBeNull();
    expect(none.book).toBeNull();
    expect(none.symbols).toEqual(['BTCEUR']);
  });
  it('keeps at most sixty trades and a day of minutes', () => {
    const s = new PriceStore(T0);
    for (let m = 0; m < 1500; m++) s.addTick(parseTick(tick('BTCEUR', 1 + m, T0 + m * 60_000), 0)!);
    const r = s.recent('BTCEUR', 1440, T0 + 1500 * 60_000);
    expect(r.points.length).toBeLessThanOrEqual(1440);
    expect(r.trades).toHaveLength(30);
  });
  it('keeps the newest book of each symbol', () => {
    const s = new PriceStore(T0);
    s.addBook(parseBook({ symbol: 'ETHEUR', time: T0 + 5, bids: [[10, 1]], asks: [[11, 1]] }, 0)!);
    s.addBook(parseBook({ symbol: 'ETHEUR', time: T0 + 1, bids: [[9, 1]], asks: [[12, 1]] }, 0)!);
    expect(s.recent('ETHEUR', 60, T0 + 10).book?.bids[0][0]).toBe(10);
    expect(s.recent('ETHEUR', 60, T0 + 10).seen).toBe(T0 + 5);
  });
});

describe('Hub', () => {
  it('gives every subscribed socket every message (two sockets, same messages)', () => {
    const hub = new Hub();
    const a: string[] = [];
    const b: string[] = [];
    const c: string[] = [];
    hub.add((t) => a.push(t)).channels.add('prices');
    hub.add((t) => b.push(t)).channels.add('prices');
    hub.add((t) => c.push(t)).channels.add('news');
    for (let i = 0; i < 200; i++) {
      hub.queueTick(parseTick(tick('BTCEUR', 100 + i, T0 + i), 0)!);
      hub.flushTicks();
    }
    expect(a).toHaveLength(200);
    expect(b).toEqual(a);
    expect(c).toHaveLength(0);
  });
  it('sends the newest tick of each symbol once per flush', () => {
    const hub = new Hub();
    const got: any[] = [];
    hub.add((t) => got.push(JSON.parse(t))).channels.add('prices');
    hub.queueTick(parseTick(tick('BTCEUR', 100, T0), 0)!);
    hub.queueTick(parseTick(tick('BTCEUR', 101, T0 + 1), 0)!);
    hub.queueTick(parseTick(tick('ETHEUR', 50, T0 + 2), 0)!);
    hub.flushTicks();
    hub.flushTicks();
    expect(got).toHaveLength(1);
    expect(got[0].channel).toBe('prices');
    expect(got[0].data.map((t: any) => [t.symbol, t.price])).toEqual([['BTCEUR', 101], ['ETHEUR', 50]]);
  });
  it('goes on when a socket fails, and forgets a removed socket', () => {
    const hub = new Hub();
    const ok: string[] = [];
    const bad = hub.add(() => { throw new Error('closed'); });
    bad.channels.add('news');
    const good = hub.add((t) => ok.push(t));
    good.channels.add('news');
    hub.publish('news', { id: 1 });
    expect(ok).toEqual(['{"channel":"news","data":{"id":1}}']);
    hub.remove(good);
    hub.publish('news', { id: 2 });
    expect(ok).toHaveLength(1);
    expect(hub.size).toBe(1);
  });
});

describe('route', () => {
  it('keeps order books apart from trades of the same stream', () => {
    const store = new PriceStore(T0);
    const hub = new Hub();
    const got: any[] = [];
    const c = hub.add((t) => got.push(JSON.parse(t)));
    c.channels.add('prices');
    c.channels.add('book');
    route(store, hub, 'stream:prices', `${T0}-0`, entry('prices', tick('BTCEUR', 100, T0)));
    route(store, hub, 'stream:prices', `${T0 + 1}-0`, entry('book', { symbol: 'BTCEUR', time: T0 + 1, bids: [['99', '1']], asks: [['101', '1']] }));
    hub.flushTicks();
    hub.flushBooks();
    expect(got.map((m) => m.channel)).toEqual(['prices', 'book']);
    expect(got[0].data[0].price).toBe(100);
    expect(got[1].data[0].asks[0]).toEqual([101, 1]);
    expect(store.recent('BTCEUR', 60, T0 + 10).last?.price).toBe(100);
  });
  it('relays the other streams on the channel named after them', () => {
    const hub = new Hub();
    const got: any[] = [];
    hub.add((t) => got.push(JSON.parse(t))).channels.add('news');
    route(new PriceStore(T0), hub, 'stream:news', `${T0}-0`, entry('news', { title: 'x' }));
    route(new PriceStore(T0), hub, 'stream:news', `${T0}-1`, ['channel', 'news', 'data', '{not json']);
    expect(got).toEqual([{ channel: 'news', data: { title: 'x' } }]);
  });
  it('fills the store without a hub (what is already in the stream at start)', () => {
    const store = new PriceStore(T0);
    route(store, null, 'stream:prices', `${T0}-0`, entry('prices', { symbol: 'BTCEUR', price: 7 }));
    expect(store.recent('BTCEUR', 60, T0 + 10).last).toMatchObject({ price: 7, time: T0 });
  });
});

describe('helpers', () => {
  it('reads the fields and the time of a stream entry', () => {
    expect(fieldsOf(['a', '1', 'b', '2', 'odd'])).toEqual({ a: '1', b: '2' });
    expect(idTime('1798070400000-3')).toBe(1798070400000);
  });
});
