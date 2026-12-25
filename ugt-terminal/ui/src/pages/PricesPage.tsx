import { useEffect, useRef, useState } from 'react';
import { Area, AreaChart, CartesianGrid, ReferenceDot, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowDown, ArrowUp, ChevronDown, CircleAlert, Clock, CloudOff, LineChart, Maximize2, RefreshCw } from 'lucide-react';
import { Button, Card, CardBar, Choices, Dot, Empty, IconLink, Loading, PageBar, cx, useSize } from '../components/ui';
import { currencySymbol, duration, hm, hms, num, pairLabel, price, quantity, signedMoney, signedPct, splitPair } from '../lib/format';
import { spread, usePrice, type Book, type MinutePoint, type PriceStatus, type PriceView, type Tick } from '../lib/prices';

// Prezzo. Il numero in grande è l'ultimo scambio arrivato dal flusso; lo stato dice quanto è
// fresco: in diretta, in ritardo (resta l'ultimo dato vero, in grigio, con da quanto), non
// raggiungibile (nessun numero). Libro degli ordini e ultimi scambi sono quelli del flusso, della
// coppia scelta. Niente è scritto a mano.

const MINUTE = 60_000;
const STORAGE_KEY = 'ugt.price.symbol';

function rememberedSymbol(): string | null {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY);
    return v && /^[A-Z0-9]{2,20}$/.test(v) ? v : null;
  } catch {
    return null;
  }
}

function remember(symbol: string): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, symbol);
  } catch {
    /* senza memoria la scelta vale fino alla chiusura della pagina */
  }
}

// ── stato ────────────────────────────────────────────────────────────────────

export function StatusLine({ status }: { status: PriceStatus }) {
  if (status.kind === 'live') {
    return (
      <span className="inline-flex items-center gap-1.5 text-t2">
        <Dot />
        In diretta <span className="num text-t3">{hms(status.at)}</span>
      </span>
    );
  }
  if (status.kind === 'late') {
    return (
      <span className="inline-flex items-center gap-1.5 text-warn" title={status.reason ?? `Ultimo dato alle ${hms(status.at)}`}>
        <Clock size={14} aria-hidden />
        In ritardo di {duration(status.lateMs)}
      </span>
    );
  }
  if (status.kind === 'unreachable') {
    return (
      <span className="inline-flex items-center gap-1.5 text-loss">
        <CircleAlert size={14} aria-hidden />
        Non raggiungibile
      </span>
    );
  }
  if (status.kind === 'empty') return <span>Nessun prezzo</span>;
  return <span>Lettura</span>;
}

// ── scelta della coppia ──────────────────────────────────────────────────────

function PairSelect({ value, options, onChange }: { value: string | null; options: string[]; onChange: (symbol: string) => void }) {
  const list = value && !options.includes(value) ? [value, ...options] : options;
  return (
    <label className="relative inline-flex h-9 shrink-0 items-center rounded border border-line2 hover:bg-s2 max-md:h-11">
      <span className="sr-only">Coppia</span>
      <select value={value ?? ''} onChange={(e) => onChange(e.target.value)} disabled={list.length === 0}
        className="num h-full cursor-pointer appearance-none rounded bg-transparent pl-3 pr-8 text-14 font-medium text-t1">
        {list.length === 0 ? <option value="">nessuna coppia</option> : null}
        {list.map((s) => <option key={s} value={s}>{pairLabel(s)}</option>)}
      </select>
      <ChevronDown size={16} className="pointer-events-none absolute right-2 text-t2" aria-hidden />
    </label>
  );
}

// ── prezzo in grande ─────────────────────────────────────────────────────────

/** Una chiave che cambia quando il valore cambia, ma al più una volta al secondo: fa partire il lampo. */
function useFlash(value: number | null): number {
  const [key, setKey] = useState(0);
  const last = useRef({ value, at: 0 });
  useEffect(() => {
    if (value === null || value === last.current.value) return;
    const now = Date.now();
    last.current.value = value;
    if (now - last.current.at < 1000) return;
    last.current.at = now;
    setKey((k) => k + 1);
  }, [value]);
  return key;
}

const windowLabel = (minutes: number): string => (minutes === 60 ? "nell'ultima ora" : `nelle ultime ${minutes / 60} ore`);

