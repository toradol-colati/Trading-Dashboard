import { FastifyInstance, FastifyPluginAsync, FastifyReply, FastifyRequest } from 'fastify';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { z } from 'zod';
import { InputError, InputStore, LIST_KINDS, type ListKind } from '../services/exam-inputs.js';

// Exam projects of Network Analysis and Social Media and Web Analytics (service exam-networks).
//
//   GET  /api/exam/net/status                 state of every step of the service
//   GET  /api/exam/net/:project/:name         one result file (read-only volume)
//   GET  /api/exam/feed/news                  news archive for the service (never mock data)
//   GET  /api/exam/feed/portfolio             positions known to UGT, per broker
//   GET|POST|PUT|DELETE /api/exam/input/...   values entered by hand in the pages
//
// Missing results are reported as missing: there is no fallback data. Every route answers only the
// UGT page and programs that are not browsers (see sameOrigin).

export const NET_PROJECTS = ['na1', 'na2', 'na3', 'na4', 'smwa1', 'smwa2', 'smwa3'] as const;
const FILE_NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;

type Db = { query: (text: string, params?: unknown[]) => Promise<{ rows: any[] }>; isMock: boolean };
export type ExamNetOptions = { netDir?: string; inputDir?: string; db?: Db };

const newsQuery = z.object({
  // lower bound on the first time the article was seen (publication or collection, the earlier)
  since: z.string().regex(/^\d{4}-\d{2}-\d{2}(T[\d:.]+(Z|[+-]\d{2}:\d{2})?)?$/).optional(),
  after_ts: z.string().regex(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$/).optional(),
  after_id: z.string().uuid().optional(),
  limit: z.coerce.number().int().min(1).max(1000).default(500),
});

function hostName(value: string | undefined) {
  if (!value) return '';
  const v = value.trim().toLowerCase();
  if (v.startsWith('[')) return v.slice(0, v.indexOf(']') + 1);
  return v.split(':')[0];
}

/** A page of another site must not be able to read or write here from the browser of who is on
 *  the tailnet (the API answers any origin): a request is accepted when it comes from the UGT
 *  page itself, or from a program that is not a browser (the service, a script). */
export function sameOrigin(request: FastifyRequest) {
  const origin = request.headers.origin;
  if (!origin) {
    const site = request.headers['sec-fetch-site'];
    return !site || site === 'same-origin' || site === 'none';
  }
  try {
    return new URL(origin).hostname.toLowerCase() === hostName(request.headers.host);
  } catch {
    return false;
  }
}

