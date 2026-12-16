import { Suspense, lazy, useEffect, useMemo, useRef, useState, type ComponentType } from 'react'
import {
  BarChart3,
  CalendarClock,
  Circle,
  GraduationCap,
  LayoutDashboard,
  LayoutGrid,
  type LucideIcon,
  Loader2,
  Maximize2,
  Newspaper,
  Settings,
  Terminal as TerminalIcon,
  Wallet,
  X
} from 'lucide-react'
import * as RGL from 'react-grid-layout'
import 'react-grid-layout/css/styles.css'
import 'react-resizable/css/styles.css'

import { NewsPage } from './pages/NewsPage'
import { PricesPage } from './pages/PricesPage'
import { DecisionPage } from './pages/DecisionPage'
import { PortfolioPage } from './pages/PortfolioPage'
import { PacPage } from './pages/PacPage'
import { useIsMobile } from './hooks/useIsMobile'
import { useHashRoute } from './hooks/useHashRoute'
import { SectionBoundary } from './components/SectionBoundary'

// Sezione Progetti d'esame: pagina separata dalla dashboard (#/esami), caricata solo quando si apre
const ExamSection = lazy(() => import('./exam/ExamSection'))

const ResponsiveGrid = RGL.Responsive
const WidthProvider = RGL.WidthProvider
const ResponsiveGridLayout = WidthProvider(ResponsiveGrid)

// Altezza della card su telefono. Le news hanno una lista che scorre al suo
// interno, quindi serve un'altezza fissa; le altre card crescono col contenuto.
const MOBILE_CARD_HEIGHT: Record<string, string> = {
  news: 'h-[34rem]',
}

type WidgetDefinition = {
  id: string
  title: string
  icon: LucideIcon
  component: ComponentType<any>
}

