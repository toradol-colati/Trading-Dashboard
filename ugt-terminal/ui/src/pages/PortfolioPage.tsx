import { Cell, Pie, PieChart } from 'recharts';
import { Landmark, Maximize2, Wallet } from 'lucide-react';
import { Card, CardBar, Empty, Failure, IconLink, Loading, Notice, PageBar, Tag, cx, useSize } from '../components/ui';
import { useApi } from '../lib/api';
import { ND, count, currencyName, currencySymbol, dayTime, dmy, money, pct, price, quantity } from '../lib/format';
import { groupsOf, lastUpdate, type ApiHolding, type Group, type Position } from './portfolio/data';

// Portafoglio. Mostra il costo di carico, cioè quanto è stato pagato, perché è l'unico numero che
// UGT conosce davvero: i prezzi di mercato non sono ancora collegati alle posizioni. Una valuta
// per volta, mai sommate. Se le posizioni non si leggono compare l'errore; se non ce ne sono, lo
// si dice con il motivo.

type Account = { id: string; broker_code: string; label: string; status: 'active' | 'inactive' | 'error' | 'syncing' | string; last_sync_at: string | null };

const REFRESH = 5 * 60_000;

const CLASS_NAMES: Record<string, string> = { crypto: 'cripto', equity: 'azioni', etf: 'ETF', cash: 'liquidità', bond: 'obbligazioni', fund: 'fondi', commodity: 'materie prime' };
const className = (c: string | null): string => (c ? CLASS_NAMES[c.toLowerCase()] ?? c.toLowerCase() : ND);

const BROKER_NAMES: Record<string, string> = {
  IBKR: 'Interactive Brokers', BINANCE: 'Binance', COINBASE: 'Coinbase', ROBINHOOD: 'Robinhood', YOUNGPLATFORM: 'Young Platform',
  YOUHODLER: 'YouHodler', TRADEREPUBLIC: 'Trade Republic',
};
const ACCOUNT_STATES: Record<string, string> = { active: 'attivo', inactive: 'non attivo', error: 'in errore', syncing: 'in aggiornamento' };

const useHoldings = () => useApi<ApiHolding[]>('/api/portfolio/aggregated', { refreshMs: REFRESH });
const useAccounts = () => useApi<Account[]>('/api/broker/accounts', { refreshMs: REFRESH });

/** Perché non c'è nessuna posizione: dipende dai conti collegati. */
function emptyReason(accounts: Account[] | null): string {
  if (!accounts) return 'Le posizioni arrivano dai conti dei broker collegati a UGT.';
  if (accounts.length === 0) return 'Nessun conto di un broker è collegato a UGT, quindi non ci sono posizioni da mostrare.';
  return `${count(accounts.length, 'conto collegato', 'conti collegati')}, ma nessuna posizione è stata ancora importata.`;
}

// ── ripartizione ─────────────────────────────────────────────────────────────

function Donut({ group, size }: { group: Group; size: number }) {
  const label = group.slices.map((s) => `${s.name} ${pct(s.share)}`).join(', ');
  return (
    <div className="shrink-0" role="img" aria-label={`Ripartizione del costo di carico: ${label}`}>
      <PieChart width={size} height={size}>
        <Pie data={group.slices} dataKey="value" nameKey="name" cx="50%" cy="50%" innerRadius={size * 0.31} outerRadius={size * 0.48}
          startAngle={90} endAngle={-270} paddingAngle={group.slices.length > 1 ? 2 : 0} stroke="none" isAnimationActive={false} rootTabIndex={-1}>
          {group.slices.map((s) => <Cell key={s.name} fill={s.color} />)}
        </Pie>
      </PieChart>
    </div>
  );
}

