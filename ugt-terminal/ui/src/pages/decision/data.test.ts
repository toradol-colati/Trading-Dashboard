import { describe, expect, it } from 'vitest';
import type { SourceRow } from '../../lib/system';
import { plansOf, type ApiPlan } from '../pac/data';
import { macroTile, modelsStale, onchainTile, pacTile, sentimentTile, signalsOf, sourceNote, type BayesSummary } from './data';

const src = (name: string, state: SourceRow['state']): SourceRow => ({ name, group: 'data', state, detail: null });
const NOW = new Date('2026-12-24T12:00:00Z');

describe('riquadri senza fonte', () => {
  it('dice perché non c\'è il dato, dallo stato delle fonti', () => {
    expect(sourceNote([])).toBe('fonte non ancora attiva');
    expect(sourceNote([src('DefiLlama', 'error')])).toBe('DefiLlama in errore');
    expect(sourceNote([src('FRED', 'nodata'), src('Trading Economics', 'nodata')])).toBe('FRED, Trading Economics: nessun dato ricevuto');
    expect(sourceNote([src('FRED', 'pending')])).toBe('fonte non ancora attiva');
    expect(sourceNote([src('DefiLlama', 'active')])).toBe('nessun dato registrato');
  });
  it('lo scenario macro non mostra mai un numero: le serie non hanno una lettura', () => {
    expect(macroTile([src('FRED', 'nodata'), src('DefiLlama', 'active')])).toEqual({ value: 'Non collegato', note: 'FRED: nessun dato ricevuto', muted: true });
    expect(macroTile([src('FRED', 'active')])).toEqual({ value: 'Non collegato', note: 'FRED: dati raccolti, lettura non ancora collegata', muted: true });
    expect(macroTile([])).toEqual({ value: 'Non collegato', note: 'fonte non ancora attiva', muted: true });
  });
  it('il sentiment senza righe è non collegato', () => {
    expect(sentimentTile([], NOW).value).toBe('Non collegato');
    expect(sentimentTile(null, NOW).muted).toBe(true);
    expect(sentimentTile([{ time: '2026-12-24T11:00:00Z', ticker: 'BTC', z_crypto: null, z_tradfi: null }], NOW).value).toBe('Non collegato');
  });
  it('l\'on-chain senza righe dice lo stato di DefiLlama', () => {
    expect(onchainTile([], [src('DefiLlama', 'error'), src('FRED', 'nodata')], NOW)).toEqual({ value: 'Non collegato', note: 'DefiLlama in errore', muted: true });
    // lo stato delle fonti non si è potuto leggere: non si dice "non ancora attiva", che sarebbe un'altra cosa
    expect(onchainTile([], null, NOW)).toEqual({ value: 'Non collegato', note: 'stato delle fonti non leggibile', muted: true });
  });
});

describe('riquadri con la fonte', () => {
  it('il sentiment è la media dei punteggi z dell\'ora più recente', () => {
    const t = sentimentTile([
      { time: '2026-12-24T11:00:00.000Z', ticker: 'BTC', z_crypto: '1.0', z_tradfi: '0.2' },
      { time: '2026-12-24T11:00:00.000Z', ticker: 'ETH', z_crypto: '0.6', z_tradfi: null },
      { time: '2026-12-24T10:00:00.000Z', ticker: 'BTC', z_crypto: '-3', z_tradfi: '-3' },
    ], NOW);
    expect(t.value).toBe('+0,60');
    expect(t.muted).toBe(false);
    expect(t.note).toContain('2 ticker');
  });
  it('un dato vecchio di più di due giorni resta, in grigio, con la data', () => {
    const t = onchainTile([{ time: '2026-12-20T00:00:00Z', source: 'defillama', chain: 'all', metric: 'tvl', value: '91234000000' }], [], NOW);
    expect(t.value).toBe('91,2 Mrd\u00a0$');
    expect(t.muted).toBe(true);
    expect(t.note).toContain('fermo a');
    expect(onchainTile([{ time: '2026-12-24T06:00:00Z', source: 'defillama', chain: 'all', metric: 'tvl', value: 91234000000 }], [], NOW).muted).toBe(false);
  });
});

