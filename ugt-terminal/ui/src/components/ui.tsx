import { forwardRef, useContext, useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react';
import clsx from 'clsx';
import { ArrowDown, ArrowLeft, ArrowUp, CloudOff, Inbox, Info, Loader, Minus, RefreshCw, TriangleAlert, type LucideIcon } from 'lucide-react';
import type { ApiError } from '../lib/api';
import { signed } from '../lib/format';
import { SystemContext, explain } from '../lib/system';

// I pezzi con cui è fatta ogni schermata. Le regole del sistema stanno qui dentro, così
// le pagine non le riscrivono: un solo bottone pieno, raggio di 4 px, niente maiuscole spaziate,
// colori solo per nome, e ogni bottone fatto di sola icona ha un nome per chi usa la tastiera o un
// lettore di schermo.

export const cx = clsx;

// ── scheda ───────────────────────────────────────────────────────────────────

export function Card({ className, children, label }: { className?: string; children: ReactNode; label?: string }) {
  return (
    <section aria-label={label} className={cx('flex min-h-0 min-w-0 flex-col overflow-hidden rounded border border-line bg-s1', className)}>
      {children}
    </section>
  );
}

type CardBarProps = {
  icon: LucideIcon;
  title: string;
  meta?: ReactNode;
  /** a destra: di solito il bottone che apre la pagina intera */
  action?: ReactNode;
  /** la barra fa da maniglia per spostare la scheda nella griglia */
  draggable?: boolean;
};

export function CardBar({ icon: Icon, title, meta, action, draggable }: CardBarProps) {
  return (
    <header className={cx('flex h-9 shrink-0 items-center gap-2 border-b border-line bg-s2 pl-3 pr-1', draggable && 'card-handle cursor-grab active:cursor-grabbing')}>
      <Icon size={16} className="shrink-0 text-t3" aria-hidden />
      <h2 className="shrink-0 text-14 font-semibold text-t1">{title}</h2>
      <div className="flex min-w-0 flex-1 items-center gap-2 truncate text-12 text-t3">{meta}</div>
      {action ? <div className="card-action flex shrink-0 items-center">{action}</div> : null}
    </header>
  );
}

// ── bottoni ──────────────────────────────────────────────────────────────────

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** pieno: l'azione principale della schermata, una sola */
  primary?: boolean;
  /** alto 44 px, per il dito */
  large?: boolean;
  icon?: LucideIcon;
  /** il bottone è uno di più scelte ed è quella attiva */
  pressed?: boolean;
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { primary, large, icon: Icon, pressed, className, children, type = 'button', ...rest }, ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-pressed={pressed}
      className={cx(
        'inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded border px-3 text-14 transition-colors',
        large ? 'h-11' : 'h-8',
        primary
          ? 'border-transparent bg-accent font-semibold text-on-accent hover:opacity-90'
          : pressed
            ? 'border-accent bg-accent-bg font-medium text-accent'
            : 'border-line2 font-medium text-t1 hover:bg-s2',
        'disabled:border-line disabled:bg-transparent disabled:text-t3 disabled:opacity-100',
        className,
      )}
      {...rest}
    >
      {Icon ? <Icon size={16} aria-hidden /> : null}
      {children}
    </button>
  );
});

type IconButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'aria-label' | 'title'> & {
  icon: LucideIcon;
  /** che cosa fa il bottone: è il suo nome per la tastiera e il testo che appare passandoci sopra */
  label: string;
  large?: boolean;
  spinning?: boolean;
};

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { icon: Icon, label, large, spinning, className, type = 'button', ...rest }, ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      title={label}
      className={cx(
        'inline-flex shrink-0 items-center justify-center rounded text-t2 transition-colors hover:bg-s3 hover:text-t1 disabled:text-t3 disabled:hover:bg-transparent',
        large ? 'h-11 w-11' : 'h-8 w-8',
        className,
      )}
      {...rest}
    >
      <Icon size={large ? 20 : 16} className={spinning ? 'animate-spin' : undefined} aria-hidden />
    </button>
  );
});

/** Collegamento a un'altra schermata che sembra un bottone di sola icona (per esempio "apri la pagina"). */
export function IconLink({ icon: Icon, label, href, className }: { icon: LucideIcon; label: string; href: string; className?: string }) {
  return (
    <a href={href} aria-label={label} title={label}
      className={cx('inline-flex h-8 w-8 shrink-0 items-center justify-center rounded text-t2 transition-colors hover:bg-s3 hover:text-t1', className)}>
      <Icon size={16} aria-hidden />
    </a>
  );
}

// ── scelte in riga (schede, filtri) ──────────────────────────────────────────

export type Choice<T extends string> = { id: T; label: string; count?: number | null; href?: string };

type ChoicesProps<T extends string> = {
  label: string;
  items: Choice<T>[];
  value: T;
  onChange?: (id: T) => void;
  className?: string;
  large?: boolean;
};

