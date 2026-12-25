import { useEffect, useRef, useState, type ReactNode } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { Bookmark, BookmarkCheck, ExternalLink, Star, ThumbsDown, ThumbsUp, X } from 'lucide-react';
import { Button, IconButton, Notice, PageBar, Sentiment, Tag, cx, useReturnFocus } from '../../components/ui';
import { ApiError, sendJson } from '../../lib/api';
import { dayTime, dm, dmyHm, hm } from '../../lib/format';
import { otherSources, paragraphs, parseWatchlist, sectionForFeedback, sourceLabel, type Article, type Saved } from './data';

// ── riga dell'elenco ─────────────────────────────────────────────────────────

type RowProps = {
  article: Article;
  href: string;
  selected?: boolean;
  /** riassunto corto (scheda della dashboard) o intero (pagina) */
  compact?: boolean;
};

/** Una notizia nell'elenco. È un collegamento: si raggiunge con Tab e si apre con Invio, e l'articolo aperto sta nell'indirizzo. */
export function NewsRow({ article: a, href, selected, compact }: RowProps) {
  const ref = useRef<HTMLAnchorElement>(null);
  // l'articolo aperto dall'indirizzo (per esempio dalla dashboard) si fa trovare nell'elenco
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: 'nearest' });
  }, [selected]);
  const others = otherSources(a);
  return (
    <a ref={ref} href={href} aria-current={selected ? 'true' : undefined}
      className={cx('block border-b border-line px-4 py-3 transition-colors focus-inset',
        selected ? 'bg-accent-bg ring-1 ring-inset ring-accent' : 'hover:bg-s2')}>
      <div className="flex flex-wrap items-baseline gap-x-2 text-12">
        <span className="text-14 font-semibold text-t1">{sourceLabel(a.source)}</span>
        <span className="num text-t3">{hm(a.published_at)}</span>
        {others ? <span className="text-t3">{others}</span> : null}
      </div>
      <h3 className="mt-0.5 text-16 font-semibold text-t1">{a.title}</h3>
      {(compact ? a.compact_summary : a.summary) ? (
        <p className={cx('mt-1 text-14 text-t2', compact && 'line-clamp-2')}>{compact ? a.compact_summary : a.summary}</p>
      ) : null}
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {a.tickers.slice(0, 6).map((t) => <Tag key={t}>{t}</Tag>)}
        <Sentiment value={a.sentiment_compound} className="ml-auto" />
      </div>
    </a>
  );
}

export function SavedRow({ saved, href, selected }: { saved: Saved; href: string; selected?: boolean }) {
  return (
    <a href={href} aria-current={selected ? 'true' : undefined}
      className={cx('block border-b border-line px-4 py-3 transition-colors focus-inset',
        selected ? 'bg-accent-bg ring-1 ring-inset ring-accent' : 'hover:bg-s2')}>
      <div className="flex flex-wrap items-baseline gap-x-2 text-12">
        <span className="text-14 font-semibold text-t1">{sourceLabel(saved.source)}</span>
        <span className="text-t3">salvata il <span className="num">{dm(saved.saved_at)}</span></span>
      </div>
      <h3 className="mt-0.5 text-16 font-semibold text-t1">{saved.title}</h3>
      {saved.summary ? <p className="mt-1 text-14 text-t2">{saved.summary}</p> : null}
    </a>
  );
}

// ── articolo aperto ──────────────────────────────────────────────────────────

/** Il collegamento all'articolo sul sito della testata: l'azione principale della schermata, l'unico bottone pieno. */
function Original({ url, large }: { url: string | null; large?: boolean }) {
  const cls = cx('inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded px-3 text-14 font-semibold', large ? 'h-11 w-full' : 'h-8');
  if (!url) {
    return (
      <span aria-disabled="true" title="La fonte non ha dato il collegamento all'articolo" className={cx(cls, 'border border-line text-t3')}>
        <ExternalLink size={16} aria-hidden />
        Originale non disponibile
      </span>
    );
  }
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className={cx(cls, 'bg-accent text-on-accent hover:opacity-90')}>
      <ExternalLink size={16} aria-hidden />
      Leggi l’originale
    </a>
  );
}

type PaneProps = {
  article: Article;
  /** scheda aperta nell'elenco: il giudizio viene attribuito a quella sezione */
  tab: string;
  phone?: boolean;
  /** sul telefono: l'indirizzo dell'elenco a cui porta la freccia della barra in alto */
  back?: string;
  /** dopo un giudizio o un salvataggio l'elenco va riletto */
  onChanged: () => void;
};

/** Sul telefono l'articolo ha la sua barra: ritorno all'elenco a sinistra, salvataggio a destra. */
function PhoneArticle({ back, action, children }: { back?: string; action: ReactNode; children: ReactNode }) {
  return (
    <div className="flex h-full flex-col">
      <PageBar phone back={back ?? '#/news'} backLabel="Notizie" title="Notizie" right={action} />
      <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
    </div>
  );
}

