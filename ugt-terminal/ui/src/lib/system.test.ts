import { describe, expect, it } from 'vitest';
import { sourceName, sourceRows, sourceSummary, type SystemStatus } from './system';

const status = (data: object | null, nlp: object | null): SystemStatus => ({
  timestamp: '2026-01-05T10:00:00Z', infrastructure: { database: 'OK', redis: 'OK' }, details: { data: data as never, nlp: nlp as never },
});

describe('fonti', () => {
  it('dà alle fonti un nome leggibile', () => {
    expect(sourceName('DefiLlamaClient')).toBe('DefiLlama');
    expect(sourceName('FredClient')).toBe('FRED');
    expect(sourceName('GlassnodeScraper')).toBe('Glassnode');
    expect(sourceName('RSSGenericIngestor')).toBe('Feed RSS delle testate');
    expect(sourceName('QualcosaDiNuovo')).toBe('QualcosaDiNuovo');
  });
  it('conta attive solo le fonti che danno dati, non quelle che hanno girato a vuoto', () => {
    const s = status(
      { active_sources_count: 11, sources: {
        CoinMarketCapClient: { status: 'no_data' }, FredClient: { status: 'no_data' }, DefiLlamaClient: { status: 'error: invalid input syntax' },
        DexScreenerClient: { status: 'success' }, DuneClient: { status: 'pending' },
      } },
      { active_sources_count: 2, ingestors: { CryptopanicIngestor: { status: 'success', last_count: 0 }, RSSGenericIngestor: { status: 'success', last_count: 37 } } },
    );
    const sum = sourceSummary(s)!;
    expect(sum).toMatchObject({ active: 3, missing: 2, errors: 1, tone: 'warn' });
    expect(sum.text).toBe('3 fonti attive, 2 da collegare, 1 in errore');
    const rows = sourceRows(s);
    expect(rows.find((r) => r.name === 'DefiLlama')).toMatchObject({ state: 'error', detail: 'invalid input syntax' });
    expect(rows.find((r) => r.name === 'Feed RSS delle testate')?.detail).toBe("37 articoli all'ultimo giro");
    expect(rows.find((r) => r.name === 'Dune')?.state).toBe('pending');
  });
  it('senza errori il tono è neutro, e il singolare è singolare', () => {
    const sum = sourceSummary(status({ sources: { A: { status: 'no_data' } } }, { ingestors: { RSSGenericIngestor: { status: 'success', last_count: 1 } } }))!;
    expect(sum.text).toBe('1 fonte attiva, 1 da collegare');
    expect(sum.tone).toBe('neutral');
  });
  it('un servizio di raccolta che non dà segni viene detto', () => {
    expect(sourceSummary(status(null, { ingestors: { RSSGenericIngestor: { status: 'success' } } }))!.text).toBe('1 fonte attiva, raccolta dei dati ferma');
    expect(sourceSummary(status(null, null))).toMatchObject({ text: 'I servizi di raccolta non danno segni', tone: 'warn' });
    expect(sourceSummary(null)).toBeNull();
    expect(sourceRows(null)).toEqual([]);
  });
});