/** Una riga di scelte di cui una è attiva. Con `href` sono collegamenti (la scelta sta nell'indirizzo). */
export function Choices<T extends string>({ label, items, value, onChange, className, large }: ChoicesProps<T>) {
  const item = 'inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded px-3 text-14 font-medium transition-colors';
  const size = large ? 'h-10' : 'h-8';
  return (
    <div role="group" aria-label={label} className={cx('flex min-w-0 items-center gap-1 overflow-x-auto', className)}>
      {items.map((it) => {
        const active = it.id === value;
        const cls = cx(item, size, active ? 'bg-accent-bg text-accent' : 'text-t2 hover:bg-s2 hover:text-t1');
        const body = (
          <>
            {it.label}
            {typeof it.count === 'number' ? <span className="num">{it.count}</span> : null}
          </>
        );
        return it.href ? (
          <a key={it.id} href={it.href} aria-current={active ? 'page' : undefined} className={cls}>{body}</a>
        ) : (
          <button key={it.id} type="button" aria-pressed={active} onClick={() => onChange?.(it.id)} className={cls}>{body}</button>
        );
      })}
    </div>
  );
}

// ── piccoli segni ────────────────────────────────────────────────────────────

/** Sigla di un titolo o di una moneta. */
export function Tag({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cx('num inline-flex items-center rounded-sm border border-line px-1.5 py-px text-12 font-medium text-t2', className)}>{children}</span>;
}

export type Tone = 'neutral' | 'gain' | 'loss' | 'warn' | 'accent';
const TONE_TEXT: Record<Tone, string> = { neutral: 'text-t2', gain: 'text-gain', loss: 'text-loss', warn: 'text-warn', accent: 'text-accent' };
const TONE_BG: Record<Tone, string> = { neutral: 'bg-t2', gain: 'bg-gain', loss: 'bg-loss', warn: 'bg-warn', accent: 'bg-accent' };

/** Punto di stato: fermo, il colore dice lo stato e la parola accanto lo ripete. */
export function Dot({ tone = 'neutral' }: { tone?: Tone }) {
  return <span aria-hidden className={cx('inline-block h-[7px] w-[7px] shrink-0 rounded-full', TONE_BG[tone])} />;
}

export const toneText = (tone: Tone): string => TONE_TEXT[tone];

/** Soglie del sentiment di una notizia: oltre ±0,5 è positivo o negativo, in mezzo è neutro. */
export const SENTIMENT_THRESHOLD = 0.5;

/** Sentiment di una notizia: parola, freccia e numero. Il colore non è mai l'unico segno. */
export function Sentiment({ value, className }: { value: number | null | undefined; className?: string }) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  const kind = value > SENTIMENT_THRESHOLD ? 'pos' : value < -SENTIMENT_THRESHOLD ? 'neg' : 'neu';
  const Icon = kind === 'pos' ? ArrowUp : kind === 'neg' ? ArrowDown : Minus;
  return (
    <span className={cx('inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap text-14', kind === 'pos' ? 'text-gain' : kind === 'neg' ? 'text-loss' : 'text-t2', className)}>
      {kind === 'pos' ? 'Positivo' : kind === 'neg' ? 'Negativo' : 'Neutro'}
      <Icon size={14} aria-hidden />
      <span className="num">{signed(value)}</span>
    </span>
  );
}

// ── stati di una scheda ──────────────────────────────────────────────────────

type StateProps = { className?: string; compact?: boolean };

export function Loading({ what = 'Caricamento', className, compact }: StateProps & { what?: string }) {
  return (
    <div role="status" className={cx('flex flex-1 items-center justify-center gap-2 text-14 text-t2', compact ? 'p-3' : 'p-6', className)}>
      <Loader size={16} className="animate-spin" aria-hidden />
      {what}
    </div>
  );
}

/** L'errore al posto dei dati: che cosa non va e il tasto per riprovare. Mai un dato di ripiego. */
export function Failure({ error, message, onRetry, className, compact }: StateProps & { error?: ApiError | Error | null; message?: string; onRetry?: () => void }) {
  const system = useContext(SystemContext);
  const unreachable = (error as ApiError | null)?.kind === 'unreachable';
  const Icon = unreachable ? CloudOff : TriangleAlert;
  const { text, raw } = explain(error, system?.widget.data ?? null);
  return (
    <div role="alert" className={cx('flex flex-1 flex-col items-center justify-center gap-3 text-center', compact ? 'p-3' : 'p-6', className)}>
      <Icon size={compact ? 20 : 28} className="text-loss" aria-hidden />
      <div className="max-w-md">
        <p className="text-14 text-t1">{message || text}</p>
        {raw && !message ? <p className="num mt-1 break-words text-12 text-t3">{raw}</p> : null}
      </div>
      {onRetry ? <Button icon={RefreshCw} onClick={onRetry}>Riprova</Button> : null}
    </div>
  );
}