function Headline({ view, minutes, onSymbol, compact }: { view: PriceView; minutes: number; onSymbol: (s: string) => void; compact?: boolean }) {
  const { status, state, change, symbol } = view;
  const quote = symbol ? splitPair(symbol).quote : null;
  const unit = quote ? currencySymbol(quote) : '';
  const live = status.kind === 'live';
  const shown = live || status.kind === 'late';
  const flash = useFlash(shown && state.last ? state.last.price : null);
  const tone = !live || !change ? 'text-t3' : change.abs > 0 ? 'text-gain' : change.abs < 0 ? 'text-loss' : 'text-t2';
  return (
    <div className="shrink-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <PairSelect value={symbol} options={view.symbols} onChange={onSymbol} />
        {shown && state.last ? (
          <span key={flash} className={cx('num rounded px-1 font-semibold tracking-tight', compact ? 'text-24' : 'text-32', live ? 'animate-flash text-t1' : 'text-t3')}>
            {price(state.last.price)}{unit ? `\u00a0${unit}` : ''}
          </span>
        ) : status.kind === 'unreachable' || status.kind === 'empty' ? (
          <span className={cx('num font-medium text-t3', compact ? 'text-16' : 'text-20')}>non disponibile</span>
        ) : null}
        {shown && change ? (
          <span className="text-14 text-t3">
            <span className={cx('num', tone)}>
              {change.abs > 0 ? <ArrowUp size={14} className="mr-1 inline align-[-2px]" aria-hidden /> : change.abs < 0 ? <ArrowDown size={14} className="mr-1 inline align-[-2px]" aria-hidden /> : null}
              {signedMoney(change.abs, quote ?? '', Math.abs(change.abs) >= 100 ? 0 : 2)} ({signedPct(change.frac)})
            </span>{' '}
            {change.whole ? windowLabel(minutes) : `dalle ${hm(change.from)}`}
          </span>
        ) : null}
      </div>
      {status.kind === 'late' && status.reason ? <p className="mt-1 text-12 text-warn">{status.reason}</p> : null}
    </div>
  );
}

// ── grafico ──────────────────────────────────────────────────────────────────

function axisDecimals(points: MinutePoint[]): number {
  let lo = Infinity;
  let hi = -Infinity;
  for (const p of points) {
    if (p.price < lo) lo = p.price;
    if (p.price > hi) hi = p.price;
  }
  const range = hi - lo;
  if (!Number.isFinite(range)) return 2;
  if (hi >= 1000 || range >= 50) return 0;
  if (hi >= 1) return 2;
  return 4;
}

function timeTicks(start: number, end: number, minutes: number): number[] {
  const step = (minutes <= 60 ? 15 : minutes <= 360 ? 60 : 240) * MINUTE;
  // i segni cadono sulle ore tonde dell'orologio del dispositivo
  const offset = new Date(start).getTimezoneOffset() * MINUTE;
  const ticks: number[] = [];
  for (let t = Math.ceil((start - offset) / step) * step + offset; t <= end; t += step) ticks.push(t);
  return ticks;
}

function ChartTip({ active, payload, unit }: { active?: boolean; payload?: { payload: MinutePoint }[]; unit: string }) {
  const p = active ? payload?.[0]?.payload : null;
  if (!p) return null;
  return (
    <div className="num rounded border border-line2 bg-s3 px-2 py-1 text-12 text-t1">
      <span className="text-t2">{hm(p.time)}</span> {price(p.price)}{unit ? `\u00a0${unit}` : ''}
    </div>
  );
}

function PriceChart({ points, minutes, late, unit }: { points: MinutePoint[]; minutes: number; late: boolean; unit: string }) {
  const { ref, width, height } = useSize<HTMLDivElement>();
  const end = Date.now();
  const start = end - minutes * MINUTE;
  const decimals = axisDecimals(points);
  const tail = points[points.length - 1];
  const tick = { fill: 'var(--text-muted)', fontSize: 12 };
  return (
    <div ref={ref} className="num min-h-[140px] flex-1" role="img"
      aria-label={points.length ? `Andamento del prezzo, ${points.length} punti da ${hm(points[0].time)} a ${hm(tail.time)}` : 'Andamento del prezzo: nessun punto'}>
      {width > 0 && height > 0 ? (
        points.length < 2 ? (
          <div className="flex h-full items-center justify-center px-4 text-center text-14 text-t3">
            Il grafico parte quando ci sono almeno due minuti di prezzi.
          </div>
        ) : (
          <AreaChart width={width} height={height} data={points} margin={{ top: 8, right: 0, bottom: 0, left: 8 }}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis dataKey="time" type="number" scale="time" domain={[start, end]} ticks={timeTicks(start, end, minutes)}
              tickFormatter={(t: number) => hm(t)} tick={tick} tickLine={false} axisLine={{ stroke: 'var(--border)' }} height={28} tickMargin={8} />
            <YAxis orientation="right" domain={['auto', 'auto']} tickFormatter={(v: number) => num(v, decimals)} tick={tick}
              tickLine={false} axisLine={false} width={decimals === 0 ? 64 : 76} tickCount={6} />
            <Tooltip content={<ChartTip unit={unit} />} cursor={{ stroke: 'var(--border-strong)' }} isAnimationActive={false} />
            <Area dataKey="price" type="linear" stroke={late ? 'var(--text-muted)' : 'var(--text)'} strokeWidth={2} strokeLinejoin="round"
              fill={late ? 'var(--area-muted)' : 'var(--area)'} fillOpacity={1} isAnimationActive={false} dot={false} activeDot={{ r: 3, fill: 'var(--text)', stroke: 'none' }} />
            {tail ? <ReferenceDot x={tail.time} y={tail.price} r={4.5} fill={late ? 'var(--text-muted)' : 'var(--text)'} stroke="var(--surface-1)" strokeWidth={2} isFront /> : null}
          </AreaChart>
        )
      ) : null}
    </div>
  );
}

