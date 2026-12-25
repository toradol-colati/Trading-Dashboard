import { appendFile, mkdir, open, readFile, rename, unlink } from 'node:fs/promises';
import { createHash, randomUUID } from 'node:crypto';
import { join } from 'node:path';
import { z } from 'zod';

// Values entered by hand in the exam projects pages (positions, forecasts read, candidate ETFs,
// files of the ETF issuers, a few settings). They live as JSON files in a volume of the server,
// never in the repository and not in the database: the exam-networks service reads them from
// the same volume (read-only). Every change raises the version of its file and is appended to
// history.jsonl; a removed item is only marked as removed.

const symbol = z.string().trim().min(1).max(24)
  .regex(/^[A-Za-z0-9^][A-Za-z0-9.\-=^]*$/, 'sigla non valida')
  .transform((s) => s.toUpperCase());
const optionalText = (max: number) => z.string().trim().max(max).optional()
  .transform((s) => (s ? s : undefined));

const position = z.object({
  symbol,
  kind: z.enum(['etf', 'stock', 'crypto', 'other']),
  // number of shares or coins, valued every night at the last price...
  quantity: z.number().positive().max(1e12).optional(),
  // ...or a value in euro written by hand, for what has no price
  value_eur: z.number().positive().max(1e12).optional(),
  broker: z.string().trim().max(40).default(''),
  name: optionalText(80),
  isin: z.string().trim().toUpperCase().regex(/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/, 'ISIN non valido').optional(),
  note: optionalText(200),
}).strict().refine((p) => (p.quantity === undefined) !== (p.value_eur === undefined), {
  message: 'serve la quantità oppure il valore in euro, non entrambi',
});

const forecast = z.object({
  author: z.string().trim().min(1).max(60),
  platform: z.string().trim().max(30).default(''),
  // the original source the author repeats, if any: forecasts sharing it count once
  source: optionalText(120),
  asset: symbol,
  direction: z.enum(['up', 'down']),
  horizon_days: z.number().int().min(1).max(365),
  // when the forecast was made; default: now
  said_at: z.string().datetime({ offset: true }).optional(),
  url: z.string().trim().max(300).regex(/^https?:\/\/\S+$/i, 'indirizzo non valido').optional(),
  note: optionalText(300),
}).strict();

const FORECAST_SUBSTANCE = ['asset', 'direction', 'horizon_days'] as const;
const FUTURE_TOLERANCE_MS = 5 * 60_000;
// no price series of the register starts earlier: a year typed wrong (0026 for 2026) would only be left out by the nightly step
const FIRST_FORECAST_MS = Date.UTC(2000, 0, 1);

const candidate = z.object({ symbol, name: optionalText(80) }).strict();
// a token to follow for the signs of a coordinated pump (SMWA 3), besides the watchlist and the positions
const token = z.object({ symbol, note: optionalText(80) }).strict();

const FILE_EXT = ['csv', 'xlsx', 'txt', 'tsv'] as const;
export const MAX_FILE_BYTES = 700_000;
const fileUpload = z.object({
  purpose: z.enum(['na1_holdings', 'na2_links']),
  // ETF the composition belongs to (na1_holdings)
  target: symbol.optional(),
  filename: z.string().trim().min(1).max(120),
  content_base64: z.string().min(1).max(Math.ceil(MAX_FILE_BYTES / 3) * 4 + 8),
}).strict();

// The same pattern is checked again by the service before the address goes into a request header.
export const CONTACT_EMAIL = /^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,80}\.[A-Za-z]{2,24}$/;

export const settingsSchema = z.object({
  // amount of the next contribution, for the comparison of the candidate ETFs
  contribution_eur: z.number().min(0).max(1e9).optional(),
  // share of the portfolio above which a company is flagged as concentrated
  alert_pct: z.number().min(0.5).max(100).optional(),
  // address the SEC asks of automated readers, sent only to the SEC by the steps of NA 1 and NA 2
  // that read its archives; an empty string removes it
  sec_contact_email: z.union([z.literal(''), z.string().trim().max(120).regex(CONTACT_EMAIL, 'indirizzo email non valido')]).optional(),
}).strict();

