import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, request } from '../../lib/api';

// Inserimenti a mano (posizioni, previsioni lette, ETF candidati, token da seguire, file, impostazioni): letti e
// scritti dall'API in un volume del server. Dopo ogni modifica il servizio ricalcola le schede.

export type Item = Record<string, unknown> & { id: string; created_at: string; updated_at: string };
export type ListState<T> = { state: 'loading' } | { state: 'ok'; items: T[]; version: number } | { state: 'error'; message: string };

// Il server dice quale campo rifiuta con il nome che il campo ha nei dati: qui diventa l'etichetta che ha nel modulo.
const FIELDS: Record<string, string> = {
  symbol: 'Sigla', kind: 'Tipo', quantity: 'Quantità', value_eur: 'Valore', broker: 'Broker', name: 'Nome', isin: 'ISIN', note: 'Nota',
  author: 'Autore', platform: 'Dove', source: 'Ripete la fonte', asset: 'Asset', direction: 'Direzione', horizon_days: 'Orizzonte',
  said_at: 'Data', url: 'Link', target: 'ETF', filename: 'File', content_base64: 'File', purpose: 'File',
  contribution_eur: 'Versamento', alert_pct: 'Soglia', sec_contact_email: 'Indirizzo',
};

/** Il rifiuto del server come frase della pagina: «url: indirizzo non valido» diventa «Link: indirizzo non valido». */
export function refusal(message: string): string {
  return message.split('; ').map((part) => {
    const m = /^([a-z_0-9.]+): (.+)$/.exec(part);
    let out = part;
    if (m) {
      const [, field, rest] = m;
      // i pochi messaggi che la libreria dei controlli scrive in inglese non dicono niente a chi legge
      const text = /^[A-Z][a-z]+ /.test(rest) || rest === 'Required' ? 'valore non accettato' : rest;
      const label = FIELDS[field];
      // «valore» è il modulo intero; un'etichetta con cui la frase comincia già non si scrive due volte
      out = field === 'valore' || (label && text.toLowerCase().startsWith(label.toLowerCase())) ? text : `${label ?? field}: ${text}`;
    }
    return out.charAt(0).toUpperCase() + out.slice(1);
  }).join('. ');
}

// Le letture e le scritture passano da dove passa il resto della pagina: stesso limite di tempo, e un server
// che non risponde lo dice con le stesse parole e lo fa sapere alle altre schede.
async function call(method: string, url: string, body?: unknown): Promise<any> {
  try {
    return await request<any>(url, {
      method,
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (!(e instanceof ApiError)) throw e;
    if (e.status === 413) throw new Error('File troppo grande: massimo 700 kB');
    // il server non risponde, o la risposta non è quella dell'API: la frase è già quella da mostrare
    if (e.kind !== 'http') throw new Error(e.message);
    if (e.status === 404 && e.code !== 'not_found') throw new Error("L'API in esecuzione non ha le rotte degli inserimenti: va aggiornato il servizio api");
    throw new Error(e.detail ? refusal(e.detail) : `Richiesta rifiutata (HTTP ${e.status})`);
  }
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
