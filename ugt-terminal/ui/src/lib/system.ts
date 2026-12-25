import { createContext, useContext, useEffect, useRef } from 'react';
import { rereadAll, useApi, type ApiError, type Loaded } from './api';

// Stato del sistema per intestazione, piè di pagina e finestra "Stato del sistema". Tutto viene
// dall'API: /api/system/widget (database, Redis, ultima notizia, ultimo prezzo, alimentazione,
// corsa notturna) e /api/system/status (le fonti, una per una). Niente è scritto a mano.

export type Widget = {
  now: string;
  database: 'OK' | 'ERROR';
  redis: 'OK' | 'ERROR';
  workers: { data: boolean; nlp: boolean };
  prices_at: string | null;
  news_at: string | null;
  power: { battery_percent: number | null; battery_status: string | null; ac_online: boolean | null } | null;
  power_error: string | null;
  bayesian: { state: 'running' | 'ok' | 'failed' | 'never'; last_start: string | null; last_end: string | null; last_ok: boolean | null; results_at: string | null };
};

type DataWorker = { sources?: Record<string, { status?: string; last_run?: number | null }> } | null;
type NlpWorker = { ingestors?: Record<string, { status?: string; last_count?: number }> } | null;

export type SystemStatus = {
  timestamp: string;
  infrastructure: { database: string; redis: string };
  details: { data: DataWorker; nlp: NlpWorker };
};

export type SourceState = 'active' | 'nodata' | 'pending' | 'error';
export type SourceRow = { name: string; group: 'data' | 'news'; state: SourceState; detail: string | null };

const NAMES: Record<string, string> = {
  CoinMarketCap: 'CoinMarketCap', Fred: 'FRED', DefiLlama: 'DefiLlama', DexScreener: 'DexScreener', Dune: 'Dune', Messari: 'Messari',
  TradingEconomics: 'Trading Economics', Glassnode: 'Glassnode', Arkham: 'Arkham', MacroMicro: 'MacroMicro', ForexFactory: 'Forex Factory',
  Cryptopanic: 'CryptoPanic', RSSGeneric: 'Feed RSS delle testate',
};

/** Nome leggibile di una fonte, da quello della sua classe nel codice (DefiLlamaClient, GlassnodeScraper…). */
export function sourceName(raw: string): string {
  const base = raw.replace(/(Client|Scraper|Ingestor|Source)$/, '');
  return NAMES[base] ?? base;
}

function stateOf(status: string | undefined): { state: SourceState; detail: string | null } {
  const s = String(status ?? '');
  if (s === 'success') return { state: 'active', detail: null };
  if (s === 'no_data') return { state: 'nodata', detail: null };
  if (s === 'pending' || s === '') return { state: 'pending', detail: null };
  return { state: 'error', detail: s.replace(/^error:\s*/, '') || null };
}

/** Le fonti una per una, come i due servizi di raccolta le dichiarano. */
export function sourceRows(status: SystemStatus | null): SourceRow[] {
  if (!status) return [];
  const rows: SourceRow[] = [];
  for (const [name, v] of Object.entries(status.details?.data?.sources ?? {})) {
    rows.push({ name: sourceName(name), group: 'data', ...stateOf(v?.status) });
  }
  for (const [name, v] of Object.entries(status.details?.nlp?.ingestors ?? {})) {
    const st = stateOf(v?.status);
    const detail = st.state === 'active' && typeof v?.last_count === 'number' ? `${v.last_count} articoli all'ultimo giro` : st.detail;
    rows.push({ name: sourceName(name), group: 'news', state: st.state, detail });
  }
  return rows;
}

/**
 * I servizi di raccolta dichiarano il loro stato in Redis: se Redis non risponde all'API lo stato
 * delle fonti non si conosce, che è diverso da "nessuna fonte attiva".
 */
export const sourcesUnknown = (status: SystemStatus | null): boolean => status?.infrastructure?.redis === 'ERROR';

export type SourceSummary = { text: string; tone: 'neutral' | 'warn'; active: number; missing: number; errors: number };

/**
 * La riga dell'intestazione: "4 fonti attive, 2 da collegare". Attiva è la fonte che all'ultimo
 * giro ha dato dati; da collegare quella che gira ma non ne dà (di solito manca la chiave); in
 * errore quella il cui ultimo giro è fallito.
 */
export function sourceSummary(status: SystemStatus | null): SourceSummary | null {
  if (!status) return null;
  if (sourcesUnknown(status)) return { text: 'Stato delle fonti non leggibile', tone: 'warn', active: 0, missing: 0, errors: 0 };
  const dataUp = !!status.details?.data;
  const nlpUp = !!status.details?.nlp;
  if (!dataUp && !nlpUp) return { text: 'I servizi di raccolta non danno segni', tone: 'warn', active: 0, missing: 0, errors: 0 };
  const rows = sourceRows(status);
  const active = rows.filter((r) => r.state === 'active').length;
  const missing = rows.filter((r) => r.state === 'nodata').length;
  const errors = rows.filter((r) => r.state === 'error').length;
  const parts = [`${active} ${active === 1 ? 'fonte attiva' : 'fonti attive'}`];
  if (missing) parts.push(`${missing} da collegare`);
  if (errors) parts.push(`${errors} in errore`);
  if (!dataUp) parts.push('raccolta dei dati ferma');
  if (!nlpUp) parts.push('raccolta delle notizie ferma');
  return { text: parts.join(', '), tone: errors || !dataUp || !nlpUp ? 'warn' : 'neutral', active, missing, errors };
}

/**
 * La frase da mostrare per una lettura fallita. Un errore interno dell'API (5xx) porta un messaggio
 * tecnico: la frase dice che cosa è successo (il database non risponde, se l'API stessa lo
 * dichiara), e il messaggio tecnico resta a parte, per chi deve capire il guasto.
 */
export function explain(error: ApiError | Error | null | undefined, widget: Widget | null): { text: string; raw: string | null } {
  if (!error) return { text: 'Errore non previsto.', raw: null };
  const api = error as ApiError;
  if (api.kind === 'http' && typeof api.status === 'number' && api.status >= 500) {
    const raw = api.detail ?? api.code ?? null;
    if (widget?.database === 'ERROR') return { text: 'Il database non risponde.', raw };
    return { text: `L'API ha risposto con un errore interno (${api.status}).`, raw };
  }
  return { text: error.message || 'Errore non previsto.', raw: null };
}

export type System = { widget: Loaded<Widget>; status: Loaded<SystemStatus> };

export function useSystemState(): System {
  const widget = useApi<Widget>('/api/system/widget', { refreshMs: 30_000 });
  const status = useApi<SystemStatus>('/api/system/status', { refreshMs: 60_000 });
  // Il database o Redis hanno smesso di rispondere all'API, o hanno ripreso: le schede rileggono
  // subito. Quelle i cui dati vengono da lì mostrano l'errore, o tornano, senza aspettare il loro passo.
  const services = widget.data ? `${widget.data.database}/${widget.data.redis}` : null;
  const before = useRef<string | null>(null);
  useEffect(() => {
    if (services === null) return;
    if (before.current !== null && before.current !== services) rereadAll();
    before.current = services;
  }, [services]);
  return { widget, status };
}

export const SystemContext = createContext<System | null>(null);

export function useSystem(): System {
  const ctx = useContext(SystemContext);
  if (!ctx) throw new Error('SystemContext mancante');
  return ctx;
}
