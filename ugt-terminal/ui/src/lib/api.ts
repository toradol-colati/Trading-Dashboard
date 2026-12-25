import { useCallback, useEffect, useRef, useState } from 'react';

// Lettura dell'API. Tre cose valgono per ogni scheda:
//  - una risposta fallita non viene mai sostituita da dati di esempio: diventa un errore che dice
//    che cosa non va;
//  - quando un aggiornamento fallisce, quello che c'era sullo schermo viene tolto: un numero che non
//    si riesce più a confermare non resta in vista come se fosse attuale;
//  - se l'API risponde senza database (MOCK_MODE) lo dichiara in un'intestazione, e la risposta
//    viene rifiutata.

/** 'slow': il server c'è, ma questa lettura non ha avuto risposta in tempo */
export type ApiErrorKind = 'unreachable' | 'slow' | 'http' | 'mock' | 'invalid';

export class ApiError extends Error {
  kind: ApiErrorKind;
  status: number | null;
  /** il codice dell'errore scritto dall'API nel campo `error` (per esempio not_available), se c'è */
  code: string | null = null;
  /** il messaggio dell'API così com'è, senza il numero dell'errore */
  detail: string | null = null;
  constructor(kind: ApiErrorKind, message: string, status: number | null = null) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
  }
}

export const UNREACHABLE = 'Il server non risponde.';
const SLOW = "L'API non ha risposto in tempo a questa lettura.";

function describe(status: number, body: unknown): string {
  if (body && typeof body === 'object') {
    const b = body as Record<string, unknown>;
    const text = typeof b.message === 'string' ? b.message : typeof b.error === 'string' ? b.error : null;
    if (text) return `${text} (errore ${status})`;
  }
  return `L'API ha risposto con l'errore ${status}.`;
}

/** oltre questo tempo senza risposta il server vale come non raggiungibile */
const TIMEOUT_MS = 15_000;

// ── il server c'è o non c'è ──────────────────────────────────────────────────
// Ogni scheda rilegge con il suo passo, che può essere di cinque minuti. Perché nessuna resti a
// mostrare numeri che non si possono più confermare, quando una lettura non trova il server lo si
// chiede a lui con una lettura leggera: se nemmeno quella riceve risposta, tutte le schede tolgono
// subito i loro dati e mostrano l'errore; la prima lettura che torna a riuscire le fa riprovare
// subito. Una sola rotta lenta o rotta non basta: la lettura leggera riesce, e le altre schede
// restano come sono.
export type Reach = 'up' | 'down';
/** 'reread': il server c'è, ma qualcosa da cui i dati dipendono ha cambiato stato */
export type Signal = Reach | 'reread';
let reach: Reach = 'up';
const reachListeners = new Set<(s: Signal) => void>();

function tell(signal: Signal): void {
  for (const fn of [...reachListeners]) fn(signal);
}

function setReach(next: Reach): void {
  if (next === reach) return;
  reach = next;
  tell(next);
}

/**
 * Avvisa quando il server smette di rispondere ('down'), quando torna a farlo ('up') e quando le
 * schede devono rileggere subito ('reread').
 */
export function onReach(fn: (s: Signal) => void): () => void {
  reachListeners.add(fn);
  return () => {
    reachListeners.delete(fn);
  };
}

/**
 * Il database o Redis hanno cambiato stato: tutte le schede rileggono subito, e quella che non ci
 * riesce toglie i suoi dati, senza aspettare il suo passo.
 */
export function rereadAll(): void {
  if (reach === 'up') tell('reread');
}

/** una rotta che l'API serve dalla memoria, senza database: risponde finché il processo è vivo */
const PROBE = '/api/prices/recent?minutes=1';
const PROBE_MS = 5_000;
let probing: Promise<boolean> | null = null;

/** 502, 503 e 504 li dà nginx quando l'API dietro di lui è ferma. */
const silent = (res: Response): boolean => res.status >= 502 && res.status <= 504;
/** Una risposta in JSON che non sia di quelle viene dall'API, anche quando è un rifiuto. */
const fromApi = (res: Response): boolean => !silent(res) && (res.headers.get('content-type') || '').includes('json');

