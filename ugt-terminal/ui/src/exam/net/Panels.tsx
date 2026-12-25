import { useState, type FormEvent, type ReactNode } from 'react';
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, FilePlus2, ListPlus, Loader, Mail, Pencil, Plus, Trash2, Upload, type LucideIcon } from 'lucide-react';
import { Button, IconButton, cx } from '../../components/ui';
import { useIsMobile } from '../../hooks/useIsMobile';
import { ND, typed, typedNumber } from '../../lib/format';
import { when } from '../data';
import { Panel, Notice, Loading, Quiet, T, TableBox } from '../ui';
import { grouped } from './Blocks';
import { fileBase64, useInputList, useSettings, type Item } from './api';

// Inserimenti a mano dei progetti: posizioni (NA 1), ETF candidati e versamento (NA 1), file degli
// emittenti e indirizzo per la SEC (NA 1), file di legami (NA 2), previsioni lette (SMWA 1), token da seguire (SMWA 3).
// Ogni voce resta sul server, con lo storico delle modifiche; una voce rimossa viene solo segnata come rimossa.

// secContact: il servizio ha un indirizzo da dichiarare alla SEC (null finché lo stato non è letto)
export type PanelProps = { onChanged: (kind: string, version: number) => void; secContact?: boolean | null };

// sul telefono campi e tasti dei moduli sono alti quanto serve a un dito
const TALL = 'h-9 max-md:h-11';
const input = cx(TALL, 'w-full min-w-0 rounded border border-line bg-bg px-2 text-14 text-t1 placeholder:text-t3 focus:border-accent');

const Field = ({ label, children, className }: { label: string; children: ReactNode; className?: string }) => (
  <label className={cx('flex min-w-0 flex-col gap-1', className)}>
    <span className="text-12 text-t2">{label}</span>
    {children}
  </label>
);

/** Il tasto che invia un modulo: gira mentre il server risponde. */
/** `missing` dice che cosa manca per poter inviare: il tasto resta spento e lo spiega al passaggio del mouse. */
const Submit = ({ busy, missing, primary, icon, children }: { busy: boolean; missing?: string | false; primary?: boolean; icon?: LucideIcon; children: ReactNode }) => (
  <Button type="submit" primary={primary} disabled={busy || !!missing} title={missing || undefined} className={TALL} icon={busy ? undefined : icon}>
    {busy ? <Loader size={16} className="animate-spin" aria-label="Invio in corso" /> : children}
  </Button>
);

