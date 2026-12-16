import { FastifyInstance, FastifyPluginAsync } from 'fastify';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';

// Exam projects (Bayesian Econometrics, PBF): read-only access to the files written every day
// by the exam-projects service on the shared volume (mounted read-only at EXAM_DATA_DIR).
// Missing files are reported as such: there is no fallback data.
const ROOT = process.env.EXAM_DATA_DIR || '/exam-data';
const PROJECTS = new Set(['bayesian', 'pbf']);
const ASSET = /^[A-Z0-9]{2,12}$/;

async function sendFile(reply: any, path: string, what: string) {
  try {
    const body = await readFile(path, 'utf8');
    return reply.header('content-type', 'application/json; charset=utf-8').send(body);
  } catch (err: any) {
    if (err?.code === 'ENOENT') {
      return reply.status(404).send({ error: 'not_available', message: `${what} non ancora prodotto dal servizio exam-projects` });
    }
    throw err;
  }
}

const examRoutes: FastifyPluginAsync = async (fastify: FastifyInstance) => {
  // GET /api/exam/:project/summary
  fastify.get<{ Params: { project: string } }>('/:project/summary', async (request, reply) => {
    const { project } = request.params;
    if (!PROJECTS.has(project)) return reply.status(400).send({ error: 'bad_project', message: 'progetto sconosciuto' });
    return sendFile(reply, join(ROOT, project, 'output', 'ugt', 'summary.json'), `Riepilogo del progetto ${project}`);
  });

  // GET /api/exam/:project/asset/:asset
  fastify.get<{ Params: { project: string; asset: string } }>('/:project/asset/:asset', async (request, reply) => {
    const { project, asset } = request.params;
    if (!PROJECTS.has(project) || !ASSET.test(asset)) {
      return reply.status(400).send({ error: 'bad_request', message: 'progetto o asset non validi' });
    }
    return sendFile(reply, join(ROOT, project, 'output', 'ugt', `${asset}.json`), `Serie di ${asset}`);
  });

  // GET /api/exam/status: last run of the daily pipeline
  fastify.get('/status', async (request, reply) => sendFile(reply, join(ROOT, 'status.json'), 'Stato della pipeline'));
};

export default examRoutes;