/** Niente da mostrare, e perché. */
export function Empty({ title, children, icon: Icon = Inbox, className, compact }: StateProps & { title: string; children?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className={cx('flex flex-1 flex-col items-center justify-center gap-2 text-center', compact ? 'p-3' : 'p-6', className)}>
      <Icon size={compact ? 20 : 24} className="text-t3" aria-hidden />
      <p className="text-14 font-medium text-t1">{title}</p>
      {children ? <p className="max-w-md text-14 text-t2">{children}</p> : null}
    </div>
  );
}

/** Avviso dentro una pagina: grigio con un'icona se informa, ambra o rosso solo se c'è un problema. */
export function Notice({ tone = 'info', title, children, className }: { tone?: 'info' | 'warn' | 'error'; title?: string; children: ReactNode; className?: string }) {
  const Icon = tone === 'info' ? Info : TriangleAlert;
  return (
    <div role={tone === 'info' ? 'note' : 'alert'}
      className={cx('flex gap-3 rounded border bg-s1 p-3 text-14', tone === 'info' ? 'border-line' : tone === 'warn' ? 'border-warn' : 'border-loss', className)}>
      <Icon size={16} className={cx('mt-0.5 shrink-0', tone === 'info' ? 'text-t3' : tone === 'warn' ? 'text-warn' : 'text-loss')} aria-hidden />
      <div className="min-w-0 flex-1 text-t2">
        {title ? <p className="font-medium text-t1">{title}</p> : null}
        {children}
      </div>
    </div>
  );
}

// ── riquadro con un valore ───────────────────────────────────────────────────

type TileProps = {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  /** il riquadro non ha un dato: il testo al posto del valore è grigio */
  muted?: boolean;
  /** il valore è un avviso */
  warn?: boolean;
  children?: ReactNode;
  className?: string;
};

export function Tile({ label, value, note, muted, warn, children, className }: TileProps) {
  return (
    <div className={cx('flex min-w-0 flex-col gap-1 rounded-sm bg-s2 px-3 py-3', className)}>
      <span className="text-12 text-t2">{label}</span>
      <span className={cx('text-20', muted ? 'font-medium text-t3' : warn ? 'font-semibold text-warn' : 'num font-semibold text-t1')}>{value}</span>
      {children}
      {note ? <span className="text-12 text-t3">{note}</span> : null}
    </div>
  );
}

// ── barra di pagina ──────────────────────────────────────────────────────────

/**
 * La riga sotto l'intestazione nelle pagine intere: ritorno, titolo e gli strumenti della pagina.
 * Sul telefono prende il posto dell'intestazione con il logo.
 */
export function PageBar({ back, backLabel, title, children, right, phone }: { back: string; backLabel: string; title: string; children?: ReactNode; right?: ReactNode; phone?: boolean }) {
  if (phone) {
    return (
      <div className="flex h-14 shrink-0 items-center gap-1 border-b border-line bg-bg px-1">
        <a href={back} aria-label={`Torna a ${backLabel}`} title={`Torna a ${backLabel}`} className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded text-t1">
          <ArrowLeft size={20} aria-hidden />
        </a>
        <h1 className="min-w-0 flex-1 truncate text-16 font-semibold text-t1">{title}</h1>
        {right}
      </div>
    );
  }
  return (
    <div className="flex min-h-[56px] shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-bg px-4 py-2">
      <a href={back} className="inline-flex h-8 shrink-0 items-center gap-2 rounded pr-2 text-14 font-medium text-t1 hover:text-accent">
        <ArrowLeft size={16} aria-hidden />
        {backLabel}
      </a>
      <h1 className="shrink-0 text-20 font-semibold text-t1">{title}</h1>
      {children}
      {right ? <div className="ml-auto flex min-w-0 items-center gap-2">{right}</div> : null}
    </div>
  );
}

// ── finestre ─────────────────────────────────────────────────────────────────

/**
 * Per una finestra aperta da un tasto che le sta fuori: alla chiusura il fuoco della tastiera torna
 * su quel tasto (Radix lo fa da solo soltanto per il suo Dialog.Trigger). Il valore va passato a
 * `onCloseAutoFocus` del contenuto della finestra.
 */
export function useReturnFocus(open: boolean) {
  const from = useRef<HTMLElement | null>(null);
  const was = useRef(false);
  // letto mentre si disegna: un effetto arriverebbe quando la finestra ha già preso il fuoco
  if (open && !was.current) from.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  was.current = open;
  return (event: Event) => {
    const el = from.current;
    if (!el || !el.isConnected) return;
    event.preventDefault();
    el.focus();
  };
}

// ── misure ───────────────────────────────────────────────────────────────────

/** Larghezza e altezza di un elemento, aggiornate quando cambia: le schede si adattano allo spazio che hanno. */
export function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver((entries) => {
      const r = entries[0]?.contentRect;
      if (r) setSize((s) => (Math.abs(s.width - r.width) < 1 && Math.abs(s.height - r.height) < 1 ? s : { width: r.width, height: r.height }));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, ...size };
}
