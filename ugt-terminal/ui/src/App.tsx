import { Suspense, lazy, useState } from 'react';
import { Footer, Header, PhoneTabBar, PhoneTopBar, type Section } from './app/Frame';
import { Dashboard } from './app/Dashboard';
import { SystemDialog } from './app/SystemDialog';
import { SectionBoundary } from './components/SectionBoundary';
import { Empty, Loading } from './components/ui';
import { useHashRoute } from './hooks/useHashRoute';
import { useIsMobile } from './hooks/useIsMobile';
import { SystemContext, useSystemState } from './lib/system';
import { DecisionCard, DecisionPage } from './pages/DecisionPage';
import { NewsCard, NewsPage } from './pages/NewsPage';
import { PacCard, PacPage } from './pages/PacPage';
import { PortfolioCard, PortfolioPage } from './pages/PortfolioPage';
import { PriceCard, PricesPage } from './pages/PricesPage';

// La sezione Esami viene caricata solo quando la si apre: è la parte più pesante (grafici, reti).
const ExamSection = lazy(() => import('./exam/ExamSection'));

// Indirizzi (tutti nella parte dopo #, così vanno con qualsiasi server e con i tasti del browser):
//   #/                          dashboard
//   #/news[/<giorno>[/<id>]]    notizie, con l'articolo aperto
//   #/prezzi[/<coppia>]         prezzo
//   #/portafoglio[/posizioni]  #/pac  #/decisione
//   #/esami[/...]               progetti d'esame

function sectionOf(first: string): Section {
  if (first === 'esami') return 'exams';
  if (first === 'news') return 'news';
  if (first === 'portafoglio' || first === 'pac' || first === 'decisione') return 'portfolio';
  return 'dashboard';
}

/** Sul telefono le schermate di primo livello hanno il logo in alto; le altre una barra con il ritorno. */
function phoneRoot(parts: string[]): boolean {
  const [first, , third] = parts;
  if (!first) return true;
  if (first === 'news') return !third;
  if (first === 'portafoglio') return parts.length === 1;
  if (first === 'esami') return parts.length === 1;
  return false;
}

const Stack = ({ children }: { children: React.ReactNode }) => <div className="flex flex-col gap-3 p-3">{children}</div>;

export default function App() {
  const { parts, go } = useHashRoute();
  const phone = useIsMobile();
  const system = useSystemState();
  const [systemOpen, setSystemOpen] = useState(false);
  const [first, second, third] = parts;
  const section = sectionOf(first ?? '');

  let page: React.ReactNode;
  if (!first) {
    page = phone ? (
      <Stack>
        <SectionBoundary name="Prezzo"><PriceCard phone /></SectionBoundary>
        <SectionBoundary name="Notizie"><NewsCard phone /></SectionBoundary>
      </Stack>
    ) : <Dashboard />;
  } else if (first === 'news') {
    page = <NewsPage day={second ?? null} id={third ?? null} phone={phone} go={go} />;
  } else if (first === 'prezzi') {
    page = <PricesPage symbol={second ?? null} phone={phone} go={go} />;
  } else if (first === 'portafoglio') {
    // sul telefono "Portafoglio" è una scheda della barra in basso con tre riquadri; le posizioni
    // una per una stanno un livello sotto
    page = phone && !second ? (
      <Stack>
        <SectionBoundary name="Portafoglio"><PortfolioCard phone /></SectionBoundary>
        <SectionBoundary name="Decisione"><DecisionCard phone /></SectionBoundary>
        <SectionBoundary name="PAC"><PacCard phone /></SectionBoundary>
      </Stack>
    ) : <PortfolioPage phone={phone} />;
  } else if (first === 'pac') {
    page = <PacPage phone={phone} />;
  } else if (first === 'decisione') {
    page = <DecisionPage phone={phone} />;
  } else if (first === 'esami') {
    page = (
      <Suspense fallback={<Loading what="Caricamento della sezione Esami" />}>
        <ExamSection route={parts.slice(1)} go={(path: string) => go(path ? `esami/${path}` : 'esami')} phone={phone} />
      </Suspense>
    );
  } else {
    page = (
      <Empty title="Pagina non trovata">
        A questo indirizzo non c'è niente. <a href="#/" className="text-accent underline">Torna alla dashboard</a>.
      </Empty>
    );
  }

  return (
    <SystemContext.Provider value={system}>
      {/* i margini sicuri tengono il contenuto fuori dalla tacca del telefono, anche in orizzontale; altrove valgono zero */}
      <div className="flex h-[100dvh] flex-col bg-bg pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)] pt-[env(safe-area-inset-top)] text-t1">
        {phone ? (phoneRoot(parts) ? <PhoneTopBar onSystem={() => setSystemOpen(true)} /> : null) : <Header section={section} onSystem={() => setSystemOpen(true)} />}
        <main className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          <SectionBoundary name="Pagina" resetKey={parts.join('/')}>{page}</SectionBoundary>
        </main>
        {phone ? <PhoneTabBar section={section} /> : <Footer />}
        <SystemDialog open={systemOpen} onOpenChange={setSystemOpen} />
      </div>
    </SystemContext.Provider>
  );
}
