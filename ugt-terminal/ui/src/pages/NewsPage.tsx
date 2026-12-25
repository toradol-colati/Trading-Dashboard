import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Bookmark, Calendar, ChevronDown, Maximize2, Newspaper, Pencil, RefreshCw } from 'lucide-react';
import { Card, CardBar, Choices, Empty, Failure, IconButton, IconLink, Loading, PageBar, Tag, cx } from '../components/ui';
import { count, isoDay, localIsoDay } from '../lib/format';
import { ALL, SAVED, articlesOf, openedOf, tabsOf, useNews, type Feed } from './news/data';
import { ArticlePane, NewsRow, SavedPane, SavedRow, WatchlistDialog } from './news/parts';

// Notizie. Sul computer l'elenco sta a sinistra e l'articolo a destra, sempre insieme: non c'è un
// pannello che copre l'elenco né che si riapre da solo. L'articolo aperto è scritto nell'indirizzo
// (#/news/<giorno>/<articolo>), quindi i tasti avanti e indietro del browser funzionano e un
// articolo si può riaprire da un collegamento. Sul telefono prima l'elenco, poi l'articolo.

const articleHref = (day: string, id: string) => `#/news/${day}/${encodeURIComponent(id)}`;

/** "del 23/12" quando le notizie mostrate non sono di oggi. */
const dayNote = (day: string) => (day === localIsoDay() ? null : `del ${isoDay(day, false)}`);

// ── scheda della dashboard ───────────────────────────────────────────────────

export function NewsCard({ draggable, phone }: { draggable?: boolean; phone?: boolean }) {
  const feed = useNews(null);
  const [tab, setTab] = useState<string>(ALL);
  const data = feed.data;
  const tabs = useMemo(() => (data ? tabsOf(data).filter((t) => t.id !== SAVED) : []), [data]);
  const current = tabs.some((t) => t.id === tab) ? tab : ALL;
  const articles = data ? articlesOf(data, current) : [];
  // sul telefono la scheda non scorre al suo interno: mostra le prime e rimanda alla pagina
  const shown = phone ? articles.slice(0, 5) : articles;
  const note = data ? dayNote(data.day) : null;

  return (
    <Card label="Notizie" className={phone ? undefined : 'h-full'}>
      <CardBar
        icon={Newspaper}
        title="Notizie"
        draggable={draggable}
        meta={data ? <span>{count(data.all_selected.length, 'selezionata', 'selezionate')}{note ? ` ${note}` : ''}</span> : null}
        action={<IconLink icon={Maximize2} label="Apri le notizie a tutta pagina" href="#/news" />}
      />
      {feed.error ? (
        <Failure error={feed.error} onRetry={feed.reload} />
      ) : !data ? (
        <Loading what="Lettura delle notizie" />
      ) : (
        <>
          {/* sul telefono la scheda va subito all'elenco: sezioni e rilettura stanno nella pagina */}
          {phone ? null : (
            <div className="flex shrink-0 items-center gap-2 border-b border-line py-2 pl-3 pr-1">
              <Choices label="Sezioni delle notizie" className="flex-1" value={current} onChange={setTab}
                items={tabs.map((t) => ({ id: t.id, label: t.label }))} />
              <IconButton icon={RefreshCw} label="Rileggi le notizie" onClick={feed.reload} spinning={feed.loading} />
            </div>
          )}
          {articles.length === 0 ? (
            <Empty title="Nessuna notizia selezionata">Per il {isoDay(data.day)} nessun articolo è entrato nelle sezioni.</Empty>
          ) : (
            <div className={cx('min-h-0', !phone && 'flex-1 overflow-y-auto')}>
              {shown.map((a) => <NewsRow key={a.id} article={a} href={articleHref(data.day, a.id)} compact />)}
              {phone && articles.length > shown.length ? (
                <a href="#/news" className="flex h-11 items-center justify-center text-14 font-medium text-accent">
                  Tutte le {articles.length} notizie
                </a>
              ) : null}
            </div>
          )}
        </>
      )}
    </Card>
  );
}

// ── pagina ───────────────────────────────────────────────────────────────────

