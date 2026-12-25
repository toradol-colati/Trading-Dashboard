import { CloudOff, GraduationCap, LayoutGrid, Newspaper, Settings, Terminal, TriangleAlert, Wallet, type LucideIcon } from 'lucide-react';
import { Dot, IconButton, cx } from '../components/ui';
import type { ApiError } from '../lib/api';
import { dayTime, hm, hms, toDate } from '../lib/format';
import { useLastTickAt, useLink } from '../lib/prices';
import { sourceSummary, useSystem } from '../lib/system';

// Cornice dell'interfaccia: intestazione e piè di pagina sul computer, barra in alto e barra delle
// sezioni in basso sul telefono. Qui non c'è nessun numero fisso: lo stato delle fonti, del database
// e di Redis e le ore dell'ultima notizia e dell'ultimo prezzo vengono dall'API, e se l'API non
// risponde lo si legge qui.

export type Section = 'dashboard' | 'news' | 'portfolio' | 'exams';

/** Il logo: l'icona del terminale e "UGT", nell'unico punto in cui compare il verde del marchio. */
export function Logo() {
  return (
    <a href="#/" aria-label="UGT, vai alla dashboard" className="num flex shrink-0 items-center gap-2 rounded text-20 font-bold tracking-tight text-brand max-md:h-11">
      <Terminal size={20} strokeWidth={2.5} aria-hidden />
      UGT
    </a>
  );
}

function NavLink({ href, icon: Icon, label, active }: { href: string; icon: LucideIcon; label: string; active: boolean }) {
  return (
    <a href={href} aria-current={active ? 'page' : undefined}
      className={cx('inline-flex h-8 items-center gap-2 rounded px-3 text-14 font-medium transition-colors', active ? 'bg-accent-bg text-accent' : 'text-t2 hover:bg-s2 hover:text-t1')}>
      <Icon size={16} aria-hidden />
      {label}
    </a>
  );
}

/** Ora di oggi, oppure giorno e ora se non è di oggi; `none` se non c'è nessuna ora da dire. */
const clock = (v: string | number | null | undefined, none: string, seconds = false): string => {
  const d = toDate(v);
  if (!d) return none;
  const today = new Date();
  const same = d.getFullYear() === today.getFullYear() && d.getMonth() === today.getMonth() && d.getDate() === today.getDate();
  return same ? (seconds ? hms(d) : hm(d)) : dayTime(d);
};

/**
 * Lo stato non si legge. Se è il server che non risponde lo si dice così; se l'API risponde con un
 * errore (per esempio con Redis fermo) il server c'è, ed è lo stato a non essere leggibile.
 */
function Trouble({ error, className }: { error: ApiError; className?: string }) {
  if (error.kind === 'unreachable') {
    return (
      <span role="alert" className={cx('inline-flex items-center gap-2 text-loss', className)}>
        <CloudOff size={14} aria-hidden />
        Il server non risponde
      </span>
    );
  }
  return (
    <span role="alert" title={error.message} className={cx('inline-flex min-w-0 items-center gap-2 text-warn', className)}>
      <TriangleAlert size={14} className="shrink-0" aria-hidden />
      <span className="truncate">Stato non leggibile</span>
    </span>
  );
}

export function Header({ section, onSystem }: { section: Section; onSystem: () => void }) {
  const { widget, status } = useSystem();
  const summary = sourceSummary(status.data);
  // tra due errori si mostra quello del server che non risponde, che spiega anche l'altro
  const trouble = [widget.error, status.error].find((e) => e?.kind === 'unreachable') ?? widget.error ?? status.error;
  return (
    <header className="flex h-[52px] shrink-0 items-center gap-6 border-b border-line bg-bg px-4">
      <Logo />
      <nav aria-label="Sezioni" className="flex items-center gap-1">
        <NavLink href="#/" icon={LayoutGrid} label="Dashboard" active={section !== 'exams'} />
        <NavLink href="#/esami" icon={GraduationCap} label="Esami" active={section === 'exams'} />
      </nav>
      <div className="ml-auto flex min-w-0 items-center gap-2">
        {trouble ? (
          <Trouble error={trouble} className="text-14" />
        ) : summary ? (
          <button type="button" onClick={onSystem} title="Apri lo stato del sistema"
            className="inline-flex h-8 min-w-0 items-center gap-2 rounded px-2 text-14 text-t2 transition-colors hover:bg-s2 hover:text-t1">
            <Dot tone={summary.tone === 'warn' ? 'warn' : 'neutral'} />
            <span className="truncate">{summary.text}</span>
          </button>
        ) : null}
        <IconButton icon={Settings} label="Stato del sistema" onClick={onSystem} />
      </div>
    </header>
  );
}