const examNetRoutes: FastifyPluginAsync<ExamNetOptions> = async (fastify: FastifyInstance, opts) => {
  const netDir = opts.netDir || process.env.EXAM_NET_DIR || '/exam-net-data';
  const store = new InputStore(opts.inputDir || process.env.EXAM_INPUT_DIR || '/exam-input');
  const db: Db = opts.db || (await import('../db/pool.js'));

  const sendFile = async (reply: FastifyReply, path: string, what: string) => {
    try {
      const body = await readFile(path, 'utf8');
      return reply.header('content-type', 'application/json; charset=utf-8').header('cache-control', 'no-store').send(body);
    } catch (err: any) {
      if (err?.code === 'ENOENT' || err?.code === 'ENOTDIR') {
        return reply.status(404).send({ error: 'not_available', message: `${what} non ancora prodotto dal servizio exam-networks` });
      }
      throw err;
    }
  };

  // positions, forecasts and the results computed on them are personal: no route answers another site
  fastify.addHook('onRequest', async (request, reply) => {
    if (!sameOrigin(request)) {
      return reply.status(403).send({ error: 'cross_origin', message: 'richiesta accettata solo dalla pagina di UGT' });
    }
    return undefined;
  });

  const fail = (reply: FastifyReply, err: unknown) => {
    if (err instanceof InputError) return reply.status(err.status).send({ error: err.code, message: err.message });
    throw err;
  };

  // ---------------------------------------------------------------- results (read-only)
  fastify.get('/net/status', async (request, reply) => sendFile(reply, join(netDir, 'status.json'), 'Stato del servizio'));

  fastify.get<{ Params: { project: string; name: string } }>('/net/:project/:name', async (request, reply) => {
    const { project, name } = request.params;
    if (!(NET_PROJECTS as readonly string[]).includes(project) || !FILE_NAME.test(name) || name.includes('..')) {
      return reply.status(400).send({ error: 'bad_request', message: 'progetto o file non validi' });
    }
    return sendFile(reply, join(netDir, 'out', project, `${name}.json`), `Il file ${name} del progetto ${project}`);
  });

  // ---------------------------------------------------------------- feed for the service
  const live = (reply: FastifyReply) => {
    if (!db.isMock) return true;
    reply.status(503).send({ error: 'mock_mode', message: 'UGT è in modalità mock (database non configurato): nessun dato reale da leggere' });
    return false;
  };

  fastify.get('/feed/news', async (request, reply) => {
    if (!live(reply)) return reply;
    const q = newsQuery.safeParse(request.query);
    if (!q.success || (q.data.after_ts === undefined) !== (q.data.after_id === undefined)) {
      return reply.status(400).send({ error: 'bad_request', message: 'parametri non validi' });
    }
    const { since, after_ts, after_id, limit } = q.data;
    const where: string[] = [];
    const params: unknown[] = [];
    if (since) {
      params.push(since);
      where.push(`LEAST(a.published_at, a.ingested_at) >= $${params.length}::timestamptz`);
    }
    if (after_ts && after_id) {
      params.push(after_ts, after_id);
      where.push(`(a.ingested_at, a.id) > ($${params.length - 1}::timestamptz, $${params.length}::uuid)`);
    }
    params.push(limit + 1);
    const ts = (column: string) => `to_char(${column} AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')`;
    const result = await db.query(
      `
        SELECT a.id, a.source_code, a.url, a.title, LEFT(a.body, 4000) AS body,
               ${ts('a.published_at')} AS published_at,
               ${ts('a.ingested_at')} AS ingested_at,
               ${ts('LEAST(a.published_at, a.ingested_at)')} AS first_seen,
               a.tickers_detected_json AS tickers
        FROM news_articles a
        ${where.length ? `WHERE ${where.join(' AND ')}` : ''}
        ORDER BY a.ingested_at ASC, a.id ASC
        LIMIT $${params.length}
      `,
      params,
    );
    const rows = result.rows.slice(0, limit).map((row) => ({
      ...row,
      tickers: Array.isArray(row.tickers) ? row.tickers.map((t: unknown) => String(t)) : [],
    }));
    const last = rows[rows.length - 1];
    return {
      mode: 'live',
      items: rows,
      next: result.rows.length > limit && last ? { after_ts: last.ingested_at, after_id: last.id } : null,
    };
  });

  fastify.get('/feed/portfolio', async (request, reply) => {
    if (!live(reply)) return reply;
    const result = await db.query(`
      SELECT h.symbol, h.quantity::float8 AS quantity, h.currency, h.asset_class,
             h.last_update_at, b.broker_code::text AS broker_code, b.label AS broker_label
      FROM portfolio_holdings h
      JOIN broker_accounts b ON b.id = h.broker_account_id
      ORDER BY b.label ASC, h.symbol ASC
    `);
    return { mode: 'live', items: result.rows };
  });

  // ---------------------------------------------------------------- values entered by hand
  let recent: number[] = [];
  const guard = async (request: FastifyRequest, reply: FastifyReply) => {
    const now = Date.now();
    recent = recent.filter((t) => now - t < 60_000);
    if (recent.length >= 120) return reply.status(429).send({ error: 'too_many_requests', message: 'troppe modifiche in un minuto' });
    recent.push(now);
    return undefined;
  };
  const kindOf = (value: string): ListKind | null => ((LIST_KINDS as string[]).includes(value) ? (value as ListKind) : null);
  const badKind = (reply: FastifyReply) => reply.status(400).send({ error: 'bad_kind', message: 'tipo di inserimento sconosciuto' });
  const small = () => ({ bodyLimit: 16 * 1024, preHandler: guard });

  fastify.get('/input/settings', async (request, reply) => store.settings().catch((e) => fail(reply, e)));
  fastify.put('/input/settings', small(), async (request, reply) => store.setSettings(request.body).catch((e) => fail(reply, e)));

  fastify.get('/input/files', async (request, reply) => store.list('files').catch((e) => fail(reply, e)));
  fastify.post('/input/files', { bodyLimit: 1024 * 1024, preHandler: guard }, async (request, reply) => (
    store.addFile(request.body).then((r) => reply.status(201).send(r)).catch((e) => fail(reply, e))
  ));
  fastify.delete<{ Params: { id: string } }>('/input/files/:id', { preHandler: guard }, async (request, reply) => (
    store.remove('files', request.params.id).catch((e) => fail(reply, e))
  ));

  fastify.get<{ Params: { kind: string } }>('/input/:kind', async (request, reply) => {
    const kind = kindOf(request.params.kind);
    if (!kind) return badKind(reply);
    return store.list(kind).catch((e) => fail(reply, e));
  });
  fastify.post<{ Params: { kind: string } }>('/input/:kind', small(), async (request, reply) => {
    const kind = kindOf(request.params.kind);
    if (!kind) return badKind(reply);
    return store.add(kind, request.body).then((r) => reply.status(201).send(r)).catch((e) => fail(reply, e));
  });
  fastify.put<{ Params: { kind: string; id: string } }>('/input/:kind/:id', small(), async (request, reply) => {
    const kind = kindOf(request.params.kind);
    if (!kind) return badKind(reply);
    return store.update(kind, request.params.id, request.body).catch((e) => fail(reply, e));
  });
  fastify.delete<{ Params: { kind: string; id: string } }>('/input/:kind/:id', { preHandler: guard }, async (request, reply) => {
    const kind = kindOf(request.params.kind);
    if (!kind) return badKind(reply);
    return store.remove(kind, request.params.id).catch((e) => fail(reply, e));
  });
};

export default examNetRoutes;