const RowActions = ({ onEdit, onRemove, busy, what }: { onEdit?: () => void; onRemove: () => void; busy: boolean; what: string }) => {
  const [ask, setAsk] = useState(false);
  if (ask) {
    return (
      <span className="inline-flex items-center gap-2 text-14">
        <span className="text-warn">Rimuovere?</span>
        <Button disabled={busy} onClick={() => { setAsk(false); onRemove(); }}>Sì</Button>
        <Button onClick={() => setAsk(false)}>No</Button>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1">
      {onEdit && <IconButton icon={Pencil} label={`Modifica ${what}`} onClick={onEdit} />}
      <IconButton icon={Trash2} label={`Rimuovi ${what}`} onClick={() => setAsk(true)} />
    </span>
  );
};

/** Una sigla aggiunta a mano, con il tasto per toglierla. */
const Chip = ({ label, busy, onRemove }: { label: string; busy: boolean; onRemove: () => void }) => (
  <span className="num inline-flex h-8 items-center gap-1 rounded border border-line pl-2 text-14 font-medium text-t1">
    {label}
    <IconButton icon={Trash2} label={`Rimuovi ${label}`} disabled={busy} onClick={onRemove} />
  </span>
);

const number = typedNumber;
const text = (v: unknown) => (typeof v === 'string' ? v : '');

// --------------------------------------------------------------------------------------------
// NA 1 · posizioni
// --------------------------------------------------------------------------------------------
type Position = Item & { symbol: string; kind: string; quantity?: number; value_eur?: number; broker?: string; name?: string; note?: string };
const KINDS = [['etf', 'ETF'], ['stock', 'Azione'], ['crypto', 'Cripto'], ['other', 'Altro']] as const;
const KIND_LABEL: Record<string, string> = Object.fromEntries(KINDS);
const EMPTY_POSITION = { symbol: '', kind: 'etf', mode: 'quantity', amount: '', broker: '', note: '' };

export const PositionsPanel = ({ onChanged }: PanelProps) => {
  const { list, busy, error, add, update, remove } = useInputList<Position>('positions');
  const [form, setForm] = useState(EMPTY_POSITION);
  const [editing, setEditing] = useState<string | null>(null);
  const [local, setLocal] = useState<string | null>(null);
  const set = (k: keyof typeof EMPTY_POSITION) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const amount = number(form.amount);
    if (!form.symbol.trim()) return setLocal('Manca la sigla.');
    if (!(amount > 0)) return setLocal(form.mode === 'quantity' ? 'La quantità deve essere un numero maggiore di zero.' : 'Il valore deve essere un numero maggiore di zero.');
    setLocal(null);
    const body = {
      symbol: form.symbol.trim(), kind: form.kind, broker: form.broker.trim(), note: form.note.trim() || undefined,
      ...(form.mode === 'quantity' ? { quantity: amount } : { value_eur: amount }),
    };
    const version = editing ? await update(editing, body) : await add(body);
    if (version !== null) { setForm(EMPTY_POSITION); setEditing(null); onChanged('positions', version); }
  };
  const edit = (p: Position) => {
    setEditing(p.id);
    setForm({
      symbol: p.symbol, kind: p.kind, mode: p.value_eur !== undefined ? 'value' : 'quantity',
      amount: typed(p.value_eur ?? p.quantity), broker: text(p.broker), note: text(p.note),
    });
  };

  return (
    <Panel title="Posizioni inserite a mano" icon={ListPlus}
      note={<>Sigla come su Yahoo Finance, con il suffisso della borsa: VWCE.DE, CSPX.L, SWDA.MI, AAPL. Per le cripto la sigla semplice (BTC, ETH).
        Con la quantità il valore si aggiorna ogni notte all'ultimo prezzo; con il valore in euro resta quello scritto. Le posizioni restano sul
        server, non nel repository. Dopo una modifica il ricalcolo parte entro un paio di minuti.</>}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="flex flex-col gap-3">
          {list.items.length === 0 ? (
            <Quiet>Nessuna posizione inserita: senza posizioni la scheda non ha un portafoglio da aprire.</Quiet>
          ) : (
            <TableBox>
              <table className={T.table}>
                <thead>
                  <tr className={T.head}>
                    <th className={T.th}>Sigla</th><th className={cx(T.th, 'max-md:hidden')}>Tipo</th>
                    <th className={cx(T.th, T.right)}>Quantità</th><th className={cx(T.th, T.right)}>Valore scritto</th>
                    <th className={T.th}>Broker</th><th className={cx(T.th, 'max-md:hidden')}>Nota</th><th />
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((p) => (
                    <tr key={p.id} className={cx(T.row, editing === p.id && 'bg-accent-bg')}>
                      <td className={cx(T.first, 'num')}>{p.symbol}</td>
                      <td className={cx(T.td, 'max-md:hidden')}>{KIND_LABEL[p.kind] || p.kind}</td>
                      <td className={T.n}>{typeof p.quantity === 'number' ? grouped(p.quantity, p.quantity % 1 ? 4 : 0) : <span className="text-t3">{ND}</span>}</td>
                      <td className={T.n}>{typeof p.value_eur === 'number' ? `${grouped(p.value_eur, 0)}\u00a0€` : <span className="text-t3">{ND}</span>}</td>
                      <td className={T.td}>{text(p.broker) || <span className="text-t3">{ND}</span>}</td>
                      <td className={cx(T.td, 'max-md:hidden')}>{text(p.note)}</td>
                      <td className="py-1 text-right"><RowActions busy={busy} what={p.symbol} onEdit={() => edit(p)}
                        onRemove={async () => { const v = await remove(p.id); if (v !== null) onChanged('positions', v); }} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
          )}
          <form onSubmit={submit} className="grid grid-cols-[1.2fr_0.9fr_1fr_1fr_1fr_1.6fr_auto] items-end gap-2 max-lg:grid-cols-2">
            <Field label="Sigla"><input className={cx(input, 'num')} value={form.symbol} onChange={set('symbol')} placeholder="VWCE.DE" maxLength={24} autoCapitalize="characters" /></Field>
            <Field label="Tipo">
              <select className={input} value={form.kind} onChange={set('kind')}>{KINDS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
            </Field>
            <Field label="Si inserisce">
              <select className={input} value={form.mode} onChange={set('mode')}><option value="quantity">Quantità</option><option value="value">Valore in euro</option></select>
            </Field>
            <Field label={form.mode === 'quantity' ? 'Quantità' : 'Valore (€)'}><input className={cx(input, 'num')} value={form.amount} onChange={set('amount')} inputMode="decimal" placeholder="0" /></Field>
            <Field label="Broker"><input className={input} value={form.broker} onChange={set('broker')} maxLength={40} placeholder="facoltativo" /></Field>
            <Field label="Nota"><input className={input} value={form.note} onChange={set('note')} maxLength={200} placeholder="facoltativa" /></Field>
            <div className="flex gap-2">
              <Submit busy={busy} primary icon={editing ? undefined : Plus}>{editing ? 'Salva' : 'Aggiungi'}</Submit>
              {editing && <Button className={TALL} onClick={() => { setEditing(null); setForm(EMPTY_POSITION); }}>Annulla</Button>}
            </div>
          </form>
          {(local || error) && <Notice tone="error" text={local || error} />}
        </div>
      )}
    </Panel>
  );
};

// --------------------------------------------------------------------------------------------
// NA 1 · ETF candidati e importo del prossimo versamento
// --------------------------------------------------------------------------------------------
type Candidate = Item & { symbol: string; name?: string };

export const CandidatesPanel = ({ onChanged }: PanelProps) => {
  const { list, busy, error, add, remove } = useInputList<Candidate>('candidates');
  const settings = useSettings();
  const [symbol, setSymbol] = useState('');
  const [amount, setAmount] = useState<string | null>(null);
  const shownAmount = amount ?? typed(settings.values?.contribution_eur);

  return (
    <Panel title="ETF candidati al prossimo versamento" icon={ListPlus}
      note={<>Sigla come su Yahoo Finance (VWCE.DE, EIMI.L) o di un ETF americano (VT, IEMG). La scheda confronta i candidati con il portafoglio di
        oggi: quanto di ciascuno finisce in società non ancora possedute e come cambia la concentrazione dopo il versamento.</>}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap gap-1.5">
            {list.items.length === 0 && <Quiet>Nessun candidato: si confrontano gli ETF già in portafoglio.</Quiet>}
            {list.items.map((c) => (
              <Chip key={c.id} label={c.symbol} busy={busy}
                onRemove={async () => { const v = await remove(c.id); if (v !== null) onChanged('candidates', v); }} />
            ))}
          </div>
          <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
            <form className="flex items-end gap-2" onSubmit={async (e) => {
              e.preventDefault();
              if (!symbol.trim()) return;
              const v = await add({ symbol: symbol.trim() });
              if (v !== null) { setSymbol(''); onChanged('candidates', v); }
            }}>
              <Field label="Nuovo candidato" className="w-40"><input className={cx(input, 'num')} value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="EIMI.L" maxLength={24} /></Field>
              <Submit busy={busy} missing={!symbol.trim() && 'Scrivi prima il simbolo del candidato'} primary icon={Plus}>Aggiungi</Submit>
            </form>
            <form className="flex items-end gap-2" onSubmit={async (e) => {
              e.preventDefault();
              const x = number(shownAmount);
              if (!(x >= 0)) return;
              const v = await settings.save({ contribution_eur: x });
              if (v !== null) { setAmount(null); onChanged('settings', v); }
            }}>
              <Field label="Versamento (€)" className="w-36"><input className={cx(input, 'num')} value={shownAmount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" placeholder="500" /></Field>
              <Submit busy={settings.busy} missing={amount === null && 'Cambia prima la cifra del versamento'}>Salva</Submit>
            </form>
          </div>
          {(error || settings.error) && <Notice tone="error" text={error || settings.error} />}
        </div>
      )}
    </Panel>
  );
};

