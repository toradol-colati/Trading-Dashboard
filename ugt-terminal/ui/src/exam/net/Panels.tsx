import { useState, type FormEvent, type ReactNode } from 'react';
import { clsx } from 'clsx';
import { ChevronDown, ChevronRight, Loader2, Pencil, Trash2, Upload } from 'lucide-react';
import { when } from '../data';
import { Panel, Notice, Loading } from '../ui';
import { grouped } from './Blocks';
import { fileBase64, useInputList, useSettings, type Item } from './api';

// Inserimenti a mano dei progetti: posizioni (NA 1), ETF candidati e versamento (NA 1), file degli
// emittenti e indirizzo per la SEC (NA 1), file di legami (NA 2), previsioni lette (SMWA 1), token da seguire (SMWA 3).
// Ogni voce resta sul server, con lo storico delle modifiche; una voce rimossa viene solo segnata come rimossa.

// secContact: il servizio ha un indirizzo da dichiarare alla SEC (null finché lo stato non è letto)
export type PanelProps = { onChanged: (kind: string, version: number) => void; secContact?: boolean | null };

const input = 'bg-black/40 border border-white/10 px-2 py-1.5 text-[12px] text-white placeholder:text-[#555] outline-none focus:border-neoGreen/50 min-w-0 w-full';
const button = 'border border-neoGreen/50 bg-neoGreen/10 px-3 py-1.5 text-[10px] font-bold uppercase tracking-widest text-neoGreen hover:bg-neoGreen/20 disabled:opacity-40 disabled:cursor-not-allowed whitespace-nowrap';
const ghost = 'border border-white/15 px-3 py-1.5 text-[10px] font-bold uppercase tracking-widest text-[#bdbdbd] hover:border-white/40 hover:text-white whitespace-nowrap';

const Field = ({ label, children, className }: { label: string; children: ReactNode; className?: string }) => (
  <label className={clsx('flex flex-col gap-1 min-w-0', className)}>
    <span className="text-[9px] font-bold uppercase tracking-[0.2em] text-[#606060]">{label}</span>
    {children}
  </label>
);

