// Numeri, date e ore come si scrivono in italiano: 81.031,40 €, 62,4%, −0,41, 24/12/2026, 01:43.
// Ogni numero dell'interfaccia passa di qui, così punto delle migliaia, virgola dei decimali e
// segno meno sono gli stessi ovunque. Un valore che manca non diventa mai zero: diventa "n.d.".

const LOCALE = 'it-IT';
export const MINUS = '\u2212';
export const ND = 'n.d.';

type Options = Intl.NumberFormatOptions & { useGrouping?: boolean | 'always' };

const cache = new Map<string, Intl.NumberFormat>();
function formatter(options: Options): Intl.NumberFormat {
  const key = JSON.stringify(options);
  let f = cache.get(key);
  if (!f) {
    // 'always': in italiano il punto delle migliaia parte altrimenti solo da 10.000
    f = new Intl.NumberFormat(LOCALE, { useGrouping: 'always', ...options } as Intl.NumberFormatOptions);
    cache.set(key, f);
  }
  return f;
}

const ok = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const minus = (s: string) => s.replace(/^-/, MINUS);

/** Numero da un valore dell'API, che può arrivare come testo: null se non è un numero. */
export function toNumber(v: unknown): number | null {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (typeof v !== 'string' || v.trim() === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

/** 1.234,50 */
export function num(v: number | null | undefined, decimals = 2, maxDecimals = decimals): string {
  if (!ok(v)) return ND;
  const max = Math.min(Math.max(decimals, maxDecimals), 20);
  // L'arrotondamento è quello di toFixed, sul valore com'è in memoria: 1,005 scritto con due decimali è
  // 1,00 e non 1,01 (il numero in memoria sta appena sotto). Chi scrive il numero poi non arrotonda più,
  // e uno zero non porta il segno.
  const rounded = Number(v.toFixed(max));
  return minus(formatter({ minimumFractionDigits: decimals, maximumFractionDigits: max }).format(rounded === 0 ? 0 : rounded));
}

/** Numero intero: 2.682.988 */
export const int = (v: number | null | undefined): string => num(ok(v) ? Math.round(v) : v, 0);

/**
 * Un numero scritto a mano in un campo. Con la virgola i punti sono migliaia (1.234,5); senza virgola il punto è il
 * decimale (0.5), come lo scrive una tastiera inglese. Quello che non è un numero scritto per intero dà NaN.
 */
export function typedNumber(text: string): number {
  const t = text.replace(/\s/g, '');
  if (!/^[+-]?[\d.]*,?\d*$/.test(t) || !/\d/.test(t)) return NaN;
  const x = Number(t.includes(',') ? t.replace(/\./g, '').replace(',', '.') : t);
  return Number.isFinite(x) ? x : NaN;
}

/** Un numero come va riscritto nel campo per correggerlo: con la virgola, senza i punti delle migliaia. */
export const typed = (v: number | null | undefined): string =>
  (ok(v) ? v.toLocaleString('en-US', { useGrouping: false, maximumFractionDigits: 20 }).replace('.', ',') : '');

/** Numero grande in breve: 91,2 Mrd, 1,5 Mln, 12.400 */
export function compact(v: number | null | undefined): string {
  if (!ok(v)) return ND;
  const a = Math.abs(v);
  if (a >= 1e9) return `${num(v / 1e9, 1)} Mrd`;
  if (a >= 1e6) return `${num(v / 1e6, 1)} Mln`;
  return num(v, 0);
}

/** Con il segno sempre scritto: +0,74 e −0,41; lo zero resta 0,00 */
export function signed(v: number | null | undefined, decimals = 2): string {
  if (!ok(v)) return ND;
  const text = num(Math.abs(v), decimals);
  const zero = Number(Math.abs(v).toFixed(decimals)) === 0;
  if (zero) return text;
  return (v > 0 ? '+' : MINUS) + text;
}

const SYMBOLS: Record<string, string> = { EUR: '€', USD: '$', GBP: '£', CHF: 'CHF', JPY: '¥' };

/** Simbolo della valuta, o la sua sigla se non ha un simbolo d'uso comune. */
export const currencySymbol = (code: string | null | undefined): string => {
  const c = (code || 'EUR').toUpperCase();
  return SYMBOLS[c] ?? c;
};

/** 81.031,40 € (la valuta dopo il numero, come in italiano) */
const CURRENCY_NAMES: Record<string, string> = { EUR: 'euro', USD: 'dollari', GBP: 'sterline', CHF: 'franchi', JPY: 'yen' };

/** La valuta a parole, per le frasi: "in euro", "in dollari"; una sigla sconosciuta resta la sigla. */
export const currencyName = (code: string | null | undefined): string => CURRENCY_NAMES[String(code || '').toUpperCase()] ?? String(code || '').toUpperCase();

export function money(v: number | null | undefined, currency: string | null | undefined = 'EUR', decimals = 2): string {
  if (!ok(v)) return ND;
  return `${num(v, decimals)}\u00a0${currencySymbol(currency)}`;
}

export const eur = (v: number | null | undefined, decimals = 2): string => money(v, 'EUR', decimals);

/** +956 € e −120,50 € */
export function signedMoney(v: number | null | undefined, currency: string | null | undefined = 'EUR', decimals = 2): string {
  if (!ok(v)) return ND;
  return `${signed(v, decimals)}\u00a0${currencySymbol(currency)}`;
}

/** Da una frazione: 0,624 diventa 62,4% */
export function pct(fraction: number | null | undefined, decimals = 1): string {
  if (!ok(fraction)) return ND;
  return `${num(fraction * 100, decimals)}%`;
}

/** Da una frazione, con il segno: +1,19% */
export function signedPct(fraction: number | null | undefined, decimals = 2): string {
  if (!ok(fraction)) return ND;
  return `${signed(fraction * 100, decimals)}%`;
}

/** Prezzo: due decimali sopra 100, fino a quattro sotto, fino a sei sotto 1 */
export function price(v: number | null | undefined): string {
  if (!ok(v)) return ND;
  const a = Math.abs(v);
  if (a >= 100) return num(v, 2);
  if (a >= 1) return num(v, 2, 4);
  return num(v, 2, 6);
}

/** Quantità di un titolo o di una moneta: fino a otto decimali, senza zeri in coda */
export function quantity(v: number | null | undefined): string {
  if (!ok(v)) return ND;
  return num(v, 0, Math.abs(v) >= 1000 ? 2 : 8);
}

/** BTCEUR diventa { base: 'BTC', quote: 'EUR' }; una coppia che non si riconosce resta intera */
const QUOTES = ['USDT', 'USDC', 'FDUSD', 'EUR', 'USD', 'GBP', 'BTC', 'ETH'];
export function splitPair(symbol: string): { base: string; quote: string | null } {
  const s = symbol.toUpperCase();
  for (const q of QUOTES) {
    if (s.length > q.length && s.endsWith(q)) return { base: s.slice(0, -q.length), quote: q };
  }
  return { base: s, quote: null };
}

export function pairLabel(symbol: string): string {
  const { base, quote } = splitPair(symbol);
  return quote ? `${base}/${quote}` : base;
}

// ── date e ore, nell'ora del dispositivo ─────────────────────────────────────

type Dateish = string | number | Date | null | undefined;

export function toDate(v: Dateish): Date | null {
  if (v === null || v === undefined || v === '') return null;
  const d = v instanceof Date ? v : new Date(v);
  return Number.isNaN(d.getTime()) ? null : d;
}

const two = (n: number) => String(n).padStart(2, '0');

/** 01:43 */
export function hm(v: Dateish): string {
  const d = toDate(v);
  return d ? `${two(d.getHours())}:${two(d.getMinutes())}` : ND;
}

/** 01:43:05 */
export function hms(v: Dateish): string {
  const d = toDate(v);
  return d ? `${hm(d)}:${two(d.getSeconds())}` : ND;
}

/** 24/12 */
export function dm(v: Dateish): string {
  const d = toDate(v);
  return d ? `${two(d.getDate())}/${two(d.getMonth() + 1)}` : ND;
}

/** 24/12/2026 */
export function dmy(v: Dateish): string {
  const d = toDate(v);
  return d ? `${dm(d)}/${d.getFullYear()}` : ND;
}

/** 24/12/2026, 01:31 */
export function dmyHm(v: Dateish): string {
  const d = toDate(v);
  return d ? `${dmy(d)}, ${hm(d)}` : ND;
}

/** 24/12, 01:30 */
export function dmHm(v: Dateish): string {
  const d = toDate(v);
  return d ? `${dm(d)}, ${hm(d)}` : ND;
}

const sameDay = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** oggi, 01:31; ieri, 22:10; altrimenti 22/12/2026, 09:00 */
export function dayTime(v: Dateish, now: Date = new Date()): string {
  const d = toDate(v);
  if (!d) return ND;
  if (sameDay(d, now)) return `oggi, ${hm(d)}`;
  const y = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (sameDay(d, y)) return `ieri, ${hm(d)}`;
  return dmyHm(d);
}

/** Un giorno scritto come 2026-12-24 (senza ora, quindi senza fuso) diventa 24/12/2026 */
export function isoDay(day: string | null | undefined, withYear = true): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day || '');
  if (!m) return ND;
  return withYear ? `${m[3]}/${m[2]}/${m[1]}` : `${m[3]}/${m[2]}`;
}

/** Il giorno di oggi nell'ora del dispositivo, scritto come 2026-12-24 */
export function localIsoDay(now: Date = new Date()): string {
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}

/** Quanto tempo è passato, a parole: 40 secondi, 6 minuti, 2 ore, 3 giorni */
export function duration(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  if (s < 60) return s === 1 ? '1 secondo' : `${s} secondi`;
  const m = Math.floor(s / 60);
  if (m < 60) return m === 1 ? '1 minuto' : `${m} minuti`;
  const h = Math.floor(m / 60);
  if (h < 48) return h === 1 ? '1 ora' : `${h} ore`;
  const d = Math.floor(h / 24);
  return `${d} giorni`;
}

/** 1 piano, 2 piani */
export const count = (n: number, one: string, many: string): string => `${int(n)} ${n === 1 ? one : many}`;
