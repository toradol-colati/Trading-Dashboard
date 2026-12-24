// I progetti d'esame, corso per corso: è l'elenco da cui nascono la barra laterale, la pagina
// d'ingresso e le schede di ogni progetto.
//
// Bayesian Econometrics e Predictive Business and Finance hanno un progetto ciascuno, con pagine
// proprie: #/esami/bayesian/<scheda>[/<asset>] e #/esami/pbf. Network Analysis e Social Media and
// Web Analytics hanno più progetti, le cui schede sono scritte dal servizio exam-networks:
// #/esami/<corso>/<numero del progetto>/<scheda>[/<elemento>], per esempio #/esami/na/2/legami/NVDA.

export type TabDef = { id: string; label: string };
export type ProjectDef = { id: string; n: number; title: string; question: string; tabs: readonly TabDef[] };
export type CourseDef = { id: 'na' | 'smwa'; name: string; projects: readonly ProjectDef[] };

// Titolo e descrizione di questi due progetti sono provvisori: si cambiano qui.
export type SingleDef = { id: 'bayesian' | 'pbf'; course: string; title: string; question: string; tabs: readonly TabDef[] };
export const SINGLES: readonly SingleDef[] = [
  {
    id: 'bayesian', course: 'Bayesian Econometrics', title: 'Volatilità e VaR del prossimo giorno',
    question: "Più modelli prevedono volatilità e VaR di ogni asset per il giorno di borsa successivo; una regola settimanale dice se mantenere o ridurre l'acquisto del PAC.",
    tabs: [{ id: 'panoramica', label: 'Panoramica' }, { id: 'asset', label: 'Asset' }, { id: 'modelli', label: 'Modelli' },
      { id: 'pac', label: 'Decisione PAC' }, { id: 'jpr', label: 'Replica JPR' }],
  },
  {
    id: 'pbf', course: 'Predictive Business and Finance', title: 'Volatilità realizzata con i modelli del corso',
    question: 'La stessa previsione del progetto Bayesian con i modelli frequentisti del corso: stessi asset, stessa finestra, stesse misure.',
    tabs: [],
  },
];

export const COURSES: readonly CourseDef[] = [
  {
    id: 'na', name: 'Network Analysis',
    projects: [
      {
        id: 'na1', n: 1, title: 'Quanto portafoglio tocca una notizia',
        question: 'Aprendo ogni ETF nei titoli che contiene: quanta parte del portafoglio riguarda una società, e una notizia.',
        tabs: [{ id: 'portafoglio', label: 'Portafoglio' }, { id: 'notizie', label: 'Notizie' }, { id: 'versamento', label: 'Prossimo versamento' },
          { id: 'controllo', label: 'Controllo' }, { id: 'rete', label: 'Rete' }],
      },
      {
        id: 'na2', n: 2, title: 'La notizia su A che muove B',
        question: 'Clienti, fornitori e concorrenti dichiarati nei bilanci: quali società sono collegate a quella della notizia.',
        tabs: [{ id: 'legami', label: 'Legami' }, { id: 'notizie', label: 'Notizie' }, { id: 'verifica', label: 'Verifica' }, { id: 'rete', label: 'Rete' }],
      },
      {
        id: 'na3', n: 3, title: 'Cosa crolla se cade una stablecoin',
        question: 'Quali protocolli tengono un token, per quanto, e chi viene colpito al secondo giro.',
        tabs: [{ id: 'scenario', label: 'Scenario' }, { id: 'parita', label: 'Parità' }, { id: 'verifica', label: 'Verifica' }, { id: 'rete', label: 'Rete' }],
      },
      {
        id: 'na4', n: 4, title: 'Chi copia chi tra le testate',
        question: 'Quali articoli sono copie dello stesso lancio e quanto ogni fonte viene ripresa dalle altre.',
        tabs: [{ id: 'copie', label: 'Copie' }, { id: 'fonti', label: 'Fonti' }, { id: 'verifica', label: 'Verifica' }, { id: 'rete', label: 'Rete' }],
      },
    ],
  },
  {
    id: 'smwa', name: 'Social Media and Web Analytics',
    projects: [
      {
        id: 'smwa1', n: 1, title: 'Chi ci ha preso',
        question: 'Registro delle previsioni lette, con il punteggio di ogni autore alla scadenza.',
        tabs: [{ id: 'registro', label: 'Registro' }, { id: 'autori', label: 'Autori' }, { id: 'regola', label: 'Regola' }],
      },
      {
        id: 'smwa2', n: 2, title: 'Notizia nuova o già vecchia',
        question: 'Per tipo di notizia: quanto spesso i social arrivano prima, e di quante ore.',
        tabs: [{ id: 'oggi', label: 'Oggi' }, { id: 'regola', label: 'Regola' }, { id: 'temi', label: 'Temi' }],
      },
      {
        id: 'smwa3', n: 3, title: 'Entusiasmo vero o spinta coordinata',
        question: 'Se un token è stato oggetto di pump organizzati, e i segni tipici con i valori di oggi.',
        tabs: [{ id: 'cerca', label: 'Cerca' }, { id: 'segni', label: 'Segni' }, { id: 'gruppi', label: 'Gruppi' }, { id: 'verifica', label: 'Verifica' }],
      },
    ],
  },
];

export const courseOf = (id: string | undefined) => COURSES.find((c) => c.id === id);

/** Il passo del servizio exam-networks il cui messaggio è "l'ultimo risultato" del progetto nella pagina d'ingresso. */
export const DAILY_STEP: Record<string, string> = {
  na1: 'na1_daily', na2: 'na2_daily', na3: 'na3_daily', na4: 'na4_copies',
  smwa1: 'smwa1_daily', smwa2: 'smwa2_daily', smwa3: 'smwa3_daily',
};

/** Una voce dell'elenco dei progetti: dove porta, a che corso appartiene, come si chiama. */
export type Entry = { id: string; path: string; course: string; title: string; question: string };

/** Tutti i progetti in ordine, raggruppati per corso. */
export const CATALOG: readonly { course: string; projects: readonly Entry[] }[] = [
  ...SINGLES.map((s) => ({ course: s.course, projects: [{ id: s.id, path: s.id, course: s.course, title: s.title, question: s.question }] })),
  ...COURSES.map((c) => ({
    course: c.name,
    projects: c.projects.map((p) => ({ id: p.id, path: `${c.id}/${p.n}`, course: c.name, title: p.title, question: p.question })),
  })),
];