function DaySelect({ feed, onChange }: { feed: Feed; onChange: (day: string) => void }) {
  const days = feed.available_days.some((d) => d.day === feed.day) ? feed.available_days : [{ day: feed.day, count: 0 }, ...feed.available_days];
  return (
    <label className="relative inline-flex h-8 shrink-0 items-center rounded border border-line2 text-14 text-t1 hover:bg-s2 max-md:h-11">
      <span className="sr-only">Giorno delle notizie</span>
      <Calendar size={16} className="pointer-events-none absolute left-3 text-t2" aria-hidden />
      <select value={feed.day} onChange={(e) => onChange(e.target.value)}
        className="num h-full cursor-pointer appearance-none rounded bg-transparent pl-9 pr-8 text-14 text-t1">
        {days.map((d) => (
          <option key={d.day} value={d.day}>{isoDay(d.day)}</option>
        ))}
      </select>
      <ChevronDown size={16} className="pointer-events-none absolute right-2 text-t2" aria-hidden />
    </label>
  );
}

function Watchlist({ feed, onEdit }: { feed: Feed; onEdit: () => void }) {
  const first = feed.watchlist.slice(0, 5);
  const rest = feed.watchlist.length - first.length;
  return (
    <div className="flex min-w-0 items-center gap-1.5">
      <span className="shrink-0 text-14 text-t3">Watchlist</span>
      {first.map((t) => <Tag key={t}>{t}</Tag>)}
      {rest > 0 ? <span className="shrink-0 text-14 text-t3">{rest === 1 ? 'e un altro' : `e altri ${rest}`}</span> : null}
      <IconButton icon={Pencil} label="Modifica la watchlist" onClick={onEdit} />
    </div>
  );
}

type PageProps = { day: string | null; id: string | null; phone: boolean; go: (path: string, opts?: { replace?: boolean }) => void };