const RowActions = ({ onEdit, onRemove, busy }: { onEdit?: () => void; onRemove: () => void; busy: boolean }) => {
  const [ask, setAsk] = useState(false);
  if (ask) {
    return (
      <span className="inline-flex items-center gap-2 text-[10px]">
        <span className="text-[#e8cf8a]">Rimuovere?</span>
        <button type="button" disabled={busy} onClick={() => { setAsk(false); onRemove(); }} className="font-bold text-[#ff3e3e] hover:text-white uppercase">Sì</button>
        <button type="button" onClick={() => setAsk(false)} className="font-bold text-[#8a8a8a] hover:text-white uppercase">No</button>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-3">
      {onEdit && <button type="button" title="Modifica" aria-label="Modifica" onClick={onEdit} className="text-[#8a8a8a] hover:text-neoGreen"><Pencil size={12} /></button>}
      <button type="button" title="Rimuovi" aria-label="Rimuovi" onClick={() => setAsk(true)} className="text-[#8a8a8a] hover:text-[#ff3e3e]"><Trash2 size={12} /></button>
    </span>
  );
};

const number = (s: string) => { const x = Number(s.replace(',', '.')); return Number.isFinite(x) ? x : NaN; };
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
      amount: String(p.value_eur ?? p.quantity ?? ''), broker: text(p.broker), note: text(p.note),
    });
  };

  return (
    <Panel title="Posizioni inserite a mano"
      note={<>Sigla come su Yahoo Finance, con il suffisso della borsa: VWCE.DE, CSPX.L, SWDA.MI, AAPL. Per le cripto la sigla semplice (BTC, ETH).
        Con la quantità il valore si aggiorna ogni notte all'ultimo prezzo; con il valore in euro resta quello scritto. Le posizioni restano sul
        server, non nel repository. Dopo una modifica il ricalcolo parte entro un paio di minuti.</>}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="space-y-3">
          {list.items.length === 0 ? (
            <div className="text-[11px] text-[#8a8a8a]">Nessuna posizione inserita: senza posizioni la scheda non ha un portafoglio da aprire.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[11px]">
                <thead>
                  <tr className="text-[9px] text-[#606060] uppercase tracking-widest text-left border-b border-white/5">
                    <th className="py-2 pr-3 font-bold">Sigla</th><th className="py-2 pr-3 font-bold">Tipo</th>
                    <th className="py-2 pr-3 font-bold text-right">Quantità</th><th className="py-2 pr-3 font-bold text-right">Valore scritto</th>
                    <th className="py-2 pr-3 font-bold">Broker</th><th className="py-2 pr-3 font-bold max-md:hidden">Nota</th><th />
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((p) => (
                    <tr key={p.id} className={clsx('border-b border-white/[0.04]', editing === p.id && 'bg-neoGreen/[0.05]')}>
                      <td className="py-1.5 pr-3 font-bold text-white">{p.symbol}</td>
                      <td className="py-1.5 pr-3 text-[#c9c9c9]">{KIND_LABEL[p.kind] || p.kind}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums text-[#c9c9c9]">{typeof p.quantity === 'number' ? grouped(p.quantity, p.quantity % 1 ? 4 : 0) : '—'}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums text-[#c9c9c9]">{typeof p.value_eur === 'number' ? `${grouped(p.value_eur, 0)} €` : '—'}</td>
                      <td className="py-1.5 pr-3 text-[#c9c9c9]">{text(p.broker) || '—'}</td>
                      <td className="py-1.5 pr-3 text-[#8a8a8a] max-md:hidden">{text(p.note)}</td>
                      <td className="py-1.5 text-right"><RowActions busy={busy} onEdit={() => edit(p)}
                        onRemove={async () => { const v = await remove(p.id); if (v !== null) onChanged('positions', v); }} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <form onSubmit={submit} className="grid grid-cols-[1.2fr_0.9fr_1fr_1fr_1fr_1.6fr_auto] max-lg:grid-cols-2 gap-2 items-end">
            <Field label="Sigla"><input className={input} value={form.symbol} onChange={set('symbol')} placeholder="VWCE.DE" maxLength={24} autoCapitalize="characters" /></Field>
            <Field label="Tipo">
              <select className={input} value={form.kind} onChange={set('kind')}>{KINDS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
            </Field>
            <Field label="Si inserisce">
              <select className={input} value={form.mode} onChange={set('mode')}><option value="quantity">Quantità</option><option value="value">Valore in euro</option></select>
            </Field>
            <Field label={form.mode === 'quantity' ? 'Quantità' : 'Valore (€)'}><input className={input} value={form.amount} onChange={set('amount')} inputMode="decimal" placeholder="0" /></Field>
            <Field label="Broker"><input className={input} value={form.broker} onChange={set('broker')} maxLength={40} placeholder="facoltativo" /></Field>
            <Field label="Nota"><input className={input} value={form.note} onChange={set('note')} maxLength={200} placeholder="facoltativa" /></Field>
            <div className="flex gap-2">
              <button type="submit" disabled={busy} className={button}>{busy ? <Loader2 size={12} className="animate-spin" /> : editing ? 'Salva' : 'Aggiungi'}</button>
              {editing && <button type="button" onClick={() => { setEditing(null); setForm(EMPTY_POSITION); }} className={ghost}>Annulla</button>}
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
  const shownAmount = amount ?? (settings.values?.contribution_eur !== undefined ? String(settings.values.contribution_eur) : '');

  return (
    <Panel title="ETF candidati al prossimo versamento"
      note={<>Sigla come su Yahoo Finance (VWCE.DE, EIMI.L) o di un ETF americano (VT, IEMG). La scheda confronta i candidati con il portafoglio di
        oggi: quanto di ciascuno finisce in società non ancora possedute e come cambia la concentrazione dopo il versamento.</>}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {list.items.length === 0 && <span className="text-[11px] text-[#8a8a8a]">Nessun candidato: si confrontano gli ETF già in portafoglio.</span>}
            {list.items.map((c) => (
              <span key={c.id} className="inline-flex items-center gap-2 border border-white/10 bg-white/[0.02] px-2 py-1 text-[11px] font-bold text-white">
                {c.symbol}
                <button type="button" title="Rimuovi" aria-label={`Rimuovi ${c.symbol}`} disabled={busy}
                  onClick={async () => { const v = await remove(c.id); if (v !== null) onChanged('candidates', v); }}
                  className="text-[#8a8a8a] hover:text-[#ff3e3e]"><Trash2 size={11} /></button>
              </span>
            ))}
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <form className="flex items-end gap-2" onSubmit={async (e) => {
              e.preventDefault();
              if (!symbol.trim()) return;
              const v = await add({ symbol: symbol.trim() });
              if (v !== null) { setSymbol(''); onChanged('candidates', v); }
            }}>
              <Field label="Nuovo candidato" className="w-40"><input className={input} value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="EIMI.L" maxLength={24} /></Field>
              <button type="submit" disabled={busy || !symbol.trim()} className={button}>Aggiungi</button>
            </form>
            <form className="flex items-end gap-2 md:ml-6" onSubmit={async (e) => {
              e.preventDefault();
              const x = number(shownAmount);
              if (!(x >= 0)) return;
              const v = await settings.save({ contribution_eur: x });
              if (v !== null) { setAmount(null); onChanged('settings', v); }
            }}>
              <Field label="Versamento (€)" className="w-36"><input className={input} value={shownAmount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" placeholder="500" /></Field>
              <button type="submit" disabled={settings.busy || amount === null} className={ghost}>Salva</button>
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
const FileUpload = ({ purpose, title, note, withTarget, tooLarge, onChanged }: PanelProps & {
  purpose: 'na1_holdings' | 'na2_links'; title: string; note: ReactNode; withTarget: boolean; tooLarge: string;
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
    <Panel title={title} note={note}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="space-y-3">
          {items.length > 0 && (
            <ul className="space-y-1 text-[11px]">
              {items.map((f) => (
                <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-white/[0.04] py-1">
                  {withTarget && <b className="text-white">{f.target}</b>}
                  <span className={clsx('break-all', withTarget ? 'text-[#c9c9c9]' : 'font-bold text-white')}>{f.filename}</span>
                  <span className="text-[#707070]">{f.size < 1000 ? 'meno di 1' : grouped(f.size / 1000)} kB · {when(f.created_at)}</span>
                  <span className="ml-auto"><RowActions busy={busy} onRemove={async () => { const v = await remove(f.id); if (v !== null) onChanged('files', v); }} /></span>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
            {withTarget && (
              <Field label="ETF" className="w-36"><input className={input} value={target} onChange={(e) => setTarget(e.target.value)} placeholder="SWDA.MI" maxLength={24} /></Field>
            )}
            <Field label="File" className="w-72 max-w-full">
              <input key={key} type="file" accept=".csv,.xlsx,.txt,.tsv" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="text-[11px] text-[#c9c9c9] file:mr-2 file:border file:border-white/15 file:bg-transparent file:px-2 file:py-1 file:text-[10px] file:font-bold file:uppercase file:tracking-widest file:text-[#bdbdbd]" />
            </Field>
            <button type="submit" disabled={busy} className={button}>
              {busy ? <Loader2 size={12} className="animate-spin" /> : <span className="inline-flex items-center gap-1.5"><Upload size={11} /> Carica</span>}
            </button>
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
    <Panel title="Indirizzo dichiarato alla SEC"
      note={<>La SEC risponde alle letture automatiche dei suoi archivi solo se chi legge dichiara un indirizzo email. Serve per la composizione
        dei fondi (NA 1) e per i bilanci annuali (NA 2). L'indirizzo resta sul server e viene inviato soltanto alla SEC; questa pagina ne mostra
        l'iniziale e il dominio.</>}>
      {settings.values === null && (settings.error ? <Notice tone="error" text={settings.error} /> : <Loading />)}
      {settings.values !== null && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
            {hint ? (
              <>
                <span className="text-[#8a8a8a]">Impostato:</span>
                <b className="text-white break-all">{hint}</b>
                <RowActions busy={settings.busy} onRemove={() => set('')} />
              </>
            ) : secContact ? (
              <span className="text-[#c9c9c9]">Nessun indirizzo scritto qui: il servizio usa quello del file .env del server.</span>
            ) : (
              <span className="text-[#e8cf8a]">Non impostato: i passi che leggono la SEC si fermano e lo dicono.</span>
            )}
          </div>
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (email.trim()) set(email.trim()); }}>
            <Field label={hint ? 'Nuovo indirizzo' : 'Indirizzo email'} className="w-72 max-w-full">
              <input className={input} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nome@esempio.it"
                maxLength={120} autoComplete="off" autoCapitalize="none" spellCheck={false} />
            </Field>
            <button type="submit" disabled={settings.busy || !email.trim()} className={button}>
              {settings.busy ? <Loader2 size={12} className="animate-spin" /> : 'Salva'}
            </button>
          </form>
          {settings.error && <Notice tone="error" text={settings.error.replace(/^sec_contact_email: /, '').replace(/^./, (c) => c.toUpperCase())} />}
        </div>
      )}
    </Panel>
  );
};

/** Scheda Controllo di NA 1: l'indirizzo per la SEC e i file caricati a mano. */
export const ControlPanel = (p: PanelProps) => (
  <div className="space-y-4">
    <SecContactPanel {...p} />
    <FilesPanel {...p} />
  </div>
);

// --------------------------------------------------------------------------------------------
// NA 2 · legami aggiunti con un file
// --------------------------------------------------------------------------------------------
export const LinksPanel = ({ onChanged }: PanelProps) => (
  <FileUpload purpose="na2_links" withTarget={false} onChanged={onChanged} title="Legami aggiunti a mano"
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

  return (
    <Panel title="Nuova previsione letta"
      note={<>Data e prezzo d'ingresso si registrano da soli: vale la prima chiusura successiva al momento della previsione. Il punteggio usa solo
        prezzi venuti dopo la registrazione: una previsione scritta qui quando il suo prezzo d'ingresso c'era già vale dalla registrazione in poi
        e, se era passata più di metà del suo orizzonte, resta fuori dal punteggio. In «Ripete la fonte» va il nome di chi ha detto la stessa cosa
        per primo: le previsioni che ripetono la stessa fonte contano una volta sola.</>}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="space-y-3">
          <form onSubmit={submit} className="grid grid-cols-6 max-lg:grid-cols-2 gap-2 items-end">
            <Field label="Autore">
              <input className={input} value={form.author} onChange={set('author')} list="smwa1-authors" maxLength={60} placeholder="nome o canale" />
              <datalist id="smwa1-authors">{authors.map((a) => <option key={a} value={a} />)}</datalist>
            </Field>
            <Field label="Dove">
              <select className={input} value={form.platform} onChange={set('platform')}>{PLATFORMS.map((p) => <option key={p} value={p}>{p}</option>)}</select>
            </Field>
            <Field label="Asset">
              <input className={input} value={form.asset} onChange={set('asset')} list="smwa1-assets" maxLength={24} placeholder="BTC, NVDA, SPX" />
              <datalist id="smwa1-assets">{assets.map((a) => <option key={a} value={a} />)}</datalist>
            </Field>
            <Field label="Direzione">
              <div className="flex">
                {([['up', 'Su'], ['down', 'Giù']] as const).map(([id, label]) => (
                  <button key={id} type="button" onClick={() => setForm({ ...form, direction: id })}
                    className={clsx('flex-1 border px-2 py-1.5 text-[11px] font-bold uppercase tracking-widest',
                      form.direction === id ? (id === 'up' ? 'border-neoGreen bg-neoGreen/15 text-neoGreen' : 'border-[#ff3e3e] bg-[#ff3e3e]/15 text-[#ff3e3e]') : 'border-white/10 text-[#8a8a8a] hover:text-white')}>
                    {label}
                  </button>
                ))}
              </div>
            </Field>
            <Field label="Orizzonte (giorni)">
              <div className="flex gap-1">
                {HORIZONS.map((h) => (
                  <button key={h} type="button" onClick={() => setForm({ ...form, horizon: String(h) })}
                    className={clsx('flex-1 border px-1 py-1.5 text-[11px] font-bold', form.horizon === String(h) ? 'border-neoGreen bg-neoGreen/15 text-neoGreen' : 'border-white/10 text-[#8a8a8a] hover:text-white')}>
                    {h}
                  </button>
                ))}
              </div>
            </Field>
            <Field label="Detta il (vuoto: adesso)"><input type="datetime-local" className={input} value={form.said} onChange={set('said')} /></Field>
            <Field label="Ripete la fonte" className="col-span-2 max-lg:col-span-1"><input className={input} value={form.source} onChange={set('source')} maxLength={120} placeholder="facoltativo" /></Field>
            <Field label="Link" className="col-span-2 max-lg:col-span-1"><input className={input} value={form.url} onChange={set('url')} maxLength={300} placeholder="facoltativo" /></Field>
            <Field label="Nota"><input className={input} value={form.note} onChange={set('note')} maxLength={300} placeholder="facoltativa" /></Field>
            <button type="submit" disabled={busy} className={button}>{busy ? <Loader2 size={12} className="animate-spin" /> : 'Registra'}</button>
          </form>
          {(local || error) && <Notice tone="error" text={local || error} />}
          {items.length > 0 && (
            <div className="text-[11px]">
              <button type="button" onClick={() => setOpen(!open)} className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.15em] text-[#8a8a8a] hover:text-white">
                {open ? <ChevronDown size={11} /> : <ChevronRight size={11} />} Voci del registro ({items.length}): rimuovere una voce sbagliata
              </button>
              {open && (
                <ul className="mt-2 space-y-1">
                  {items.slice(0, 200).map((f) => (
                    <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-white/[0.04] py-1">
                      <span className="text-[#707070] whitespace-nowrap">{when(f.said_at)}</span>
                      <b className="text-white">{f.author}</b>
                      <span className={f.direction === 'up' ? 'text-neoGreen' : 'text-[#ff3e3e]'}>{f.asset} {f.direction === 'up' ? 'su' : 'giù'} a {f.horizon_days} g</span>
                      <span className="ml-auto"><RowActions busy={busy} onRemove={async () => { const v = await remove(f.id); if (v !== null) onChanged('forecasts', v); }} /></span>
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
    <Panel title="Token da seguire"
      note={<>Sigla del token come su Binance (PEPE, WIF). I token della watchlist delle notizie e le cripto tra le posizioni sono già seguiti:
        qui si aggiungono gli altri. Di ogni token seguito la scheda legge ogni notte i prezzi al minuto degli ultimi 30 giorni.</>}>
      {list.state === 'loading' && <Loading />}
      {list.state === 'error' && <Notice tone="error" text={list.message} />}
      {list.state === 'ok' && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {list.items.length === 0 && <span className="text-[11px] text-[#8a8a8a]">Nessun token aggiunto a mano.</span>}
            {list.items.map((t) => (
              <span key={t.id} className="inline-flex items-center gap-2 border border-white/10 bg-white/[0.02] px-2 py-1 text-[11px] font-bold text-white">
                {t.symbol}
                <button type="button" title="Rimuovi" aria-label={`Rimuovi ${t.symbol}`} disabled={busy}
                  onClick={async () => { const v = await remove(t.id); if (v !== null) onChanged('tokens', v); }}
                  className="text-[#8a8a8a] hover:text-[#ff3e3e]"><Trash2 size={11} /></button>
              </span>
            ))}
          </div>
          <form className="flex items-end gap-2" onSubmit={async (e) => {
            e.preventDefault();
            if (!symbol.trim()) return;
            const v = await add({ symbol: symbol.trim() });
            if (v !== null) { setSymbol(''); onChanged('tokens', v); }
          }}>
            <Field label="Nuovo token" className="w-40"><input className={input} value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="PEPE" maxLength={24} /></Field>
            <button type="submit" disabled={busy || !symbol.trim()} className={button}>Aggiungi</button>
          </form>
          {error && <Notice tone="error" text={error} />}
        </div>
      )}
    </Panel>
  );
};
