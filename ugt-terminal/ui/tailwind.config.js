/** @type {import('tailwindcss').Config} */

// Il tema non estende quello di Tailwind: lo sostituisce. Colori, corpi, raggi e spaziature delle
// lettere sono solo quelli di UGT, così una classe fuori dal sistema (text-red-500, text-[9px],
// tracking-widest) non produce niente e `npm run check` la segnala. I colori stanno in
// src/design/tokens.css; qui hanno solo un nome.
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      bg: 'var(--bg)',
      s1: 'var(--surface-1)',
      s2: 'var(--surface-2)',
      s3: 'var(--surface-3)',
      t1: 'var(--text)',
      t2: 'var(--text-2)',
      t3: 'var(--text-muted)',
      line: 'var(--border)',
      line2: 'var(--border-strong)',
      brand: 'var(--brand)',
      accent: 'var(--accent)',
      'accent-bg': 'var(--accent-bg)',
      'on-accent': 'var(--on-accent)',
      gain: 'var(--gain)',
      loss: 'var(--loss)',
      warn: 'var(--warn)',
      scrim: 'var(--scrim)',
    },
    fontFamily: {
      sans: ['"Inter Variable"', 'Inter', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
      mono: ['"JetBrains Mono Variable"', '"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
    },
    // scala dei corpi: 11 è il minimo; 24 solo per il titolo dell'articolo aperto; 32 solo per il prezzo
    fontSize: {
      11: ['11px', { lineHeight: '16px' }],
      12: ['12px', { lineHeight: '16px' }],
      14: ['14px', { lineHeight: '20px' }],
      16: ['16px', { lineHeight: '24px' }],
      20: ['20px', { lineHeight: '28px' }],
      24: ['24px', { lineHeight: '32px' }],
      32: ['32px', { lineHeight: '40px' }],
    },
    fontWeight: { normal: '400', medium: '500', semibold: '600', bold: '700' },
    letterSpacing: { normal: '0', tight: '-0.02em' },
    borderRadius: { none: '0', sm: '2px', DEFAULT: 'var(--radius)', full: '9999px' },
    boxShadow: { none: 'none' },
    backgroundImage: { none: 'none' },
    extend: {
      keyframes: {
        // solo il punto del collegamento, e solo quando il collegamento è caduto
        blink: { '0%, 100%': { opacity: '1' }, '50%': { opacity: '0.25' } },
        // il prezzo che cambia: un lampo breve, al più una volta al secondo
        flash: { '0%': { backgroundColor: 'var(--accent-bg)' }, '100%': { backgroundColor: 'transparent' } },
      },
      animation: {
        blink: 'blink 1.2s ease-in-out infinite',
        flash: 'flash 500ms ease-out 1',
      },
    },
  },
  plugins: [],
};