// ── corpo: grafico, oppure perché non c'è ────────────────────────────────────

function Body({ view, minutes }: { view: PriceView; minutes: number }) {
  const { status, points, symbol } = view;
  if (status.kind === 'loading') return <Loading what="Lettura dei prezzi" />;
  if (status.kind === 'unreachable') {
    return (
      <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
        <CloudOff size={28} className="text-loss" aria-hidden />
        <p className="max-w-sm text-14 text-t1">{status.message} Nessun prezzo viene mostrato finché il collegamento non torna.</p>
        <Button icon={RefreshCw} onClick={view.retry}>Riprova</Button>
      </div>
    );
  }
  if (status.kind === 'empty') return <Empty title="Nessun prezzo">{status.reason}</Empty>;
  const quote = symbol ? splitPair(symbol).quote : null;
  return <PriceChart points={points} minutes={minutes} late={status.kind === 'late'} unit={quote ? currencySymbol(quote) : ''} />;
}

// ── scheda della dashboard ───────────────────────────────────────────────────

export function PriceCard({ draggable, phone }: { draggable?: boolean; phone?: boolean }) {
  const [symbol, setSymbol] = useState<string | null>(rememberedSymbol);
  const view = usePrice(symbol, 60);
  const choose = (s: string) => {
    setSymbol(s);
    remember(s);
  };
  return (
    <Card label="Prezzo" className={phone ? 'h-[380px]' : 'h-full'}>
      <CardBar icon={LineChart} title="Prezzo" draggable={draggable} meta={<StatusLine status={view.status} />}
        action={<IconLink icon={Maximize2} label="Apri il prezzo a tutta pagina" href={view.symbol ? `#/prezzi/${view.symbol}` : '#/prezzi'} />} />
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3">
        <Headline view={view} minutes={60} onSymbol={choose} compact={phone} />
        <Body view={view} minutes={60} />
      </div>
    </Card>
  );
}

// ── pagina ───────────────────────────────────────────────────────────────────

function BookTable({ book, unit }: { book: Book | null; unit: string }) {
  if (!book || (book.bids.length === 0 && book.asks.length === 0)) {
    return <p className="p-3 text-14 text-t3">Il libro degli ordini non è ancora arrivato per questa coppia.</p>;
  }
  const most = Math.max(...book.bids.map((l) => l[1]), ...book.asks.map((l) => l[1]), 0);
  const gap = spread(book);
  const row = (level: [number, number], side: 'ask' | 'bid', i: number) => (
    <tr key={`${side}${i}`}>
      <td className="py-1 pl-3 text-t2">{side === 'ask' ? 'Lettera' : 'Denaro'}</td>
      <td className="num py-1 text-right text-t1">{price(level[0])}</td>
      <td className="num py-1 pl-3 text-right text-t2">{quantity(level[1])}</td>
      <td className="w-20 py-1 pl-3 pr-3">
        <span className="block h-1.5 rounded-sm bg-s3"><span className="block h-full rounded-sm bg-t3" style={{ width: `${most > 0 ? Math.max(2, (level[1] / most) * 100) : 0}%` }} /></span>
      </td>
    </tr>
  );
  return (
    <table className="w-full text-14">
      <caption className="sr-only">Libro degli ordini: cinque livelli in lettera e cinque in denaro, con prezzo e quantità</caption>
      <thead>
        <tr className="text-12 text-t3">
          <th scope="col" className="py-1.5 pl-3 text-left font-medium">Lato</th>
          <th scope="col" className="py-1.5 text-right font-medium">Prezzo{unit ? ` (${unit})` : ''}</th>
          <th scope="col" className="py-1.5 pl-3 text-right font-medium">Quantità</th>
          <th scope="col" className="py-1.5 pl-3 pr-3"><span className="sr-only">Quantità, in proporzione</span></th>
        </tr>
      </thead>
      <tbody>
        {[...book.asks].reverse().map((l, i) => row(l, 'ask', i))}
        <tr className="border-y border-line">
          <td className="py-1.5 pl-3 text-t2">Spread</td>
          <td className="num py-1.5 text-right font-semibold text-t1">{gap === null ? 'n.d.' : price(gap)}</td>
          <td colSpan={2} className="py-1.5 pl-3 pr-3 text-right text-12 text-t3">lettera meno denaro</td>
        </tr>
        {book.bids.map((l, i) => row(l, 'bid', i))}
      </tbody>
    </table>
  );
}

