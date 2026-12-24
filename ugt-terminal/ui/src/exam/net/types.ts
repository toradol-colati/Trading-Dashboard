// Formato dei file scritti dal servizio exam-networks (xn/blocks.py) e letti da /api/exam/net/*.
// Una scheda è un elenco di blocchi: il servizio decide cosa mostrare, la pagina lo disegna.

export type Tone = 'good' | 'warn' | 'bad' | 'info' | 'muted';

export type ColumnKind = 'text' | 'mono' | 'int' | 'num' | 'pct' | 'eur' | 'usd' | 'date' | 'when' | 'link' | 'badge' | 'chips' | 'bar';
export type Column = {
  key: string; label: string; kind: ColumnKind; digits?: number; align?: 'left' | 'right'; help?: string; max?: number;
  hide_mobile?: boolean;
};
export type Detail = { label?: string | null; text: string; href?: string | null };
export type Row = Record<string, unknown> & { _detail?: Detail[]; _tone?: Tone };
export type NumFilter = { key: string; label: string; min: number; max: number; step: number; default: number; unit?: string };

export type KpisBlock = { type: 'kpis'; items: { label: string; value: string | number | null; sub?: string | null; tone?: Tone | null }[] };
export type TableBlock = {
  type: 'table'; id?: string | null; title: string; columns: Column[]; rows: Row[]; note?: string | null;
  sort?: string | null; desc?: boolean; search?: boolean; page?: number | null; sortable?: boolean; empty?: string;
  filter?: NumFilter | null;
};
export type TextBlock = { type: 'text'; title?: string | null; paragraphs: string[] };
export type NoticeBlock = { type: 'notice'; tone: 'info' | 'warn' | 'error'; text: string };
export type BarsBlock = {
  type: 'bars'; title: string; rows: { label: string; value: number | null; sub?: string | null; tone?: Tone | null }[];
  unit?: string; note?: string | null; digits?: number; max?: number | null;
};
export type SeriesBlock = {
  type: 'series'; title: string; x: (string | number)[]; lines: { name: string; values: (number | null)[]; tone?: Tone | null }[];
  note?: string | null; unit?: string; digits?: number; zero_line?: boolean;
};
export type NetNode = { id: string; label: string; x: number; y: number; size?: number; group?: number; title?: string | null; show?: boolean };
export type NetEdge = { s: string; t: string; w?: number };
export type NetworkBlock = {
  type: 'network'; id?: string | null; title: string; nodes: NetNode[]; edges: NetEdge[]; note?: string | null;
  legend?: { label: string; group: number }[]; directed?: boolean;
  captions?: { x: number; y: number; text: string; group?: number }[];
};
export type Block = KpisBlock | TableBlock | TextBlock | NoticeBlock | BarsBlock | SeriesBlock | NetworkBlock;

// Scelta di un elemento (una società, un token): l'elenco sta nella scheda, il dettaglio in un file a parte
export type Picker = {
  label: string; placeholder?: string; prefix: string; items: { id: string; label: string; sub?: string | null }[];
  default?: string | null; empty?: string;
};
export type Variant = { id: string; label: string; blocks: Block[] };
export type TabFile = {
  project: string; tab: string; generated: string; data_through?: string | null; blocks: Block[];
  picker?: Picker | null; inputs_version?: Record<string, number>;
};
// Con le varianti, i blocchi comuni stanno sopra la scelta e la variante mostrata all'apertura è default_variant
export type ItemFile = { generated?: string; blocks?: Block[]; variants?: Variant[]; variant_label?: string; default_variant?: string };

export type StepStatus = {
  name: string; project: string; title: string; lane: 'light' | 'heavy'; period: 'daily' | 'weekly' | 'after'; running: boolean;
  start?: string | null; end?: string | null; ok?: boolean | null; seconds?: number | null; message?: string | null;
  last_ok?: string | null; data_through?: string | null; warnings?: string[]; seen?: Record<string, number>; next?: string | null;
  triggers?: string[];                   // ciò che il passo segue: "positions", "step:feed", …
  waits?: boolean;                       // non riuscito perché gli manca qualcosa (un valore da scrivere, un altro passo): non è un guasto
};
export type NetStatus = {
  service: string; updated: string; started: string; inputs: Record<string, number>; sec_contact: boolean; steps: StepStatus[];
};
