import { useSyncExternalStore } from 'react';

// Disposizione delle schede della dashboard. Quella di partenza riprende il disegno approvato:
// Notizie a sinistra con Portafoglio e PAC sotto, Prezzo e Decisione a destra. Chi sposta o
// ridimensiona una scheda la ritrova così: la disposizione resta nel browser (localStorage), e si
// riporta a quella di partenza da "Stato del sistema".

export type Item = { i: string; x: number; y: number; w: number; h: number; minW?: number; minH?: number };
export type Layouts = { lg: Item[]; sm: Item[] };

export const WIDGETS = ['news', 'prices', 'decision', 'portfolio', 'pac'] as const;
export type WidgetId = (typeof WIDGETS)[number];

/** righe che la disposizione di partenza occupa: la dashboard le fa stare nell'altezza della finestra */
export const BASE_ROWS = 20;
export const COLS = { lg: 12, sm: 6 } as const;

const MIN: Record<WidgetId, { minW: number; minH: number }> = {
  news: { minW: 3, minH: 6 },
  prices: { minW: 3, minH: 6 },
  decision: { minW: 3, minH: 6 },
  portfolio: { minW: 2, minH: 5 },
  pac: { minW: 2, minH: 5 },
};

const item = (i: WidgetId, x: number, y: number, w: number, h: number): Item => ({ i, x, y, w, h, ...MIN[i] });

export const DEFAULT_LAYOUTS: Layouts = {
  lg: [item('news', 0, 0, 6, 13), item('portfolio', 0, 13, 4, 7), item('pac', 4, 13, 2, 7), item('prices', 6, 0, 6, 9), item('decision', 6, 9, 6, 11)],
  sm: [item('prices', 0, 0, 6, 9), item('news', 0, 9, 6, 13), item('decision', 0, 22, 6, 11), item('portfolio', 0, 33, 3, 7), item('pac', 3, 33, 3, 7)],
};

// la chiave porta la versione: una disposizione salvata con un'altra griglia non viene riletta
export const STORAGE_KEY = 'ugt.dashboard.layout.v1';

const whole = (n: unknown): n is number => typeof n === 'number' && Number.isInteger(n) && n >= 0;

function cleanList(list: unknown, cols: number): Item[] | null {
  if (!Array.isArray(list) || list.length !== WIDGETS.length) return null;
  const out: Item[] = [];
  for (const id of WIDGETS) {
    const it = list.find((x) => x && (x as Item).i === id) as Item | undefined;
    if (!it || !whole(it.x) || !whole(it.y) || !whole(it.w) || !whole(it.h)) return null;
    const { minW, minH } = MIN[id];
    if (it.w < minW || it.h < minH || it.x + it.w > cols || it.h > 60) return null;
    out.push({ i: id, x: it.x, y: it.y, w: it.w, h: it.h, minW, minH });
  }
  return out;
}

/** Rilegge una disposizione salvata: se non è completa e sensata vale quella di partenza. */
export function parseLayouts(text: string | null): Layouts {
  if (!text) return DEFAULT_LAYOUTS;
  try {
    const raw = JSON.parse(text) as Partial<Layouts>;
    const lg = cleanList(raw?.lg, COLS.lg);
    const sm = cleanList(raw?.sm, COLS.sm);
    return { lg: lg ?? DEFAULT_LAYOUTS.lg, sm: sm ?? DEFAULT_LAYOUTS.sm };
  } catch {
    return DEFAULT_LAYOUTS;
  }
}

export const sameLayouts = (a: Layouts, b: Layouts): boolean => {
  const key = (l: Item[]) => [...l].sort((p, q) => p.i.localeCompare(q.i)).map((it) => `${it.i}:${it.x},${it.y},${it.w},${it.h}`).join('|');
  return key(a.lg) === key(b.lg) && key(a.sm) === key(b.sm);
};

// ── memoria nel browser ──────────────────────────────────────────────────────

let current: Layouts | null = null;
const listeners = new Set<() => void>();

function read(): Layouts {
  if (current) return current;
  let text: string | null = null;
  try {
    text = window.localStorage.getItem(STORAGE_KEY);
  } catch {
    /* navigazione privata o memoria negata: si parte dalla disposizione di base */
  }
  current = parseLayouts(text);
  return current;
}

function write(next: Layouts): void {
  current = next;
  try {
    if (sameLayouts(next, DEFAULT_LAYOUTS)) window.localStorage.removeItem(STORAGE_KEY);
    else window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    /* la disposizione vale comunque fino alla chiusura della pagina */
  }
  for (const fn of [...listeners]) fn();
}

export function saveLayouts(next: Partial<Layouts>): void {
  const now = read();
  const merged: Layouts = {
    lg: cleanList(next.lg, COLS.lg) ?? now.lg,
    sm: cleanList(next.sm, COLS.sm) ?? now.sm,
  };
  if (!sameLayouts(merged, now)) write(merged);
}

export const resetLayouts = (): void => write(DEFAULT_LAYOUTS);

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => listeners.delete(fn);
};

export function useLayouts(): { layouts: Layouts; changed: boolean } {
  const layouts = useSyncExternalStore(subscribe, read, () => DEFAULT_LAYOUTS);
  return { layouts, changed: !sameLayouts(layouts, DEFAULT_LAYOUTS) };
}
