import { Component, type ReactNode } from 'react';

// Isola una sezione: se va in errore (dati inattesi, file del bundle non più disponibile dopo un
// aggiornamento) mostra il messaggio al suo posto e il resto dell'interfaccia continua a funzionare.

// resetKey: quando cambia (per esempio l'indirizzo della scheda) la sezione riprova da capo
type Props = { name: string; resetKey?: string; children: ReactNode };
type State = { error: Error | null };

export class SectionBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error(`[${this.props.name}]`, error);
  }

  componentDidUpdate(prev: Props) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <div className="m-2 border border-[#ff3e3e]/40 bg-[#ff3e3e]/5 p-4 font-mono text-[11px] leading-relaxed text-[#ffb3b3]">
        <div className="text-[10px] font-bold uppercase tracking-[0.2em] text-[#ff3e3e]">{this.props.name}: errore</div>
        <p className="mt-2 break-words">{error.message || String(error)}</p>
        <p className="mt-1 text-[#9a9a9a]">L'errore riguarda solo questa sezione: il resto di UGT funziona normalmente.</p>
        <div className="mt-3 flex gap-2">
          <button type="button" onClick={() => this.setState({ error: null })}
            className="border border-white/20 px-3 py-1 text-[10px] font-bold uppercase tracking-widest text-white hover:border-neoGreen hover:text-neoGreen">
            Riprova
          </button>
          <button type="button" onClick={() => window.location.reload()}
            className="border border-white/20 px-3 py-1 text-[10px] font-bold uppercase tracking-widest text-white hover:border-neoGreen hover:text-neoGreen">
            Ricarica la pagina
          </button>
        </div>
      </div>
    );
  }
}
