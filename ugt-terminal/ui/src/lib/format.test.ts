import { describe, expect, it } from 'vitest';
import {
  ND, compact, count, dayTime, dm, dmHm, dmy, dmyHm, duration, eur, hm, hms, int, isoDay, localIsoDay, money, num, pairLabel, pct,
  price, quantity, signed, signedMoney, signedPct, splitPair, toNumber, typed, typedNumber,
} from './format';

// lo spazio tra numero e valuta è uno spazio che non va a capo
const s = (text: string) => text.replace(/\u00a0/g, ' ');

describe('numeri', () => {
  it('punto delle migliaia (anche sotto 10.000) e virgola dei decimali', () => {
    expect(num(81031.4)).toBe('81.031,40');
    expect(num(1234.5)).toBe('1.234,50');
    expect(num(0.5)).toBe('0,50');
    expect(int(2682988)).toBe('2.682.988');
    expect(int(1100)).toBe('1.100');
  });
  it('il meno è il segno tipografico, non il trattino', () => {
    expect(num(-4)).toBe('\u22124,00');
    expect(signed(-0.41)).toBe('\u22120,41');
    expect(signed(0.74)).toBe('+0,74');
  });
  it('lo zero non prende segno, nemmeno quando è uno zero per arrotondamento', () => {
    expect(signed(0)).toBe('0,00');
    expect(signed(-0.001)).toBe('0,00');
    expect(signed(0.004)).toBe('0,00');
  });
  it("l'arrotondamento è quello del valore in memoria, lo stesso delle pagine di prima", () => {
    // 1,535 in memoria sta appena sotto: con due decimali è 1,53. Il formato del browser da solo scriverebbe 1,54.
    expect(num(1.535)).toBe('1,53');
    expect(num(1.005)).toBe('1,00');
    expect(num(2.15, 1)).toBe('2,1');
    expect(num(14.35, 1)).toBe('14,3');
    expect(num(0.125)).toBe('0,13');           // una metà esatta sale
    expect(num(2.5, 0)).toBe('3');
    expect(num(1234.5678, 2, 4)).toBe('1.234,5678');
    expect(num(1234.5, 2, 4)).toBe('1.234,50');
  });
  it('uno zero per arrotondamento non porta il meno', () => {
    expect(num(-0.001)).toBe('0,00');
    expect(num(-0.4, 0)).toBe('0');
    expect(num(-0.005, 2)).toBe('\u22120,01');
  });
  it('un numero scritto a mano si legge con la virgola o con il punto', () => {
    expect(typedNumber('1234,5')).toBe(1234.5);
    expect(typedNumber('1.234,5')).toBe(1234.5);           // con la virgola i punti sono migliaia
    expect(typedNumber('1.234.567,89')).toBe(1234567.89);
    expect(typedNumber(' 12 000,50 ')).toBe(12000.5);
    expect(typedNumber('0.5')).toBe(0.5);                  // senza virgola il punto è il decimale
    expect(typedNumber('0,5')).toBe(0.5);
    expect(typedNumber('500')).toBe(500);
    expect(typedNumber(',5')).toBe(0.5);
    for (const bad of ['', ' ', 'abc', '1,2,3', '1,234.5', '1.2.3', '1e3', '0x10', 'Infinity', '.', ',', '12 euro']) {
      expect(typedNumber(bad), bad).toBeNaN();
    }
  });
  it('un numero da correggere torna nel campo in una forma che si rilegge uguale', () => {
    expect(typed(1234.5)).toBe('1234,5');
    expect(typed(500)).toBe('500');
    expect(typed(0.0000001)).toBe('0,0000001');            // mai la forma con l'esponente
    expect(typed(undefined)).toBe('');
    for (const x of [0.5, 1234.5678, 68959, 0.00012345, 1e-7, 123456789.25]) expect(typedNumber(typed(x)), String(x)).toBe(x);
  });
  it('un valore che manca non diventa zero', () => {
    for (const v of [null, undefined, NaN, Infinity]) {
      expect(num(v as number)).toBe(ND);
      expect(eur(v as number)).toBe(ND);
      expect(pct(v as number)).toBe(ND);
      expect(signed(v as number)).toBe(ND);
      expect(price(v as number)).toBe(ND);
    }
  });
  it('legge i numeri che l\'API manda come testo', () => {
    expect(toNumber('175.000000')).toBe(175);
    expect(toNumber('')).toBeNull();
    expect(toNumber(null)).toBeNull();
    expect(toNumber('abc')).toBeNull();
    expect(toNumber(3)).toBe(3);
  });
});