/** Il segno di una notizia già salvata: è uno stato, non un tasto. */
const SavedMark = () => (
  <span role="img" aria-label="Notizia salvata" title="Notizia salvata" className="inline-flex h-11 w-11 shrink-0 items-center justify-center text-accent">
    <BookmarkCheck size={20} aria-hidden />
  </span>
);

const RATINGS: { value: -1 | 1 | 2; label: string; icon: typeof ThumbsUp; hint: string }[] = [
  { value: -1, label: 'Poco', icon: ThumbsDown, hint: "Poco utile: la notizia esce dall'elenco" },
  { value: 1, label: 'Utile', icon: ThumbsUp, hint: 'Utile' },
  { value: 2, label: 'Molto', icon: Star, hint: 'Molto utile' },
];

export function ArticlePane({ article: a, tab, phone, back, onChanged }: PaneProps) {
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [rating, setRating] = useState<number | null>(a.feedback_rating);
  const [saved, setSaved] = useState(a.archived);
  // un altro articolo: i suoi giudizi, nessun messaggio dell'articolo di prima
  useEffect(() => {
    setRating(a.feedback_rating);
    setSaved(a.archived);
    setNote(null);
    setBusy(null);
  }, [a.id, a.feedback_rating, a.archived]);

  const fail = (what: string, err: unknown) => setNote({ tone: 'error', text: `${what}: ${err instanceof ApiError ? err.message : 'errore non previsto.'}` });

  const rate = async (value: -1 | 1 | 2) => {
    setBusy(`rate${value}`);
    setNote(null);
    try {
      await sendJson('POST', '/api/news/feedback', { article_id: a.id, rating: value, section_code: sectionForFeedback(a, tab) });
      setRating(value);
      setNote({ tone: 'ok', text: value === -1 ? "Segnata come poco utile: esce dall'elenco." : 'Giudizio registrato.' });
      onChanged();
    } catch (err) {
      fail('Giudizio non registrato', err);
    } finally {
      setBusy(null);
    }
  };

  const save = async () => {
    setBusy('save');
    setNote(null);
    try {
      await sendJson('POST', '/api/news/archive', { article_id: a.id });
      setSaved(true);
      setNote({ tone: 'ok', text: 'Salvata: si trova nella scheda Salvate.' });
      onChanged();
    } catch (err) {
      fail('Notizia non salvata', err);
    } finally {
      setBusy(null);
    }
  };

  const body = a.body_mode === 'full' ? paragraphs(a.body_full) : paragraphs(a.body_preview);
  const ratings = (
    <div className={cx('flex items-center gap-2', phone && 'w-full')}>
      {RATINGS.map(({ value, label, icon, hint }) => (
        <Button key={value} icon={icon} large={phone} pressed={rating === value} disabled={busy !== null} title={hint}
          onClick={() => rate(value)} className={phone ? 'flex-1' : undefined}>
          {label}
        </Button>
      ))}
    </div>
  );

  const content = (
    <article className={cx('mx-auto w-full max-w-[760px]', phone ? 'px-4 pb-6 pt-4' : 'px-10 py-8')}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-14 font-semibold text-t1">{sourceLabel(a.source)}</span>
        <span className="num text-14 text-t3">{phone ? dayTime(a.published_at) : dmyHm(a.published_at)}</span>
        {!phone ? <Sentiment value={a.sentiment_compound} className="ml-auto" /> : null}
      </div>
      <h2 className={cx('mt-2 font-semibold text-t1', phone ? 'text-20' : 'text-24')}>{a.title}</h2>
      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="flex flex-wrap items-center gap-1.5">{a.tickers.map((t) => <Tag key={t}>{t}</Tag>)}</div>
        {a.matched_keywords.length ? <span className="text-14 text-t3">parole chiave: {a.matched_keywords.join(', ')}</span> : null}
        {phone ? <Sentiment value={a.sentiment_compound} className="ml-auto" /> : null}
      </div>

      {!phone ? (
        <div className="mt-5 flex flex-wrap items-center gap-x-3 gap-y-2 border-y border-line py-3">
          <span className="text-14 text-t2">Quanto ti è utile?</span>
          {ratings}
          <div className="ml-auto flex items-center gap-2">
            <Button icon={saved ? BookmarkCheck : Bookmark} onClick={save} disabled={saved || busy !== null}>{saved ? 'Salvata' : 'Salva'}</Button>
            <Original url={a.url} />
          </div>
        </div>
      ) : null}
      {note && !phone ? <p role="status" className={cx('mt-2 text-14', note.tone === 'error' ? 'text-loss' : 'text-t2')}>{note.text}</p> : null}

      <div className="mt-5 space-y-4 text-16 leading-7 text-t1">
        {body.map((p, i) => <p key={i}>{p}</p>)}
      </div>
      {a.body_mode !== 'full' ? (
        <Notice className="mt-4">
          {body.length ? 'Questo è un estratto: il testo completo si legge sul sito della fonte.' : 'La fonte non dà il testo: si legge sul suo sito.'}
        </Notice>
      ) : null}

      {phone ? (
        <div className="mt-6">
          <p className="mb-2 text-14 text-t2">Quanto ti è utile?</p>
          {ratings}
          <div className="mt-3 flex flex-col">
            <Original url={a.url} large />
          </div>
          {note ? <p role="status" className={cx('mt-3 text-14', note.tone === 'error' ? 'text-loss' : 'text-t2')}>{note.text}</p> : null}
        </div>
      ) : null}

      {a.related_sources.length ? (
        <section className="mt-8">
          <h3 className="border-b border-line pb-2 text-14 font-semibold text-t1">Stessa notizia altrove</h3>
          <ul>
            {a.related_sources.map((r) => (
              <li key={r.id} className="flex items-baseline gap-3 border-b border-line py-2.5">
                <span className="shrink-0 text-14 font-semibold text-t1">{sourceLabel(r.source)}</span>
                <span className="min-w-0 flex-1 text-14 text-t2">{r.title}</span>
                {r.url ? (
                  <a href={r.url} target="_blank" rel="noopener noreferrer" aria-label={`Apri su ${sourceLabel(r.source)}`} title={`Apri su ${sourceLabel(r.source)}`}
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center self-center rounded text-t2 hover:bg-s3 hover:text-t1">
                    <ExternalLink size={16} aria-hidden />
                  </a>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </article>
  );
  if (!phone) return content;
  return (
    <PhoneArticle back={back} action={saved ? <SavedMark /> : <IconButton large icon={Bookmark} label="Salva la notizia" onClick={save} disabled={busy !== null} />}>
      {content}
    </PhoneArticle>
  );
}

/** Una notizia salvata: di lei restano titolo, riassunto e collegamento. */
export function SavedPane({ saved, phone, back }: { saved: Saved; phone?: boolean; back?: string }) {
  const content = (
    <article className={cx('mx-auto w-full max-w-[760px]', phone ? 'px-4 pb-6 pt-4' : 'px-10 py-8')}>
      <div className="flex flex-wrap items-baseline gap-x-3">
        <span className="text-14 font-semibold text-t1">{sourceLabel(saved.source)}</span>
        <span className="text-14 text-t3">salvata il <span className="num">{dmyHm(saved.saved_at)}</span></span>
      </div>
      <h2 className={cx('mt-2 font-semibold text-t1', phone ? 'text-20' : 'text-24')}>{saved.title}</h2>
      {saved.summary ? <p className="mt-5 text-16 leading-7 text-t1">{saved.summary}</p> : null}
      <div className={cx('mt-5', !phone && 'flex')}>
        <Original url={saved.url} large={phone} />
      </div>
    </article>
  );
  return phone ? <PhoneArticle back={back} action={<SavedMark />}>{content}</PhoneArticle> : content;
}

// ── watchlist ────────────────────────────────────────────────────────────────

type WatchlistProps = { open: boolean; onOpenChange: (open: boolean) => void; tickers: string[]; onSaved: () => void };

/** Modifica della watchlist: una finestra di dialogo vera (Esc, clic fuori, tastiera che resta dentro). */
export function WatchlistDialog({ open, onOpenChange, tickers, onSaved }: WatchlistProps) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const returnFocus = useReturnFocus(open);
  useEffect(() => {
    if (open) {
      setText(tickers.join(', '));
      setError(null);
    }
  }, [open, tickers]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const parsed = parseWatchlist(text);
    if (parsed.error) return setError(parsed.error);
    setBusy(true);
    setError(null);
    try {
      await sendJson('POST', '/api/news/watchlist', { tickers: parsed.tickers });
      onSaved();
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Errore non previsto.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim" />
        <Dialog.Content onCloseAutoFocus={returnFocus} className="fixed left-1/2 top-1/2 z-50 w-[min(520px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 rounded border border-line2 bg-s1">
          <form onSubmit={submit}>
            <div className="flex items-center gap-3 border-b border-line py-2 pl-4 pr-2">
              <Dialog.Title className="min-w-0 flex-1 text-16 font-semibold text-t1">Watchlist delle notizie</Dialog.Title>
              <Dialog.Close asChild>
                <IconButton icon={X} label="Chiudi" />
              </Dialog.Close>
            </div>
            <div className="space-y-3 p-4">
              <Dialog.Description className="text-14 text-t2">
                Le sigle che contano di più nella scelta delle notizie. Separate da virgole, al massimo 50.
              </Dialog.Description>
              <label className="block">
                <span className="mb-1 block text-12 font-medium text-t2">Sigle</span>
                <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} spellCheck={false} autoCapitalize="characters"
                  className="num block w-full resize-y rounded border border-line2 bg-bg px-3 py-2 text-14 text-t1 placeholder:text-t3" />
              </label>
              {error ? <p role="alert" className="text-14 text-loss">{error}</p> : null}
            </div>
            <div className="flex justify-end gap-2 border-t border-line p-3">
              <Dialog.Close asChild>
                <Button>Annulla</Button>
              </Dialog.Close>
              <Button type="submit" primary disabled={busy}>{busy ? 'Salvataggio' : 'Salva la watchlist'}</Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