/**
 * Un segno dal collegamento dal vivo: è caduto (il server può non esserci più) oppure si è riaperto
 * (può essere tornato). In tutti e due i casi lo si chiede al server.
 */
export function checkServer(sign: 'lost' | 'found'): void {
  if (sign === 'lost' ? reach === 'up' : reach === 'down') void probe();
}

/** Chiede al server se c'è, una richiesta per volta. Vero se qualcuno risponde, falso se nessuno. */
function probe(): Promise<boolean> {
  if (!probing) {
    probing = ask().finally(() => {
      probing = null;
    });
  }
  return probing;
}

async function ask(): Promise<boolean> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), PROBE_MS);
  try {
    const res = await fetch(PROBE, { cache: 'no-store', signal: ctrl.signal });
    if (silent(res)) {
      setReach('down');
      return false;
    }
    // una pagina al posto dei dati (l'interfaccia servita senza l'API) non è un server muto: lì ogni
    // scheda dice da sé che cosa manca
    if (fromApi(res)) setReach('up');
    return true;
  } catch {
    setReach('down');
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, TIMEOUT_MS);
  const outer = init?.signal;
  const relay = () => ctrl.abort();
  if (outer) {
    if (outer.aborted) ctrl.abort();
    else outer.addEventListener('abort', relay, { once: true });
  }
  try {
    res = await fetch(path, { cache: 'no-store', ...init, signal: ctrl.signal });
  } catch (err) {
    // interrotta da chi l'ha chiesta (la scheda è stata chiusa): non è un errore del server
    if ((err as Error)?.name === 'AbortError' && !timedOut) throw err;
    // senza risposta entro il limite: se il server risponde a una lettura leggera è questa rotta a essere lenta
    if (timedOut) throw (await probe()) ? new ApiError('slow', SLOW) : new ApiError('unreachable', UNREACHABLE);
    // mentre il server è già dato per muto un'altra lettura fallita non insegna niente
    if (reach === 'up') void probe();
    throw new ApiError('unreachable', UNREACHABLE);
  } finally {
    clearTimeout(timer);
    outer?.removeEventListener('abort', relay);
  }
  if (res.headers.get('x-ugt-data') === 'mock') {
    throw new ApiError('mock', "L'API lavora senza database e risponde con dati di esempio: non vengono mostrati.", res.status);
  }
  // 502, 503 e 504 li dà nginx quando l'API dietro di lui è ferma
  if (silent(res)) {
    if (reach === 'up') void probe();
    throw new ApiError('unreachable', UNREACHABLE, res.status);
  }
  const type = res.headers.get('content-type') || '';
  if (fromApi(res)) setReach('up');
  let body: unknown = null;
  if (type.includes('json')) {
    try {
      body = await res.json();
    } catch {
      throw new ApiError('invalid', "La risposta dell'API non si legge.", res.status);
    }
  }
  if (!res.ok) {
    // una pagina al posto dei dati: a questo indirizzo c'è l'interfaccia ma non l'API
    if (!type.includes('json') && (res.status === 404 || res.status === 405)) {
      throw new ApiError('unreachable', "A questo indirizzo c'è l'interfaccia ma non l'API di UGT.", res.status);
    }
    const failure = new ApiError('http', describe(res.status, body), res.status);
    if (body && typeof body === 'object') {
      const b = body as Record<string, unknown>;
      if (typeof b.error === 'string') failure.code = b.error;
      if (typeof b.message === 'string') failure.detail = b.message;
    }
    throw failure;
  }
  if (!type.includes('json')) throw new ApiError('invalid', "La risposta dell'API non è nel formato atteso.", res.status);
  return body as T;
}

export const getJson = <T,>(path: string, signal?: AbortSignal): Promise<T> => request<T>(path, { signal });

