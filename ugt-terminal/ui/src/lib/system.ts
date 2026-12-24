import { createContext, useContext } from 'react';
import { useApi, type Loaded } from './api';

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

export type SourceSummary = { text: string; tone: 'neutral' | 'warn'; active: number; missing: number; errors: number };

/**
 * La riga dell'intestazione: "4 fonti attive, 2 da collegare". Attiva è la fonte che all'ultimo
 * giro ha dato dati; da collegare quella che gira ma non ne dà (di solito manca la chiave); in
 * errore quella il cui ultimo giro è fallito.
 */
export function sourceSummary(status: SystemStatus | null): SourceSummary | null {
  if (!status) return null;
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

export type System = { widget: Loaded<Widget>; status: Loaded<SystemStatus> };

export function useSystemState(): System {
  const widget = useApi<Widget>('/api/system/widget', { refreshMs: 30_000 });
  const status = useApi<SystemStatus>('/api/system/status', { refreshMs: 60_000 });
  return { widget, status };
}

export const SystemContext = createContext<System | null>(null);

export function useSystem(): System {
  const ctx = useContext(SystemContext);
  if (!ctx) throw new Error('SystemContext mancante');
  return ctx;
}
