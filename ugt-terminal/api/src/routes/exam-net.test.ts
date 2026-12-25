import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import fastify, { type FastifyInstance } from 'fastify';
import { mkdtemp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import examNetRoutes from './exam-net.js';

let dir: string;
let app: FastifyInstance;
let calls: { text: string; params?: unknown[] }[];
let rows: any[];

async function build(isMock = false) {
  const server = fastify();
  await server.register(examNetRoutes, {
    prefix: '/api/exam',
    netDir: join(dir, 'net'),
    inputDir: join(dir, 'input'),
    db: { isMock, query: async (text: string, params?: unknown[]) => { calls.push({ text, params }); return { rows }; } },
  });
  return server;
}

beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'exam-net-'));
  calls = [];
  rows = [];
  app = await build();
});

afterEach(async () => {
  await app.close();
  await rm(dir, { recursive: true, force: true });
});

const post = (url: string, payload: unknown, headers: Record<string, string> = {}) =>
  app.inject({ method: 'POST', url, payload: payload as any, headers });

describe('results', () => {
  it('reports a missing file as not available, without fallback data', async () => {
    const r = await app.inject({ method: 'GET', url: '/api/exam/net/na4/tab-copie' });
    expect(r.statusCode).toBe(404);
    expect(r.json().error).toBe('not_available');
    expect((await app.inject({ method: 'GET', url: '/api/exam/net/status' })).statusCode).toBe(404);
  });

  it('serves a file written by the service', async () => {
    await mkdir(join(dir, 'net', 'out', 'na4'), { recursive: true });
    await writeFile(join(dir, 'net', 'out', 'na4', 'tab-copie.json'), '{"project":"na4","blocks":[]}');
    await writeFile(join(dir, 'net', 'status.json'), '{"service":"exam-networks","steps":[]}');
    const r = await app.inject({ method: 'GET', url: '/api/exam/net/na4/tab-copie' });
    expect(r.statusCode).toBe(200);
    expect(r.json().project).toBe('na4');
    expect((await app.inject({ method: 'GET', url: '/api/exam/net/status' })).json().service).toBe('exam-networks');
  });

  it('refuses unknown projects and paths outside the results folder', async () => {
    await writeFile(join(dir, 'secret.json'), '{"x":1}');
    for (const url of ['/api/exam/net/bayesian/summary', '/api/exam/net/na4/..%2F..%2F..%2Fsecret', '/api/exam/net/na4/%2e%2e',
      '/api/exam/net/na4/.hidden', '/api/exam/net/na4/a%2Fb', '/api/exam/net/..%2Fx/y']) {
      const r = await app.inject({ method: 'GET', url });
      expect([400, 404]).toContain(r.statusCode);
      expect(r.body).not.toContain('"x":1');
    }
  });
});

