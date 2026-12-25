import { describe, expect, it } from 'vitest';
import { dayOf, daysBetween, dueIn, dueWords, nextPlan, nextSevenDays, overdue, plansOf, targetsOf, toPlan, type ApiPlan } from './data';

const plan = (over: Partial<ApiPlan>): ApiPlan => ({
  id: 'a', label: 'Piano', target_allocation_json: { BTC: 0.6, ETH: 0.4 }, contribution_amount: '500.00', contribution_currency: 'EUR',
  frequency: 'weekly', next_execution_date: '2026-12-27T00:00:00.000Z', active: true, ...over,
});

describe('date', () => {
  it('il giorno del database resta quello, qualunque sia il fuso di chi guarda', () => {
    expect(dayOf('2026-12-27T00:00:00.000Z')).toBe('2026-12-27');
    expect(dayOf('2026-12-27')).toBe('2026-12-27');
    expect(dayOf(null)).toBeNull();
    expect(dayOf('non una data')).toBeNull();
  });
  it('conta i giorni di calendario, anche a cavallo dell\'anno e del cambio dell\'ora', () => {
    expect(daysBetween('2026-12-24', '2026-12-27')).toBe(3);
    expect(daysBetween('2026-12-24', '2027-01-05')).toBe(12);
    expect(daysBetween('2026-12-24', '2026-12-20')).toBe(-4);
    expect(daysBetween('2026-03-28', '2026-03-30')).toBe(2);
  });
  it('dice la scadenza in parole', () => {
    expect([0, 1, 5, -1, -3].map(dueWords)).toEqual(['oggi', 'domani', 'tra 5 giorni', 'da ieri', 'da 3 giorni']);
  });
});

describe('ripartizione', () => {
  it('legge quote da 0 a 1', () => {
    expect(targetsOf({ ETH: 0.4, BTC: 0.6 })).toEqual({ targets: [{ symbol: 'BTC', share: 0.6 }, { symbol: 'ETH', share: 0.4 }], sum: 1 });
  });
  it('legge percentuali da 0 a 100 e testo JSON', () => {
    const t = targetsOf('{"btc": 60, "eth": 30, "sol": 10}');
    expect(t.targets.map((x) => [x.symbol, x.share])).toEqual([['BTC', 0.6], ['ETH', 0.3], ['SOL', 0.1]]);
    expect(t.sum).toBeCloseTo(1, 12);
  });
  it('una ripartizione che non arriva al 100% resta com\'è, e la somma lo dice', () => {
    expect(targetsOf({ BTC: 0.5, ETH: 0.4 }).sum).toBeCloseTo(0.9, 12);
  });
  it('senza ripartizione leggibile non inventa niente', () => {
    expect(targetsOf(null)).toEqual({ targets: [], sum: 0 });
    expect(targetsOf('{rotto')).toEqual({ targets: [], sum: 0 });
    expect(targetsOf({ BTC: 'x', ETH: -1 }).targets).toEqual([]);
  });
});

describe('piani', () => {
  const today = '2026-12-24';
  const rows = [
    plan({ id: 'm', label: 'Mensile', frequency: 'monthly', contribution_amount: '2000', next_execution_date: '2027-01-05T00:00:00.000Z' }),
    plan({ id: 'w', label: 'Settimanale' }),
    plan({ id: 'u', label: 'In dollari', contribution_currency: 'usd', contribution_amount: 100, next_execution_date: '2026-12-30T00:00:00.000Z' }),
    plan({ id: 'o', label: 'Passato', next_execution_date: '2026-12-20T00:00:00.000Z', contribution_amount: '50' }),
    plan({ id: 's', label: 'Sospeso', active: false, next_execution_date: '2026-12-25T00:00:00.000Z' }),
    plan({ id: 'e', label: 'Al limite', contribution_amount: '10', next_execution_date: '2026-12-31T00:00:00.000Z' }),
  ];
  const plans = plansOf(rows);
  it('legge importo, valuta e cadenza', () => {
    expect(toPlan(rows[1])).toMatchObject({ amount: 500, currency: 'EUR', every: 'ogni settimana', day: '2026-12-27', active: true });
    expect(toPlan(rows[0]).every).toBe('ogni mese');
    expect(toPlan(plan({ frequency: 'biweekly' })).every).toBe('ogni due settimane');
  });
  it('ordina gli attivi per data e mette in fondo i sospesi', () => {
    expect(plans.map((p) => p.id)).toEqual(['o', 'w', 'u', 'e', 'm', 's']);
  });
  it('nei prossimi sette giorni conta solo i piani attivi con la data tra oggi e fra sei giorni, per valuta', () => {
    // dentro: settimanale (27/12, 500 €) e in dollari (30/12, 100 $); fuori: passato, sospeso, 31/12 (settimo giorno), gennaio
    expect(nextSevenDays(plans, today)).toEqual([{ currency: 'EUR', total: 500, plans: 1 }, { currency: 'USD', total: 100, plans: 1 }]);
    expect(nextSevenDays(plans, '2026-12-25')).toEqual([{ currency: 'EUR', total: 510, plans: 2 }, { currency: 'USD', total: 100, plans: 1 }]);
    expect(nextSevenDays([], today)).toEqual([]);
  });
  it('trova i piani con la data passata e il prossimo versamento', () => {
    expect(overdue(plans, today).map((p) => p.id)).toEqual(['o']);
    expect(nextPlan(plans, today)?.id).toBe('w');
    expect(dueIn(plans[0], today)).toBe(-4);
    expect(nextPlan(plansOf([rows[3], rows[4]]), today)).toBeNull();
  });
});
