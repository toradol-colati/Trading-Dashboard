import { useEffect, useRef } from 'react';
import { useApi, type Loaded } from '../../lib/api';
import { link } from '../../lib/live';

// Dati delle Notizie: la risposta di /api/news/intelligence e quello che la pagina ne ricava
// (schede con i conteggi, righe della scheda scelta, articolo aperto). Nessun articolo di ripiego:
// se la lettura fallisce la pagina mostra l'errore.

export type Article = {
  id: string;
  title: string;
  summary: string;
  compact_summary: string;
  source: string;
  url: string | null;
  published_at: string;
  language: string;
  tickers: string[];
  sentiment_compound: number;
  feedback_rating: number | null;
  feedback_section_code: string | null;
  archived: boolean;
  cluster_size: number;
  related_sources: { id: string; source: string; title: string; url: string | null }[];
  body_full: string | null;
  body_preview: string | null;
  body_mode: 'full' | 'excerpt' | 'link_only';
  section_scores: Record<string, number>;
  matched_keywords: string[];
};

export type Saved = { id: string; title: string; summary: string; url: string | null; saved_at: string; source: string };

export type Feed = {
  mode: 'mock' | 'live';
  day: string;
  available_days: { day: string; count: number }[];
  watchlist: string[];
  archive: Saved[];
  sections: { code: string; label: string; articles: Article[] }[];
  all_selected: Article[];
};

export const ALL = 'all';
export const SAVED = 'saved';

// nomi corti delle sezioni per le schede; una sezione nuova dell'API compare con il suo nome intero
const SHORT: Record<string, string> = {
  impact_tickers: 'Ticker',
  macro_relevant: 'Macro',
  crypto_stablecoin: 'Crypto e stablecoin',
  commodities: 'Materie prime',
  equities: 'Azioni',
  extreme_sentiment: 'Sentiment estremo',
  urgency: 'Urgenti',
  keyword_specific: 'Parole chiave',
};

export type Tab = { id: string; label: string; count: number };

/** Le schede: Tutte, le sezioni che hanno articoli, Salvate. */
export function tabsOf(feed: Feed): Tab[] {
  const tabs: Tab[] = [{ id: ALL, label: 'Tutte', count: feed.all_selected.length }];
  for (const s of feed.sections) {
    if (s.articles.length) tabs.push({ id: s.code, label: SHORT[s.code] ?? s.label, count: s.articles.length });
  }
  tabs.push({ id: SAVED, label: 'Salvate', count: feed.archive.length });
  return tabs;
}

/** Gli articoli della scheda scelta, nell'ordine in cui l'API li dà. Una scheda che non c'è più vale Tutte. */
export function articlesOf(feed: Feed, tab: string): Article[] {
  if (tab === SAVED) return [];
  if (tab === ALL) return feed.all_selected;
  return feed.sections.find((s) => s.code === tab)?.articles ?? feed.all_selected;
}

export type Opened = { kind: 'article'; article: Article } | { kind: 'saved'; saved: Saved } | null;

/**
 * L'articolo da mostrare: quello dell'indirizzo se esiste ancora, altrimenti il primo della scheda
 * (solo dove elenco e articolo stanno fianco a fianco: `fallback`). È un valore ricavato, non uno
 * stato: chiudere o cambiare scheda non può "riaprire" niente da solo.
 */
export function openedOf(feed: Feed, tab: string, id: string | null, fallback: boolean): Opened {
  if (id) {
    for (const list of [feed.all_selected, ...feed.sections.map((s) => s.articles)]) {
      const found = list.find((a) => a.id === id);
      if (found) return { kind: 'article', article: found };
    }
    const saved = feed.archive.find((a) => a.id === id);
    if (saved) return { kind: 'saved', saved };
  }
  if (!fallback) return null;
  if (tab === SAVED) return feed.archive[0] ? { kind: 'saved', saved: feed.archive[0] } : null;
  const first = articlesOf(feed, tab)[0];
  return first ? { kind: 'article', article: first } : null;
}

