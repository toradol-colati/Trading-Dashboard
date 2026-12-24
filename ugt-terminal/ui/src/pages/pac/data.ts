import { toNumber } from '../../lib/format';

// PAC, piani di accumulo. UGT conserva i piani (importo, cadenza, prossima data, ripartizione) ma
// non invia ordini: sono un promemoria. Qui si legge quello che l'API dà e si calcola solo ciò che
// segue dalle date: tra quanti giorni cade il prossimo versamento, quanto esce nei prossimi sette
// giorni, quali piani hanno la data già passata.

export type ApiPlan = {
  id: string | number;
  label: string;
  target_allocation_json: Record<string, unknown> | string | null;
  contribution_amount: string | number | null;
  contribution_currency: string | null;
  frequency: string;
  next_execution_date: string | null;
  active?: boolean | null;
};

export type Target = { symbol: string; share: number };

export type Plan = {
  id: string;
  label: string;
  amount: number | null;
  currency: string;
  /** cadenza in parole: "ogni settimana" */
  every: string;
  /** giorno del prossimo versamento, AAAA-MM-GG, o null se la data non si legge */
  day: string | null;
  active: boolean;
  targets: Target[];
  /** somma delle quote: 1 se la ripartizione è completa */
  targetsSum: number;
};

const EVERY: Record<string, string> = { weekly: 'ogni settimana', biweekly: 'ogni due settimane', monthly: 'ogni mese' };

const pad = (n: number): string => String(n).padStart(2, '0');

/**
 * Il giorno di calendario di una data dell'API. Il database dà un giorno senza ora; l'API lo scrive
 * come mezzanotte del proprio fuso (UTC nel contenitore). Mezzanotte UTC esatta è quindi quel
 * giorno; ogni altro istante viene letto nel fuso di chi guarda.
 */
export function dayOf(value: string | null | undefined): string | null {
  if (!value) return null;
  const s = String(value);
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  if (/^\d{4}-\d{2}-\d{2}T00:00:00(\.0+)?(Z|\+00:00)$/.test(s)) return s.slice(0, 10);
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return null;
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Giorni di calendario da `from` a `to` (AAAA-MM-GG): 0 è lo stesso giorno, negativo se `to` è passato. */
export function daysBetween(from: string, to: string): number {
  const utc = (s: string) => Date.UTC(Number(s.slice(0, 4)), Number(s.slice(5, 7)) - 1, Number(s.slice(8, 10)));
  return Math.round((utc(to) - utc(from)) / 86_400_000);
}

/** La ripartizione scritta nel piano: quote da 0 a 1, oppure percentuali da 0 a 100. */
export function targetsOf(raw: ApiPlan['target_allocation_json']): { targets: Target[]; sum: number } {
  let obj: unknown = raw;
  if (typeof raw === 'string') {
    try {
      obj = JSON.parse(raw);
    } catch {
      obj = null;
    }
  }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return { targets: [], sum: 0 };
  const pairs: Target[] = [];
  for (const [symbol, v] of Object.entries(obj as Record<string, unknown>)) {
    const n = toNumber(v);
    if (n !== null && n > 0) pairs.push({ symbol: symbol.toUpperCase(), share: n });
  }
  const total = pairs.reduce((s, t) => s + t.share, 0);
  const scale = total > 1.5 ? 100 : 1;
  const targets = pairs.map((t) => ({ symbol: t.symbol, share: t.share / scale })).sort((a, b) => b.share - a.share);
  return { targets, sum: total / scale };
}

export function toPlan(p: ApiPlan): Plan {
  const { targets, sum } = targetsOf(p.target_allocation_json);
  return {
    id: String(p.id),
    label: String(p.label || 'Piano senza nome'),
    amount: toNumber(p.contribution_amount),
    currency: String(p.contribution_currency || 'EUR').toUpperCase(),
    every: EVERY[p.frequency] ?? p.frequency,
    day: dayOf(p.next_execution_date),
    active: p.active !== false,
    targets,
    targetsSum: sum,
  };
}

/** I piani in ordine: prima gli attivi per data, poi i sospesi. */
export function plansOf(rows: ApiPlan[]): Plan[] {
  return rows.map(toPlan).sort((a, b) => {
    if (a.active !== b.active) return a.active ? -1 : 1;
    return (a.day ?? '9999').localeCompare(b.day ?? '9999') || a.label.localeCompare(b.label);
  });
}

/** Tra quanti giorni cade il versamento: negativo se la data è passata, null se non si conosce. */
export const dueIn = (plan: Plan, today: string): number | null => (plan.day ? daysBetween(today, plan.day) : null);

/** Piani attivi con la data già passata: UGT non li esegue, quindi la data resta ferma. */
export const overdue = (plans: Plan[], today: string): Plan[] => plans.filter((p) => p.active && (dueIn(p, today) ?? 0) < 0);

export type Outflow = { currency: string; total: number; plans: number };

/** Quanto esce nei prossimi sette giorni (da oggi a fra sei giorni), per valuta. Solo piani attivi. */
export function nextSevenDays(plans: Plan[], today: string): Outflow[] {
  const by = new Map<string, Outflow>();
  for (const p of plans) {
    const d = dueIn(p, today);
    if (!p.active || d === null || d < 0 || d > 6 || p.amount === null) continue;
    const o = by.get(p.currency) ?? { currency: p.currency, total: 0, plans: 0 };
    by.set(p.currency, { currency: p.currency, total: o.total + p.amount, plans: o.plans + 1 });
  }
  return [...by.values()].sort((a, b) => (a.currency === 'EUR' ? -1 : b.currency === 'EUR' ? 1 : a.currency.localeCompare(b.currency)));
}

/** Il prossimo versamento tra i piani attivi con la data non passata. */
export function nextPlan(plans: Plan[], today: string): Plan | null {
  return plans.find((p) => p.active && (dueIn(p, today) ?? -1) >= 0) ?? null;
}

/** "oggi", "domani", "tra 5 giorni", "da 3 giorni" */
export function dueWords(days: number): string {
  if (days === 0) return 'oggi';
  if (days === 1) return 'domani';
  if (days > 1) return `tra ${days} giorni`;
  return days === -1 ? 'da ieri' : `da ${-days} giorni`;
}