const UNREADABLE = 'non leggibile';

function Service({ name, ok }: { name: string; ok: boolean }) {
  return ok ? <span>{name} attivo</span> : <span role="alert" className="text-loss">{name} non risponde</span>;
}

export function Footer() {
  const { widget } = useSystem();
  const liveTick = useLastTickAt();
  const linkState = useLink();
  const w = widget.data;
  // l'ora dell'ultimo prezzo: quella arrivata dal vivo se il collegamento è aperto, altrimenti quella che dà l'API
  const fromApi = w?.prices_at ? Date.parse(w.prices_at) : null;
  const priceAt = linkState === 'open' && liveTick !== null ? Math.max(liveTick, fromApi ?? 0) : fromApi;
  return (
    <footer className="flex h-[30px] shrink-0 items-center gap-6 border-t border-line bg-bg px-4 text-12 text-t3">
      {widget.error ? (
        <Trouble error={widget.error} />
      ) : w ? (
        <>
          <Service name="Database" ok={w.database === 'OK'} />
          <Service name="Redis" ok={w.redis === 'OK'} />
          {/* senza il servizio da cui l'ora viene letta non si sa quale sia: è diverso da "nessuna" */}
          <span className="ml-auto">Ultima notizia <span className="num text-t2">{w.database === 'OK' ? clock(w.news_at, 'nessuna') : UNREADABLE}</span></span>
          <span>Ultimo prezzo <span className="num text-t2">{priceAt === null && w.redis !== 'OK' ? UNREADABLE : clock(priceAt, 'nessuno', true)}</span></span>
        </>
      ) : null}
    </footer>
  );
}

// ── telefono ─────────────────────────────────────────────────────────────────

export function PhoneTopBar({ onSystem }: { onSystem: () => void }) {
  const { widget } = useSystem();
  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-bg pl-4 pr-1">
      <Logo />
      <div className="ml-auto flex min-w-0 items-center gap-2 text-14 text-t2">
        {widget.error ? (
          <Trouble error={widget.error} />
        ) : widget.at ? (
          <>
            <Dot />
            <span className="truncate">Aggiornato alle <span className="num">{hm(widget.at)}</span></span>
          </>
        ) : null}
      </div>
      <IconButton icon={Settings} label="Stato del sistema" onClick={onSystem} large />
    </header>
  );
}

const TABS: { id: Section; href: string; label: string; icon: LucideIcon }[] = [
  { id: 'dashboard', href: '#/', label: 'Dashboard', icon: LayoutGrid },
  { id: 'news', href: '#/news', label: 'Notizie', icon: Newspaper },
  { id: 'portfolio', href: '#/portafoglio', label: 'Portafoglio', icon: Wallet },
  { id: 'exams', href: '#/esami', label: 'Esami', icon: GraduationCap },
];

export function PhoneTabBar({ section }: { section: Section }) {
  return (
    <nav aria-label="Sezioni" className="flex shrink-0 border-t border-line bg-bg pb-[env(safe-area-inset-bottom)]">
      {TABS.map(({ id, href, label, icon: Icon }) => {
        const active = id === section;
        return (
          <a key={id} href={href} aria-current={active ? 'page' : undefined}
            className={cx('flex h-14 min-w-0 flex-1 flex-col items-center justify-center gap-1 text-12 font-medium', active ? 'text-accent' : 'text-t2')}>
            <Icon size={20} aria-hidden />
            <span className="truncate">{label}</span>
          </a>
        );
      })}
    </nav>
  );
}
