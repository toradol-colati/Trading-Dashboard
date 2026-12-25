import { describe, expect, it } from 'vitest';
import { BASE_ROWS, COLS, DEFAULT_LAYOUTS, WIDGETS, parseLayouts, sameLayouts, type Item } from './layout';

const covers = (list: Item[], cols: number) => {
  const cells = new Set<string>();
  for (const it of list) {
    expect(it.x + it.w).toBeLessThanOrEqual(cols);
    for (let x = it.x; x < it.x + it.w; x++) for (let y = it.y; y < it.y + it.h; y++) {
      expect(cells.has(`${x},${y}`)).toBe(false); // nessuna scheda sopra un'altra
      cells.add(`${x},${y}`);
    }
  }
  return cells.size;
};

describe('disposizione di partenza', () => {
  it('ha tutte le schede, senza sovrapposizioni e senza buchi', () => {
    expect(DEFAULT_LAYOUTS.lg.map((i) => i.i).sort()).toEqual([...WIDGETS].sort());
    expect(covers(DEFAULT_LAYOUTS.lg, COLS.lg)).toBe(COLS.lg * BASE_ROWS);
    const rowsSm = Math.max(...DEFAULT_LAYOUTS.sm.map((i) => i.y + i.h));
    expect(covers(DEFAULT_LAYOUTS.sm, COLS.sm)).toBe(COLS.sm * rowsSm);
  });
});

describe('disposizione salvata', () => {
  it('viene riletta se è completa', () => {
    const moved = { ...DEFAULT_LAYOUTS, lg: DEFAULT_LAYOUTS.lg.map((i) => (i.i === 'pac' ? { ...i, h: 9 } : i)) };
    const back = parseLayouts(JSON.stringify(moved));
    expect(back.lg.find((i) => i.i === 'pac')?.h).toBe(9);
    expect(sameLayouts(back, DEFAULT_LAYOUTS)).toBe(false);
    expect(sameLayouts(parseLayouts(JSON.stringify(DEFAULT_LAYOUTS)), DEFAULT_LAYOUTS)).toBe(true);
  });
  it('vale quella di partenza se manca una scheda, se esce dalla griglia o se non si legge', () => {
    const missing = { lg: DEFAULT_LAYOUTS.lg.slice(1), sm: DEFAULT_LAYOUTS.sm };
    expect(parseLayouts(JSON.stringify(missing)).lg).toEqual(DEFAULT_LAYOUTS.lg);
    const outside = { ...DEFAULT_LAYOUTS, lg: DEFAULT_LAYOUTS.lg.map((i) => (i.i === 'news' ? { ...i, x: 9 } : i)) };
    expect(parseLayouts(JSON.stringify(outside)).lg).toEqual(DEFAULT_LAYOUTS.lg);
    const tiny = { ...DEFAULT_LAYOUTS, sm: DEFAULT_LAYOUTS.sm.map((i) => (i.i === 'prices' ? { ...i, h: 1 } : i)) };
    expect(parseLayouts(JSON.stringify(tiny)).sm).toEqual(DEFAULT_LAYOUTS.sm);
    for (const bad of [null, '', '{', '[]', '{"lg":"x"}', '{"lg":[{"i":"news","x":"0"}]}']) expect(parseLayouts(bad)).toEqual(DEFAULT_LAYOUTS);
  });
  it('una metà rovinata non butta via l\'altra', () => {
    const moved = DEFAULT_LAYOUTS.sm.map((i) => (i.i === 'pac' ? { ...i, h: 8 } : i));
    const back = parseLayouts(JSON.stringify({ lg: 'rotto', sm: moved }));
    expect(back.lg).toEqual(DEFAULT_LAYOUTS.lg);
    expect(back.sm.find((i) => i.i === 'pac')?.h).toBe(8);
  });
});
