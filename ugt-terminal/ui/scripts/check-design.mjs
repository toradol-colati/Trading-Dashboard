// Controllo delle regole di stile di UGT: `npm run check` (lo esegue anche `npm run build`).
//
// Le regole, in breve:
//   - i colori hanno un valore in un solo file, src/design/tokens.css; il resto del codice usa i nomi
//     (classi del tema in tailwind.config.js, oppure var(--nome) nei grafici);
//   - i corpi del testo sono 11, 12, 14, 16, 20, 24 e 32 px, mai sotto 11;
//   - niente maiuscole forzate, lettere spaziate, sfumature, aloni, ombre, animazioni senza fine;
//   - un solo raggio (4 px);
//   - il verde del marchio compare solo nel logo;
//   - verde e rosso solo su numeri e sentiment, con un segno o una freccia; ambra solo per gli avvisi;
//     blu solo per ciò che è scelto o si può premere (queste tre non si possono leggere dal codice:
//     si guardano a schermo).
//
// Il tema di Tailwind sostituisce quello predefinito, quindi una classe fuori dal sistema
// (text-red-500, text-sm, rounded-lg) non produce nessuno stile e l'errore non si vede finché non si
// guarda la pagina. Questo controllo lo dice prima: legge i sorgenti ed elenca le violazioni.
// Non sostituisce la misura a schermo del contrasto e della grandezza dei testi.
// `node scripts/check-design.mjs --prova` prova le regole stesse su righe vietate e righe lecite.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, extname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const TOKENS = 'src/design/tokens.css';
const MIN_PX = 11;

const walk = (dir) => readdirSync(dir).flatMap((name) => {
  const path = join(dir, name);
  return statSync(path).isDirectory() ? walk(path) : [path];
});
const rel = (path) => relative(root, path).split('\\').join('/');
const read = (path) => readFileSync(join(root, path), 'utf8');

const sources = walk(join(root, 'src')).map(rel).filter((p) => ['.ts', '.tsx', '.css'].includes(extname(p)) && !/\.test\.tsx?$/.test(p));
const others = ['index.html', 'tailwind.config.js', 'public/favicon.svg'];

// i colori dichiarati: il solo posto dove un colore ha un valore
const tokens = new Map();
for (const m of read(TOKENS).matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)) tokens.set(m[1], m[2].trim().toLowerCase());
const tokenValues = new Set(tokens.values());

const problems = [];
const say = (file, line, rule, text) => problems.push(`${file}:${line}  ${rule}: ${text.trim().slice(0, 140)}`);