describe('riquadro del PAC', () => {
  const plan = (over: Partial<ApiPlan>): ApiPlan => ({
    id: 'a', label: 'Piano', target_allocation_json: { BTC: 1 }, contribution_amount: '500', contribution_currency: 'EUR', frequency: 'weekly',
    next_execution_date: '2026-12-27T00:00:00.000Z', active: true, ...over,
  });
  it('senza piani lo dice', () => {
    expect(pacTile([], '2026-12-24')).toEqual({ value: 'Nessun piano', note: 'nessun piano di accumulo registrato', muted: true });
    expect(pacTile(null, '2026-12-24').muted).toBe(true);
  });
  it('mostra la data del prossimo versamento', () => {
    expect(pacTile(plansOf([plan({ label: 'Core' })]), '2026-12-24')).toEqual({ value: '27/12', note: 'prossimo versamento: Core, 500\u00a0€', muted: false });
    expect(pacTile(plansOf([plan({})]), '2026-12-27').value).toBe('Oggi');
  });
  it('segnala una data passata prima di ogni altra cosa', () => {
    const t = pacTile(plansOf([plan({ label: 'Vecchio', next_execution_date: '2026-12-20T00:00:00.000Z' }), plan({})]), '2026-12-24');
    expect(t).toEqual({ value: 'Data passata', note: 'Vecchio, dal 20/12', muted: false, warn: true });
  });
  it('con soli piani sospesi non c\'è una data', () => {
    expect(pacTile(plansOf([plan({ active: false })]), '2026-12-24').value).toBe('Nessuna data');
  });
});

describe('segnali dei modelli', () => {
  const summary: BayesSummary = {
    generated: '2026-12-24T00:41:12Z',
    assets: [
      { asset: 'BTC', next_date: '2026-12-24', models: [{ model: 'HAR', var5: -9, status5: 'too_many_breaches' }, { model: 'BMA', var5: -3.02, status5: 'coverage_ok' }],
        decision: { week_from: '2026-12-28', p_high: 0.02, action_equal_losses: 'keep' } },
      { asset: 'SOL', next_date: '2026-12-24', models: [{ model: 'BMA', var5: -9.14, status5: 'inconclusive' }],
        decision: { week_from: '2026-12-28', p_high: 0.72, action_equal_losses: 'reduce' } },
      { asset: 'SPX', next_date: '2026-12-28', models: [{ model: 'BMA', var5: -1.5, status5: 'too_many_breaches' }],
        decision: { week_from: '2026-12-28', p_high: 0.31, action_equal_losses: 'keep' } },
      { asset: 'GOLD', next_date: '2026-12-28', models: [{ model: 'HAR', var5: -1, status5: 'coverage_ok' }], decision: null },
    ],
  };
  const s = signalsOf(summary);
  it('mette prima gli avvisi: ridurre e VaR violato troppo spesso', () => {
    expect(s.map((x) => [x.id, x.kind])).toEqual([
      ['pac-SOL', 'warn'], ['var-SPX', 'warn'], ['var-BTC', 'ok'], ['var-SOL', 'info'], ['pac-keep', 'info'],
    ]);
  });
  it('scrive i numeri del file, con la data e non "domani"', () => {
    expect(s[0].text).toBe('SOL: 72% di probabilità di una settimana ad alta volatilità dal 28/12, regola del PAC: ridurre');
    expect(s[2].text).toBe('BTC: VaR al 5% per il 24/12 \u22123,0%, copertura confermata');
    expect(s[1].text).toBe('SPX: VaR al 5% per il 28/12 \u22121,5%, troppe violazioni finora');
    expect(s[4].text).toBe('Regola del PAC: mantenere su 2 asset, probabilità di una settimana ad alta volatilità al più 31%');
    expect(s[0].tag).toBe('HAR');
    expect(s[2].tag).toBe('BMA');
    expect(s[2].href).toBe('#/esami/bayesian/asset/BTC');
  });
  it('usa il VaR della media dei modelli, non di un modello singolo', () => {
    // GOLD non ha la riga BMA: nessun segnale sul VaR, e nessuna decisione
    expect(s.find((x) => x.id.endsWith('GOLD'))).toBeUndefined();
  });
  it('senza riepilogo non c\'è nessun segnale', () => {
    expect(signalsOf(null)).toEqual([]);
    expect(signalsOf({ generated: null, assets: null })).toEqual([]);
  });
  it('un solo asset da mantenere viene chiamato per nome', () => {
    const one = signalsOf({ assets: [{ asset: 'ETH', decision: { week_from: '2026-12-28', p_high: 0.1, action_equal_losses: 'keep' } }] });
    expect(one[0].text).toBe('Regola del PAC: mantenere su ETH, probabilità di una settimana ad alta volatilità 10%');
  });
  it('risultati più vecchi di un giorno e mezzo sono segnalati', () => {
    expect(modelsStale(summary, NOW)).toBe(false);
    expect(modelsStale(summary, new Date('2026-12-26T00:00:00Z'))).toBe(true);
    expect(modelsStale(null, NOW)).toBe(false);
  });
});
