import { CalendarClock, Maximize2, TriangleAlert } from 'lucide-react';
import { Card, CardBar, Empty, Failure, IconLink, Loading, Notice, PageBar, Tag, cx } from '../components/ui';
import { useApi } from '../lib/api';
import { count, dayTime, isoDay, localIsoDay, money, pct } from '../lib/format';
import { useNow } from '../lib/prices';
import { dueIn, dueWords, nextSevenDays, overdue, plansOf, targetsOf, type ApiPlan, type Outflow, type Plan } from './pac/data';

// PAC. I piani sono un promemoria: UGT ne conserva importo, cadenza, prossima data e ripartizione,
// ma non invia ordini ai broker e non segna da solo i versamenti come fatti. La pagina dice
// quindi solo quello che segue dalle date; un piano con la data passata viene segnalato.

type Execution = { id?: string; executed_at: string; amount: string | number | null; asset_allocation_actual_json: Record<string, unknown> | string | null };
type PlanStatus = { plan: ApiPlan; executions: Execution[] };

const REFRESH = 5 * 60_000;

const usePlans = () => useApi<ApiPlan[]>('/api/pac/plans', { refreshMs: REFRESH });
const useToday = (): string => localIsoDay(new Date(useNow(60_000)));

const amountOf = (p: Plan): string => (p.amount === null ? 'importo non indicato' : money(p.amount, p.currency, Number.isInteger(p.amount) ? 0 : 2));

function outflowText(out: Outflow[]): string {
  if (out.length === 0) return 'nessun versamento';
  return out.map((o) => money(o.total, o.currency, Number.isInteger(o.total) ? 0 : 2)).join(' e ');
}

/** "prossimo 27/12", oppure la data passata, segnalata. */
function NextDate({ plan, today, long }: { plan: Plan; today: string; long?: boolean }) {
  const days = dueIn(plan, today);
  if (!plan.active) return <span className="text-t2">sospeso</span>;
  if (days === null) return <span className="text-t2">data non indicata</span>;
  if (days < 0) {
    return (
      <span className="inline-flex items-center gap-1.5 text-warn">
        <TriangleAlert size={14} className="shrink-0" aria-hidden />
        <span>data passata {long ? `il ${isoDay(plan.day)}, ${dueWords(days)}` : <>il <span className="num">{isoDay(plan.day, false)}</span></>}</span>
      </span>
    );
  }
  return (
    <span className="text-t2">
      prossimo <span className="num text-t1">{isoDay(plan.day, !!long)}</span>{long ? `, ${dueWords(days)}` : ''}
    </span>
  );
}

// ── scheda della dashboard ───────────────────────────────────────────────────

export function PacCard({ draggable, phone }: { draggable?: boolean; phone?: boolean }) {
  const plans = usePlans();
  const today = useToday();
  const list = plans.data ? plansOf(plans.data) : null;
  const active = list ? list.filter((p) => p.active) : [];
  return (
    <Card label="PAC" className={phone ? undefined : 'h-full'}>
      <CardBar icon={CalendarClock} title="PAC" draggable={draggable}
        meta={list && list.length ? <span>{count(active.length, 'piano', 'piani')}</span> : null}
        action={<IconLink icon={Maximize2} label="Apri i piani di accumulo a tutta pagina" href="#/pac" />} />
      {plans.error ? (
        <Failure compact error={plans.error} onRetry={plans.reload} />
      ) : !list ? (
        <Loading compact what="Lettura dei piani" />
      ) : list.length === 0 ? (
        <Empty compact icon={CalendarClock} title="Nessun piano">Nessun piano di accumulo è registrato in UGT.</Empty>
      ) : (
        <>
          <ul className={cx('min-h-0 flex-1 px-3', !phone && 'overflow-y-auto')}>
            {list.map((p) => (
              <li key={p.id} className="border-b border-line py-3 last:border-b-0">
                <p className={cx('truncate text-14 font-semibold', p.active ? 'text-t1' : 'text-t2')} title={p.label}>{p.label}</p>
                <p className="mt-0.5 text-14 text-t2"><span className="num">{amountOf(p)}</span> {p.every}</p>
                <p className="mt-0.5 text-14"><NextDate plan={p} today={today} /></p>
              </li>
            ))}
          </ul>
          <p className="shrink-0 border-t border-line px-3 py-2 text-14 text-t2">
            Prossimi 7 giorni <span className="num text-t1">{outflowText(nextSevenDays(list, today))}</span>
          </p>
        </>
      )}
    </Card>
  );
}

// ── pagina ───────────────────────────────────────────────────────────────────

function Targets({ plan }: { plan: Plan }) {
  if (plan.targets.length === 0) return <p className="text-14 text-t2">Il piano non ha una ripartizione leggibile.</p>;
  const off = Math.abs(plan.targetsSum - 1) > 0.005;
  return (
    <div>
      <ul className="flex flex-col gap-1.5">
        {plan.targets.map((t) => (
          <li key={t.symbol} className="flex items-center gap-3 text-14">
            <span className="w-16 shrink-0"><Tag>{t.symbol}</Tag></span>
            <span className="h-1.5 min-w-0 flex-1 rounded-sm bg-s3" aria-hidden>
              <span className="block h-full rounded-sm bg-t2" style={{ width: `${Math.min(100, Math.max(0, t.share * 100))}%` }} />
            </span>
            <span className="num w-14 shrink-0 text-right text-t1">{pct(t.share, 0)}</span>
            {plan.amount !== null ? <span className="num w-24 shrink-0 text-right text-t2">{money(plan.amount * t.share, plan.currency)}</span> : null}
          </li>
        ))}
      </ul>
      {off ? <p className="mt-2 text-12 text-warn">Le quote sommano a {pct(plan.targetsSum, 0)}, non al 100%.</p> : null}
    </div>
  );
}

