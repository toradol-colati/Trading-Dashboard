import { FastifyInstance } from 'fastify';
import Redis from 'ioredis';
import { isMock } from '../db/pool.js';
import { sameOrigin } from '../routes/exam-net.js';
import { Hub, PriceStore, route } from './hub.js';

// Live stream for the page (/ws/stream, reached through nginx as /ws/).
//
// One reader for the whole process follows the Redis streams from the moment it starts and hands
// every message to every open socket that asked for its channel. Reading through a consumer group,
// one read per socket, had two effects: the first socket received everything still in the streams
// (thousands of old messages shown as new), and two sockets shared the messages between them, half
// each.
//
// Protocol, unchanged for the page: {"action":"subscribe","channel":"prices"} and "unsubscribe";
// messages are {"channel", "data"}. "prices" carries an array with the newest trade of each symbol,
// four times a second at most; "book" an array with the newest order book of each symbol, once a
// second; the other channels carry one message as the workers wrote it.

const STREAMS = ['stream:prices', 'stream:onchain', 'stream:macro', 'stream:news', 'stream:sentiment', 'stream:portfolio', 'stream:pac'];
const CHANNELS = new Set(['prices', 'book', 'onchain', 'macro', 'news', 'sentiment', 'portfolio', 'pac']);
const PRIME_MS = 60 * 60 * 1000;       // ticks still in the stream at start fill the first chart
const MAX_BUFFERED = 1_000_000;        // a socket that does not read is skipped, not fed without end

export type FeedState = 'off' | 'starting' | 'ok' | 'error';

export const store = new PriceStore();
const hub = new Hub();
let feed: FeedState = 'off';
let feedError: string | null = null;

/** State of the reader: "off" when Redis is not used (MOCK_MODE), "error" while it cannot be read. */
export const feedState = (): { state: FeedState; error: string | null } => ({ state: feed, error: feedError });

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function redisUrl(): Promise<string> {
  if (process.env.REDIS_URL) return process.env.REDIS_URL;
  // outside compose (a local run) the name "redis" does not resolve
  const dns = await import('node:dns/promises');
  const inCompose = await dns.lookup('redis').then((r) => !!r.address).catch(() => false);
  return inCompose ? 'redis://redis:6379' : 'redis://127.0.0.1:6379';
}

async function read(fastify: FastifyInstance): Promise<void> {
  const redis = new Redis(await redisUrl(), {
    // the reader lives as long as the process: it waits for Redis instead of giving up
    maxRetriesPerRequest: null,
    retryStrategy: (times) => Math.min(times * 500, 5000),
  });
  redis.on('error', (err: Error) => {
    if (feed !== 'error') fastify.log.error(`WS: Redis non raggiungibile: ${err.message}`);
    feed = 'error';
    feedError = err.message;
  });

  let last: Record<string, string> | null = null;
  for (;;) {
    try {
      if (!last) {
        // start from the present: what is already in the streams is not sent to the page as new.
        // The positions are kept only once all seven are known: a failure halfway starts again.
        const found: Record<string, string> = {};
        for (const s of STREAMS) {
          const tail = await redis.xrevrange(s, '+', '-', 'COUNT', 1);
          found[s] = tail.length ? tail[0][0] : '0-0';
        }
        last = found;
        if (last['stream:prices'] !== '0-0') {
          const old = await redis.xrange('stream:prices', String(Date.now() - PRIME_MS), last['stream:prices']);
          for (const [id, fields] of old) route(store, null, 'stream:prices', id, fields);
        }
        if (feed !== 'ok') fastify.log.info('WS: lettura dei flussi attiva');
        feed = 'ok';
        feedError = null;
      }
      const from = last;
      const res = (await redis.xread('COUNT', 1000, 'BLOCK', 5000, 'STREAMS', ...STREAMS, ...STREAMS.map((s) => from[s]))) as
        | [string, [string, string[]][]][]
        | null;
      if (feed !== 'ok') fastify.log.info('WS: lettura dei flussi ripresa');
      feed = 'ok';
      feedError = null;
      if (!res) continue;
      for (const [stream, entries] of res) {
        for (const [id, fields] of entries) {
          from[stream] = id;
          route(store, hub, stream, id, fields);
        }
      }
    } catch (err: any) {
      if (feed !== 'error') fastify.log.error(`WS: lettura dei flussi fallita: ${err?.message || err}`);
      feed = 'error';
      feedError = String(err?.message || err);
      await sleep(2000);
    }
  }
}

export default async function wsStream(fastify: FastifyInstance) {
  if (isMock) {
    fastify.log.warn('WS: MOCK_MODE, nessun flusso letto');
  } else {
    feed = 'starting';
    void read(fastify);
    setInterval(() => hub.flushTicks(), 250).unref();
    setInterval(() => hub.flushBooks(), 1000).unref();
  }

  fastify.get('/ws/stream', {
    websocket: true,
    // a page of another site must not read the stream through the browser of who is on the tailnet
    preValidation: async (request, reply) => {
      if (!sameOrigin(request)) return reply.status(403).send({ error: 'cross_origin' });
      return undefined;
    },
  }, (connection) => {
    const socket = (connection as any).socket || connection;
    if (!socket || typeof socket.on !== 'function') {
      fastify.log.error('WS: socket non disponibile');
      return;
    }
    const client = hub.add((text) => {
      if (socket.readyState === 1 && socket.bufferedAmount < MAX_BUFFERED) socket.send(text);
    });
    fastify.log.info(`WS: connessione aperta (${hub.size})`);

    socket.on('message', (message: any) => {
      try {
        const { action, channel } = JSON.parse(message.toString());
        if (typeof channel !== 'string' || !CHANNELS.has(channel)) return;
        if (action === 'subscribe') client.channels.add(channel);
        else if (action === 'unsubscribe') client.channels.delete(channel);
      } catch {
        /* not a message of the protocol: ignored */
      }
    });
    const drop = () => hub.remove(client);
    socket.on('close', () => {
      drop();
      fastify.log.info(`WS: connessione chiusa (${hub.size})`);
    });
    socket.on('error', drop);
  });
}
