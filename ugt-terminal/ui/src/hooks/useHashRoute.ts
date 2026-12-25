import { useCallback, useEffect, useState } from 'react';

// Indirizzo della vista nella parte dopo # (per esempio #/esami/bayesian/asset/BTC): funziona con
// qualsiasi server statico, senza toccare nginx, e i tasti avanti/indietro del browser restano validi.

const read = () => window.location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map((p) => {
  try { return decodeURIComponent(p); } catch { return p; }
});

export function useHashRoute() {
  const [parts, setParts] = useState<string[]>(read);
  useEffect(() => {
    const on = () => setParts(read());
    window.addEventListener('hashchange', on);
    window.addEventListener('popstate', on);
    return () => {
      window.removeEventListener('hashchange', on);
      window.removeEventListener('popstate', on);
    };
  }, []);
  const go = useCallback((path: string, opts?: { replace?: boolean }) => {
    const next = path ? `#/${path.replace(/^\/+/, '')}` : '';
    if (window.location.hash === next) return;
    if (opts?.replace) {
      // correzione di un indirizzo sbagliato: prende il suo posto nella cronologia, così "indietro" non ci torna
      window.history.replaceState(null, '', window.location.pathname + window.location.search + next);
      setParts(read());
      return;
    }
    if (next) window.location.hash = next;
    else {
      // ritorno alla dashboard: indirizzo senza # residuo
      window.history.pushState(null, '', window.location.pathname + window.location.search);
      setParts([]);
    }
  }, []);
  return { parts, go };
}
