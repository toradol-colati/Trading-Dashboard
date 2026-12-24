import { describe, expect, it } from 'vitest';
import type { Load, PipelineStatus, Summary } from './data';
import { atWords, bayesRow, clockOrDay, netRow, nextUpdate, pacLine, pbfRow, projectRows, NONE } from './landing';
import { CATALOG } from './net/registry';
import type { NetStatus, StepStatus } from './net/types';

// Le date sono costruite nell'ora del dispositivo, così la prova non dipende dal fuso in cui gira.
const at = (d: number, h: number, m: number) => new Date(2026, 11, d, h, m, 0);
const now = at(24, 12, 0);

const entry = (id: string) => CATALOG.flatMap((g) => g.projects).find((p) => p.id === id)!;

const asset = (name: string, p: number, action: 'keep' | 'reduce') =>
  ({ asset: name, data_through: '2026-12-23', decision: { p_high: p, action_equal_losses: action } }) as unknown as Summary['assets'][number];
const summary = (assets: Summary['assets']): Load<Summary> =>
  ({ state: 'ok', data: { project: 'bayesian', generated: at(24, 0, 41).toISOString(), assets } });
const pipeline = (ok: boolean): Load<PipelineStatus> =>
  ({ state: 'ok', data: { last_start: at(24, 0, 30).toISOString(), last_end: at(24, 0, 56).toISOString(), ok, log: 'logs/run.log' } });

const step = (over: Partial<StepStatus>): StepStatus => ({
  name: 'na1_daily', project: 'na1', title: 'Portafoglio aperto', lane: 'light', period: 'daily', running: false,
  ok: true, message: '7 posizioni, 28.000 €', last_ok: at(24, 0, 51).toISOString(), end: at(24, 0, 51).toISOString(),
  next: at(25, 3, 30).toISOString(), triggers: [], ...over,
});
const net = (steps: StepStatus[], updated: Date = now): Load<NetStatus> =>
  ({ state: 'ok', data: { service: 'exam-networks', updated: updated.toISOString(), started: at(23, 9, 0).toISOString(), inputs: {}, sec_contact: false, steps } });

describe('ore e giorni nelle righe', () => {
  it("scrive l'ora se è di oggi e il giorno altrimenti", () => {
    expect(clockOrDay(at(24, 0, 41).toISOString(), now)).toBe('00:41');
    expect(clockOrDay(at(22, 9, 5).toISOString(), now)).toBe('22/12');
    expect(clockOrDay(null, now)).toBeNull();
  });
  it('nelle frasi distingue oggi dagli altri giorni', () => {
    expect(atWords(at(24, 0, 56).toISOString(), now)).toBe('alle 00:56');
    expect(atWords(at(22, 0, 56).toISOString(), now)).toBe('il 22/12 alle 00:56');
  });
});

describe('progetto Bayesian', () => {
  it('dice su quali asset la regola riduce e la probabilità più alta', () => {
    const s = summary([asset('BTC', 0.31, 'keep'), asset('SOL', 0.62, 'reduce'), asset('SUI', 0.55, 'reduce')]);
    expect(pacLine((s as { data: Summary }).data)).toBe('PAC: ridurre su SOL e SUI; probabilità di una settimana ad alta volatilità fino al 62%');
    const r = bayesRow(entry('bayesian'), s, pipeline(true), now);
    expect(r.state).toBe('ok');
    expect(r.updated).toBe(at(24, 0, 41).toISOString());
  });
  it('quando nessun asset supera la soglia dice di mantenere su tutti', () => {
    const s = summary([asset('BTC', 0.31, 'keep'), asset('ETH', 0.12, 'keep')]);
    expect(bayesRow(entry('bayesian'), s, pipeline(true), now).result)
      .toBe('PAC: mantenere su tutti i 2 asset; probabilità di una settimana ad alta volatilità al più 31%');
  });
  it('con molti asset da ridurre li conta invece di elencarli', () => {
    const s = summary(['A', 'B', 'C', 'D'].map((n) => asset(n, 0.7, 'reduce')).concat(asset('E', 0.1, 'keep')));
    expect(bayesRow(entry('bayesian'), s, pipeline(true), now).result).toMatch(/^PAC: ridurre su 4 asset su 5;/);
  });
  it("un'esecuzione fallita è un avviso, con il giorno a cui sono fermi i dati", () => {
    const r = bayesRow(entry('bayesian'), summary([asset('BTC', 0.31, 'keep')]), pipeline(false), now);
    expect(r.state).toBe('failed');
    expect(r.result).toBe('Ultima esecuzione fallita alle 00:56, dati fermi al 24/12');
  });
  it('senza file dei risultati il progetto è in preparazione, e un errore resta un errore', () => {
    expect(bayesRow(entry('bayesian'), { state: 'missing', message: 'x' }, pipeline(true), now)).toMatchObject({ state: 'none', result: NONE });
    expect(bayesRow(entry('bayesian'), { state: 'error', message: 'Il server non risponde.' }, pipeline(true), now))
      .toMatchObject({ state: 'error', result: 'Il server non risponde.' });
    expect(bayesRow(entry('bayesian'), summary([]), pipeline(true), now).state).toBe('failed');
  });
});

