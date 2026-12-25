import { useId, useState, type ReactNode } from 'react';
import { ChevronDown, ChevronUp, TriangleAlert } from 'lucide-react';
import { Choices, PageBar, cx } from '../components/ui';
import { atWords } from './landing';

// La pagina di un progetto, uguale per tutti e nove: corso, titolo e domanda a sinistra; a destra
// quando è stato aggiornato e lo stato dei suoi passi, che si apre; sotto le schede e il contenuto.
// Sul telefono in testa c'è la barra con il ritorno all'elenco.

export type ProjectTab = { id: string; label: string; href: string };

type Props = {
  course: string;
  title: string;
  question: string;
  phone?: boolean;
  /** quando è stato scritto l'ultimo risultato valido */
  updated?: string | null;
  /** lo stato in una riga: "3 passi su 3 riusciti" */
  line?: string | null;
  /** la riga di stato è un avviso */
  warn?: boolean;
  /** ciò che la riga di stato apre: i passi uno per uno */
  details?: ReactNode;
  tabs?: ProjectTab[];
  tab?: string;
  children: ReactNode;
};

export function ProjectPage({ course, title, question, phone, updated, line, warn, details, tabs, tab, children }: Props) {
  const [open, setOpen] = useState(false);
  const region = useId();
  // "aggiornato alle 00:41": le parole nel carattere del testo, ore e date in quello dei numeri
  const stamp = updated ? (
    <>aggiornato {atWords(updated).split(/(\d[\d:/]*)/).map((part, i) => (/^\d/.test(part) ? <span key={i} className="num text-t1">{part}</span> : part))}</>
  ) : null;
  const toggle = line ? (
    <button type="button" aria-expanded={open} aria-controls={region} onClick={() => setOpen(!open)}
      className={cx('inline-flex items-center gap-1.5 rounded text-left hover:text-t1', phone ? 'min-h-[44px] text-14' : 'min-h-[24px] text-12', warn ? 'text-warn' : 'text-t2')}>
      {warn ? <TriangleAlert size={14} className="shrink-0" aria-hidden /> : null}
      <span>{phone && stamp ? <>{stamp}, </> : null}{line}</span>
      {open ? <ChevronUp size={14} className="shrink-0" aria-hidden /> : <ChevronDown size={14} className="shrink-0" aria-hidden />}
    </button>
  ) : null;
  const pad = phone ? 'px-3' : 'px-5';

  return (
    <div className="flex min-w-0 flex-col pb-6">
      {phone ? <PageBar phone back="#/esami" backLabel="Esami" title="Esami" /> : null}
      <header className={cx('flex flex-wrap items-start gap-x-6 gap-y-1', pad, phone ? 'pt-3' : 'pt-4')}>
        <div className="min-w-0 flex-1 basis-[420px]">
          <p className="text-12 text-t3">{course}</p>
          <h1 className="text-20 font-semibold text-t1">{title}</h1>
          {phone ? null : <p className="mt-0.5 max-w-[110ch] text-14 text-t2">{question}</p>}
        </div>
        {phone ? (
          <div className="w-full">{toggle ?? (stamp ? <p className="py-1 text-14 text-t2">{stamp}</p> : null)}</div>
        ) : (
          <div className="flex shrink-0 flex-col items-end gap-0.5 pt-0.5 text-12 text-t2">
            {stamp ? <span>{stamp}</span> : null}
            {toggle}
          </div>
        )}
      </header>
      {open ? (
        <div id={region} className={cx('flex flex-col gap-2 pt-2', pad)}>
          {phone ? <p className="text-14 text-t2">{question}</p> : null}
          {details}
        </div>
      ) : null}
      {tabs && tabs.length > 0 && tab ? (
        <Choices label="Schede del progetto" items={tabs} value={tab} large={phone} className={cx('pt-3', pad)} />
      ) : null}
      <div className={cx('flex min-w-0 flex-col gap-4 pt-4', pad)}>{children}</div>
    </div>
  );
}