// --------------------------------------------------------------------------------------------
// NA 1 · file con la composizione di un ETF, scaricato dal sito dell'emittente
// --------------------------------------------------------------------------------------------
type Stored = Item & { purpose: string; target?: string; filename: string; size: number };
const MAX_FILE = 700_000;

// Un file caricato per uno scopo: la composizione di un ETF (NA 1, con la sigla dell'ETF) o una tabella di legami (NA 2).
const FileUpload = ({ purpose, title, note, withTarget, tooLarge, primary, onChanged }: PanelProps & {
  purpose: 'na1_holdings' | 'na2_links'; title: string; note: ReactNode; withTarget: boolean; tooLarge: string; primary?: boolean;
}) => {
  const { list, busy, error, add, remove } = useInputList<Stored>('files');
  const [target, setTarget] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [local, setLocal] = useState<string | null>(null);
  const [key, setKey] = useState(0);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (withTarget && !target.trim()) return setLocal("Manca la sigla dell'ETF a cui il file si riferisce.");
    if (!file) return setLocal('Manca il file.');
    if (file.size > MAX_FILE) return setLocal(`File troppo grande (${grouped(file.size / 1000)} kB, massimo 700 kB): ${tooLarge}`);
    if (!/\.(csv|xlsx|txt|tsv)$/i.test(file.name)) return setLocal('Formato non accettato: servono file CSV o XLSX.');
    setLocal(null);
    let content: string;
    try { content = await fileBase64(file); } catch { return setLocal('File non leggibile.'); }
    const v = await add({ purpose, ...(withTarget ? { target: target.trim() } : {}), filename: file.name, content_base64: content });
    if (v !== null) { setFile(null); setTarget(''); setKey(key + 1); onChanged('files', v); }
  };
  const items = list.state === 'ok' ? list.items.filter((f) => f.purpose === purpose) : [];

  return (
    <Panel title={title} icon={FilePlus2} note={note}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="flex flex-col gap-3">
          {items.length > 0 && (
            <ul className="text-14">
              {items.map((f) => (
                <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line py-1">
                  {withTarget && <b className="num font-semibold text-t1">{f.target}</b>}
                  <span className={cx('break-all', withTarget ? 'text-t2' : 'font-semibold text-t1')}>{f.filename}</span>
                  <span className="text-12 text-t3">{f.size < 1000 ? 'meno di 1' : grouped(f.size / 1000)} kB · {when(f.created_at)}</span>
                  <span className="ml-auto"><RowActions busy={busy} what={f.filename} onRemove={async () => { const v = await remove(f.id); if (v !== null) onChanged('files', v); }} /></span>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
            {withTarget && (
              <Field label="ETF" className="w-36"><input className={cx(input, 'num')} value={target} onChange={(e) => setTarget(e.target.value)} placeholder="SWDA.MI" maxLength={24} /></Field>
            )}
            <Field label="File" className="w-80 max-w-full">
              <input key={key} type="file" accept=".csv,.xlsx,.txt,.tsv" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="h-9 text-14 text-t2 file:mr-3 file:h-9 file:cursor-pointer max-md:h-11 max-md:file:h-11 file:rounded file:border file:border-solid file:border-line2 file:bg-transparent file:px-3 file:text-14 file:font-medium file:text-t1" />
            </Field>
            <Submit busy={busy} primary={primary} icon={Upload}>Carica</Submit>
          </form>
          {(local || error) && <Notice tone="error" text={local || error} />}
        </div>
      )}
    </Panel>
  );
};

const FilesPanel = ({ onChanged }: PanelProps) => (
  <FileUpload purpose="na1_holdings" withTarget onChanged={onChanged} title="Composizione caricata a mano"
    tooLarge="salvarlo in formato CSV con le sole colonne nome, ISIN e peso."
    note={<>Per un ETF che la SEC non copre: il file con la composizione scaricato dal sito dell'emittente (CSV o XLSX, fino a 700 kB). Le colonne
      di nome, ISIN, sigla e peso vengono riconosciute da sole; l'esito della lettura compare nella tabella dei controlli qui sotto. Un nuovo file
      per lo stesso ETF sostituisce il precedente.</>} />
);

// --------------------------------------------------------------------------------------------
// NA 1 e NA 2 · indirizzo dichiarato alla SEC
// --------------------------------------------------------------------------------------------
// La SEC risponde alle letture automatiche solo se chi legge dichiara un indirizzo. Si scrive qui una volta: resta nel
// volume degli inserimenti, il servizio lo mette nelle richieste alla SEC e la pagina non lo rilegge mai intero.
const SecContactPanel = ({ onChanged, secContact }: PanelProps) => {
  const settings = useSettings();
  const [email, setEmail] = useState('');
  const hint = settings.values?.sec_contact_hint;
  const set = async (value: string) => {
    const v = await settings.save({ sec_contact_email: value });
    if (v !== null) { setEmail(''); onChanged('settings', v); }
  };

  return (
    <Panel title="Indirizzo dichiarato alla SEC" icon={Mail}
      note={<>La SEC risponde alle letture automatiche dei suoi archivi solo se chi legge dichiara un indirizzo email. Serve per la composizione
        dei fondi (NA 1) e per i bilanci annuali (NA 2). L'indirizzo resta sul server e viene inviato soltanto alla SEC; questa pagina ne mostra
        l'iniziale e il dominio.</>}>
      {settings.values === null && (settings.error ? <Notice tone="error" text={settings.error} /> : <Loading />)}
      {settings.values !== null && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-14">
            {hint ? (
              <>
                <span className="text-t2">Impostato:</span>
                <b className="break-all font-semibold text-t1">{hint}</b>
                <RowActions busy={settings.busy} what="l'indirizzo" onRemove={() => set('')} />
              </>
            ) : secContact ? (
              <span className="text-t2">Nessun indirizzo scritto qui: il servizio usa quello impostato sul server.</span>
            ) : (
              <span className="text-warn">Non impostato: i passi che leggono la SEC si fermano e lo dicono.</span>
            )}
          </div>
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (email.trim()) set(email.trim()); }}>
            <Field label={hint ? 'Nuovo indirizzo' : 'Indirizzo email'} className="w-80 max-w-full">
              <input className={input} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nome@esempio.it"
                maxLength={120} autoComplete="off" autoCapitalize="none" spellCheck={false} />
            </Field>
            <Submit busy={settings.busy} missing={!email.trim() && "Scrivi prima l'indirizzo"} primary={!hint && !secContact}>Salva</Submit>
          </form>
          {settings.error && <Notice tone="error" text={settings.error} />}
        </div>
      )}
    </Panel>
  );
};