describe('progetto PBF', () => {
  it('senza risultati è in preparazione', () => {
    expect(pbfRow(entry('pbf'), { state: 'missing', message: 'x' })).toMatchObject({ state: 'none', result: NONE, updated: null });
    expect(pbfRow(entry('pbf'), summary([])).state).toBe('none');
  });
  it('con i risultati dice quanti asset e fino a che giorno', () => {
    expect(pbfRow(entry('pbf'), summary([asset('BTC', 0.1, 'keep'), asset('ETH', 0.1, 'keep')])).result)
      .toBe('Previsioni per 2 asset, dati al 23/12/2026');
  });
});

describe('progetti di rete', () => {
  it("mostra il messaggio dell'ultimo calcolo riuscito, con la maiuscola", () => {
    const r = netRow(entry('na4'), net([step({ name: 'na4_copies', project: 'na4', message: '49 gruppi di articoli con lo stesso testo' })]), now);
    expect(r).toMatchObject({ state: 'ok', result: '49 gruppi di articoli con lo stesso testo', aside: null });
    const lower = netRow(entry('na2'), net([step({ name: 'na2_daily', project: 'na2', message: 'nessun legame: nessun bilancio letto' })]), now);
    expect(lower.result).toBe('Nessun legame: nessun bilancio letto');
  });
  it('un passo fallito diventa un avviso, con il giorno a cui sono fermi i suoi dati', () => {
    const steps = [
      step({ name: 'na3_daily', project: 'na3', message: '64 stablecoin seguite' }),
      step({ name: 'na3_map', project: 'na3', ok: false, end: at(24, 0, 56).toISOString(), last_ok: at(22, 1, 0).toISOString(), message: 'errore' }),
    ];
    const r = netRow(entry('na3'), net(steps), now);
    expect(r.state).toBe('failed');
    expect(r.result).toBe('Passo fallito alle 00:56, dati fermi al 22/12');
    const never = netRow(entry('na3'), net([steps[0], { ...steps[1], last_ok: null }]), now);
    expect(never.result).toBe('Passo fallito alle 00:56, mai riuscito finora');
  });
  it('il guasto di un passo comune seguito dal progetto vale per il progetto', () => {
    const steps = [
      step({ name: 'feed', project: 'common', ok: false, message: 'database non raggiungibile' }),
      step({ name: 'na1_daily', project: 'na1', triggers: ['positions', 'step:feed'] }),
      step({ name: 'smwa3_daily', project: 'smwa3', triggers: ['tokens'] }),
    ];
    expect(netRow(entry('na1'), net(steps), now).state).toBe('failed');
    expect(netRow(entry('smwa3'), net(steps), now).state).toBe('ok');
  });
  it('un passo in attesa non è un guasto: resta il risultato, con una riga in più', () => {
    const steps = [
      step({ name: 'na1_daily', project: 'na1' }),
      step({ name: 'na1_study', project: 'na1', ok: false, waits: true, last_ok: null, message: 'contatto per la SEC non impostato' }),
    ];
    expect(netRow(entry('na1'), net(steps), now)).toMatchObject({ state: 'ok', result: '7 posizioni, 28.000 €', aside: '1 passo in attesa' });
  });
  it('senza un primo risultato il progetto è in preparazione, o dice che cosa aspetta', () => {
    expect(netRow(entry('na1'), net([]), now)).toMatchObject({ state: 'none', result: NONE });
    expect(netRow(entry('na1'), net([step({ last_ok: null, ok: null, running: true })]), now).result).toBe('Primo calcolo in corso');
    const blocked = netRow(entry('na1'), net([step({ last_ok: null, ok: false, waits: true, message: 'manca il contatto' })]), now);
    expect(blocked).toMatchObject({ state: 'waiting', result: 'In attesa: manca il contatto' });
    expect(netRow(entry('na1'), { state: 'missing', message: 'x' }, now).state).toBe('none');
  });
  it('un servizio che non scrive più il suo stato è un avviso', () => {
    const r = netRow(entry('na1'), net([step({})], at(24, 11, 40)), now);
    expect(r.state).toBe('failed');
    expect(r.result).toBe('Servizio fermo dal 24/12, 11:40');
  });
});

describe("pagina d'ingresso", () => {
  const loads = {
    bayes: summary([asset('BTC', 0.31, 'keep')]), pbf: { state: 'missing', message: 'x' } as Load<Summary>, status: pipeline(true),
    net: net([step({})]),
  };
  it('elenca tutti i progetti del catalogo, corso per corso', () => {
    const groups = projectRows(loads, now);
    expect(groups.map((g) => g.course)).toEqual(['Bayesian Econometrics', 'Predictive Business and Finance', 'Network Analysis', 'Social Media and Web Analytics']);
    expect(groups.flatMap((g) => g.rows)).toHaveLength(9);
    expect(groups[2].rows[0]).toMatchObject({ id: 'na1', path: 'na/1', state: 'ok' });
  });
  it('il prossimo aggiornamento è il primo in programma, e ignora quelli passati', () => {
    const soon = at(24, 13, 15).toISOString();
    const n = net([step({ next: soon }), step({ name: 'x', next: at(24, 9, 0).toISOString() })]);
    expect(nextUpdate(n, now)).toBe(new Date(soon).toISOString());
    // senza lo stato del servizio resta la corsa notturna di Bayesian, alle 00:30 UTC
    const nightly = nextUpdate({ state: 'loading' }, now)!;
    expect(new Date(nightly).getUTCHours()).toBe(0);
    expect(new Date(nightly).getUTCMinutes()).toBe(30);
    expect(Date.parse(nightly)).toBeGreaterThan(now.getTime());
  });
});