export function NewsPage({ day: asked, id, phone, go }: PageProps) {
  // un giorno scritto male nell'indirizzo non arriva all'API: si mostrano le notizie più recenti
  const day = asked && /^\d{4}-\d{2}-\d{2}$/.test(asked) ? asked : null;
  useEffect(() => {
    if (asked && !day) go('news', { replace: true });
  }, [asked, day, go]);
  const feed = useNews(day);
  const [tab, setTab] = useState<string>(ALL);
  const [editing, setEditing] = useState(false);
  const data = feed.data;
  const tabs = useMemo(() => (data ? tabsOf(data) : []), [data]);
  const current = tabs.some((t) => t.id === tab) ? tab : ALL;
  // sul telefono l'articolo si apre solo se è nell'indirizzo; sul computer, senza indirizzo, è il primo dell'elenco
  const opened = data ? openedOf(data, current, id, !phone) : null;
  const openedId = opened ? (opened.kind === 'article' ? opened.article.id : opened.saved.id) : null;

  // un indirizzo che porta a un articolo che non c'è più viene corretto al suo posto nella cronologia,
  // così "indietro" non ci torna
  useEffect(() => {
    if (data && id && openedId !== id) go(`news/${data.day}`, { replace: true });
  }, [data, id, openedId, go]);

  // Sul telefono l'elenco lascia il posto all'articolo e poi torna: riprende dal punto in cui era,
  // finché giorno e sezione sono gli stessi.
  const listTop = useRef(0);
  const listKey = `${data?.day ?? ''}|${current}`;
  const keptKey = useRef(listKey);
  if (keptKey.current !== listKey) { keptKey.current = listKey; listTop.current = 0; }
  const listRef = useCallback((el: HTMLDivElement | null) => { if (el) el.scrollTop = listTop.current; }, []);

  const changeTab = (next: string) => {
    setTab(next);
    if (data && id) go(`news/${data.day}`);
  };

  const list = data ? (
    current === SAVED ? (
      data.archive.length === 0 ? (
        <Empty title="Nessuna notizia salvata" icon={Bookmark}>Il tasto Salva di un articolo lo mette qui.</Empty>
      ) : (
        data.archive.map((s) => <SavedRow key={s.id} saved={s} href={articleHref(data.day, s.id)} selected={s.id === openedId} />)
      )
    ) : articlesOf(data, current).length === 0 ? (
      <Empty title="Nessuna notizia selezionata">Per il {isoDay(data.day)} nessun articolo è entrato nelle sezioni.</Empty>
    ) : (
      articlesOf(data, current).map((a) => <NewsRow key={a.id} article={a} href={articleHref(data.day, a.id)} selected={a.id === openedId} />)
    )
  ) : null;

  const pane = opened ? (
    opened.kind === 'article' ? (
      <ArticlePane article={opened.article} tab={current} phone={phone} back={data ? `#/news/${data.day}` : undefined} onChanged={feed.reload} />
    ) : (
      <SavedPane saved={opened.saved} phone={phone} back={data ? `#/news/${data.day}` : undefined} />
    )
  ) : null;

  const tabsRow = data ? (
    <Choices label="Sezioni delle notizie" value={current} onChange={changeTab} large={phone}
      items={tabs.map((t) => ({ id: t.id, label: t.label, count: t.count }))} />
  ) : null;

  // ── telefono: l'elenco, oppure l'articolo con il ritorno all'elenco ──
  if (phone) {
    // l'articolo porta la sua barra: ritorno all'elenco e salvataggio
    if (id && pane && data) return pane;
    return (
      <div className="flex h-full flex-col">
        {feed.error ? (
          <Failure error={feed.error} onRetry={feed.reload} />
        ) : !data ? (
          <Loading what="Lettura delle notizie" />
        ) : (
          <>
            <div className="flex shrink-0 items-center gap-2 border-b border-line px-3 py-2">
              <h1 className="text-16 font-semibold text-t1">Notizie</h1>
              <DaySelect feed={data} onChange={(d) => go(`news/${d}`)} />
              <span className="ml-auto" />
              <IconButton icon={Pencil} label="Modifica la watchlist" onClick={() => setEditing(true)} large />
              <IconButton icon={RefreshCw} label="Rileggi le notizie" onClick={feed.reload} spinning={feed.loading} large />
            </div>
            <div className="shrink-0 border-b border-line px-2 py-1.5">{tabsRow}</div>
            <div ref={listRef} onScroll={(e) => { listTop.current = e.currentTarget.scrollTop; }} className="min-h-0 flex-1 overflow-y-auto">{list}</div>
            <WatchlistDialog open={editing} onOpenChange={setEditing} tickers={data.watchlist} onSaved={feed.reload} />
          </>
        )}
      </div>
    );
  }

  // ── computer: elenco e articolo fianco a fianco ──
  return (
    <div className="flex h-full flex-col">
      <PageBar back="#/" backLabel="Dashboard" title="Notizie"
        right={data ? (
          <>
            <Watchlist feed={data} onEdit={() => setEditing(true)} />
            <IconButton icon={RefreshCw} label="Rileggi le notizie" onClick={feed.reload} spinning={feed.loading} />
          </>
        ) : null}>
        {data ? <DaySelect feed={data} onChange={(d) => go(`news/${d}`)} /> : null}
      </PageBar>
      {data ? <div className="shrink-0 border-b border-line px-3 py-1.5">{tabsRow}</div> : null}
      {feed.error ? (
        <Failure error={feed.error} onRetry={feed.reload} />
      ) : !data ? (
        <Loading what="Lettura delle notizie" />
      ) : (
        <div className="flex min-h-0 flex-1">
          {pane ? (
            <>
              <div className="flex w-[39%] min-w-[340px] max-w-[560px] shrink-0 flex-col overflow-y-auto border-r border-line bg-s1" aria-label="Elenco delle notizie">
                {list}
              </div>
              <div key={openedId} className="min-w-0 flex-1 overflow-y-auto">{pane}</div>
            </>
          ) : (
            // senza articoli non c'è niente da affiancare: il motivo sta al centro della pagina
            <div className="min-w-0 flex-1 overflow-y-auto">{list}</div>
          )}
          <WatchlistDialog open={editing} onOpenChange={setEditing} tickers={data.watchlist} onSaved={feed.reload} />
        </div>
      )}
    </div>
  );
}
