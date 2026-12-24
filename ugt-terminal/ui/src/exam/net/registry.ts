// Corsi, progetti e schede dei progetti di Network Analysis e di Social Media and Web Analytics.
// Indirizzi: #/esami/<corso>/<numero del progetto>/<scheda>[/<elemento>], per esempio #/esami/na/2/legami/NVDA.

export type TabDef = { id: string; label: string };
export type ProjectDef = { id: string; n: number; title: string; question: string; tabs: readonly TabDef[] };
export type CourseDef = { id: 'na' | 'smwa'; name: string; projects: readonly ProjectDef[] };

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