export function sendJson<T>(method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method,
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export type Loaded<T> = {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  /** quando è arrivata la risposta mostrata */
  at: number | null;
  reload: () => void;
};

type Options<T> = {
  /** ogni quanto rileggere, in millisecondi */
  refreshMs?: number;
  /** dopo un errore si riprova da soli con questo passo (15 s se non indicato) */
  retryMs?: number;
  /**
   * La stessa risposta letta poco prima da un'altra schermata: viene mostrata mentre la si rilegge,
   * così passando da una schermata all'altra il contenuto non sparisce per un istante. Se la
   * rilettura fallisce viene tolta come ogni altro dato.
   */
  seed?: T | null;
};

/** Legge un indirizzo dell'API e lo rilegge a intervalli. `path` nullo: non legge niente. */
export function useApi<T>(path: string | null, { refreshMs, retryMs = 15_000, seed = null }: Options<T> = {}): Loaded<T> {
  const [state, setState] = useState<{ path: string | null; data: T | null; error: ApiError | null; loading: boolean; at: number | null }>({
    path, data: seed, error: null, loading: path !== null, at: null,
  });
  const [turn, setTurn] = useState(0);
  const failed = useRef(false);
  /** il server ha appena smesso di rispondere: al prossimo giro i dati vengono tolti senza rileggere */
  const forced = useRef(false);
  const seedRef = useRef(seed);
  seedRef.current = seed;

  useEffect(() => {
    const force = forced.current;
    forced.current = false;
    if (path === null) {
      setState({ path, data: null, error: null, loading: false, at: null });
      return;
    }
    if (force) {
      failed.current = true;
      setState({ path, data: null, error: new ApiError('unreachable', UNREACHABLE), loading: false, at: null });
      const again = window.setTimeout(() => setTurn((t) => t + 1), retryMs);
      return () => window.clearTimeout(again);
    }
    const ctrl = new AbortController();
    let timer: number | undefined;
    // un altro indirizzo: quello che c'era non lo riguarda
    setState((s) => (s.path === path ? { ...s, loading: true } : { path, data: seedRef.current, error: null, loading: true, at: null }));
    getJson<T>(path, ctrl.signal)
      .then((data) => {
        // la scheda ha già cambiato indirizzo o è stata chiusa: questa risposta non la riguarda più
        if (ctrl.signal.aborted) return;
        failed.current = false;
        setState({ path, data, error: null, loading: false, at: Date.now() });
        if (refreshMs) timer = window.setTimeout(() => setTurn((t) => t + 1), refreshMs);
      })
      .catch((err) => {
        if (ctrl.signal.aborted) return;
        failed.current = true;
        const error = err instanceof ApiError ? err : new ApiError('invalid', String(err?.message || err));
        setState({ path, data: null, error, loading: false, at: null });
        timer = window.setTimeout(() => setTurn((t) => t + 1), retryMs);
      });
    return () => {
      ctrl.abort();
      if (timer) window.clearTimeout(timer);
    };
  }, [path, turn, refreshMs, retryMs]);

  // tornando sulla scheda dopo un errore si riprova subito, senza aspettare il passo
  useEffect(() => {
    const on = () => {
      if (document.visibilityState === 'visible' && failed.current) setTurn((t) => t + 1);
    };
    document.addEventListener('visibilitychange', on);
    window.addEventListener('online', on);
    // il server ha appena smesso di rispondere: quello che c'è sullo schermo viene tolto subito;
    // è appena tornato: chi era in errore riprova subito; database o Redis hanno cambiato stato:
    // si rilegge subito
    const off = onReach((signal) => {
      if (signal === 'down') {
        if (failed.current) return;
        forced.current = true;
      } else if (signal === 'up' && !failed.current) return;
      setTurn((t) => t + 1);
    });
    return () => {
      document.removeEventListener('visibilitychange', on);
      window.removeEventListener('online', on);
      off();
    };
  }, []);

  const reload = useCallback(() => setTurn((t) => t + 1), []);
  // con un indirizzo appena cambiato lo stato è ancora quello vecchio per un giro: non lo si mostra
  if (state.path !== path) return { data: path === null ? null : seed, error: null, loading: path !== null, at: null, reload };
  return { data: state.data, error: state.error, loading: state.loading, at: state.at, reload };
}