function Executions({ id }: { id: string }) {
  const status = useApi<PlanStatus>(`/api/pac/plans/${encodeURIComponent(id)}/status`, { refreshMs: REFRESH });
  if (status.error) return <Failure compact error={status.error} onRetry={status.reload} />;
  if (!status.data) return <Loading compact what="Lettura dei versamenti" />;
  const rows = status.data.executions ?? [];
  if (rows.length === 0) return <p className="text-14 text-t2">Nessun versamento registrato.</p>;
  return (
    <table className="w-full text-14">
      <caption className="sr-only">Versamenti registrati: data, importo e ripartizione</caption>
      <thead>
        <tr className="border-b border-line text-12 text-t2">
          <th scope="col" className="py-1.5 text-left font-medium">Data</th>
          <th scope="col" className="py-1.5 pl-3 text-right font-medium">Importo</th>
          <th scope="col" className="py-1.5 pl-3 text-left font-medium">Ripartizione</th>
        </tr>
      </thead>
      <tbody>
        {rows.slice(0, 12).map((e, i) => {
          const { targets } = targetsOf(e.asset_allocation_actual_json);
          const amount = typeof e.amount === 'string' ? Number(e.amount) : e.amount;
          return (
            <tr key={e.id ?? i} className="border-b border-line last:border-b-0">
              <td className="num py-1.5 text-t2">{dayTime(e.executed_at)}</td>
              <td className="num py-1.5 pl-3 text-right text-t1">{money(amount, status.data?.plan?.contribution_currency ?? 'EUR')}</td>
              <td className="num py-1.5 pl-3 text-t2">{targets.length ? targets.map((t) => `${t.symbol} ${pct(t.share, 0)}`).join(', ') : 'n.d.'}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function PlanCard({ plan, today }: { plan: Plan; today: string }) {
  const head = 'text-12 text-t2';
  return (
    <Card label={`Piano ${plan.label}`}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-line bg-s2 px-4 py-2">
        <h2 className={cx('text-16 font-semibold', plan.active ? 'text-t1' : 'text-t2')}>{plan.label}</h2>
        <span className="text-14 text-t2"><span className="num">{amountOf(plan)}</span> {plan.every}</span>
        <span className="ml-auto text-14"><NextDate plan={plan} today={today} long /></span>
      </div>
      <div className="grid gap-x-8 gap-y-4 p-4 md:grid-cols-2">
        <div>
          <h3 className={cx(head, 'mb-2')}>Ripartizione di ogni versamento</h3>
          <Targets plan={plan} />
        </div>
        <div>
          <h3 className={cx(head, 'mb-2')}>Versamenti registrati</h3>
          <Executions id={plan.id} />
        </div>
      </div>
    </Card>
  );
}

export function PacPage({ phone }: { phone: boolean }) {
  const plans = usePlans();
  const today = useToday();
  const list = plans.data ? plansOf(plans.data) : null;
  const late = list ? overdue(list, today) : [];
  return (
    <div className="flex h-full flex-col">
      <PageBar phone={phone} back={phone ? '#/portafoglio' : '#/'} backLabel={phone ? 'Portafoglio' : 'Dashboard'} title={phone ? 'PAC' : 'Piani di accumulo'}
        right={list && list.length && !phone ? <span className="text-14 text-t2">Prossimi 7 giorni <span className="num text-t1">{outflowText(nextSevenDays(list, today))}</span></span> : null} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-[1100px] flex-col gap-3 p-3">
          {plans.error ? (
            <Card label="Piani"><Failure error={plans.error} onRetry={plans.reload} /></Card>
          ) : !list ? (
            <Card label="Piani"><Loading what="Lettura dei piani" /></Card>
          ) : list.length === 0 ? (
            <Card label="Piani">
              <Empty icon={CalendarClock} title="Nessun piano">
                Nessun piano di accumulo è registrato in UGT. Questa pagina li mostra, ma non ha ancora un modulo per crearne.
              </Empty>
            </Card>
          ) : (
            <>
              {late.length ? (
                <Notice tone="warn" title={late.length === 1 ? 'Un piano ha la data già passata' : `${late.length} piani hanno la data già passata`}>
                  UGT non esegue i versamenti e non sposta la data da solo: finché il piano non viene aggiornato resta quella vecchia.
                </Notice>
              ) : (
                <Notice>
                  I piani sono un promemoria: UGT ne conserva importo, cadenza e ripartizione, ma non invia ordini ai broker.
                </Notice>
              )}
              {phone ? (
                <p className="px-1 text-14 text-t2">Prossimi 7 giorni <span className="num text-t1">{outflowText(nextSevenDays(list, today))}</span></p>
              ) : null}
              {list.map((p) => <PlanCard key={p.id} plan={p} today={today} />)}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