describe('feed', () => {
  it('is refused in mock mode', async () => {
    const mock = await build(true);
    for (const url of ['/api/exam/feed/news', '/api/exam/feed/portfolio']) {
      const r = await mock.inject({ method: 'GET', url });
      expect(r.statusCode).toBe(503);
      expect(r.json().error).toBe('mock_mode');
    }
    expect(calls.length).toBe(0);
    await mock.close();
  });

  it('pages the news by collection time and id', async () => {
    rows = [
      { id: '00000000-0000-4000-8000-000000000001', source_code: 'FINANCIALTIMES', title: 'a', tickers: ['NVDA'], ingested_at: '2026-12-20T10:00:00.000001Z' },
      { id: '00000000-0000-4000-8000-000000000002', source_code: 'WSJ', title: 'b', tickers: null, ingested_at: '2026-12-20T10:00:00.000002Z' },
      { id: '00000000-0000-4000-8000-000000000003', source_code: 'WSJ', title: 'c', tickers: [], ingested_at: '2026-12-20T10:00:00.000003Z' },
    ];
    const r = await app.inject({ method: 'GET', url: '/api/exam/feed/news?limit=2&since=2026-12-01' });
    expect(r.statusCode).toBe(200);
    const body = r.json();
    expect(body.mode).toBe('live');
    expect(body.items.length).toBe(2);
    expect(body.items[1].tickers).toEqual([]);
    expect(body.next).toEqual({ after_ts: '2026-12-20T10:00:00.000002Z', after_id: '00000000-0000-4000-8000-000000000002' });
    expect(calls[0].params).toEqual(['2026-12-01', 3]);
    expect(calls[0].text).toContain('LEAST(a.published_at, a.ingested_at) >=');

    rows = rows.slice(2);
    const r2 = await app.inject({ method: 'GET', url: `/api/exam/feed/news?limit=2&after_ts=${body.next.after_ts}&after_id=${body.next.after_id}` });
    expect(r2.json().next).toBeNull();
    expect(calls[1].params).toEqual(['2026-12-20T10:00:00.000002Z', '00000000-0000-4000-8000-000000000002', 3]);
  });

  it('refuses malformed parameters', async () => {
    for (const q of ['limit=0', 'limit=5000', 'since=yesterday', 'after_ts=2026-12-20T10:00:00.000002Z', "since=2026-12-01';DROP TABLE x"]) {
      expect((await app.inject({ method: 'GET', url: `/api/exam/feed/news?${q}` })).statusCode).toBe(400);
    }
    expect(calls.length).toBe(0);
  });
});

