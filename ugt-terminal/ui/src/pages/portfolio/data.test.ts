import { describe, expect, it } from 'vitest';
import { groupsOf, lastUpdate, toPosition, withoutCost, type ApiHolding } from './data';

const h = (symbol: string, q: number, avg: number | null, currency = 'EUR', over: Partial<ApiHolding> = {}): ApiHolding => ({
  symbol, total_quantity: String(q), avg_cost: avg === null ? null : String(avg), cost_value: avg === null ? null : String(q * avg),
  quantity_without_cost: avg === null ? String(q) : '0', currency, asset_class: 'crypto', last_update_at: '2026-01-05T10:00:00.000Z', ...over,
});

describe('posizioni', () => {
  it('legge i numeri che arrivano come testo e usa il costo noto dato dall\'API', () => {
    // 3 azioni, di cui 2 con costo 150: il costo di carico è 300, non 3 x 150
    const p = toPosition({ symbol: 'aapl', total_quantity: '3.000', avg_cost: '150.0', cost_value: '300.0', quantity_without_cost: '1.0', currency: 'usd', asset_class: 'equity' });
    expect(p).toMatchObject({ symbol: 'AAPL', currency: 'USD', quantity: 3, avgCost: 150, cost: 300, uncosted: 1 });
  });
  it('con un\'API che non dà il costo noto, ripiega su quantità per costo medio', () => {
    expect(toPosition({ symbol: 'BTC', total_quantity: '2', avg_cost: '100', currency: 'EUR', asset_class: null }).cost).toBe(200);
    expect(toPosition({ symbol: 'XRP', total_quantity: '7', avg_cost: null, currency: 'EUR', asset_class: null }).cost).toBeNull();
  });
});

describe('gruppi per valuta', () => {
  const rows = [h('BTC', 1, 700), h('ETH', 2, 100), h('AAPL', 2, 150, 'USD'), h('VWCE', 10, 90), h('XRP', 7, null), h('NVDA', 1, 50, 'USD')];
  const groups = groupsOf(rows);
  it('non somma valute diverse, e mette prima l\'euro', () => {
    expect(groups.map((g) => g.currency)).toEqual(['EUR', 'USD']);
    expect(groups[0].total).toBe(700 + 200 + 900);
    expect(groups[1].total).toBe(350);
  });
  it('ordina per costo e calcola le quote sul totale della valuta', () => {
    expect(groups[0].positions.map((p) => p.symbol)).toEqual(['VWCE', 'BTC', 'ETH']);
    expect(groups[0].positions.map((p) => p.share)).toEqual([0.5, 700 / 1800, 200 / 1800]);
    expect(groups[0].slices.reduce((s, x) => s + x.share, 0)).toBeCloseTo(1, 12);
  });
  it('una posizione senza costo resta fuori dal totale e viene contata a parte', () => {
    expect(groups[0].uncosted.map((p) => p.symbol)).toEqual(['XRP']);
    expect(withoutCost(groups[0])).toBe(1);
    expect(withoutCost(groups[1])).toBe(0);
  });
  it('oltre cinque posizioni le ultime diventano una fetta sola', () => {
    const many = groupsOf([h('A', 1, 60), h('B', 1, 50), h('C', 1, 40), h('D', 1, 30), h('E', 1, 15), h('F', 1, 5)])[0];
    expect(many.slices.map((s) => s.name)).toEqual(['A', 'B', 'C', 'D', 'Altri 2']);
    expect(many.slices[4].value).toBe(20);
    expect(many.slices[4].share).toBeCloseTo(0.1, 12);
    const five = groupsOf([h('A', 1, 60), h('B', 1, 50), h('C', 1, 40), h('D', 1, 30), h('E', 1, 15)])[0];
    expect(five.slices.map((s) => s.name)).toEqual(['A', 'B', 'C', 'D', 'E']);
  });
  it('senza posizioni non c\'è niente', () => {
    expect(groupsOf([])).toEqual([]);
    expect(lastUpdate([])).toBeNull();
  });
  it('la data è quella dell\'aggiornamento più recente', () => {
    expect(lastUpdate([h('A', 1, 1), h('B', 1, 1, 'EUR', { last_update_at: '2026-02-01T00:00:00.000Z' }), h('C', 1, 1, 'EUR', { last_update_at: null })])).toBe('2026-02-01T00:00:00.000Z');
  });
});
