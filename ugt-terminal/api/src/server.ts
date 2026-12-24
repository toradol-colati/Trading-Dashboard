import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import fastify from 'fastify';
import cors from '@fastify/cors';
import websocket from '@fastify/websocket';
import multipart from '@fastify/multipart';
import pino from 'pino';
import { bootstrapKek } from './crypto/kek.js';
import pool, { isMock } from './db/pool.js';
import migrate from 'node-pg-migrate';

const __dirname = dirname(fileURLToPath(import.meta.url));

/** Docker image ships SQL under dist/db/migrations; dev uses src/db/migrations. */
function resolveMigrationsDir(): string {
  const fromDist = join(__dirname, 'db', 'migrations');
  if (existsSync(fromDist)) return fromDist;
  const fromSrc = join(__dirname, '..', 'src', 'db', 'migrations');
  if (existsSync(fromSrc)) return fromSrc;
  return fromDist;
}

// Route imports
import priceRoutes from './routes/prices.js';
import onchainRoutes from './routes/onchain.js';
import newsRoutes from './routes/news.js';
import sentimentRoutes from './routes/sentiment.js';
import portfolioRoutes from './routes/portfolio.js';
import pacRoutes from './routes/pac.js';
import brokerRoutes from './routes/broker.js';
import systemRoutes from './routes/system.js';
import examRoutes from './routes/exam.js';
import examNetRoutes from './routes/exam-net.js';
import wsStream from './ws/stream.js';

const logger = pino({
  level: process.env.NODE_ENV === 'production' ? 'info' : 'debug',
});

const server = fastify({
  logger,
  disableRequestLogging: true,
});

// Plugins
await server.register(cors, { origin: true });
await server.register(websocket);
await server.register(multipart);

// Without a database the routes answer with sample rows (MOCK_MODE). Every answer then says so,
// and the page refuses it: sample numbers must never be shown as if they were real.
server.addHook('onSend', async (_request, reply, payload) => {
  if (isMock) reply.header('x-ugt-data', 'mock');
  return payload;
});

// Healthcheck
server.get('/health', async (request, reply) => {
  try {
    await pool.query('SELECT 1');
    return { status: 'OK' };
  } catch (err) {
    server.log.error(err);
    return reply.status(500).send({ status: 'ERROR', error: 'Database unreachable' });
  }
});

// Register routes
server.register(priceRoutes, { prefix: '/api/prices' });
server.register(onchainRoutes, { prefix: '/api/onchain' });
server.register(newsRoutes, { prefix: '/api/news' });
server.register(sentimentRoutes, { prefix: '/api/sentiment' });
server.register(portfolioRoutes, { prefix: '/api/portfolio' });
server.register(pacRoutes, { prefix: '/api/pac' });
server.register(brokerRoutes, { prefix: '/api/broker' });
server.register(systemRoutes, { prefix: '/api/system' });
server.register(examRoutes, { prefix: '/api/exam' });
server.register(examNetRoutes, { prefix: '/api/exam' });
server.register(wsStream);

const start = async () => {
  try {
    // 1. Run migrations
    const { isMock } = await import('./db/pool.js');
    if (!isMock) {
      console.log('Running migrations...');
      try {
        await migrate({
          databaseUrl: process.env.DATABASE_URL as string,
          migrationsTable: 'pgmigrations',
          dir: resolveMigrationsDir(),
          direction: 'up',
          count: Infinity,
        });
      } catch (migrateErr) {
        console.error('[WARN] Critical: Migrations failed. Continuing in degraded mode.');
      }
    } else {
      console.log('Skipping migrations (MOCK_MODE)');
    }

    // 2. Bootstrap KEK
    console.log('Bootstrapping KEK...');
    await bootstrapKek();

    // 3. Start server
    const port = parseInt(process.env.PORT || '3001');
    await server.listen({ port, host: '0.0.0.0' });
    console.log(`Server listening on port ${port}`);
  } catch (err) {
    server.log.error(err);
    process.exit(1);
  }
};

start();