/** Scheda Controllo di NA 1: l'indirizzo per la SEC e i file caricati a mano. */
export const ControlPanel = (p: PanelProps) => (
  <div className="flex flex-col gap-4">
    <SecContactPanel {...p} />
    <FilesPanel {...p} />
  </div>
);

// --------------------------------------------------------------------------------------------
// NA 2 · legami aggiunti con un file
// --------------------------------------------------------------------------------------------
export const LinksPanel = ({ onChanged }: PanelProps) => (
  <FileUpload purpose="na2_links" withTarget={false} primary onChanged={onChanged} title="Legami aggiunti a mano"
    tooLarge="dividerlo in più file."
    note={<>Per un legame che nessun bilancio dichiara: un file CSV o XLSX (fino a 700 kB) con una riga di intestazione <b>source, target, type</b> e,
      se serve, <b>note</b>; poi una riga per legame, con i ticker come li scrive UGT e il tipo customer, supplier o competitor. I file si sommano:
      per correggerne uno, rimuoverlo e caricarlo di nuovo. L'esito della lettura compare nella tabella dei file qui sotto.</>} />
);

// --------------------------------------------------------------------------------------------
// SMWA 1 · registro delle previsioni lette
// --------------------------------------------------------------------------------------------
type Forecast = Item & {
  author: string; platform?: string; source?: string; asset: string; direction: 'up' | 'down'; horizon_days: number;
  said_at: string; url?: string; note?: string;
};
const HORIZONS = [1, 5, 20, 60];
const PLATFORMS = ['YouTube', 'X', 'Telegram', 'Reddit', 'StockTwits', 'Newsletter', 'Altro'];
const EMPTY_FORECAST = { author: '', platform: 'YouTube', asset: '', direction: 'up', horizon: '5', said: '', source: '', url: '', note: '' };

export const ForecastsPanel = ({ onChanged }: PanelProps) => {
  const { list, busy, error, add, remove } = useInputList<Forecast>('forecasts');
  const [form, setForm] = useState(EMPTY_FORECAST);
  const [local, setLocal] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  // sul telefono il modulo è lungo: resta chiuso dietro il suo tasto finché non serve
  const phone = useIsMobile();
  const [writing, setWriting] = useState(false);
  const set = (k: keyof typeof EMPTY_FORECAST) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const items = list.state === 'ok' ? list.items.slice().sort((a, b) => (a.created_at < b.created_at ? 1 : -1)) : [];
  const authors = [...new Set(items.map((f) => f.author))].sort();
  const assets = [...new Set(['BTC', 'ETH', 'SOL', 'SUI', 'NASDAQ', 'SPX', 'DXY', 'EURUSD', 'GOLD', ...items.map((f) => f.asset)])];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const horizon = Math.round(number(form.horizon));
    if (!form.author.trim()) return setLocal("Manca l'autore.");
    if (!form.asset.trim()) return setLocal("Manca l'asset.");
    if (!(horizon >= 1 && horizon <= 365)) return setLocal("L'orizzonte va da 1 a 365 giorni.");
    let said: string | undefined;
    if (form.said) {
      const t = new Date(form.said);
      if (Number.isNaN(t.getTime())) return setLocal('Data non valida.');
      if (t.getTime() > Date.now() + 60_000) return setLocal('La data della previsione non può essere nel futuro.');
      if (t.getTime() < Date.UTC(2000, 0, 1)) return setLocal("La data della previsione non può essere prima del 2000: l'anno va scritto con quattro cifre.");
      said = t.toISOString();
    }
    if (form.url.trim() && !/^https?:\/\/\S+$/i.test(form.url.trim())) return setLocal("Il link deve iniziare con http:// o https://.");
    setLocal(null);
    const v = await add({
      author: form.author.trim(), platform: form.platform, asset: form.asset.trim(), direction: form.direction, horizon_days: horizon,
      said_at: said, source: form.source.trim() || undefined, url: form.url.trim() || undefined, note: form.note.trim() || undefined,
    });
    if (v !== null) { setForm({ ...EMPTY_FORECAST, author: form.author, platform: form.platform }); onChanged('forecasts', v); }
  };

  const formShown = !phone || writing;
  return (
    // sul telefono la spiegazione dei campi compare insieme ai campi: prima c'è solo il tasto, poi i risultati
    <Panel title="Nuova previsione letta" icon={ListPlus}
      note={formShown ? <>Data e prezzo d'ingresso si registrano da soli: vale la prima chiusura successiva al momento della previsione. Il punteggio usa solo
        prezzi venuti dopo la registrazione: una previsione scritta qui quando il suo prezzo d'ingresso c'era già vale dalla registrazione in poi
        e, se era passata più di metà del suo orizzonte, resta fuori dal punteggio. In «Ripete la fonte» va il nome di chi ha detto la stessa cosa
        per primo: le previsioni che ripetono la stessa fonte contano una volta sola.</> : undefined}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="flex flex-col gap-3">
          {!formShown && <Button primary large icon={Plus} className="w-full" onClick={() => setWriting(true)}>Aggiungi una previsione letta</Button>}
          {formShown && (
          <form onSubmit={submit} className="grid grid-cols-6 items-end gap-2 max-lg:grid-cols-2">
            <Field label="Autore">
              <input className={input} value={form.author} onChange={set('author')} list="smwa1-authors" maxLength={60} placeholder="nome o canale" />
              <datalist id="smwa1-authors">{authors.map((a) => <option key={a} value={a} />)}</datalist>
            </Field>
            <Field label="Dove">
              <select className={input} value={form.platform} onChange={set('platform')}>{PLATFORMS.map((p) => <option key={p} value={p}>{p}</option>)}</select>
            </Field>
            <Field label="Asset">
              <input className={cx(input, 'num')} value={form.asset} onChange={set('asset')} list="smwa1-assets" maxLength={24} placeholder="BTC, NVDA, SPX" />
              <datalist id="smwa1-assets">{assets.map((a) => <option key={a} value={a} />)}</datalist>
            </Field>
            {/* gruppi di tasti, non campi: l'etichetta non è una <label>, che passerebbe il tocco al primo tasto */}
            <div role="group" aria-label="Direzione" className="flex min-w-0 flex-col gap-1">
              <span className="text-12 text-t2">Direzione</span>
              <div className="flex gap-1">
                {([['up', 'Su', ArrowUp], ['down', 'Giù', ArrowDown]] as const).map(([id, label, icon]) => (
                  <Button key={id} icon={icon} pressed={form.direction === id} className={cx(TALL, 'flex-1 px-2')} onClick={() => setForm({ ...form, direction: id })}>{label}</Button>
                ))}
              </div>
            </div>
            <div role="group" aria-label="Orizzonte in giorni" className="flex min-w-0 flex-col gap-1">
              <span className="text-12 text-t2">Orizzonte (giorni)</span>
              <div className="flex gap-1">
                {HORIZONS.map((h) => (
                  <Button key={h} pressed={form.horizon === String(h)} className={cx(TALL, 'num flex-1 px-1')} onClick={() => setForm({ ...form, horizon: String(h) })}>{h}</Button>
                ))}
              </div>
            </div>
            <Field label="Detta il (vuoto: adesso)"><input type="datetime-local" className={input} value={form.said} onChange={set('said')} /></Field>
            <Field label="Ripete la fonte" className="col-span-2 max-lg:col-span-1"><input className={input} value={form.source} onChange={set('source')} maxLength={120} placeholder="facoltativo" /></Field>
            <Field label="Link" className="col-span-2 max-lg:col-span-1"><input className={input} value={form.url} onChange={set('url')} maxLength={300} placeholder="facoltativo" /></Field>
            <Field label="Nota"><input className={input} value={form.note} onChange={set('note')} maxLength={300} placeholder="facoltativa" /></Field>
            <Submit busy={busy} primary>Registra</Submit>
          </form>
          )}
          {(local || error) && <Notice tone="error" text={local || error} />}
          {items.length > 0 && (
            <div className="text-14">
              <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="inline-flex min-h-[32px] items-center gap-1.5 rounded text-left text-t2 hover:text-t1">
                {open ? <ChevronDown size={16} aria-hidden /> : <ChevronRight size={16} aria-hidden />} Voci del registro ({items.length}): rimuovere una voce sbagliata
              </button>
              {open && (
                <ul className="mt-1">
                  {items.slice(0, 200).map((f) => (
                    <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line py-1">
                      <span className="num whitespace-nowrap text-12 text-t3">{when(f.said_at)}</span>
                      <b className="font-semibold text-t1">{f.author}</b>
                      <span className="inline-flex items-center gap-1 text-t2">
                        <span className="num">{f.asset}</span>
                        {f.direction === 'up' ? <ArrowUp size={14} aria-hidden /> : <ArrowDown size={14} aria-hidden />}
                        {f.direction === 'up' ? 'su' : 'giù'} a {f.horizon_days} g
                      </span>
                      <span className="ml-auto"><RowActions busy={busy} what="la voce" onRemove={async () => { const v = await remove(f.id); if (v !== null) onChanged('forecasts', v); }} /></span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </Panel>
  );
};

// --------------------------------------------------------------------------------------------
// SMWA 3 · token da seguire
// --------------------------------------------------------------------------------------------
type Token = Item & { symbol: string; note?: string };

export const TokensPanel = ({ onChanged }: PanelProps) => {
  const { list, busy, error, add, remove } = useInputList<Token>('tokens');
  const [symbol, setSymbol] = useState('');

  return (
    <Panel title="Token da seguire" icon={ListPlus}
      note={<>Sigla del token come su Binance (PEPE, WIF). I token della watchlist delle notizie e le cripto tra le posizioni sono già seguiti:
        qui si aggiungono gli altri. Di ogni token seguito la scheda legge ogni notte i prezzi al minuto degli ultimi 30 giorni.</>}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap gap-1.5">
            {list.items.length === 0 && <Quiet>Nessun token aggiunto a mano.</Quiet>}
            {list.items.map((t) => (
              <Chip key={t.id} label={t.symbol} busy={busy}
                onRemove={async () => { const v = await remove(t.id); if (v !== null) onChanged('tokens', v); }} />
            ))}
          </div>
          <form className="flex items-end gap-2" onSubmit={async (e) => {
            e.preventDefault();
            if (!symbol.trim()) return;
            const v = await add({ symbol: symbol.trim() });
            if (v !== null) { setSymbol(''); onChanged('tokens', v); }
          }}>
            <Field label="Nuovo token" className="w-40"><input className={cx(input, 'num')} value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="PEPE" maxLength={24} /></Field>
            <Submit busy={busy} missing={!symbol.trim() && 'Scrivi prima il simbolo del token'} primary icon={Plus}>Aggiungi</Submit>
          </form>
          {error && <Notice tone="error" text={error} />}
        </div>
      )}
    </Panel>
  );
};
