import { useCallback, useEffect, useRef, useState } from 'react';

// Inserimenti a mano (posizioni, previsioni lette, ETF candidati, token da seguire, file, impostazioni): letti e
// scritti dall'API in un volume del server. Dopo ogni modifica il servizio ricalcola le schede.

export type Item = Record<string, unknown> & { id: string; created_at: string; updated_at: string };
export type ListState<T> = { state: 'loading' } | { state: 'ok'; items: T[]; version: number } | { state: 'error'; message: string };

async function call(method: string, url: string, body?: unknown): Promise<any> {
  let res: Response;
  try {
    res = await fetch(url, {
      method, cache: 'no-store',
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('API non raggiungibile');
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 413) throw new Error('File troppo grande: massimo 700 kB');
    if (res.status === 404 && data?.error !== 'not_found') throw new Error("L'API in esecuzione non ha le rotte degli inserimenti: va aggiornato il servizio api");
    throw new Error(data?.message || `Richiesta rifiutata (HTTP ${res.status})`);
  }
  return data;
}

export function useInputList<T extends Item>(kind: 'positions' | 'forecasts' | 'candidates' | 'tokens' | 'files') {
  const [list, setList] = useState<ListState<T>>({ state: 'loading' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const reload = useCallback(async () => {
    try {
      const data = await call('GET', `/api/exam/input/${kind}`);
      if (alive.current) setList({ state: 'ok', items: Array.isArray(data?.items) ? data.items : [], version: Number(data?.version) || 0 });
    } catch (e) {
      if (alive.current) setList({ state: 'error', message: e instanceof Error ? e.message : String(e) });
    }
  }, [kind]);
  useEffect(() => { reload(); }, [reload]);

  // esegue una modifica e restituisce la nuova versione dell'elenco, o null se è stata rifiutata
  const run = useCallback(async (fn: () => Promise<any>): Promise<number | null> => {
    setBusy(true);
    setError(null);
    try {
      const data = await fn();
      await reload();
      return Number(data?.version) || 0;
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      if (alive.current) setBusy(false);
    }
  }, [reload]);

  return {
    list, busy, error, clearError: () => setError(null),
    add: (item: unknown) => run(() => call('POST', `/api/exam/input/${kind}`, item)),
    update: (id: string, item: unknown) => run(() => call('PUT', `/api/exam/input/${kind}/${encodeURIComponent(id)}`, item)),
    remove: (id: string) => run(() => call('DELETE', `/api/exam/input/${kind}/${encodeURIComponent(id)}`)),
  };
}

// L'indirizzo dichiarato alla SEC si scrive e non si rilegge: il server ne restituisce solo l'iniziale e il dominio.
export type Settings = { contribution_eur?: number; alert_pct?: number; sec_contact_hint?: string };
export type SettingsPatch = { contribution_eur?: number; alert_pct?: number; sec_contact_email?: string };
export function useSettings() {
  const [values, setValues] = useState<Settings | null>(null);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let alive = true;
    call('GET', '/api/exam/input/settings')
      .then((d) => { if (alive) { setValues(d?.values || {}); setVersion(Number(d?.version) || 0); } })
      .catch((e) => { if (alive) setError(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, []);
  /** Salva e restituisce la nuova versione delle impostazioni, o null se il server rifiuta. */
  const save = async (patch: SettingsPatch): Promise<number | null> => {
    setBusy(true);
    setError(null);
    try {
      const d = await call('PUT', '/api/exam/input/settings', patch);
      const v = Number(d?.version) || 0;
      setValues(d?.values || {});
      setVersion(v);
      return v;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      setBusy(false);
    }
  };
  return { values, version, error, busy, save };
}

/** Contenuto di un file in base64, letto nel browser. */
export const fileBase64 = (file: File) => new Promise<string>((resolve, reject) => {
  const r = new FileReader();
  r.onerror = () => reject(new Error('File non leggibile'));
  r.onload = () => {
    const s = String(r.result || '');
    resolve(s.slice(s.indexOf(',') + 1));
  };
  r.readAsDataURL(file);
});