describe('values entered by hand', () => {
  const position = { symbol: 'vwce.de', kind: 'etf', quantity: 12.5, broker: 'Directa' };

  it('stores, edits and removes a position, keeping the history', async () => {
    const added = await post('/api/exam/input/positions', position);
    expect(added.statusCode).toBe(201);
    const { item, version } = added.json();
    expect(item.symbol).toBe('VWCE.DE');
    expect(version).toBe(1);

    const edited = await app.inject({ method: 'PUT', url: `/api/exam/input/positions/${item.id}`, payload: { ...position, quantity: 20 } });
    expect(edited.json().item.quantity).toBe(20);
    expect(edited.json().item.created_at).toBe(item.created_at);
    expect(edited.json().version).toBe(2);

    const removed = await app.inject({ method: 'DELETE', url: `/api/exam/input/positions/${item.id}` });
    expect(removed.json().version).toBe(3);
    const list = (await app.inject({ method: 'GET', url: '/api/exam/input/positions' })).json();
    expect(list.items).toEqual([]);
    expect(list.version).toBe(3);

    const file = JSON.parse(await readFile(join(dir, 'input', 'positions.json'), 'utf8'));
    expect(file.items.length).toBe(1);                       // removed items are kept, marked
    expect(file.items[0].deleted_at).toBeTruthy();
    const history = (await readFile(join(dir, 'input', 'history.jsonl'), 'utf8')).trim().split('\n').map((l) => JSON.parse(l));
    expect(history.map((h) => h.action)).toEqual(['add', 'update', 'delete']);
    expect((await app.inject({ method: 'DELETE', url: `/api/exam/input/positions/${item.id}` })).statusCode).toBe(404);
  });

  it('validates what it stores', async () => {
    const bad = [
      { ...position, quantity: -1 },
      { ...position, quantity: undefined },
      { ...position, value_eur: 100 },                       // quantity and value together
      { ...position, symbol: '../etc' },
      { ...position, kind: 'house' },
      { ...position, extra: 1 },
      { ...position, isin: 'IE00BK5BQT8' },
    ];
    for (const payload of bad) expect((await post('/api/exam/input/positions', payload)).statusCode).toBe(400);
    expect((await post('/api/exam/input/positions', { symbol: 'CASH', kind: 'other', value_eur: 1500 })).statusCode).toBe(201);
    expect((await post('/api/exam/input/unknown', position)).statusCode).toBe(400);
    expect((await post('/api/exam/input/positions', 'x'.repeat(20000), { 'content-type': 'text/plain' })).statusCode).toBeGreaterThanOrEqual(400);
  });

  it('accepts a change only from the UGT page', async () => {
    const other = await post('/api/exam/input/positions', position, { origin: 'http://evil.example', host: 'ugt-server' });
    expect(other.statusCode).toBe(403);
    const site = await post('/api/exam/input/positions', position, { 'sec-fetch-site': 'cross-site' });
    expect(site.statusCode).toBe(403);
    const same = await post('/api/exam/input/positions', position, { origin: 'http://ugt-server:3000', host: 'ugt-server' });
    expect(same.statusCode).toBe(201);
    expect((await app.inject({ method: 'GET', url: '/api/exam/input/positions' })).json().items.length).toBe(1);
  });

  it('answers a reading only to the UGT page or to a program that is not a browser', async () => {
    await mkdir(join(dir, 'net', 'out', 'na1'), { recursive: true });
    await writeFile(join(dir, 'net', 'out', 'na1', 'tab-portafoglio.json'), '{"project":"na1","blocks":[]}');
    await writeFile(join(dir, 'net', 'status.json'), '{"service":"exam-networks","steps":[]}');
    const urls = ['/api/exam/input/positions', '/api/exam/input/settings', '/api/exam/input/files', '/api/exam/net/status',
      '/api/exam/net/na1/tab-portafoglio', '/api/exam/feed/portfolio', '/api/exam/feed/news'];
    const get = (url: string, headers: Record<string, string> = {}) => app.inject({ method: 'GET', url, headers });
    for (const url of urls) {
      expect((await get(url, { origin: 'https://evil.example', host: 'ugt-server' })).statusCode, url).toBe(403);
      expect((await get(url, { 'sec-fetch-site': 'cross-site', host: 'ugt-server' })).statusCode, url).toBe(403);
      expect((await get(url, { 'sec-fetch-site': 'same-site', host: 'ugt-server' })).statusCode, url).toBe(403);
      expect((await get(url, { origin: 'null', host: 'ugt-server' })).statusCode, url).toBe(403);
      // the page (through nginx, which passes the host without the port), the address bar, the service
      expect((await get(url, { 'sec-fetch-site': 'same-origin', host: 'ugt-server' })).statusCode, url).toBe(200);
      expect((await get(url, { origin: 'http://100.101.102.103:8080', host: '100.101.102.103' })).statusCode, url).toBe(200);
      expect((await get(url, { 'sec-fetch-site': 'none', host: 'ugt-server:8080' })).statusCode, url).toBe(200);
      expect((await get(url, { host: 'api:3001' })).statusCode, url).toBe(200);
    }
  });

  it('records when a forecast was written and keeps that moment on edits', async () => {
    const f = { author: 'Autore', platform: 'YouTube', asset: 'btc', direction: 'up', horizon_days: 5 };
    const added = (await post('/api/exam/input/forecasts', f)).json();
    expect(added.item.asset).toBe('BTC');
    expect(Math.abs(Date.parse(added.item.said_at) - Date.now())).toBeLessThan(5000);
    const edited = await app.inject({ method: 'PUT', url: `/api/exam/input/forecasts/${added.item.id}`,
      payload: { ...f, direction: 'down', said_at: '2020-01-01T00:00:00Z' } });
    expect(edited.json().item.said_at).toBe(added.item.said_at);
    expect(edited.json().item.direction).toBe('down');
    expect((await post('/api/exam/input/forecasts', { ...f, horizon_days: 0 })).statusCode).toBe(400);
    expect((await post('/api/exam/input/forecasts', { ...f, url: 'javascript:alert(1)' })).statusCode).toBe(400);
    const back = (await post('/api/exam/input/forecasts', { ...f, said_at: '2026-01-01T10:00:00+01:00' })).json();
    expect(back.item.said_at).toBe('2026-01-01T10:00:00+01:00');
    const future = await post('/api/exam/input/forecasts', { ...f, said_at: new Date(Date.now() + 3_600_000).toISOString() });
    expect(future.statusCode).toBe(400);
    expect(future.json().message).toContain('nel futuro');
    for (const old of ['0001-01-01T00:00:00Z', '0026-12-24T10:00:00Z', '1999-12-31T23:59:59Z']) {
      const past = await post('/api/exam/input/forecasts', { ...f, said_at: old });
      expect(past.statusCode, old).toBe(400);
      expect(past.json().message, old).toContain('prima del 2000');
    }
    expect((await post('/api/exam/input/forecasts', { ...f, said_at: '2000-01-01T00:00:00Z' })).statusCode).toBe(201);
  });

  it('restarts the clock of the score when asset, direction or horizon change, not for a note', async () => {
    const f = { author: 'Autore', platform: 'YouTube', asset: 'BTC', direction: 'up', horizon_days: 5, said_at: '2026-01-01T10:00:00Z' };
    const added = (await post('/api/exam/input/forecasts', f)).json().item;
    expect(added.fixed_at).toBe(added.created_at);
    await new Promise((r) => setTimeout(r, 15));
    const put = (payload: object) => app.inject({ method: 'PUT', url: `/api/exam/input/forecasts/${added.id}`, payload });
    const noted = (await put({ ...f, note: 'solo una nota', author: 'Altro nome' })).json().item;
    expect(noted.fixed_at).toBe(added.fixed_at);
    expect(noted.updated_at > added.updated_at).toBe(true);
    const lower = (await put({ ...f, asset: 'btc' })).json().item;                  // the same asset written in lower case
    expect(lower.fixed_at).toBe(added.fixed_at);
    const turned = (await put({ ...f, direction: 'down' })).json().item;
    expect(turned.fixed_at > added.fixed_at).toBe(true);
    expect(turned.fixed_at).toBe(turned.updated_at);
    expect(turned.created_at).toBe(added.created_at);
    await new Promise((r) => setTimeout(r, 15));
    const longer = (await put({ ...f, direction: 'down', horizon_days: 20 })).json().item;
    expect(longer.fixed_at > turned.fixed_at).toBe(true);
    const kept = (await put({ ...f, direction: 'down', horizon_days: 20, url: 'https://example.org/v' })).json().item;
    expect(kept.fixed_at).toBe(longer.fixed_at);
  });

  it('stores an uploaded file under a name of its own and replaces the file of the same ETF', async () => {
    const content = Buffer.from('Ticker,Name,Weight (%)\nNVDA,NVIDIA CORP,7.1\n').toString('base64');
    const up = await post('/api/exam/input/files', { purpose: 'na1_holdings', target: 'CSPX.L', filename: '../../CSPX holdings.csv', content_base64: content });
    expect(up.statusCode).toBe(201);
    const item = up.json().item;
    expect(item.stored).toMatch(/^[0-9a-f-]{36}\.csv$/);
    expect(item.filename).not.toContain('/');
    expect(await readFile(join(dir, 'input', 'files', item.stored), 'utf8')).toContain('NVIDIA');
    expect(item.content_base64).toBeUndefined();

    const again = await post('/api/exam/input/files', { purpose: 'na1_holdings', target: 'CSPX.L', filename: 'new.csv', content_base64: content });
    const list = (await app.inject({ method: 'GET', url: '/api/exam/input/files' })).json();
    expect(list.items.map((i: any) => i.id)).toEqual([again.json().item.id]);

    expect((await post('/api/exam/input/files', { purpose: 'na1_holdings', target: 'X', filename: 'a.exe', content_base64: content })).statusCode).toBe(400);
    expect((await post('/api/exam/input/files', { purpose: 'na1_holdings', filename: 'a.csv', content_base64: content })).statusCode).toBe(400);
    expect((await post('/api/exam/input/files', { purpose: 'na1_holdings', target: 'X', filename: 'a.csv', content_base64: '***' })).statusCode).toBe(400);
    const big = Buffer.alloc(800_000, 65).toString('base64');
    expect((await post('/api/exam/input/files', { purpose: 'na1_holdings', target: 'X', filename: 'a.csv', content_base64: big })).statusCode).toBeGreaterThanOrEqual(400);
  });

  it('keeps the settings and merges the changes', async () => {
    expect((await app.inject({ method: 'GET', url: '/api/exam/input/settings' })).json()).toEqual({ version: 0, updated_at: null, values: {} });
    await app.inject({ method: 'PUT', url: '/api/exam/input/settings', payload: { contribution_eur: 500 } });
    const r = await app.inject({ method: 'PUT', url: '/api/exam/input/settings', payload: { alert_pct: 5 } });
    expect(r.json().values).toEqual({ contribution_eur: 500, alert_pct: 5 });
    expect(r.json().version).toBe(2);
    expect((await app.inject({ method: 'PUT', url: '/api/exam/input/settings', payload: { alert_pct: 0 } })).statusCode).toBe(400);
    expect((await app.inject({ method: 'PUT', url: '/api/exam/input/settings', payload: { other: 1 } })).statusCode).toBe(400);
  });

  it('takes the contact for the SEC and never gives it back whole', async () => {
    const put = (payload: unknown) => app.inject({ method: 'PUT', url: '/api/exam/input/settings', payload: payload as any });
    await put({ alert_pct: 5 });
    const set = await put({ sec_contact_email: '  prova.nome@example.org ' });
    expect(set.statusCode).toBe(200);
    expect(set.json().values).toEqual({ alert_pct: 5, sec_contact_hint: 'p•••@example.org' });
    expect(set.body).not.toContain('prova.nome');
    const got = await app.inject({ method: 'GET', url: '/api/exam/input/settings' });
    expect(got.json().values).toEqual({ alert_pct: 5, sec_contact_hint: 'p•••@example.org' });
    expect(got.body).not.toContain('prova.nome');
    // the service reads the whole address from the volume; the history only says that it changed
    const stored = JSON.parse(await readFile(join(dir, 'input', 'settings.json'), 'utf8'));
    expect(stored.values).toEqual({ alert_pct: 5, sec_contact_email: 'prova.nome@example.org' });
    expect(await readFile(join(dir, 'input', 'history.jsonl'), 'utf8')).not.toContain('prova.nome');
    // another setting leaves it where it is
    expect((await put({ contribution_eur: 300 })).json().values).toEqual({ alert_pct: 5, contribution_eur: 300, sec_contact_hint: 'p•••@example.org' });
    // nothing that could break a request header, and nothing that is not an address
    for (const bad of ['prova', 'a@b', 'a b@example.org', 'a@example.org\r\nX-Other: 1', 'a@exam ple.org', `${'x'.repeat(70)}@example.org`, 'nome <a@example.org>', 5, null]) {
      expect((await put({ sec_contact_email: bad })).statusCode).toBe(400);
    }
    expect(JSON.parse(await readFile(join(dir, 'input', 'settings.json'), 'utf8')).values.sec_contact_email).toBe('prova.nome@example.org');
    // an empty string removes it
    const gone = await put({ sec_contact_email: '' });
    expect(gone.json().values).toEqual({ alert_pct: 5, contribution_eur: 300 });
    expect(JSON.parse(await readFile(join(dir, 'input', 'settings.json'), 'utf8')).values).toEqual({ alert_pct: 5, contribution_eur: 300 });
    const lines = (await readFile(join(dir, 'input', 'history.jsonl'), 'utf8')).trim().split('\n').map((l) => JSON.parse(l));
    expect(lines.filter((l) => l.values?.sec_contact_email).map((l) => l.values.sec_contact_email)).toEqual(['(impostato)', '(rimosso)']);
  });

  it('keeps the tokens to follow', async () => {
    const a = await post('/api/exam/input/tokens', { symbol: ' pepe ', note: 'visto su un canale' });
    expect(a.statusCode).toBe(201);
    expect(a.json().item.symbol).toBe('PEPE');
    expect((await post('/api/exam/input/tokens', { symbol: 'not a symbol' })).statusCode).toBe(400);
    expect((await post('/api/exam/input/tokens', { symbol: 'SOL', other: 1 })).statusCode).toBe(400);
    const list = (await app.inject({ method: 'GET', url: '/api/exam/input/tokens' })).json();
    expect(list.items.map((i: any) => i.symbol)).toEqual(['PEPE']);
    const gone = await app.inject({ method: 'DELETE', url: `/api/exam/input/tokens/${a.json().item.id}` });
    expect(gone.statusCode).toBe(200);
    expect((await app.inject({ method: 'GET', url: '/api/exam/input/tokens' })).json().items).toEqual([]);
  });

  it('does not take the same token or the same candidate twice', async () => {
    for (const kind of ['tokens', 'candidates']) {
      const url = `/api/exam/input/${kind}`;
      const first = await post(url, { symbol: 'wif' });
      expect(first.statusCode).toBe(201);
      const again = await post(url, { symbol: ' WIF ' });           // the same symbol, however it is typed
      expect(again.statusCode).toBe(409);
      expect(again.json()).toEqual({ error: 'duplicate', message: "WIF è già nell'elenco" });
      const other = await post(url, { symbol: 'BONK' });
      expect(other.statusCode).toBe(201);
      // an edit cannot make two lines equal, and an edit that keeps the symbol is not a duplicate of itself
      const put = (id: string, symbol: string) => app.inject({ method: 'PUT', url: `${url}/${id}`, payload: { symbol } });
      expect((await put(other.json().item.id, 'WIF')).statusCode).toBe(409);
      expect((await put(other.json().item.id, 'BONK')).statusCode).toBe(200);
      const before = (await app.inject({ method: 'GET', url })).json();
      expect(before.items.map((i: any) => i.symbol)).toEqual(['WIF', 'BONK']);
      // once removed, the symbol can be written again
      expect((await app.inject({ method: 'DELETE', url: `${url}/${first.json().item.id}` })).statusCode).toBe(200);
      expect((await post(url, { symbol: 'WIF' })).statusCode).toBe(201);
    }
    // a position can repeat: the same ETF at two brokers
    for (const broker of ['Uno', 'Due']) {
      expect((await post('/api/exam/input/positions', { symbol: 'VWCE.DE', kind: 'etf', quantity: 1, broker })).statusCode).toBe(201);
    }
  });

  it('never writes over a list it cannot read, and leaves no piece of a file behind', async () => {
    expect((await post('/api/exam/input/positions', position)).statusCode).toBe(201);
    const path = join(dir, 'input', 'positions.json');
    const damaged = '{"version": 1, "items": [{"symb';
    await writeFile(path, damaged);
    const read = await app.inject({ method: 'GET', url: '/api/exam/input/positions' });
    expect(read.statusCode).toBe(500);
    expect(read.json()).toMatchObject({ error: 'unreadable' });
    expect(read.json().message).toContain('positions.json illeggibile');
    expect((await post('/api/exam/input/positions', position)).statusCode).toBe(500);
    expect(await readFile(path, 'utf8')).toBe(damaged);        // what is there stays there: the history holds every change
    const history = (await readFile(join(dir, 'input', 'history.jsonl'), 'utf8')).trim().split('\n');
    expect(history.length).toBe(1);
    // the other lists go on, and no temporary file is left beside them
    expect((await post('/api/exam/input/candidates', { symbol: 'VWCE' })).statusCode).toBe(201);
    expect((await readdir(join(dir, 'input'))).sort()).toEqual(['candidates.json', 'history.jsonl', 'positions.json']);
  });

  it('serialises concurrent changes', async () => {
    const results = await Promise.all(Array.from({ length: 25 }, (_, i) => post('/api/exam/input/candidates', { symbol: `ETF${i}` })));
    expect(results.every((r) => r.statusCode === 201)).toBe(true);
    const list = (await app.inject({ method: 'GET', url: '/api/exam/input/candidates' })).json();
    expect(list.items.length).toBe(25);
    expect(list.version).toBe(25);
  });
});
