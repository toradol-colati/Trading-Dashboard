import { describe, expect, it } from 'vitest';
import { ApiError } from './api';
import { explain, sourceName, sourceRows, sourceSummary, sourcesUnknown, type SystemStatus, type Widget } from './system';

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

describe('stato delle fonti senza Redis', () => {
  it('con Redis che non risponde lo stato non si conosce: non è "nessun segno"', () => {
    const s: SystemStatus = { timestamp: '2026-01-05T10:00:00Z', infrastructure: { database: 'OK', redis: 'ERROR' }, details: { data: null, nlp: null } };
    expect(sourcesUnknown(s)).toBe(true);
    expect(sourceSummary(s)).toMatchObject({ text: 'Stato delle fonti non leggibile', tone: 'warn' });
    expect(sourcesUnknown(status(null, null))).toBe(false);
    expect(sourceSummary(status(null, null))?.text).toBe('I servizi di raccolta non danno segni');
    expect(sourcesUnknown(null)).toBe(false);
  });
});

describe('frase di una lettura fallita', () => {
  const widget = (database: 'OK' | 'ERROR') => ({ database, redis: 'OK' }) as Widget;
  const internal = () => {
    const e = new ApiError('http', 'getaddrinfo ENOTFOUND postgres (errore 500)', 500);
    e.code = 'getaddrinfo ENOTFOUND postgres';
    return e;
  };
  it("un errore interno dell'API con il database fermo: lo dice, e tiene a parte il messaggio tecnico", () => {
    expect(explain(internal(), widget('ERROR'))).toEqual({ text: 'Il database non risponde.', raw: 'getaddrinfo ENOTFOUND postgres' });
  });
  it("un errore interno dell'API con il database attivo resta un errore interno", () => {
    expect(explain(internal(), widget('OK'))).toEqual({ text: "L'API ha risposto con un errore interno (500).", raw: 'getaddrinfo ENOTFOUND postgres' });
    expect(explain(internal(), null).text).toBe("L'API ha risposto con un errore interno (500).");
  });
  it('il messaggio scritto dall\'API (campo message) viene prima del suo codice', () => {
    const e = internal();
    e.detail = 'sorry, too many clients already';
    expect(explain(e, widget('ERROR')).raw).toBe('sorry, too many clients already');
  });
  it('un rifiuto, il server muto e un errore qualunque tengono la loro frase', () => {
    expect(explain(new ApiError('http', 'symbol o minutes non validi (errore 400)', 400), widget('ERROR'))).toEqual({ text: 'symbol o minutes non validi (errore 400)', raw: null });
    expect(explain(new ApiError('unreachable', 'Il server non risponde.', 502), widget('ERROR'))).toEqual({ text: 'Il server non risponde.', raw: null });
    expect(explain(new Error('qualcosa'), null)).toEqual({ text: 'qualcosa', raw: null });
    expect(explain(null, null)).toEqual({ text: 'Errore non previsto.', raw: null });
  });
});
