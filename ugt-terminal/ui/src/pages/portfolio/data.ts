import { toNumber } from '../../lib/format';

// Portafoglio: le posizioni come le dà /api/portfolio/aggregated, raggruppate per valuta.
// Il numero mostrato è il costo di carico (quanto è stato pagato), non il valore di oggi: i prezzi
// di mercato non sono collegati al portafoglio. Importi in valute diverse non vengono mai sommati,
// e una posizione di cui non si conosce il costo resta fuori dal totale e viene detta.

export type ApiHolding = {
  symbol: string;
  total_quantity: string | number | null;
  avg_cost: string | number | null;
  cost_value?: string | number | null;
  quantity_without_cost?: string | number | null;
  currency: string | null;
  asset_class: string | null;
  last_update_at?: string | null;
};

export type Position = {
  symbol: string;
  currency: string;
  assetClass: string | null;
  quantity: number | null;
  avgCost: number | null;
  /** costo di carico noto; null se nessun conto ha dato il costo */
  cost: number | null;
  /** parte della quantità di cui non si conosce il costo */
  uncosted: number;
  updatedAt: string | null;
};

export type Slice = { name: string; value: number; share: number; color: string };

export type Group = {
  currency: string;
  total: number;
  /** posizioni con un costo, dalla più grande */
  positions: (Position & { share: number })[];
  /** posizioni senza alcun costo noto */
  uncosted: Position[];
  slices: Slice[];
};

const COLORS = ['var(--alloc-1)', 'var(--alloc-2)', 'var(--alloc-3)', 'var(--alloc-4)', 'var(--alloc-5)'];
const OTHER = 'var(--alloc-other)';

export function toPosition(h: ApiHolding): Position {
  const quantity = toNumber(h.total_quantity);
  const avgCost = toNumber(h.avg_cost);
  // un'API non ancora aggiornata non dà cost_value: allora il costo è quantità per costo medio
  const given = toNumber(h.cost_value);
  const cost = given !== null ? given : quantity !== null && avgCost !== null ? quantity * avgCost : null;
  return {
    symbol: String(h.symbol || '').toUpperCase(),
    currency: String(h.currency || 'EUR').toUpperCase(),
    assetClass: h.asset_class || null,
    quantity,
    avgCost,
    cost,
    uncosted: toNumber(h.quantity_without_cost) ?? 0,
    updatedAt: h.last_update_at ?? null,
  };
}

/** Le fette della ripartizione: le quattro posizioni più grandi e, se ce ne sono altre, la loro somma. */
function slicesOf(positions: (Position & { share: number })[]): Slice[] {
  const head = positions.length > COLORS.length ? positions.slice(0, COLORS.length - 1) : positions;
  const slices: Slice[] = head.map((p, i) => ({ name: p.symbol, value: p.cost as number, share: p.share, color: COLORS[i] }));
  const rest = positions.slice(head.length);
  if (rest.length) {
    slices.push({
      name: `Altri ${rest.length}`,
      value: rest.reduce((s, p) => s + (p.cost as number), 0),
      share: rest.reduce((s, p) => s + p.share, 0),
      color: OTHER,
    });
  }
  return slices;
}

/** Le posizioni raggruppate per valuta: prima l'euro, poi le altre per sigla. */
export function groupsOf(rows: ApiHolding[]): Group[] {
  const by = new Map<string, Position[]>();
  for (const row of rows) {
    const p = toPosition(row);
    if (!p.symbol) continue;
    by.set(p.currency, [...(by.get(p.currency) ?? []), p]);
  }
  const groups: Group[] = [];
  for (const [currency, list] of by) {
    const costed = list.filter((p) => p.cost !== null && p.cost > 0).sort((a, b) => (b.cost as number) - (a.cost as number));
    const total = costed.reduce((s, p) => s + (p.cost as number), 0);
    const positions = costed.map((p) => ({ ...p, share: total > 0 ? (p.cost as number) / total : 0 }));
    groups.push({ currency, total, positions, uncosted: list.filter((p) => p.cost === null || p.cost <= 0), slices: slicesOf(positions) });
  }
  return groups.sort((a, b) => (a.currency === 'EUR' ? -1 : b.currency === 'EUR' ? 1 : a.currency.localeCompare(b.currency)));
}

/** La data dell'ultimo aggiornamento tra tutte le posizioni. */
export function lastUpdate(rows: ApiHolding[]): string | null {
  let best: string | null = null;
  for (const r of rows) {
    if (r.last_update_at && (!best || Date.parse(r.last_update_at) > Date.parse(best))) best = r.last_update_at;
  }
  return best;
}

/** Quante posizioni hanno una parte, o tutto, senza costo noto. */
export const withoutCost = (group: Group): number => group.uncosted.length + group.positions.filter((p) => p.uncosted > 0).length;