function App() {
  const [isSystemOnline] = useState(true)
  const isMobile = useIsMobile()
  const [expandedWidgetId, setExpandedWidgetId] = useState<string | null>(null)
  const [expandedNewsArticleId, setExpandedNewsArticleId] = useState<string | null>(null)
  const { parts, go } = useHashRoute()
  const view = parts[0] === 'esami' ? 'exam' : 'dashboard'
  const route = parts.join('/')
  const mainRef = useRef<HTMLElement>(null)

  // cambio di vista o di scheda: si riparte dall'alto e si chiude una card ingrandita
  useEffect(() => {
    mainRef.current?.scrollTo({ top: 0 })
  }, [route])
  useEffect(() => {
    setExpandedWidgetId(null)
    setExpandedNewsArticleId(null)
  }, [view])

  const initialLayout = [
    { i: 'news', x: 0, y: 0, w: 6, h: 6 },
    { i: 'prices', x: 6, y: 0, w: 6, h: 4 },
    { i: 'decision', x: 6, y: 4, w: 6, h: 5 },
    { i: 'portfolio', x: 0, y: 6, w: 4, h: 3 },
    { i: 'pac', x: 4, y: 6, w: 2, h: 3 },
  ]

  const layouts = {
    lg: initialLayout,
    md: initialLayout,
    sm: initialLayout,
    xs: initialLayout,
    xxs: initialLayout
  }

  const widgets: WidgetDefinition[] = [
    { id: 'news', title: 'ANALYSIS_NEWS', component: NewsPage, icon: Newspaper },
    { id: 'prices', title: 'TERMINAL_PRICE', component: PricesPage, icon: BarChart3 },
    { id: 'decision', title: 'STRATEGIC_DECISION', component: DecisionPage, icon: LayoutDashboard },
    { id: 'portfolio', title: 'BROKER_PORTFOLIO', component: PortfolioPage, icon: Wallet },
    { id: 'pac', title: 'PAC_ENGINE', component: PacPage, icon: CalendarClock },
  ]

  const expandedWidget = useMemo(
    () => widgets.find((widget) => widget.id === expandedWidgetId) || null,
    [expandedWidgetId],
  )

  const openWidget = (widgetId: string, articleId?: string) => {
    setExpandedWidgetId(widgetId)
    setExpandedNewsArticleId(articleId || null)
  }

  const closeExpandedWidget = () => {
    setExpandedWidgetId(null)
    setExpandedNewsArticleId(null)
  }

  const renderWidget = (widget: WidgetDefinition, isWidget: boolean) => {
    const Component = widget.component

    if (widget.id === 'news') {
      return (
        <Component
          isWidget={isWidget}
          onRequestExpand={(articleId?: string) => openWidget('news', articleId)}
          initialArticleId={!isWidget ? expandedNewsArticleId : null}
        />
      )
    }

    return <Component isWidget={isWidget} />
  }

  const renderCard = (widget: WidgetDefinition, className = '') => (
    <div
      key={widget.id}
      className={`${className} bg-[#0d0d0d] border border-[#1a1a1a] flex flex-col group hover:border-neoGreen/50 transition-all duration-300 shadow-[0_0_20px_rgba(0,0,0,0.5)]`}
    >
      <div className="h-8 border-b border-[#1a1a1a] bg-[#121212] flex items-center justify-between px-3 widget-drag-handle cursor-grab active:cursor-grabbing group-hover:bg-[#1a1a1a]">
        <div className="flex items-center gap-2">
          <widget.icon size={12} className="text-neoGreen opacity-70" />
          <span className="text-[10px] font-bold uppercase tracking-[0.2em] text-[#888] group-hover:text-neoGreen transition-colors flex items-center gap-2">
            {widget.title}
            <div className="h-1 w-1 rounded-full bg-neoGreen opacity-0 group-hover:opacity-100" />
          </span>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onMouseDown={(event) => event.stopPropagation()}
            onClick={() => openWidget(widget.id)}
            className="text-[#333] hover:text-white transition-colors"
          >
            <Maximize2 size={10} />
          </button>
        </div>
      </div>
      <div className="flex-1 overflow-hidden relative bg-black/40">
        {renderWidget(widget, true)}
      </div>
    </div>
  )

  return (
    <div className="flex flex-col h-screen max-md:h-[100dvh] w-screen bg-[#0a0a0a] text-white overflow-hidden font-mono selection:bg-[#00ff41] selection:text-black">
      <header className="h-14 border-b border-neoGreen/20 flex items-center justify-between px-6 max-md:px-3 bg-black z-50">
        <div className="flex items-center gap-4 max-md:gap-2 max-md:min-w-0">
          <TerminalIcon className="text-neoGreen animate-pulse max-md:shrink-0" size={20} />
          <h1 className="font-bold tracking-tighter text-xl max-md:text-base whitespace-nowrap text-neoGreen">
            UGT.STRAT v1.0.5 <span className="text-[10px] bg-neoGreen/10 px-1 border border-neoGreen/30 ml-2">STABLE</span>
          </h1>
          <div className="h-4 w-px bg-[#2a2a2a] mx-2 max-md:hidden" />
          <div className="flex items-center gap-2 text-[10px] text-[#606060] uppercase tracking-[0.2em]">
            <Circle size={6} fill={isSystemOnline ? '#00ff41' : '#ff3e3e'} className={isSystemOnline ? 'animate-pulse' : ''} />
            <span className="max-md:hidden">CORE_STATUS: {isSystemOnline ? 'HEALTHY' : 'CRITICAL'}</span>
          </div>
          <div className="h-4 w-px bg-[#2a2a2a] mx-2 max-md:hidden" />
          <nav aria-label="Sezioni" className="flex items-center shrink-0">
            <div className="flex border border-[#222] max-md:hidden">
              {([['dashboard', 'DASHBOARD', LayoutGrid, ''], ['exam', 'ESAMI', GraduationCap, 'esami']] as const).map(([id, label, Icon, path]) => (
                <button
                  key={id}
                  type="button"
                  title={id === 'exam' ? "Progetti d'esame" : 'Dashboard'}
                  aria-current={view === id ? 'page' : undefined}
                  onClick={() => go(path)}
                  className={`flex h-7 items-center gap-1.5 px-2 text-[10px] font-bold uppercase tracking-[0.2em] transition-colors ${view === id ? 'bg-neoGreen/10 text-neoGreen' : 'text-[#606060] hover:text-white'}`}
                >
                  <Icon size={13} />
                  <span className="hidden xl:inline">{label}</span>
                </button>
              ))}
            </div>
            <button
              type="button"
              title={view === 'exam' ? 'Dashboard' : "Progetti d'esame"}
              aria-label={view === 'exam' ? 'Torna alla dashboard' : "Apri i progetti d'esame"}
              onClick={() => go(view === 'exam' ? '' : 'esami')}
              className={`md:hidden p-1.5 transition-colors ${view === 'exam' ? 'text-neoGreen' : 'text-[#8a8a8a] hover:text-neoGreen'}`}
            >
              {view === 'exam' ? <LayoutGrid size={16} /> : <GraduationCap size={16} />}
            </button>
          </nav>
        </div>
        <div className="flex items-center gap-6 text-[10px] uppercase text-[#606060] font-bold max-md:shrink-0">
          <div className="hidden lg:flex gap-6">
            <span className="border-l border-[#222] pl-4">MEM: 124MB</span>
            <span className="border-l border-[#222] pl-4 text-white">CPU: 4.2%</span>
            <span className="border-l border-[#222] pl-4">NET: 42KB/S</span>
          </div>
          <button className="hover:text-neoGreen transition-all hover:scale-110">
            <Settings size={18} />
          </button>
        </div>
      </header>

      <main ref={mainRef} className="flex-1 overflow-y-auto p-2 bg-[#050505]">
        {view === 'exam' ? (
          <SectionBoundary name="Progetti d'esame" resetKey={route}>
            <Suspense
              fallback={
                <div className="flex items-center gap-2 p-6 text-[10px] uppercase tracking-[0.2em] text-[#606060]">
                  <Loader2 size={12} className="animate-spin" /> Caricamento
                </div>
              }
            >
              <ExamSection route={parts.slice(1)} go={(path: string) => go(`esami/${path}`)} />
            </Suspense>
          </SectionBoundary>
        ) : isMobile ? (
          <div className="flex flex-col gap-[10px] p-[10px]">
            {widgets.map((widget) => renderCard(widget, MOBILE_CARD_HEIGHT[widget.id] || ''))}
          </div>
        ) : (
          <ResponsiveGridLayout
            className="layout"
            layouts={layouts}
            breakpoints={{ lg: 1200, md: 996, sm: 768, xs: 480, xxs: 0 }}
            cols={{ lg: 12, md: 10, sm: 6, xs: 4, xxs: 2 }}
            rowHeight={80}
            draggableHandle=".widget-drag-handle"
            margin={[10, 10]}
          >
            {widgets.map((widget) => renderCard(widget))}
          </ResponsiveGridLayout>
        )}
      </main>

      {expandedWidget && (
        <div className="fixed inset-0 z-[80] bg-[rgba(2,4,10,0.82)] backdrop-blur-sm p-4 max-md:p-0">
          <div className="flex h-full flex-col rounded-[28px] max-md:rounded-none border border-[#1d2533] bg-[#06090f] shadow-[0_28px_100px_rgba(0,0,0,0.55)]">
            <div className="flex h-14 items-center justify-between border-b border-[#18202e] px-5 max-md:px-3">
              <div className="flex items-center gap-3 max-md:min-w-0">
                <expandedWidget.icon size={14} className="text-[#8fb0ff]" />
                <span className="text-[12px] uppercase tracking-[0.26em] max-md:tracking-[0.14em] max-md:truncate text-[#dfe7ff]">{expandedWidget.title}</span>
              </div>
              <button
                type="button"
                onClick={closeExpandedWidget}
                className="inline-flex items-center gap-2 rounded-full border border-[#2a3240] bg-[#0e141d] px-3 py-2 text-[11px] uppercase tracking-[0.18em] text-[#d8e1ff] hover:border-[#6280ff]"
              >
                <X size={13} />
                Chiudi
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-hidden">
              {renderWidget(expandedWidget, false)}
            </div>
          </div>
        </div>
      )}

      <footer className="h-8 border-t border-[#1a1a1a] bg-[#050505] flex items-center px-4 justify-between text-[9px] font-bold uppercase text-[#333] max-md:whitespace-nowrap max-md:overflow-hidden">
        <div className="flex gap-8">
          <span className="flex items-center gap-2 italic">
            <div className="h-1.5 w-1.5 rounded-full bg-neoGreen animate-ping" /> ROOT@TERMINAL:~# DATA_INGESTION_ACTIVE
          </span>
          <span className="text-neoGreen/40 max-md:hidden">U.G.T. CORE SYSTEM v1.0.5-ULTRA OPERATIONAL</span>
        </div>
        <div className="flex gap-6 items-center max-md:hidden">
          <span className="hover:text-white transition-colors cursor-help">LATENCY: 0.002MS</span>
          <span className="h-3 w-px bg-[#1a1a1a]" />
          <span>SYSTEM_TIME: {new Date().toISOString()}</span>
        </div>
      </footer>
    </div>
  )
}

export default App
