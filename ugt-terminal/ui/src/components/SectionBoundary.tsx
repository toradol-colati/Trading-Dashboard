import { Component, type ReactNode } from 'react';
import { TriangleAlert } from 'lucide-react';
import { Button } from './ui';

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
      <div role="alert" className="m-3 flex flex-col gap-2 rounded border border-loss bg-s1 p-4 text-14">
        <p className="flex items-center gap-2 font-semibold text-t1">
          <TriangleAlert size={16} className="text-loss" aria-hidden />
          {this.props.name}: errore
        </p>
        <p className="break-words text-t2">{error.message || String(error)}</p>
        <p className="text-t3">L'errore riguarda solo questa parte: il resto di UGT funziona.</p>
        <div className="mt-1 flex flex-wrap gap-2">
          <Button onClick={() => this.setState({ error: null })}>Riprova</Button>
          <Button onClick={() => window.location.reload()}>Ricarica la pagina</Button>
        </div>
      </div>
    );
  }
}