/** The address as the API gives it back: first letter and domain, enough to recognise it. */
export const maskEmail = (email: string) => {
  const at = email.lastIndexOf('@');
  return at > 0 ? `${email[0]}•••${email.slice(at)}` : '•••';
};

/** Settings as the page may read them: the contact for the SEC is personal data and never leaves whole. */
const shown = (values: Record<string, unknown>) => {
  const { sec_contact_email: email, ...rest } = values;
  return typeof email === 'string' && email ? { ...rest, sec_contact_hint: maskEmail(email) } : rest;
};

const LIST_SCHEMAS = { positions: position, forecasts: forecast, candidates: candidate, tokens: token } as const;
export type ListKind = keyof typeof LIST_SCHEMAS;
export const LIST_KINDS = Object.keys(LIST_SCHEMAS) as ListKind[];
const MAX_ITEMS: Record<ListKind | 'files', number> = { positions: 300, forecasts: 20000, candidates: 30, tokens: 40, files: 40 };

type Item = Record<string, unknown> & { id: string; created_at: string; updated_at: string; deleted_at?: string };
type ListFile = { kind: string; version: number; updated_at: string | null; items: Item[] };

export class InputError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

/** Written under another name, flushed to the disk and then renamed: after a power cut the file is
 *  the old one or the new one, never a piece of it. A disk that takes no write is said as such. */
async function writeDurable(path: string, tmp: string, data: string | Buffer) {
  try {
    const fh = await open(tmp, 'w', 0o644);
    try {
      await fh.writeFile(data);
      await fh.sync();
    } finally {
      await fh.close();
    }
    await rename(tmp, path);
  } catch (err: any) {
    await unlink(tmp).catch(() => undefined);
    if (err?.code === 'ENOSPC' || err?.code === 'EDQUOT' || err?.code === 'EROFS') {
      throw new InputError(507, 'disk', 'salvataggio non riuscito: il disco del server non accetta scritture (spazio esaurito o sola lettura)');
    }
    throw err;
  }
}

const issues = (e: z.ZodError) => e.issues.map((i) => `${i.path.join('.') || 'valore'}: ${i.message}`).join('; ');

export class InputStore {
  private queue: Promise<unknown> = Promise.resolve();

  constructor(private dir: string) {}

  /** One change at a time: two requests never write the same file together. */
  private serial<T>(fn: () => Promise<T>): Promise<T> {
    const run = this.queue.then(fn, fn);
    this.queue = run.catch(() => undefined);
    return run;
  }

  private async read(kind: string): Promise<ListFile> {
    try {
      const body = JSON.parse(await readFile(join(this.dir, `${kind}.json`), 'utf8'));
      if (!body || !Array.isArray(body.items)) throw new Error('formato inatteso');
      return body as ListFile;
    } catch (err: any) {
      if (err?.code === 'ENOENT') return { kind, version: 0, updated_at: null, items: [] };
      throw new InputError(500, 'unreadable', `file ${kind}.json illeggibile: ${err?.message || err}`);
    }
  }

  private async write(kind: string, body: ListFile | Record<string, unknown>) {
    await mkdir(this.dir, { recursive: true });
    const path = join(this.dir, `${kind}.json`);
    await writeDurable(path, `${path}.${process.pid}.tmp`, JSON.stringify(body));
  }

  private async history(entry: Record<string, unknown>) {
    await appendFile(join(this.dir, 'history.jsonl'), `${JSON.stringify({ ts: new Date().toISOString(), ...entry })}\n`, { mode: 0o644 });
  }

  async list(kind: ListKind | 'files') {
    const f = await this.read(kind);
    return { kind, version: f.version, updated_at: f.updated_at, items: f.items.filter((i) => !i.deleted_at) };
  }

