import { afterEach, describe, expect, it, vi } from 'vitest';

// Il segnale "il server c'è o non c'è": chi lo riceve toglie i dati dallo schermo, quindi deve
// partire solo quando il server non risponde davvero, e una volta sola.

const PROBE = '/api/prices/recent?minutes=1';
const json = (status: number, body: unknown = {}) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const page = (status: number) => new Response('<html></html>', { status, headers: { 'content-type': 'text/html' } });
const tick = () => new Promise((r) => setTimeout(r, 5));

/** Il modulo tiene lo stato del server in memoria: ogni prova ne carica uno nuovo. */
async function load(answer: (url: string) => Response | Promise<Response>) {
  vi.resetModules();
  const calls: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    calls.push(url);
    return answer(url);
  }));
  const api = await import('./api');
  const seen: string[] = [];
  api.onReach((r) => seen.push(r));
  return { api, calls, seen };
}

describe("il server c'è o non c'è", () => {
  afterEach(() => vi.unstubAllGlobals());

  it('lettura fallita e server che non risponde nemmeno alla lettura leggera: un solo avviso', async () => {
    const { api, calls, seen } = await load(() => page(502));
    await expect(api.request('/api/portfolio/aggregated')).rejects.toMatchObject({ kind: 'unreachable', message: api.UNREACHABLE });
    await vi.waitFor(() => expect(seen).toEqual(['down']));
    expect(calls).toEqual(['/api/portfolio/aggregated', PROBE]);
    // mentre il server è muto le altre letture falliscono senza chiedere di nuovo e senza un altro avviso
    await expect(api.request('/api/pac/plans')).rejects.toMatchObject({ kind: 'unreachable' });
    await tick();
    expect(seen).toEqual(['down']);
    expect(calls).toEqual(['/api/portfolio/aggregated', PROBE, '/api/pac/plans']);
  });

  it("la rete che cade vale come il server muto", async () => {
    const { api, seen } = await load(() => {
      throw new TypeError('Failed to fetch');
    });
    await expect(api.request('/api/system/widget')).rejects.toMatchObject({ kind: 'unreachable' });
    await vi.waitFor(() => expect(seen).toEqual(['down']));
  });

  it("la prima risposta dell'API avvisa che il server è tornato", async () => {
    let up = false;
    const { api, seen } = await load(() => (up ? json(200, { ok: true }) : page(502)));
    await expect(api.request('/api/system/widget')).rejects.toBeInstanceOf(api.ApiError);
    await vi.waitFor(() => expect(seen).toEqual(['down']));
    up = true;
    await expect(api.request('/api/system/widget')).resolves.toEqual({ ok: true });
    expect(seen).toEqual(['down', 'up']);
    // e da qui un'altra caduta viene di nuovo controllata e avvisata
    up = false;
    await expect(api.request('/api/system/widget')).rejects.toBeInstanceOf(api.ApiError);
    await vi.waitFor(() => expect(seen).toEqual(['down', 'up', 'down']));
  });

  it('una sola rotta che non risponde non tocca le altre schede', async () => {
    const { api, calls, seen } = await load((url) => (url === PROBE ? json(200, { points: [] }) : page(504)));
    await expect(api.request('/api/news/intelligence')).rejects.toMatchObject({ kind: 'unreachable' });
    await tick();
    expect(calls).toEqual(['/api/news/intelligence', PROBE]);
    expect(seen).toEqual([]);
    // a ogni nuovo fallimento lo si richiede, sempre senza avvisi
    await expect(api.request('/api/news/intelligence')).rejects.toMatchObject({ kind: 'unreachable' });
    await tick();
    expect(calls).toHaveLength(4);
    expect(seen).toEqual([]);
  });

  it("un rifiuto dell'API è una risposta: il server c'è", async () => {
    let up = false;
    const { api, seen } = await load(() => (up ? json(404, { error: 'not_available', message: 'non ancora prodotto' }) : page(503)));
    await expect(api.request('/api/exam/pbf/summary')).rejects.toMatchObject({ kind: 'unreachable' });
    await vi.waitFor(() => expect(seen).toEqual(['down']));
    up = true;
    await expect(api.request('/api/exam/pbf/summary')).rejects.toMatchObject({ kind: 'http', status: 404, code: 'not_available' });
    expect(seen).toEqual(['down', 'up']);
  });

  it("un'API più vecchia, senza la rotta della lettura leggera, vale come presente", async () => {
    const { api, seen } = await load((url) => (url === PROBE ? json(404, { message: 'Route GET:/api/prices/recent not found' }) : page(502)));
    await expect(api.request('/api/portfolio/aggregated')).rejects.toMatchObject({ kind: 'unreachable' });
    await tick();
    expect(seen).toEqual([]);
  });

  it("la pagina servita senza l'API (una risposta che non è JSON) non conta come server presente", async () => {
    const { api, calls, seen } = await load(() => page(404));
    await expect(api.request('/api/system/widget')).rejects.toMatchObject({ kind: 'unreachable', status: 404 });
    await tick();
    // qui ogni scheda dice da sé che cosa manca: nessuna lettura leggera e nessun avviso
    expect(calls).toEqual(['/api/system/widget']);
    expect(seen).toEqual([]);
    // nemmeno quando il collegamento dal vivo, che lì non esiste, cade
    api.checkServer('lost');
    await tick();
    expect(calls).toEqual(['/api/system/widget', PROBE]);
    expect(seen).toEqual([]);
  });

  it('più letture che falliscono insieme chiedono al server una volta sola', async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => {
      release = r;
    });
    const { api, calls, seen } = await load(async (url) => {
      if (url === PROBE) await gate;
      return page(502);
    });
    const all = Promise.allSettled([api.request('/api/a'), api.request('/api/b'), api.request('/api/c')]);
    await tick();
    release();
    await all;
    await vi.waitFor(() => expect(seen).toEqual(['down']));
    expect(calls.filter((u) => u === PROBE)).toHaveLength(1);
  });

  it('il collegamento dal vivo caduto fa chiedere al server, e avvisa solo se non risponde', async () => {
    let up = true;
    const { api, calls, seen } = await load(() => (up ? json(200, { points: [] }) : page(502)));
    api.checkServer('lost');
    await tick();
    expect(calls).toEqual([PROBE]);
    expect(seen).toEqual([]);
    // riaperto mentre il server c'è: niente da chiedere
    api.checkServer('found');
    await tick();
    expect(calls).toEqual([PROBE]);
    up = false;
    api.checkServer('lost');
    await vi.waitFor(() => expect(seen).toEqual(['down']));
    // a server muto i nuovi tentativi falliti del collegamento non chiedono altro
    api.checkServer('lost');
    await tick();
    expect(calls).toEqual([PROBE, PROBE]);
  });

  it('il collegamento dal vivo riaperto fa riprovare subito le schede in errore', async () => {
    let up = false;
    const { api, calls, seen } = await load(() => (up ? json(200, { points: [] }) : page(502)));
    await expect(api.request('/api/system/widget')).rejects.toBeInstanceOf(api.ApiError);
    await vi.waitFor(() => expect(seen).toEqual(['down']));
    up = true;
    api.checkServer('found');
    await vi.waitFor(() => expect(seen).toEqual(['down', 'up']));
    expect(calls).toEqual(['/api/system/widget', PROBE, PROBE]);
  });

  it('database o Redis che cambiano stato fanno rileggere le schede, ma non a server muto', async () => {
    let up = true;
    const { api, calls, seen } = await load(() => (up ? json(200, {}) : page(502)));
    api.rereadAll();
    expect(seen).toEqual(['reread']);
    expect(calls).toEqual([]);
    up = false;
    await expect(api.request('/api/system/widget')).rejects.toBeInstanceOf(api.ApiError);
    await vi.waitFor(() => expect(seen).toEqual(['reread', 'down']));
    api.rereadAll();
    expect(seen).toEqual(['reread', 'down']);
  });

  describe('una lettura senza risposta entro il limite', () => {
    /** una risposta che non arriva mai: finisce solo quando chi l'ha chiesta la interrompe */
    const never = (init?: RequestInit) => new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
    });
    async function slow(probeAnswer: () => Response) {
      vi.resetModules();
      vi.useFakeTimers();
      const calls: string[] = [];
      vi.stubGlobal('fetch', vi.fn((url: string, init?: RequestInit) => {
        calls.push(url);
        return url === PROBE ? Promise.resolve(probeAnswer()) : never(init);
      }));
      const api = await import('./api');
      const seen: string[] = [];
      api.onReach((r) => seen.push(r));
      const outcome = api.request('/api/system/status').catch((e) => e);
      await vi.advanceTimersByTimeAsync(15_000);
      const error = await outcome;
      vi.useRealTimers();
      return { api, error, calls, seen };
    }

    it('se il server risponde alla lettura leggera è questa rotta a essere lenta: le altre schede restano', async () => {
      const { error, calls, seen } = await slow(() => json(200, { points: [] }));
      expect(error).toMatchObject({ kind: 'slow', message: "L'API non ha risposto in tempo a questa lettura." });
      expect(calls).toEqual(['/api/system/status', PROBE]);
      expect(seen).toEqual([]);
    });

    it('se non risponde nemmeno quella, il server non risponde', async () => {
      const { api, error, seen } = await slow(() => page(502));
      expect(error).toMatchObject({ kind: 'unreachable', message: api.UNREACHABLE });
      expect(seen).toEqual(['down']);
    });
  });

  it('chi smette di ascoltare non viene più avvisato', async () => {
    const { api } = await load(() => page(502));
    const seen: string[] = [];
    const off = api.onReach((r) => seen.push(r));
    off();
    await expect(api.request('/api/system/widget')).rejects.toBeInstanceOf(api.ApiError);
    await tick();
    expect(seen).toEqual([]);
  });
});