function TradesTable({ trades, unit }: { trades: Tick[]; unit: string }) {
  if (trades.length === 0) return <p className="p-3 text-14 text-t3">Nessuno scambio ricevuto per questa coppia.</p>;
  return (
    <table className="w-full text-14">
      <caption className="sr-only">Ultimi scambi: ora, verso, prezzo e quantità</caption>
      <thead>
        <tr className="text-12 text-t3">
          <th scope="col" className="py-1.5 pl-3 text-left font-medium">Ora</th>
          <th scope="col" className="py-1.5 text-left font-medium">Verso</th>
          <th scope="col" className="py-1.5 text-right font-medium">Prezzo{unit ? ` (${unit})` : ''}</th>
          <th scope="col" className="py-1.5 pl-3 pr-3 text-right font-medium">Quantità</th>
        </tr>
      </thead>
      <tbody>
        {trades.map((t, i) => {
          const buy = t.side === 'buy';
          const sell = t.side === 'sell';
          return (
            <tr key={`${t.time}-${i}`} className="border-t border-line">
              <td className="num py-1 pl-3 text-t2">{hms(t.time)}</td>
              <td className={cx('py-1', buy ? 'text-gain' : sell ? 'text-loss' : 'text-t3')}>
                {buy ? <ArrowUp size={14} className="mr-1 inline align-[-2px]" aria-hidden /> : sell ? <ArrowDown size={14} className="mr-1 inline align-[-2px]" aria-hidden /> : null}
                {buy ? 'acquisto' : sell ? 'vendita' : 'n.d.'}
              </td>
              <td className="num py-1 text-right text-t1">{price(t.price)}</td>
              <td className="num py-1 pl-3 pr-3 text-right text-t2">{t.volume === null ? 'n.d.' : quantity(t.volume)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const WINDOWS = [
  { id: '60', label: '1 ora' },
  { id: '360', label: '6 ore' },
  { id: '1440', label: '24 ore' },
] as const;

export function PricesPage({ symbol, phone, go }: { symbol: string | null; phone: boolean; go: (path: string) => void }) {
  const [minutes, setMinutes] = useState<'60' | '360' | '1440'>('60');
  const wanted = symbol && /^[A-Za-z0-9]{2,20}$/.test(symbol) ? symbol.toUpperCase() : rememberedSymbol();
  const view = usePrice(wanted, Number(minutes));
  const choose = (s: string) => {
    remember(s);
    go(`prezzi/${s}`);
  };
  const quote = view.symbol ? splitPair(view.symbol).quote : null;
  const unit = quote ? currencySymbol(quote) : '';
  const shown = view.status.kind === 'live' || view.status.kind === 'late';
  const windows = <Choices label="Intervallo del grafico" items={[...WINDOWS]} value={minutes} onChange={setMinutes} large={phone} />;

  return (
    <div className="flex h-full flex-col">
      <PageBar phone={phone} back="#/" backLabel="Dashboard" title="Prezzo" right={<span className="text-14"><StatusLine status={view.status} /></span>}>
        {windows}
      </PageBar>
      <div className={cx('flex min-h-0 flex-1 gap-3 p-3', phone ? 'flex-col overflow-y-auto' : 'flex-row')}>
        <Card label="Andamento del prezzo" className={phone ? 'h-[420px] shrink-0' : 'min-w-0 flex-1'}>
          <div className="flex min-h-0 flex-1 flex-col gap-3 p-4">
            <Headline view={view} minutes={Number(minutes)} onSymbol={choose} compact={phone} />
            {phone ? windows : null}
            <Body view={view} minutes={Number(minutes)} />
          </div>
        </Card>
        {shown ? (
          <div className={cx('flex min-h-0 flex-col gap-3', phone ? 'shrink-0' : 'w-[380px] shrink-0')}>
            <Card label="Libro degli ordini" className="shrink-0">
              <CardBar icon={LineChart} title="Libro degli ordini"
                meta={view.state.book ? <span>alle <span className="num">{hms(view.state.book.time)}</span></span> : null} />
              <BookTable book={view.state.book} unit={unit} />
            </Card>
            <Card label="Ultimi scambi" className={phone ? 'shrink-0' : 'min-h-0 flex-1'}>
              <CardBar icon={Clock} title="Ultimi scambi" meta={view.state.trades.length ? <span>{view.state.trades.length} più recenti</span> : null} />
              <div className={cx(!phone && 'min-h-0 flex-1 overflow-y-auto')}>
                <TradesTable trades={view.state.trades} unit={unit} />
              </div>
            </Card>
          </div>
        ) : null}
      </div>
    </div>
  );
}