  /** A candidate or a token is a symbol and nothing else: the same one twice would only be a second line to remove.
   *  Positions and forecasts can repeat (the same ETF at two brokers, the same call read twice). */
  private unique(kind: ListKind, items: Item[], data: Record<string, unknown>, except?: string) {
    if (kind !== 'candidates' && kind !== 'tokens') return;
    if (items.some((i) => !i.deleted_at && i.id !== except && i.symbol === data.symbol)) {
      throw new InputError(409, 'duplicate', `${data.symbol} è già nell'elenco`);
    }
  }

  add(kind: ListKind, raw: unknown) {
    return this.serial(async () => {
      const parsed = LIST_SCHEMAS[kind].safeParse(raw);
      if (!parsed.success) throw new InputError(400, 'bad_input', issues(parsed.error));
      const f = await this.read(kind);
      if (f.items.filter((i) => !i.deleted_at).length >= MAX_ITEMS[kind]) {
        throw new InputError(409, 'too_many', `numero massimo raggiunto (${MAX_ITEMS[kind]})`);
      }
      this.unique(kind, f.items, parsed.data);
      const now = new Date().toISOString();
      const data: Record<string, unknown> = { ...parsed.data };
      if (kind === 'forecasts') {
        if (!data.said_at) data.said_at = now;
        else if (Date.parse(String(data.said_at)) > Date.now() + FUTURE_TOLERANCE_MS) {
          throw new InputError(400, 'bad_input', 'said_at: la data della previsione è nel futuro');
        } else if (Date.parse(String(data.said_at)) < FIRST_FORECAST_MS) {
          throw new InputError(400, 'bad_input', 'said_at: la data della previsione è prima del 2000');
        }
        // from this moment asset, direction and horizon stand as they are: the score uses only later prices
        data.fixed_at = now;
      }
      const item: Item = { id: randomUUID(), ...data, created_at: now, updated_at: now };
      f.items.push(item);
      f.version += 1;
      f.updated_at = now;
      await this.write(kind, f);
      await this.history({ kind, action: 'add', id: item.id, item });
      return { item, version: f.version };
    });
  }

  update(kind: ListKind, id: string, raw: unknown) {
    return this.serial(async () => {
      const parsed = LIST_SCHEMAS[kind].safeParse(raw);
      if (!parsed.success) throw new InputError(400, 'bad_input', issues(parsed.error));
      const f = await this.read(kind);
      const index = f.items.findIndex((i) => i.id === id && !i.deleted_at);
      if (index < 0) throw new InputError(404, 'not_found', 'voce non trovata');
      this.unique(kind, f.items, parsed.data, id);
      const now = new Date().toISOString();
      const before = f.items[index];
      const data: Record<string, unknown> = { ...parsed.data };
      if (kind === 'forecasts') {
        // the moment of a forecast is written once: an edit cannot move it
        data.said_at = before.said_at;
        // a change of what was forecast restarts the clock of the score; a change of a note does not
        const same = FORECAST_SUBSTANCE.every((k) => data[k] === before[k]);
        data.fixed_at = same ? before.fixed_at ?? before.created_at : now;
      }
      const item: Item = { id, ...data, created_at: before.created_at, updated_at: now };
      f.items[index] = item;
      f.version += 1;
      f.updated_at = now;
      await this.write(kind, f);
      await this.history({ kind, action: 'update', id, before, item });
      return { item, version: f.version };
    });
  }

  remove(kind: ListKind | 'files', id: string) {
    return this.serial(async () => {
      const f = await this.read(kind);
      const item = f.items.find((i) => i.id === id && !i.deleted_at);
      if (!item) throw new InputError(404, 'not_found', 'voce non trovata');
      const now = new Date().toISOString();
      item.deleted_at = now;
      item.updated_at = now;
      f.version += 1;
      f.updated_at = now;
      await this.write(kind, f);
      await this.history({ kind, action: 'delete', id });
      return { version: f.version };
    });
  }