describe('denaro e percentuali', () => {
  it('la valuta sta dopo il numero', () => {
    expect(s(eur(81031.4))).toBe('81.031,40 €');
    expect(s(money(1234.5, 'USD'))).toBe('1.234,50 $');
    expect(s(money(10, 'usdt'))).toBe('10,00 USDT');
    expect(s(money(72604, 'EUR', 0))).toBe('72.604 €');
    expect(s(signedMoney(956, 'EUR', 0))).toBe('+956 €');
    expect(s(signedMoney(-120.5))).toBe('\u2212120,50 €');
  });
  it('le percentuali partono da una frazione', () => {
    expect(pct(0.624)).toBe('62,4%');
    expect(pct(1)).toBe('100,0%');
    expect(signedPct(0.0119)).toBe('+1,19%');
    expect(signedPct(-0.04, 1)).toBe('\u22124,0%');
  });
  it('i prezzi piccoli tengono più decimali', () => {
    expect(price(81031.4)).toBe('81.031,40');
    expect(price(2.5)).toBe('2,50');
    expect(price(1.23456)).toBe('1,2346');
    expect(price(0.000123)).toBe('0,000123');
  });
  it('i numeri grandi in breve', () => {
    expect(compact(91_234_000_000)).toBe('91,2 Mrd');
    expect(compact(1_500_000)).toBe('1,5 Mln');
    expect(compact(12_400)).toBe('12.400');
    expect(compact(null)).toBe(ND);
  });
  it('le quantità non hanno zeri in coda', () => {
    expect(quantity(0.4285)).toBe('0,4285');
    expect(quantity(25)).toBe('25');
    expect(quantity(0.00000001)).toBe('0,00000001');
    expect(quantity(12500.5)).toBe('12.500,5');
  });
});

describe('coppie', () => {
  it('separa la valuta di quotazione', () => {
    expect(splitPair('BTCEUR')).toEqual({ base: 'BTC', quote: 'EUR' });
    expect(splitPair('ethusdt')).toEqual({ base: 'ETH', quote: 'USDT' });
    expect(splitPair('EUR')).toEqual({ base: 'EUR', quote: null });
    expect(pairLabel('SOLEUR')).toBe('SOL/EUR');
    expect(pairLabel('XYZ')).toBe('XYZ');
  });
});

describe('date e ore', () => {
  const d = new Date(2026, 11, 24, 1, 43, 5);
  it('scrive ore e date all\'italiana', () => {
    expect(hm(d)).toBe('01:43');
    expect(hms(d)).toBe('01:43:05');
    expect(dm(d)).toBe('24/12');
    expect(dmy(d)).toBe('24/12/2026');
    expect(dmyHm(d)).toBe('24/12/2026, 01:43');
    expect(dmHm(d)).toBe('24/12, 01:43');
  });
  it('oggi e ieri a parole', () => {
    const now = new Date(2026, 11, 24, 9, 0, 0);
    expect(dayTime(d, now)).toBe('oggi, 01:43');
    expect(dayTime(new Date(2026, 11, 23, 22, 10), now)).toBe('ieri, 22:10');
    expect(dayTime(new Date(2026, 11, 20, 9, 0), now)).toBe('20/12/2026, 09:00');
    // il primo del mese: ieri è l'ultimo del mese prima
    expect(dayTime(new Date(2026, 10, 30, 8, 0), new Date(2026, 11, 1, 8, 0))).toBe('ieri, 08:00');
  });
  it('una data che non si legge non diventa una data inventata', () => {
    for (const v of [null, undefined, '', 'boh']) {
      expect(hm(v)).toBe(ND);
      expect(dmy(v)).toBe(ND);
    }
  });
  it('un giorno senza ora non cambia con il fuso', () => {
    expect(isoDay('2026-12-24')).toBe('24/12/2026');
    expect(isoDay('2026-12-24', false)).toBe('24/12');
    expect(isoDay('2026-01-05T00:00:00.000Z')).toBe('05/01/2026');
    expect(isoDay(null)).toBe(ND);
    expect(localIsoDay(new Date(2026, 0, 5, 23, 59))).toBe('2026-01-05');
  });
  it('la durata a parole', () => {
    expect(duration(1000)).toBe('1 secondo');
    expect(duration(40_000)).toBe('40 secondi');
    expect(duration(60_000)).toBe('1 minuto');
    expect(duration(6 * 60_000 + 30_000)).toBe('6 minuti');
    expect(duration(2 * 3600_000)).toBe('2 ore');
    expect(duration(3 * 86400_000)).toBe('3 giorni');
    expect(duration(-5)).toBe('0 secondi');
  });
  it('singolare e plurale', () => {
    expect(count(1, 'piano', 'piani')).toBe('1 piano');
    expect(count(2, 'piano', 'piani')).toBe('2 piani');
    expect(count(0, 'piano', 'piani')).toBe('0 piani');
  });
});