const SOURCES: Record<string, string> = {
  COINDESK: 'CoinDesk', COINTELEGRAPH: 'Cointelegraph', THEBLOCK: 'The Block', WSJ: 'WSJ', BLOOMBERG: 'Bloomberg',
  FINANCIALTIMES: 'Financial Times', ILSOLE24ORE: 'Il Sole 24 Ore', CNBC: 'CNBC', REUTERS: 'Reuters', CRYPTOPANIC: 'CryptoPanic', DECRYPT: 'Decrypt',
};

/** Nome della testata, dal codice con cui il servizio di raccolta la registra. */
export function sourceLabel(code: string): string {
  const key = String(code || '').replace(/[^a-z0-9]/gi, '').toUpperCase();
  return SOURCES[key] ?? (code || 'Fonte non indicata');
}

/** "e un'altra fonte", "e altre 2 fonti": quante testate oltre la prima riportano la stessa notizia. */
export function otherSources(article: Pick<Article, 'cluster_size'>): string | null {
  const n = Math.max(0, Math.round(article.cluster_size) - 1);
  if (n === 0) return null;
  return n === 1 ? "e un'altra fonte" : `e altre ${n} fonti`;
}

/** La sezione a cui attribuire un giudizio: quella aperta, se l'articolo ne fa parte, altrimenti la più forte. */
export function sectionForFeedback(article: Article, tab: string): string | undefined {
  if (tab !== ALL && tab !== SAVED && typeof article.section_scores[tab] === 'number') return tab;
  if (article.feedback_section_code) return article.feedback_section_code;
  let best: string | undefined;
  for (const [code, score] of Object.entries(article.section_scores)) {
    if (best === undefined || score > article.section_scores[best]) best = code;
  }
  return best;
}

/** Legge la watchlist scritta a mano: sigle separate da virgole o spazi, senza doppioni. */
export function parseWatchlist(text: string): { tickers: string[]; error: string | null } {
  const tickers: string[] = [];
  for (const raw of text.split(/[\s,;]+/)) {
    const t = raw.trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
    if (t && !tickers.includes(t)) tickers.push(t);
  }
  if (tickers.length === 0) return { tickers, error: 'Serve almeno una sigla.' };
  if (tickers.length > 50) return { tickers, error: 'Al massimo 50 sigle.' };
  return { tickers, error: null };
}

/** Il testo dell'articolo diviso in capoversi. */
export const paragraphs = (text: string | null | undefined): string[] => (text || '').split(/\n+/).map((p) => p.trim()).filter(Boolean);

const path = (day: string | null) => `/api/news/intelligence${day ? `?day=${encodeURIComponent(day)}` : ''}`;

// l'ultima risposta di ogni giorno ('' è il giorno più recente): passando dalla scheda alla pagina,
// o aprendo un articolo, la stessa risposta è già lì mentre viene riletta
const seen = new Map<string, Feed>();

/** Le notizie di un giorno (quello più recente se `day` è nullo), rilette quando ne arriva una nuova. */
export function useNews(day: string | null): Loaded<Feed> {
  const feed = useApi<Feed>(path(day), { refreshMs: 120_000, seed: seen.get(day ?? '') ?? null });
  const reload = useRef(feed.reload);
  reload.current = feed.reload;
  useEffect(() => {
    if (!feed.data || feed.loading) return;
    seen.set(feed.data.day, feed.data);
    if (day === null) seen.set('', feed.data);
  }, [feed.data, feed.loading, day]);
  useEffect(() => {
    // una lettura fallita toglie anche la copia: non deve ricomparire alla schermata dopo
    if (feed.error) seen.clear();
  }, [feed.error]);
  useEffect(() => {
    let timer: number | undefined;
    // più articoli arrivano insieme: una sola rilettura, poco dopo l'ultimo
    const off = link.on('news', () => {
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(() => reload.current(), 3000);
    });
    return () => {
      off();
      if (timer) window.clearTimeout(timer);
    };
  }, []);
  return feed;
}