  addFile(raw: unknown) {
    return this.serial(async () => {
      const parsed = fileUpload.safeParse(raw);
      if (!parsed.success) throw new InputError(400, 'bad_input', issues(parsed.error));
      const { purpose, target, filename, content_base64 } = parsed.data;
      const ext = (filename.split('.').pop() || '').toLowerCase();
      if (!(FILE_EXT as readonly string[]).includes(ext)) {
        throw new InputError(400, 'bad_file', `formato non accettato: servono file ${FILE_EXT.join(', ')}`);
      }
      if (purpose === 'na1_holdings' && !target) throw new InputError(400, 'bad_input', "manca la sigla dell'ETF");
      if (!/^[A-Za-z0-9+/]*={0,2}$/.test(content_base64)) throw new InputError(400, 'bad_file', 'contenuto non leggibile');
      const bytes = Buffer.from(content_base64, 'base64');
      if (bytes.length === 0) throw new InputError(400, 'bad_file', 'file vuoto');
      if (bytes.length > MAX_FILE_BYTES) {
        throw new InputError(413, 'too_large', `file troppo grande: massimo ${Math.round(MAX_FILE_BYTES / 1000)} kB`);
      }
      const f = await this.read('files');
      if (f.items.filter((i) => !i.deleted_at).length >= MAX_ITEMS.files) {
        throw new InputError(409, 'too_many', `numero massimo di file raggiunto (${MAX_ITEMS.files})`);
      }
      const now = new Date().toISOString();
      const id = randomUUID();
      await mkdir(join(this.dir, 'files'), { recursive: true });
      const stored = `${id}.${ext}`;
      const tmp = join(this.dir, 'files', `${stored}.tmp`);
      await writeDurable(join(this.dir, 'files', stored), tmp, bytes);
      const item: Item = {
        id, purpose, target, filename: filename.replace(/[^\w.\- ()]/g, '_'), stored, size: bytes.length,
        sha256: createHash('sha256').update(bytes).digest('hex'), created_at: now, updated_at: now,
      };
      // a new file for the same ETF replaces the previous one (which stays on disk, marked as removed)
      if (purpose === 'na1_holdings') {
        for (const old of f.items) {
          if (!old.deleted_at && old.purpose === purpose && old.target === target) { old.deleted_at = now; old.updated_at = now; }
        }
      }
      f.items.push(item);
      f.version += 1;
      f.updated_at = now;
      await this.write('files', f);
      await this.history({ kind: 'files', action: 'add', id, item });
      return { item, version: f.version };
    });
  }

  private async storedSettings(): Promise<{ version: number; updated_at: string | null; values: Record<string, unknown> }> {
    try {
      const body = JSON.parse(await readFile(join(this.dir, 'settings.json'), 'utf8'));
      const values = body.values && typeof body.values === 'object' && !Array.isArray(body.values) ? body.values : {};
      return { version: Number(body.version) || 0, updated_at: body.updated_at ?? null, values };
    } catch (err: any) {
      if (err?.code === 'ENOENT') return { version: 0, updated_at: null, values: {} };
      throw new InputError(500, 'unreadable', `file settings.json illeggibile: ${err?.message || err}`);
    }
  }

  async settings() {
    const s = await this.storedSettings();
    return { ...s, values: shown(s.values) };
  }

  setSettings(raw: unknown) {
    return this.serial(async () => {
      const parsed = settingsSchema.safeParse(raw);
      if (!parsed.success) throw new InputError(400, 'bad_input', issues(parsed.error));
      const current = await this.storedSettings();
      const values: Record<string, unknown> = { ...current.values, ...parsed.data };
      const logged: Record<string, unknown> = { ...parsed.data };
      if (parsed.data.sec_contact_email !== undefined) {
        if (parsed.data.sec_contact_email === '') delete values.sec_contact_email;
        // the history says that the contact changed, not what it is
        logged.sec_contact_email = parsed.data.sec_contact_email === '' ? '(rimosso)' : '(impostato)';
      }
      const body = { kind: 'settings', version: current.version + 1, updated_at: new Date().toISOString(), values };
      await this.write('settings', body);
      await this.history({ kind: 'settings', action: 'set', values: logged });
      return { version: body.version, updated_at: body.updated_at, values: shown(values) };
    });
  }
}
