import { useState } from 'react';
import { Responsive, type Layout, type Layouts as GridLayouts } from 'react-grid-layout';
import 'react-grid-layout/css/styles.css';
import 'react-resizable/css/styles.css';
import { SectionBoundary } from '../components/SectionBoundary';
import { useSize } from '../components/ui';
import { BASE_ROWS, COLS, WIDGETS, saveLayouts, useLayouts, type Item, type WidgetId } from '../lib/layout';
import { DecisionCard } from '../pages/DecisionPage';
import { NewsCard } from '../pages/NewsPage';
import { PacCard } from '../pages/PacPage';
import { PortfolioCard } from '../pages/PortfolioPage';
import { PriceCard } from '../pages/PricesPage';

// La dashboard del computer: cinque schede in una griglia. Si spostano trascinandole dalla barra
// del titolo e si ridimensionano dall'angolo; la disposizione viene ricordata. Nella disposizione
// di partenza le schede riempiono l'altezza della finestra senza far scorrere la pagina.

const GAP = 12;
const NAMES: Record<WidgetId, string> = { news: 'Notizie', prices: 'Prezzo', decision: 'Decisione', portfolio: 'Portafoglio', pac: 'PAC' };

function card(id: WidgetId) {
  switch (id) {
    case 'news': return <NewsCard draggable />;
    case 'prices': return <PriceCard draggable />;
    case 'decision': return <DecisionCard draggable />;
    case 'portfolio': return <PortfolioCard draggable />;
    case 'pac': return <PacCard draggable />;
  }
}

const plain = (list: Layout[] | undefined): Item[] | undefined => list?.map(({ i, x, y, w, h }) => ({ i, x, y, w, h }));

export function Dashboard() {
  const { layouts } = useLayouts();
  // la larghezza della griglia è quella misurata qui: il componente della libreria che la misura da
  // solo perde il conto quando gli si chiede di aspettare la prima misura
  const { ref, width, height } = useSize<HTMLDivElement>();
  const [breakpoint, setBreakpoint] = useState<'lg' | 'sm'>('lg');
  // righe alte quanto serve perché la disposizione di partenza riempia la finestra, mai meno di 24 px
  const fit = Math.floor((height - 2 * GAP - (BASE_ROWS - 1) * GAP) / BASE_ROWS);
  const rowHeight = breakpoint === 'lg' ? Math.max(24, fit) : 28;

  return (
    <div ref={ref} className="h-full overflow-y-auto overflow-x-hidden">
      {height > 0 && width > 0 ? (
        <Responsive
          width={width}
          layouts={layouts as unknown as GridLayouts}
          breakpoints={{ lg: 996, sm: 0 }}
          cols={COLS}
          rowHeight={rowHeight}
          margin={[GAP, GAP]}
          containerPadding={[GAP, GAP]}
          draggableHandle=".card-handle"
          draggableCancel=".card-action"
          onBreakpointChange={(bp: string) => setBreakpoint(bp === 'sm' ? 'sm' : 'lg')}
          onLayoutChange={(_current: Layout[], all: GridLayouts) => saveLayouts({ lg: plain(all.lg), sm: plain(all.sm) })}
        >
          {WIDGETS.map((id) => (
            <div key={id}>
              <SectionBoundary name={NAMES[id]}>{card(id)}</SectionBoundary>
            </div>
          ))}
        </Responsive>
      ) : null}
    </div>
  );
}