// colori di Tailwind che il tema non ha più: la classe non produrrebbe niente
const PALETTE = 'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black';
const COLOR_UTIL = 'text|bg|border|ring|ring-offset|outline|fill|stroke|from|via|to|divide|decoration|caret|placeholder|accent|shadow';
const RULES = [
  ['colore scritto a mano (i colori stanno in tokens.css)', /#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b(?![\w/-])|\b(?:rgba?|hsla?)\(/],
  ['colore di Tailwind fuori dal tema', new RegExp(`(?<![\\w-])(?:${COLOR_UTIL})-(?:${PALETTE})(?:-\\d{2,3})?(?:/\\d+)?(?![\\w-])`)],
  ['corpo del testo fuori dalla scala (11, 12, 14, 16, 20, 24, 32)', /(?<![\w-])text-(?:xs|sm|base|lg|xl|[2-9]xl)(?![\w-])|(?<![\w-])text-\[\d/],
  ['maiuscole o lettere spaziate', /(?<![\w-])(?:uppercase|tracking-(?:wide|wider|widest|\[))(?![\w-])|text-transform\s*:\s*uppercase|letter-spacing\s*:\s*(?!\s|-|normal|0(?:px|em|rem)?\s*(?:[;!}]|$))/],
  ['sfumatura, alone o ombra', /(?<![\w.-])(?:bg-gradient-|shadow-(?!none)|drop-shadow|(?:backdrop-)?blur(?![\w(]))|(?:linear|radial|conic)-gradient\(|box-shadow\s*:\s*(?!\s|none)|text-shadow\s*:|filter\s*:\s*(?!\s|none)/],
  ['animazione senza fine', /(?<![\w-])animate-(?:pulse|ping|bounce)(?![\w-])/],
  ['raggio fuori dal sistema (4 px)', /(?<![\w-])rounded(?:-[trblse]{1,2})?-(?:md|lg|xl|[23]xl|\[)/],
];

// corpi scritti a mano: nei grafici (fontSize: 12) e negli stili
const smallText = (text) => [...text.matchAll(/font-?[sS]ize\s*[:=]\s*\{?\s*['"]?(\d+(?:\.\d+)?)(?:px)?/g)].some((m) => Number(m[1]) < MIN_PX);
const broken = (text) => [...RULES.filter(([, rx]) => rx.test(text)).map(([rule]) => rule), ...(smallText(text) ? [`testo sotto ${MIN_PX} px`] : [])];

// `node scripts/check-design.mjs --prova`: le regole devono vedere ciò che vietano e lasciar passare ciò che si usa
if (process.argv.includes('--prova')) {
  const bad = [
    'className="text-[#ff0000]"', "stroke: '#52dba9'", 'color: rgba(0, 0, 0, 0.5)', 'className="text-red-500"', 'className="bg-white/10"', 'className="border-slate-700"',
    'className="text-sm"', 'className="text-[9px]"', 'className="uppercase"', 'className="tracking-widest"', 'text-transform: uppercase;', 'letter-spacing: 0.08em;',
    'className="bg-gradient-to-r"', 'className="shadow-lg"', 'className="backdrop-blur"', 'className="blur-sm"', 'background: linear-gradient(red, blue);',
    'box-shadow: 0 0 8px red;', 'className="animate-pulse"', 'className="rounded-lg"', 'className="rounded-t-xl"', 'tick={{ fontSize: 10 }}', 'font-size: 9px;', "fontSize='10.5'",
  ];
  const good = [
    'className="text-t2 bg-s1 border-line text-accent bg-accent-bg text-warn"', 'className="text-12 text-14 text-32"', 'className="tracking-tight rounded rounded-sm rounded-full"',
    'href="#/esami/bayesian"', "stroke: 'var(--series-1)'", 'tick={{ fontSize: 12 }}', 'font-size: 11px;', '(e.target as HTMLInputElement).blur();', 'className="shadow-none"',
    'className="animate-spin"', 'className="text-left text-right"', 'letter-spacing: 0;', 'className="ring-1 ring-inset ring-line2"', 'box-shadow: none;', 'const id = "#root";',
  ];
  const missed = bad.filter((t) => broken(t).length === 0);
  const wrong = good.filter((t) => broken(t).length > 0);
  for (const t of missed) console.error(`  non vista: ${t}`);
  for (const t of wrong) console.error(`  segnalata a torto: ${t} (${broken(t).join('; ')})`);
  console.log(`Prova delle regole: ${bad.length - missed.length} violazioni viste su ${bad.length}, ${good.length - wrong.length} righe lecite passate su ${good.length}.`);
  process.exit(missed.length || wrong.length ? 1 : 0);
}

for (const file of sources) {
  if (file === TOKENS) continue;
  read(file).split('\n').forEach((text, i) => {
    for (const rule of broken(text)) say(file, i + 1, rule, text);
  });
}

// il verde del logo: una sola riga in tutto il codice, quella del logo
const brandLines = sources.filter((f) => f !== TOKENS).flatMap((f) => read(f).split('\n').filter((t) => /(?<![\w-])(?:text|bg|border|fill|stroke)-brand(?![\w-])|var\(--brand\)/.test(t)).map((t) => `${f}: ${t.trim()}`));
if (brandLines.length !== 1) problems.push(`il verde del logo compare in ${brandLines.length} righe, deve comparire in una (il logo):\n    ${brandLines.join('\n    ')}`);

// fuori da src un colore non può leggere tokens.css: deve almeno essere uno dei suoi valori
for (const file of others) {
  read(file).split('\n').forEach((text, i) => {
    if (file === 'tailwind.config.js') {
      if (RULES[0][1].test(text)) say(file, i + 1, 'colore scritto a mano (il tema dà solo i nomi)', text);
      return;
    }
    for (const m of text.matchAll(/#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/g)) {
      if (!tokenValues.has(m[0].toLowerCase())) say(file, i + 1, 'colore che non è tra quelli di tokens.css', text);
    }
  });
}
const themeColor = /name="theme-color" content="([^"]+)"/.exec(read('index.html'))?.[1]?.toLowerCase();
if (themeColor !== tokens.get('--bg')) problems.push(`index.html: theme-color (${themeColor}) diverso da --bg (${tokens.get('--bg')})`);
if (!/<html lang="it">/.test(read('index.html'))) problems.push('index.html: manca lang="it"');

// ogni nome usato nel codice è dichiarato (i commenti possono parlare di var(--nome) in generale)
const code = (text) => text.split('\n').filter((t) => !/^\s*(?:\/\/|\/?\*)/.test(t)).join('\n');
for (const m of read('tailwind.config.js').matchAll(/var\((--[a-z0-9-]+)\)/g)) {
  if (!tokens.has(m[1])) problems.push(`tailwind.config.js: ${m[1]} non è dichiarato in ${TOKENS}`);
}
for (const file of sources) {
  for (const m of code(read(file)).matchAll(/var\((--[a-z0-9-]+)\)/g)) {
    if (!tokens.has(m[1])) problems.push(`${file}: ${m[1]} non è dichiarato in ${TOKENS}`);
  }
}

if (problems.length) {
  console.error(`Regole di stile: ${problems.length} ${problems.length === 1 ? 'violazione' : 'violazioni'}\n`);
  for (const p of problems) console.error('  ' + p);
  process.exit(1);
}
console.log(`Regole di stile: ${sources.length} file letti, nessuna violazione.`);
