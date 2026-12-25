import { describe, expect, it } from 'vitest';
import { ALL, SAVED, articlesOf, openedOf, otherSources, paragraphs, parseWatchlist, sectionForFeedback, sourceLabel, tabsOf, type Article, type Feed } from './data';

const art = (id: string, over: Partial<Article> = {}): Article => ({
  id, title: `Titolo ${id}`, summary: 's', compact_summary: 'c', source: 'COINDESK', url: null, published_at: '2026-01-05T10:00:00.000Z',
  language: 'en', tickers: [], sentiment_compound: 0, feedback_rating: null, feedback_section_code: null, archived: false, cluster_size: 1,
  related_sources: [], body_full: null, body_preview: null, body_mode: 'link_only', section_scores: {}, matched_keywords: [], ...over,
});

const feed: Feed = {
  mode: 'live', day: '2026-01-05', available_days: [{ day: '2026-01-05', count: 3 }], watchlist: ['BTC'],
  archive: [{ id: 'z', title: 'Salvata', summary: 's', url: null, saved_at: '2026-01-04T09:00:00.000Z', source: 'WSJ' }],
  sections: [
    { code: 'impact_tickers', label: 'Impatto sui ticker', articles: [art('b'), art('a')] },
    { code: 'macro_relevant', label: 'Macro rilevanti', articles: [] },
    { code: 'nuova_sezione', label: 'Sezione nuova', articles: [art('c')] },
  ],
  all_selected: [art('a'), art('b'), art('c')],
};

describe('schede', () => {
  it('Tutte, le sezioni con articoli (nome corto, o quello dell\'API se la sezione è nuova), Salvate', () => {
    expect(tabsOf(feed)).toEqual([
      { id: ALL, label: 'Tutte', count: 3 },
      { id: 'impact_tickers', label: 'Ticker', count: 2 },
      { id: 'nuova_sezione', label: 'Sezione nuova', count: 1 },
      { id: SAVED, label: 'Salvate', count: 1 },
    ]);
  });
  it('gli articoli della scheda, nell\'ordine dell\'API', () => {
    expect(articlesOf(feed, ALL).map((a) => a.id)).toEqual(['a', 'b', 'c']);
    expect(articlesOf(feed, 'impact_tickers').map((a) => a.id)).toEqual(['b', 'a']);
    expect(articlesOf(feed, 'sparita').map((a) => a.id)).toEqual(['a', 'b', 'c']);
    expect(articlesOf(feed, SAVED)).toEqual([]);
  });
});

describe('articolo aperto', () => {
  it('è quello dell\'indirizzo, dovunque si trovi', () => {
    expect(openedOf(feed, 'impact_tickers', 'c', true)).toMatchObject({ kind: 'article', article: { id: 'c' } });
    expect(openedOf(feed, ALL, 'z', true)).toMatchObject({ kind: 'saved', saved: { id: 'z' } });
  });
  it('senza indirizzo è il primo della scheda, ma solo dove elenco e articolo stanno fianco a fianco', () => {
    expect(openedOf(feed, 'impact_tickers', null, true)).toMatchObject({ kind: 'article', article: { id: 'b' } });
    expect(openedOf(feed, SAVED, null, true)).toMatchObject({ kind: 'saved', saved: { id: 'z' } });
    expect(openedOf(feed, ALL, null, false)).toBeNull();
  });
  it('un articolo che non c\'è più non resta aperto', () => {
    expect(openedOf(feed, ALL, 'tolto', true)).toMatchObject({ kind: 'article', article: { id: 'a' } });
    expect(openedOf(feed, ALL, 'tolto', false)).toBeNull();
    expect(openedOf({ ...feed, all_selected: [], sections: [], archive: [] }, ALL, null, true)).toBeNull();
  });
});

describe('testi', () => {
  it('nome della testata', () => {
    expect(sourceLabel('ILSOLE24ORE')).toBe('Il Sole 24 Ore');
    expect(sourceLabel('ilSole24ore')).toBe('Il Sole 24 Ore');
    expect(sourceLabel('FinancialTimes')).toBe('Financial Times');
    expect(sourceLabel('Testata Nuova')).toBe('Testata Nuova');
    expect(sourceLabel('')).toBe('Fonte non indicata');
  });
  it('altre fonti della stessa notizia', () => {
    expect(otherSources({ cluster_size: 1 })).toBeNull();
    expect(otherSources({ cluster_size: 2 })).toBe("e un'altra fonte");
    expect(otherSources({ cluster_size: 4 })).toBe('e altre 3 fonti');
  });
  it('capoversi', () => {
    expect(paragraphs('Uno.\n\nDue.\n  \nTre.')).toEqual(['Uno.', 'Due.', 'Tre.']);
    expect(paragraphs(null)).toEqual([]);
  });
});

describe('giudizio e watchlist', () => {
  it('il giudizio va alla sezione aperta se l\'articolo ne fa parte, altrimenti alla più forte', () => {
    const a = art('x', { section_scores: { macro_relevant: 4, impact_tickers: 7 } });
    expect(sectionForFeedback(a, 'macro_relevant')).toBe('macro_relevant');
    expect(sectionForFeedback(a, 'equities')).toBe('impact_tickers');
    expect(sectionForFeedback(a, ALL)).toBe('impact_tickers');
    expect(sectionForFeedback({ ...a, feedback_section_code: 'macro_relevant' }, ALL)).toBe('macro_relevant');
    expect(sectionForFeedback(art('y'), ALL)).toBeUndefined();
  });
  it('legge la watchlist scritta a mano', () => {
    expect(parseWatchlist('btc, eth;sol  btc\n$sui')).toEqual({ tickers: ['BTC', 'ETH', 'SOL', 'SUI'], error: null });
    expect(parseWatchlist(' , ').error).toBe('Serve almeno una sigla.');
    expect(parseWatchlist(Array.from({ length: 51 }, (_, i) => `T${i}`).join(',')).error).toBe('Al massimo 50 sigle.');
  });
});
