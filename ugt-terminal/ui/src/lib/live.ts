// Collegamento dal vivo con l'API: uno solo per tutta la pagina, sullo stesso indirizzo
// dell'interfaccia (/ws/stream, che nginx passa all'API). Prima ogni scheda apriva il suo, verso la
// porta 3001, che fuori dal server non è raggiungibile.
//
// Si riapre da solo se cade (dopo 1, 2, 4, 8 e poi ogni 15 secondi) e quando si torna sulla scheda.
// Chi usa i dati si iscrive a un canale; lo stato del collegamento è leggibile a parte.

export type LinkState = 'idle' | 'connecting' | 'open' | 'closed';
type Listener = (data: unknown) => void;

const BACKOFF_MS = [1000, 2000, 4000, 8000, 15000];
/** tornando sulla scheda, un collegamento muto da più di così viene riaperto: può essere rimasto appeso */
const STALE_MS = 20_000;

class Link {
  private ws: WebSocket | null = null;
  private current: LinkState = 'idle';
  private channels = new Map<string, Set<Listener>>();
  private watchers = new Set<() => void>();
  private attempts = 0;
  private timer: number | undefined;
  private lastMessage = 0;
  private openedAt = 0;
  private wired = false;

  state = (): LinkState => this.current;
  /** Da quanto il collegamento aperto non riceve niente (dall'apertura, se non ha ancora ricevuto). */
  quietFor = (now: number): number => now - Math.max(this.lastMessage, this.openedAt);

  watch = (fn: () => void): (() => void) => {
    this.watchers.add(fn);
    return () => this.watchers.delete(fn);
  };

  /** Riceve i messaggi di un canale. Restituisce la funzione che toglie l'iscrizione. */
  on(channel: string, fn: Listener): () => void {
    let set = this.channels.get(channel);
    if (!set) {
      set = new Set();
      this.channels.set(channel, set);
      this.send({ action: 'subscribe', channel });
    }
    set.add(fn);
    this.start();
    return () => {
      const s = this.channels.get(channel);
      if (!s) return;
      s.delete(fn);
      if (s.size === 0) {
        this.channels.delete(channel);
        this.send({ action: 'unsubscribe', channel });
      }
    };
  }

  /** Chiude e riapre subito (il tasto Riprova, o un collegamento che non dà più segni). */
  restart(): void {
    this.attempts = 0;
    this.drop();
    this.open();
  }

  private start(): void {
    if (!this.wired && typeof window !== 'undefined') {
      this.wired = true;
      const wake = () => {
        if (document.visibilityState !== 'visible') return;
        if (this.current === 'closed' || this.current === 'idle') this.restart();
        else if (this.current === 'open' && this.quietFor(Date.now()) > STALE_MS) this.restart();
      };
      document.addEventListener('visibilitychange', wake);
      window.addEventListener('online', wake);
    }
    if (!this.ws && this.current !== 'connecting') this.open();
  }

  private open(): void {
    if (typeof window === 'undefined' || typeof WebSocket === 'undefined') return;
    if (this.timer) window.clearTimeout(this.timer);
    this.timer = undefined;
    const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    let ws: WebSocket;
    try {
      ws = new WebSocket(`${scheme}//${window.location.host}/ws/stream`);
    } catch {
      this.set('closed');
      this.again();
      return;
    }
    this.ws = ws;
    this.set('connecting');
    ws.onopen = () => {
      if (this.ws !== ws) return;
      this.attempts = 0;
      this.openedAt = Date.now();
      for (const channel of this.channels.keys()) ws.send(JSON.stringify({ action: 'subscribe', channel }));
      this.set('open');
    };
    ws.onmessage = (event) => {
      if (this.ws !== ws) return;
      this.lastMessage = Date.now();
      let msg: { channel?: unknown; data?: unknown };
      try {
        msg = JSON.parse(String(event.data));
      } catch {
        return;
      }
      if (typeof msg?.channel !== 'string') return;
      const set = this.channels.get(msg.channel);
      if (!set) return;
      for (const fn of [...set]) {
        try {
          fn(msg.data);
        } catch (err) {
          console.error('[live]', msg.channel, err);
        }
      }
    };
    const gone = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.set('closed');
      this.again();
    };
    ws.onclose = gone;
    ws.onerror = () => {
      try {
        ws.close();
      } catch {
        /* già chiuso */
      }
    };
  }

  private again(): void {
    if (this.channels.size === 0) return;
    const wait = BACKOFF_MS[Math.min(this.attempts, BACKOFF_MS.length - 1)];
    this.attempts += 1;
    if (this.timer) window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => this.open(), wait);
  }

  private drop(): void {
    const ws = this.ws;
    this.ws = null;
    if (ws) {
      ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
      try {
        ws.close();
      } catch {
        /* già chiuso */
      }
    }
  }

  private send(message: object): void {
    if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify(message));
  }

  private set(next: LinkState): void {
    if (this.current === next) return;
    this.current = next;
    for (const fn of [...this.watchers]) fn();
  }
}

export const link = new Link();