function Legend({ group }: { group: Group }) {
  // una griglia, così la colonna degli importi è larga quanto il più lungo e il nome tiene il resto
  return (
    <ul className="grid min-w-0 flex-1 grid-cols-[auto_minmax(0,1fr)_auto_auto] items-center gap-x-2 text-14">
      {group.slices.map((s) => (
        <li key={s.name} className="contents">
          <span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />
          <span className="num truncate py-1 font-medium text-t1">{s.name}</span>
          <span className="num py-1 text-right text-t1">{pct(s.share)}</span>
          <span className="num py-1 pl-2 text-right text-t2">{money(s.value, group.currency, 0)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Le posizioni di cui manca il costo, del tutto o in parte: dette, mai contate a zero. */
function MissingCost({ group }: { group: Group }) {
  const partial = group.positions.filter((p) => p.uncosted > 0);
  if (group.uncosted.length === 0 && partial.length === 0) return null;
  const whole = group.uncosted.map((p) => `${p.symbol} (${quantity(p.quantity)})`);
  const part = partial.map((p) => `${p.symbol} (${quantity(p.uncosted)} su ${quantity(p.quantity)})`);
  return (
    <p className="text-12 text-t2">
      Fuori dal totale perché senza costo noto: <span className="num">{[...whole, ...part].join(', ')}</span>.
    </p>
  );
}

function GroupSummary({ group, several, donut }: { group: Group; several: boolean; donut: number }) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
        <span className="text-14 text-t2">Costo di carico{several ? ` in ${currencyName(group.currency)}` : ''}</span>
        <span className="num text-20 font-semibold text-t1">{money(group.total, group.currency, 0)}</span>
      </div>
      {group.positions.length > 0 ? (
        <div className="flex items-center gap-4">
          {donut > 0 ? <Donut group={group} size={donut} /> : null}
          <Legend group={group} />
        </div>
      ) : null}
      <MissingCost group={group} />
    </div>
  );
}

// ── scheda della dashboard ───────────────────────────────────────────────────

export function PortfolioCard({ draggable, phone }: { draggable?: boolean; phone?: boolean }) {
  const holdings = useHoldings();
  const accounts = useAccounts();
  const { ref, width } = useSize<HTMLDivElement>();
  const rows = holdings.data;
  const groups = rows ? groupsOf(rows) : [];
  const updated = rows ? lastUpdate(rows) : null;
  // sotto i 330 px la ciambella toglie posto ai numeri: resta l'elenco
  const donut = width >= 330 ? 104 : 0;
  return (
    <Card label="Portafoglio" className={phone ? undefined : 'h-full'}>
      <CardBar icon={Wallet} title="Portafoglio" draggable={draggable} meta={updated ? <span>al <span className="num">{dmy(updated)}</span></span> : null}
        action={<IconLink icon={Maximize2} label="Apri il portafoglio a tutta pagina" href={phone ? '#/portafoglio/posizioni' : '#/portafoglio'} />} />
      <div ref={ref} className={cx('flex min-h-0 flex-1 flex-col gap-4 p-3', !phone && 'overflow-y-auto')}>
        {holdings.error ? (
          <Failure compact error={holdings.error} onRetry={holdings.reload} />
        ) : !rows ? (
          <Loading compact what="Lettura delle posizioni" />
        ) : groups.length === 0 ? (
          <Empty compact icon={Wallet} title="Nessuna posizione">{emptyReason(accounts.data)}</Empty>
        ) : (
          groups.map((g) => <GroupSummary key={g.currency} group={g} several={groups.length > 1} donut={donut} />)
        )}
      </div>
    </Card>
  );
}

// ── pagina ───────────────────────────────────────────────────────────────────

function PositionsTable({ group }: { group: Group }) {
  const all: (Position & { share: number | null })[] = [...group.positions, ...group.uncosted.map((p) => ({ ...p, share: null }))];
  const th = 'py-2 font-medium';
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] text-14">
        <caption className="sr-only">Posizioni in {group.currency}: quantità, costo medio, costo di carico e quota sul totale</caption>
        <thead>
          <tr className="border-b border-line text-12 text-t2">
            <th scope="col" className={cx(th, 'pl-4 text-left')}>Posizione</th>
            <th scope="col" className={cx(th, 'pl-3 text-left')}>Classe</th>
            <th scope="col" className={cx(th, 'text-right')}>Quantità</th>
            <th scope="col" className={cx(th, 'pl-4 text-right')}>Costo medio</th>
            <th scope="col" className={cx(th, 'pl-4 text-right')}>Costo di carico</th>
            <th scope="col" className={cx(th, 'pl-4 pr-4 text-right')}>Quota</th>
          </tr>
        </thead>
        <tbody>
          {all.map((p) => (
            <tr key={p.symbol} className="border-b border-line last:border-b-0">
              <td className="py-2 pl-4"><Tag>{p.symbol}</Tag></td>
              <td className="py-2 pl-3 text-t2">{className(p.assetClass)}</td>
              <td className="num py-2 text-right text-t1">
                {quantity(p.quantity)}
                {p.uncosted > 0 && p.cost !== null ? <span className="block text-12 text-t2">{quantity(p.uncosted)} senza costo</span> : null}
              </td>
              <td className="num py-2 pl-4 text-right text-t2">{p.avgCost === null ? 'non noto' : `${price(p.avgCost)}\u00a0${currencySymbol(p.currency)}`}</td>
              <td className="num py-2 pl-4 text-right text-t1">{p.cost === null || p.share === null ? <span className="text-t2">non noto</span> : money(p.cost, p.currency)}</td>
              <td className="num py-2 pl-4 pr-4 text-right text-t1">{p.share === null ? <span className="text-t2">fuori dal totale</span> : pct(p.share)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AccountsCard({ accounts }: { accounts: ReturnType<typeof useAccounts> }) {
  const list = accounts.data;
  return (
    <Card label="Conti collegati">
      <CardBar icon={Landmark} title="Conti collegati" meta={list && list.length ? <span className="num">{list.length}</span> : null} />
      {accounts.error ? (
        <Failure compact error={accounts.error} onRetry={accounts.reload} />
      ) : !list ? (
        <Loading compact what="Lettura dei conti" />
      ) : list.length === 0 ? (
        <Empty compact icon={Landmark} title="Nessun conto collegato">I conti dei broker si collegano a UGT con le loro chiavi di sola lettura.</Empty>
      ) : (
        <ul>
          {list.map((a) => (
            <li key={a.id} className="border-b border-line px-4 py-2 last:border-b-0">
              <div className="flex flex-wrap items-baseline gap-x-3 text-14">
                <span className="font-medium text-t1">{a.label}</span>
                <span className="text-t2">{BROKER_NAMES[a.broker_code] ?? a.broker_code}</span>
                <span className={cx('ml-auto', a.status === 'error' ? 'text-loss' : 'text-t2')}>{ACCOUNT_STATES[a.status] ?? a.status}</span>
              </div>
              <p className="text-12 text-t2">
                {a.last_sync_at ? <>ultima lettura <span className="num">{dayTime(a.last_sync_at)}</span></> : 'mai letto'}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function PortfolioPage({ phone }: { phone: boolean }) {
  const holdings = useHoldings();
  const accounts = useAccounts();
  const rows = holdings.data;
  const groups = rows ? groupsOf(rows) : [];
  const updated = rows ? lastUpdate(rows) : null;
  return (
    <div className="flex h-full flex-col">
      <PageBar phone={phone} back={phone ? '#/portafoglio' : '#/'} backLabel={phone ? 'Portafoglio' : 'Dashboard'} title={phone ? 'Posizioni' : 'Portafoglio'}
        right={updated ? <span className="text-14 text-t2">al <span className="num">{dmy(updated)}</span></span> : null} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-[1100px] flex-col gap-3 p-3">
          {holdings.error ? (
            <Card label="Posizioni"><Failure error={holdings.error} onRetry={holdings.reload} /></Card>
          ) : !rows ? (
            <Card label="Posizioni"><Loading what="Lettura delle posizioni" /></Card>
          ) : groups.length === 0 ? (
            <Card label="Posizioni"><Empty icon={Wallet} title="Nessuna posizione">{emptyReason(accounts.data)}</Empty></Card>
          ) : (
            <>
              <Notice>
                Il numero mostrato è il costo di carico: quanto è stato pagato, non quanto vale oggi. I prezzi di mercato non sono
                ancora collegati alle posizioni, e importi in valute diverse non vengono sommati.
              </Notice>
              {groups.map((g) => (
                <Card key={g.currency} label={`Posizioni in ${g.currency}`}>
                  <div className="p-4">
                    <GroupSummary group={g} several={groups.length > 1} donut={phone ? 0 : 136} />
                  </div>
                  <div className="border-t border-line">
                    <PositionsTable group={g} />
                  </div>
                </Card>
              ))}
            </>
          )}
          <AccountsCard accounts={accounts} />
        </div>
      </div>
    </div>
  );
}
