import { FastifyInstance, FastifyPluginAsync } from 'fastify';
import pool from '../db/pool.js';
import Redis from 'ioredis';
import { readdir, readFile, stat } from 'node:fs/promises';
import { join } from 'node:path';

const redis = new Redis(process.env.REDIS_URL || 'redis://redis:6379');

// The host's power supply, as the kernel shows it in sysfs (Docker mounts /sys read-only in
// every container, and power_supply is not namespaced). null with a reason if it cannot be read.
const POWER_DIR = process.env.POWER_SUPPLY_DIR || '/sys/class/power_supply';
const EXAM_ROOT = process.env.EXAM_DATA_DIR || '/exam-data';

// The widget waits at most 10 s: a part that hangs (Redis reconnecting) counts as failed after 2 s.
function within<T>(p: Promise<T>, fallback: T, ms = 2000): Promise<T> {
  return Promise.race([p.catch(() => fallback), new Promise<T>((res) => setTimeout(() => res(fallback), ms))]);
}

async function readText(path: string): Promise<string | null> {
  try { return (await readFile(path, 'utf8')).trim(); } catch { return null; }
}

async function readPower() {
  let names: string[];
  try { names = await readdir(POWER_DIR); } catch (err: any) {
    return { power: null, power_error: `${POWER_DIR} non leggibile: ${err?.code || err?.message}` };
  }
  let battery: { percent: number | null; status: string | null } | null = null;
  let ac: boolean | null = null;
  for (const name of names) {
    const type = await readText(join(POWER_DIR, name, 'type'));
    if (type === 'Battery' && !battery) {
      const cap = await readText(join(POWER_DIR, name, 'capacity'));
      battery = { percent: cap === null ? null : Number(cap), status: await readText(join(POWER_DIR, name, 'status')) };
    } else if (type === 'Mains') {
      const online = await readText(join(POWER_DIR, name, 'online'));
      if (online !== null) ac = ac === true || online === '1';
    }
  }
  if (!battery && ac === null) return { power: null, power_error: `nessuna batteria o alimentatore in ${POWER_DIR}` };
  // status: Charging | Discharging | Full | Not charging | Unknown (kernel words)
  return { power: { battery_percent: battery?.percent ?? null, battery_status: battery?.status ?? null, ac_online: ac }, power_error: null };
}

// State of the daily exam-projects pipeline. run_daily.sh writes status.json only when a run
// ends, and creates logs/pipeline-<day>.log when it starts and writes it as it goes: a log
// written after the last end means a run is in progress.
async function readExamState() {
  const statusText = await readText(join(EXAM_ROOT, 'status.json'));
  let status: any = null;
  if (statusText) { try { status = JSON.parse(statusText); } catch { status = null; } }
  let newestLog: number | null = null;
  try {
    for (const f of await readdir(join(EXAM_ROOT, 'logs'))) {
      if (!/^pipeline-.*\.log$/.test(f)) continue;
      const m = (await stat(join(EXAM_ROOT, 'logs', f))).mtimeMs;
      if (newestLog === null || m > newestLog) newestLog = m;
    }
  } catch { /* no logs yet */ }
  let resultsAt: string | null = null;
  try { resultsAt = (await stat(join(EXAM_ROOT, 'bayesian', 'output', 'ugt', 'summary.json'))).mtime.toISOString(); } catch { /* none yet */ }
  const lastEnd = status?.last_end ? Date.parse(status.last_end) : null;
  let state: 'running' | 'ok' | 'failed' | 'never';
  if (newestLog !== null && (lastEnd === null || newestLog > lastEnd + 1000)) state = 'running';
  else if (status) state = status.ok === true ? 'ok' : 'failed';
  else state = 'never';
  return {
    state,
    last_start: state === 'running' ? null : status?.last_start ?? null,
    log_written_at: newestLog !== null ? new Date(newestLog).toISOString() : null,
    last_end: status?.last_end ?? null,
    last_ok: status ? status.ok === true : null,
    results_at: resultsAt,
  };
}

const systemRoutes: FastifyPluginAsync = async (fastify: FastifyInstance) => {
  // GET /api/system/widget: small summary for the iPhone status widget (read-only, tailnet only
  // like the rest of the API). Each part fails on its own and says so; nothing is made up.
  fastify.get('/widget', async () => {
    const [db, red, power, exam] = await Promise.all([
      within(pool.query('SELECT 1').then(() => 'OK'), 'ERROR'),
      within(redis.ping().then(() => 'OK'), 'ERROR'),
      readPower(),
      readExamState(),
    ]);
    const lastTime = (sql: string) =>
      within(pool.query(sql).then((r: any) => (r.rows[0]?.t ? new Date(r.rows[0].t).toISOString() : null)), null, 4000);
    const [pricesAt, newsAt, wData, wNlp] = await Promise.all([
      // Live prices are not stored in the database: worker-broker writes them only to the Redis
      // stream stream:prices, whose entry ids start with the time in ms.
      red === 'OK' ? within(redis.xrevrange('stream:prices', '+', '-', 'COUNT', 1).then((r) => {
        const ms = r.length ? Number(String(r[0][0]).split('-')[0]) : NaN;
        return Number.isFinite(ms) ? new Date(ms).toISOString() : null;
      }), null) : null,
      db === 'OK' ? lastTime('SELECT max(ingested_at) AS t FROM news_articles') : null,
      red === 'OK' ? within(redis.exists('status:worker-data'), 0) : 0,
      red === 'OK' ? within(redis.exists('status:worker-nlp'), 0) : 0,
    ]);
    return {
      now: new Date().toISOString(),
      database: db,
      redis: red,
      workers: { data: wData === 1, nlp: wNlp === 1 },
      prices_at: pricesAt,
      news_at: newsAt,
      ...power,
      bayesian: exam,
    };
  });

  // GET /api/system/status
  fastify.get('/status', async (request, reply) => {
    try {
      // Each part waits 2 s at most, like the widget: while Redis reconnects its commands wait without
      // end, the answer never came and the page took the whole API for unreachable.
      const dbStatus = await within(pool.query('SELECT 1').then(() => 'OK'), 'ERROR');
      const redisStatus = await within(redis.ping().then(() => 'OK'), 'ERROR');

      // Fetch heartbeats (not readable without Redis: `infrastructure.redis` says so)
      const heartbeat = (key: string) => (redisStatus === 'OK' ? within(redis.get(key).then(v => v ? JSON.parse(v) : null), null) : Promise.resolve(null));
      const dataWorkerStatus = await heartbeat("status:worker-data");
      const nlpWorkerStatus = await heartbeat("status:worker-nlp");

      return {
        timestamp: new Date().toISOString(),
        infrastructure: {
          database: dbStatus,
          redis: redisStatus
        },
        services: {
          api: 'OK',
          'worker-data': dataWorkerStatus ? 'OK' : 'UNKNOWN',
          'worker-nlp': nlpWorkerStatus ? 'OK' : 'UNKNOWN',
          'worker-broker': 'OK'
        },
        active_sources_count: (dataWorkerStatus?.active_sources_count || 0) + (nlpWorkerStatus?.active_sources_count || 0),
        details: {
          data: dataWorkerStatus,
          nlp: nlpWorkerStatus
        }
      };
    } catch (err: any) {
      fastify.log.error(err);
      return reply.status(500).send({ 
        status: 'ERROR', 
        error: err?.message || 'Internal Server Error',
        stack: process.env.NODE_ENV === 'development' ? err?.stack : undefined
      });
    }
  });
};

export default systemRoutes;
