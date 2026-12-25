import * as Dialog from '@radix-ui/react-dialog';
import { RotateCcw, X } from 'lucide-react';
import { Button, Failure, IconButton, Loading, cx, useReturnFocus } from '../components/ui';
import { dmHm, hms } from '../lib/format';
import { resetLayouts, useLayouts } from '../lib/layout';
import { useLastTickAt, useLink } from '../lib/prices';
import { sourceRows, sourcesUnknown, useSystem, type SourceRow, type Widget } from '../lib/system';

// "Stato del sistema": si apre dall'ingranaggio. Dice una per una che cosa funziona e che cosa no,
// con le parole dei servizi stessi, e riporta le schede della dashboard alla disposizione di partenza.
// È una finestra di dialogo vera: Esc e il clic fuori la chiudono, e la tastiera resta al suo interno.

const STATE_LABEL: Record<SourceRow['state'], string> = {
  active: 'attiva',
  nodata: 'da collegare: gira ma non dà dati',
  pending: 'in attesa del primo giro',
  error: 'in errore',
};

function Row({ name, value, tone, detail }: { name: string; value: string; tone?: 'ok' | 'warn' | 'error'; detail?: string | null }) {
  return (
    <li className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-b border-line py-2 last:border-b-0">
      <span className="min-w-0 flex-1 text-14 text-t1">{name}</span>
      <span className={cx('text-14', tone === 'error' ? 'text-loss' : tone === 'warn' ? 'text-warn' : 'text-t2')}>{value}</span>
      {detail ? <span className="w-full break-words text-12 text-t3">{detail}</span> : null}
    </li>
  );
}

function power(w: Widget): { value: string; tone?: 'warn' } {
  if (!w.power) return { value: 'non leggibile' };
  const pct = typeof w.power.battery_percent === 'number' ? `batteria al ${w.power.battery_percent}%` : 'batteria non letta';
  if (w.power.ac_online === true) return { value: `a corrente, ${pct}` };
  if (w.power.ac_online === false) return { value: `a batteria, ${pct}`, tone: 'warn' };
  return { value: pct };
}

function bayesian(w: Widget): { value: string; tone?: 'warn' | 'error' } {
  const b = w.bayesian;
  if (b.state === 'running') return { value: 'in corso' };
  if (b.state === 'ok') return { value: `riuscita, finita il ${dmHm(b.last_end)}` };
  if (b.state === 'failed') return { value: `fallita il ${dmHm(b.last_end)}`, tone: 'error' };
  return { value: 'mai eseguita', tone: 'warn' };
}

export function SystemDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { widget, status } = useSystem();
  const linkState = useLink();
  const lastTick = useLastTickAt();
  const { changed } = useLayouts();
  const returnFocus = useReturnFocus(open);
  const w = widget.data;
  const rows = sourceRows(status.data);
  const data = rows.filter((r) => r.group === 'data');
  const news = rows.filter((r) => r.group === 'news');
  const linkText = linkState === 'open' ? (lastTick ? `aperto, ultimo prezzo alle ${hms(lastTick)}` : 'aperto, nessun prezzo ricevuto') : linkState === 'connecting' ? 'in apertura' : 'chiuso';

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim" />
        <Dialog.Content onCloseAutoFocus={returnFocus}
          className="fixed left-1/2 top-1/2 z-50 flex max-h-[88dvh] w-[min(600px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col rounded border border-line2 bg-s1">
          <div className="flex shrink-0 items-center gap-3 border-b border-line py-2 pl-4 pr-2">
            <div className="min-w-0 flex-1">
              <Dialog.Title className="text-16 font-semibold text-t1">Stato del sistema</Dialog.Title>
              <Dialog.Description className="text-12 text-t3">
                {widget.at ? `Letto dall'API alle ${hms(widget.at)}.` : "Stato dei servizi e delle fonti, letto dall'API."}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <IconButton icon={X} label="Chiudi" />
            </Dialog.Close>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
            <h3 className="pb-1 pt-4 text-12 font-semibold text-t2">Servizi</h3>
            {widget.error ? (
              <Failure error={widget.error} onRetry={widget.reload} compact />
            ) : !w ? (
              <Loading compact />
            ) : (
              <ul>
                <Row name="Database" value={w.database === 'OK' ? 'attivo' : 'non risponde'} tone={w.database === 'OK' ? 'ok' : 'error'} />
                <Row name="Redis" value={w.redis === 'OK' ? 'attivo' : 'non risponde'} tone={w.redis === 'OK' ? 'ok' : 'error'} />
                <Row name="Raccolta dei dati di mercato" value={w.workers.data ? 'attiva' : 'nessun segno'} tone={w.workers.data ? 'ok' : 'warn'} />
                <Row name="Raccolta delle notizie" value={w.workers.nlp ? 'attiva' : 'nessun segno'} tone={w.workers.nlp ? 'ok' : 'warn'} />
                <Row name="Prezzi dal vivo in questa pagina" value={linkText} tone={linkState === 'open' ? 'ok' : 'warn'} />
                <Row name="Corsa notturna dei progetti d'esame" {...bayesian(w)} />
                <Row name="Alimentazione del server" {...power(w)} detail={w.power ? null : w.power_error} />
              </ul>
            )}

            <h3 className="pb-1 pt-5 text-12 font-semibold text-t2">Fonti</h3>
            {status.error ? (
              <Failure error={status.error} onRetry={status.reload} compact />
            ) : !status.data ? (
              <Loading compact />
            ) : sourcesUnknown(status.data) ? (
              <p role="alert" className="py-2 text-14 text-warn">Redis non risponde: lo stato delle fonti non si può leggere.</p>
            ) : rows.length === 0 ? (
              <p className="py-2 text-14 text-t2">I servizi di raccolta non hanno ancora dichiarato le loro fonti.</p>
            ) : (
              <>
                {news.length ? (
                  <ul aria-label="Fonti di notizie">
                    {news.map((r) => <Row key={`n-${r.name}`} name={r.name} value={STATE_LABEL[r.state]} tone={r.state === 'error' ? 'error' : 'ok'} detail={r.detail} />)}
                  </ul>
                ) : null}
                {data.length ? (
                  <ul aria-label="Fonti di dati di mercato" className={news.length ? 'border-t border-line' : undefined}>
                    {data.map((r) => <Row key={`d-${r.name}`} name={r.name} value={STATE_LABEL[r.state]} tone={r.state === 'error' ? 'error' : 'ok'} detail={r.detail} />)}
                  </ul>
                ) : null}
              </>
            )}

            <h3 className="pb-1 pt-5 text-12 font-semibold text-t2">Dashboard</h3>
            <div className="flex flex-wrap items-center gap-3 py-2">
              <Button icon={RotateCcw} onClick={resetLayouts} disabled={!changed}>Ripristina la disposizione</Button>
              <span className="text-12 text-t3">
                {changed ? 'Le schede tornano dove erano in partenza.' : 'Le schede sono nella disposizione di partenza.'}
              </span>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
