"""NA 2: the blocks of the tabs Legami, Notizie, Verifica and Rete, written from what xn/steps/na2_daily.py
computes and from the numbers of r/na2_links.R. Nothing is computed here beyond changes of unit and of
wording."""
from __future__ import annotations

import re

from . import blocks as B
from .links import ROLE
from .na1 import clean_name, display_name
from .na2 import KINDS
from .util import cap, fmt_num, fmt_pct, i_num, il_day, il_pct, times

KIND_TONE = {"customer": "good", "supplier": "info", "competitor": "warn"}
KIND_PLURAL = {"customer": "clienti", "supplier": "fornitori", "competitor": "concorrenti"}
GROUP_LABEL = {"large": "società dell'elenco", "other": "altre società"}
MAX_LINKS = 4000           # rows of the table of the links
MAX_NEWS = 150
MAX_CHIPS = 6              # linked companies written in a row of the news; the others are in the opened row
MAX_EDGES = 1500           # ties drawn in the network
SHORT_TEXT = 30_000        # characters: a report shorter than this is said (median of the 266 reports of 2020 read in development: 293 thousand)
SHOWN_LABELS = 45          # names written on the drawing: the companies with most links
CLIP = 320                 # characters of a sentence shown under a link
HOW = ("Cliente: chi scrive vende alla società nominata. Fornitore: chi scrive compra da lei o dipende da lei per qualcosa che lei fa. "
       "Concorrente: le fa concorrenza. Ogni legame è la lettura di una frase: aprire la riga per leggerla.")


SOURCES = ("Fonti. Bilanci annuali (10-K e 20-F) depositati alla SEC (EDGAR, www.sec.gov), pubblici. Regole scritte e misurate su EDGAR-CORPUS "
           "(Loukas, Fergadiotis, Androutsopoulos e Malakasiotis, 2021; Zenodo, doi:10.5281/zenodo.5589195, licenza CC BY 4.0). Titoli per la prova "
           "dei nomi: elenchi degli articoli di The GDELT Project (www.gdeltproject.org). Prezzi: Yahoo Finance.")


def short_name(names) -> str:
    """Name of a company for a table: its first name without the legal form, or a shorter one of its names
    when that is long (Taiwan Semiconductor Manufacturing -> TSMC)."""
    if isinstance(names, str):
        names = (names,)
    full = display_name(names[0])
    if len(full) > 22:
        short = [n for n in names[1:] if 3 <= len(n) <= 22 and n[:1].isupper() and (n != n.upper() or len(n) <= 5)]
        if short:
            return min(short, key=len)
    return full


_STATE = re.compile(r"\s*/[A-Z]{2,3}/?\s*$")          # "MATTEL INC /DE/": the State the SEC adds to a name


def filer_name(company: str, tickers: dict[str, str], names: dict[str, str]) -> str:
    """Name for the page of a company written as the SEC does: the one of the list when the company is there
    (tickers: cleaned name -> ticker), otherwise its own without the State and the legal form."""
    plain = _STATE.sub("", str(company or ""))
    t = tickers.get(clean_name(plain))
    return names[t] if t in names else display_name(plain)


def clip(sentence: str, named: str, width: int = CLIP) -> str:
    """The part of a sentence around the name, cut at spaces."""
    s = " ".join(str(sentence or "").split())
    if len(s) <= width:
        return s
    at = max(0, s.find(named)) if named else 0
    start = max(0, min(at - width // 2, len(s) - width))
    if start:
        start = s.find(" ", start) + 1
    end = min(len(s), start + width)
    if end < len(s):
        end = max(start + 1, s.rfind(" ", start, end))
    return ("… " if start else "") + s[start:end] + (" …" if end < len(s) else "")


def only(rows: list[dict], columns: list[dict]) -> list[dict]:
    """The rows with the cells of the columns shown and nothing else."""
    keys = {c["key"] for c in columns}
    return [{k: v for k, v in r.items() if k in keys or k.startswith("_")} for r in rows]


def badge(kind: str) -> dict:
    return {"label": ROLE[kind], "tone": KIND_TONE[kind]}


# ------------------------------------------------------------------------------------------
# Legami
# ------------------------------------------------------------------------------------------
def links_blocks(every: list[dict], stored: dict[str, dict], summary: dict | None, files: list[dict], names: dict[str, str]) -> list[dict]:
    """every: all the links; stored: the reports read, by ticker; summary: what the last run of the step
    na2_links says (None before its first run); files: one row per uploaded file; names: the list."""
    counts = {k: sum(1 for x in every if x["kind"] == k) for k in KINDS}
    companies = {x["source"] for x in every} | {x["target"] for x in every}
    last = max((str(r["filed"]) for r in stored.values() if r.get("filed")), default=None)
    out: list[dict] = [B.kpis([
        B.kpi("Legami", fmt_num(len(every)), ", ".join(f"{fmt_num(counts[k])} {KIND_PLURAL[k]}" for k in KINDS)),
        B.kpi("Bilanci letti", fmt_num(len(stored)), f"su {fmt_num(len(names))} società in elenco" + (f"; l'ultimo depositato {il_day(last)}" if last else "")),
        B.kpi("Società collegate", fmt_num(len(companies)), "chi scrive e chi è nominato"),
        B.kpi("Aggiunti da file", fmt_num(sum(1 for x in every if x["origin"] == "file")), times(len(files), "file caricato", "file caricati")),
    ])]
    if summary is None:
        out.append(B.notice("I bilanci non sono ancora stati letti (passo «Legami dai bilanci (SEC)»)" + (": la tabella mostra solo i legami dei file caricati." if every else "."), "warn"))
    elif summary.get("contact"):
        new = (summary.get("counts") or {}).get("new")
        out.append(B.notice(("Lettura dei bilanci interrotta: " if new else "Nessun bilancio nuovo letto: ") + f"{summary['contact']}.", "warn"))
    elif summary.get("pending"):
        out.append(B.notice(f"{times(summary['pending'], 'bilancio', 'bilanci')} ancora da leggere: il passo li legge al prossimo giro.", "info"))

    rows = []
    for x in every[:MAX_LINKS]:
        if x["origin"] == "bilancio":
            where = f"{x.get('form') or 'bilancio'} {il_day(x.get('filed'), 'di')}"
            detail = [{"label": "Frase", "text": clip(x.get("sentence") or "", x.get("named") or ""), "href": x.get("url")}]
        else:
            where = f"file {x.get('file') or ''}".strip()
            detail = [{"label": "Nota", "text": x.get("note") or "nessuna nota nel file"}]
        rows.append({"source": names.get(x["source"], x["source"]), "kind": badge(x["kind"]), "target": names.get(x["target"], x["target"]),
                     "since": x.get("since") or x.get("filed"), "where": where, "_detail": detail})
    out.append(B.table("I legami dichiarati", [
        B.col("source", "Chi scrive"), B.col("kind", "Tipo", "badge"), B.col("target", "Società nominata"),
        B.col("since", "Dal", "date", hide_mobile=True, help="data del primo bilancio letto che lo dichiara"), B.col("where", "Fonte", hide_mobile=True),
    ], rows, search=True, page=25, sort="since", id="na2-links", empty="Nessun legame: nessun bilancio letto e nessun file caricato.",
        note=HOW + (f" Sono mostrati i primi {fmt_num(MAX_LINKS)} legami di {fmt_num(len(every))}." if len(every) > MAX_LINKS else "")))

    if files:
        frows = []
        for f in files:
            bad = f.get("error") or (f"{times(len(f['refused']), 'riga scartata', 'righe scartate')}" if f.get("refused") else None)
            frows.append({"file": f["filename"], "when": f["created_at"][:10] or None, "links": f["links"], "problem": bad, "_tone": "bad" if f.get("error") else "warn" if f.get("refused") else None,
                          "_detail": [{"label": "Righe scartate", "text": "; ".join(f["refused"][:8]) + ("; …" if len(f["refused"]) > 8 else "")}] if f.get("refused") else []})
        out.append(B.table("I file caricati", [B.col("file", "File"), B.col("when", "Caricato il", "date"), B.col("links", "Legami letti", "int"),
                                               B.col("problem", "Problemi")], frows, sortable=False))
    out.append(B.text("Come sono letti i legami aggiunti a mano", [
        "In un file caricato qui sopra source è la società che dichiara e target quella nominata, come in un bilancio: la riga «AAPL, TSM, supplier» "
        "dice che Apple compra da TSMC, e «TSM, AAPL, customer» dice la stessa cosa dall'altra parte. Un legame già letto in un bilancio resta quello "
        "del bilancio. Una società che non è nell'elenco compare tra le collegate, ma senza la sua quota del portafoglio e senza essere cercata nei "
        "titoli."]))
    return out


# ------------------------------------------------------------------------------------------
# Notizie
# ------------------------------------------------------------------------------------------
def news_blocks(rows: list[dict], week: list[dict], stats: dict) -> list[dict]:
    """rows: one per news of the last day and company it names (when, source, url, title, company, direct,
    indirect, linked, partners: [{name, roles, share, statements: [{label, text, url}]}]); week: the
    companies most named in the week; stats: read, named, only_links, top, left_out, portfolio (whether a
    portfolio with a value exists), or empty (the reason why there is nothing to show)."""
    if stats.get("empty"):
        return [B.notice(stats["empty"], "info")]
    has = bool(stats.get("portfolio"))
    out: list[dict] = [B.kpis([
        B.kpi("Notizie lette", fmt_num(stats["read"]), "ultime 24 ore"),
        B.kpi("Su una società con legami", fmt_num(stats["named"]), "nominata dalle etichette di UGT o nel titolo"),
        B.kpi("Toccano il portafoglio solo per un legame", fmt_num(stats["only_links"]) if has else "n.d.",
              "nessuna società della notizia è in portafoglio, una collegata sì" if has else "nessuna posizione con un valore",
              "info" if has and stats["only_links"] else None),
        B.kpi("Quota collegata più alta", fmt_pct(stats["top"], 1) if has and rows else "n.d.", "somma delle quote nelle società collegate"),
    ])]
    if not has:
        out.append(B.notice("Nessuna posizione con un valore nella scheda Portafoglio di NA 1: le notizie sono mostrate con le società collegate, senza quote.", "info"))
    table_rows = []
    for r in rows[:MAX_NEWS]:
        chips: list = [{"label": f"{q['name']} · {' e '.join(ROLE[k] for k in q['roles'])}", "tone": KIND_TONE[q["roles"][0]]} for q in r["partners"][:MAX_CHIPS]]
        if r["linked"] > MAX_CHIPS:
            chips.append(f"+{fmt_num(r['linked'] - MAX_CHIPS)}")
        detail = [{"label": f"{q['name']} · {st['label'].lower()}" + (f" · {fmt_pct(q['share'], 2)}" if has else ""), "text": st["text"], "href": st.get("url")}
                  for q in r["partners"] for st in q["statements"]]
        table_rows.append({"when": r["when"], "source": r["source"], "title": {"href": r["url"], "label": r["title"]} if r.get("url") else r["title"],
                           "company": r["company"], "direct": round(100 * r["direct"], 2) if has else None, "partners": chips, "linked": r["linked"],
                           "indirect": round(100 * r["indirect"], 2) if has else None, "_detail": detail})
    left = stats.get("left_out") or 0
    # on a phone the names of the linked companies are in the opened row: the table keeps one number about them
    columns = [B.col("when", "Ora", "when"), B.col("source", "Fonte", hide_mobile=True),
               B.col("title", "Titolo", "link" if rows and all(r.get("url") for r in rows[:MAX_NEWS]) else "text"),
               B.col("company", "Società della notizia")]
    if has:
        columns += [B.col("direct", "In portafoglio", "pct", digits=2, hide_mobile=True, help="quota del portafoglio nella società della notizia, fondi aperti compresi"),
                    B.col("partners", "Collegate in portafoglio", "chips", hide_mobile=True),
                    B.col("indirect", "Quota collegata", "pct", digits=2, help="somma delle quote del portafoglio nelle società collegate")]
    else:
        columns += [B.col("partners", "Collegate", "chips", hide_mobile=True), B.col("linked", "Quante", "int", help="società collegate a quella della notizia")]
    out.append(B.table("Le notizie di oggi e chi ne è toccato per un legame", columns, only(table_rows, columns), sort="indirect" if has else None, page=25, sortable=has,
        empty="Nessuna notizia delle ultime 24 ore nomina una società con un legame verso il portafoglio." if has
        else "Nessuna notizia delle ultime 24 ore nomina una società con legami.",
        note="Una riga per notizia e società nominata. Collegata = cliente, fornitore o concorrente della società della notizia, secondo un bilancio o un file: "
             "aprire la riga per chi lo scrive e con quale frase. La quota collegata è quanto portafoglio sta in quelle società, non una stima dell'effetto della notizia. "
             "Banche, agenzie di rating e grandi gestori contano solo se il titolo li nomina, e non come autori di un giudizio su altro"
             + (f": nelle ultime 24 ore sono stati lasciati fuori {times(left, 'volta', 'volte')}. " if left else ". ")
             + "L'ordine della pagina News di UGT non cambia: questa scheda mostra che cosa aggiungerebbe."
             + (f" Sono mostrate le prime {fmt_num(MAX_NEWS)} righe di {fmt_num(len(rows))}." if len(rows) > MAX_NEWS else "")))
    if week:
        columns = [B.col("company", "Società"), B.col("day", "Notizie 24 ore", "int", hide_mobile=True), B.col("week", "Notizie 7 giorni", "int")]
        if has:
            columns += [B.col("links", "Collegate", "int", hide_mobile=True), B.col("held", "Di cui in portafoglio", "int", hide_mobile=True),
                        B.col("indirect", "Quota collegata", "pct", digits=2)]
        else:
            columns += [B.col("links", "Collegate", "int")]
        out.append(B.table("Le società più nominate nella settimana e le loro collegate", columns, only(week, columns), sort="week", sortable=True, page=15))
    return out


# ------------------------------------------------------------------------------------------
# Verifica
# ------------------------------------------------------------------------------------------
# who read: said wherever a reading by hand is reported
READER = ("Le letture a mano di questa scheda (i legami, i nomi nei titoli, autore o protagonista) sono state fatte una volta sola, dall'assistente AI "
          "che ha scritto le regole e con il loro esito sotto gli occhi: una seconda lettura fatta da un'altra persona manca, e gli stessi campioni "
          "si possono estrarre di nuovo per farla.")


def titles_text(found: dict | None, judged: dict | None, reader: bool = False) -> dict | None:
    """The two measures on the titles (tools/na2_authors.py): the names found, and the banks named as authors.
    reader: say here who read, when the block of the hand check of the links, which says it, is not shown."""
    text = []
    if found:
        wrong, doubtful = found["wrong"], found["doubtful"]
        text.append(f"Le società sono cercate nei titoli con i nomi dell'elenco. Su {fmt_num(found['titles'])} titoli di testate finanziarie "
                    f"(dal {found['from'][:4]} al {found['to'][:4]}) i nomi trovati sono {fmt_num(found['recognitions'])}, di {fmt_num(found['companies'])} società. "
                    f"{cap(i_num(found['read'], 'di'))} estratti a sorte e letti, " + ("nessuno nomina" if not wrong else f"{fmt_num(wrong)} nominano" if wrong > 1 else "1 nomina")
                    + " un'altra cosa" + ("." if not doubtful else f" e {times(doubtful, 'è dubbio', 'sono dubbi')} (un fondo o una controllata che porta il nome della società)."))
    if judged:
        e, r = judged["estimate"], judged["read"]
        text.append("Una banca, un'agenzia di rating o un grande gestore è spesso nominato come autore di un giudizio su altro e non come protagonista: "
                    f"nei titoli delle testate che UGT legge succede {il_pct(e['author_share'], prep='in')} delle volte in cui uno di loro è nominato. "
                    "La regola che li riconosce è stata scritta su metà dei titoli e letta sull'altra metà, senza più cambiarla: quando dice «autore» ha ragione "
                    f"{fmt_num(r['author']['right'])} volte su {fmt_num(r['author']['judged'])}, quando dice «protagonista» {fmt_num(r['subject']['right'])} su {fmt_num(r['subject']['judged'])}. "
                    f"Toglie così {il_pct(e['taken_away'])} delle citazioni da autore; tra i nomi che restano {il_pct(e['left_among_kept'])} lo è ancora, "
                    f"e va perso {il_pct(e['subjects_lost'], 1)} dei protagonisti veri.")
    if text and reader:
        text.append(READER)
    return B.text("I nomi nei titoli", text) if text else None


def check_blocks(measures: dict, summary: dict | None, study: dict | None, names: dict[str, str],
                 tickers: dict[str, str] | None = None, *, behind: bool = False) -> list[dict]:
    """measures: the files of results/na2 (check: the hand check of the links; names and authors: the two
    measures on the titles); summary: what the step na2_links found for each company; study: the test on
    prices of the step na2_study, None when it has not run; tickers: cleaned name of a company of the list ->
    ticker, to write the companies of the hand check as the other tabs do; behind: the links changed after
    the test on prices was made (a file uploaded, the reports read again)."""
    check = measures.get("check")
    out: list[dict] = []
    if check:
        total = {k: [0, 0] for k in KINDS}
        for kinds in check["precision"].values():
            for k, cell in kinds.items():
                total[k][0] += cell["right"]
                total[k][1] += cell["judged"]
        right, judged = sum(v[0] for v in total.values()), sum(v[1] for v in total.values())
        out.append(B.kpis([B.kpi("Legami giusti alla lettura", f"{fmt_num(right)} su {fmt_num(judged)}", fmt_pct(right / judged, 0) + " su bilanci mai visti prima")]
                          + [B.kpi(KIND_PLURAL[k].capitalize(), f"{fmt_num(total[k][0])} su {fmt_num(total[k][1])}", fmt_pct(total[k][0] / total[k][1], 0),
                                   "warn" if total[k][0] / total[k][1] < 0.8 else None) for k in KINDS if total[k][1]]))
        t = check["test_half"]
        out.append(B.text("Come sono state misurate le regole", [
            "Le regole che leggono i legami sono state scritte sui bilanci del 2020 di metà delle società statunitensi e poi provate sull'altra metà, "
            "mai letta prima, senza più cambiarle: da lì sono stati estratti a sorte i legami della tabella qui sotto e ognuno è stato letto nella sua frase.",
            f"Nella metà di prova le regole hanno letto {fmt_num(t['large reports'])} bilanci di società dell'elenco e {fmt_num(t['other reports'])} di altre società, "
            f"più piccole, trovando {fmt_num(sum(v for k, v in t.items() if not k.endswith('reports')))} legami. "
            "Un legame conta come giusto solo se la frase dice proprio quello, della società giusta; un legame dubbio conta come sbagliato.",
            READER,
            SOURCES,
        ]))
        prows = []
        for group in ("large", "other"):
            for k in KINDS:
                cell = (check["precision"].get(group) or {}).get(k)
                if cell:
                    prows.append({"group": GROUP_LABEL[group], "kind": badge(k), "judged": cell["judged"], "right": cell["right"],
                                  "share": round(100 * cell["right"] / cell["judged"], 0), "sentences": cell.get("sentences")})
        out.append(B.table("Giusti per gruppo e tipo", [
            B.col("group", "Bilanci di"), B.col("kind", "Tipo", "badge"), B.col("judged", "Letti", "int"), B.col("right", "Giusti", "int"),
            B.col("share", "Quota", "pct", digits=0), B.col("sentences", "Frasi diverse", "int", hide_mobile=True,
                                                            help="più legami possono venire dalla stessa frase, e allora sono giusti o sbagliati insieme"),
        ], prows, sortable=False, note="Con qualche decina di legami per riga, ogni quota ha un margine di una decina di punti."))
        wrong = [x for x in check["links"] if not x["right"]]
        out.append(B.table("Gli errori trovati", [
            B.col("company", "Chi scrive"), B.col("kind", "Letto come", "badge", hide_mobile=True), B.col("target", "Nominata"), B.col("reason", "Perché è sbagliato"),
        ], [{"company": filer_name(x["company"], tickers or {}, names), "kind": badge(x["kind"]), "target": names.get(x["target"], x["target"]), "reason": x["reason"]} for x in wrong],
            sortable=False, note="Le regole non sono state corrette dopo la prova, perché il numero qui sopra valga per le regole in uso: questi sono i loro limiti."))
    else:
        out.append(B.notice("Il risultato della prova a mano non è nel servizio (results/na2/check.json).", "warn"))
    titles = titles_text(measures.get("names"), measures.get("authors"), reader=not check)
    if titles:
        out.append(titles)

    if study and study.get("rows"):
        if behind:
            out.append(B.notice("I legami, o le società dell'elenco, sono cambiati dopo la prova sui prezzi qui sotto: il passo «Legami e prezzi (Yahoo)» "
                                "la rifà nella notte.", "info"))
        q = study["params"]
        srows = []
        for r in study["rows"]:
            verdict = {"label": "pochi casi", "tone": "muted"} if r["pass"] is None else {"label": "oltre il caso", "tone": "good"} if r["pass"] else {"label": "come il caso", "tone": "muted"}
            srows.append({"kind": badge(r["kind"]), "horizon": "stesso giorno" if r["lag"] == 0 else "seduta dopo",
                          "null": "stesso settore" if r["null"] == "sector" else "qualunque società", "pairs": r["pairs"],
                          "move": round(100 * r["mean"], 3) if r["mean"] is not None else None,
                          "random": round(100 * r["null_mean"], 3) if r["null_mean"] is not None else None,
                          "z": round(r["z"], 1) if r.get("z") is not None else None, "verdict": verdict})
        out.append(B.table("Quando una società si muove molto, le collegate la seguono?", [
            B.col("kind", "Le collegate sono", "badge"), B.col("horizon", "Quando"), B.col("null", "Confronto con", hide_mobile=True), B.col("pairs", "Casi", "int"),
            B.col("move", "Movimento medio", "pct", digits=3, help="nello stesso verso della società che si è mossa, oltre la media di tutte le società"),
            B.col("random", "Società a caso", "pct", digits=3, hide_mobile=True), B.col("z", "Distanza dal caso", "num", digits=1, hide_mobile=True,
                                                                                          help="in deviazioni standard delle società prese a caso"),
            B.col("verdict", "Esito", "badge"),
        ], srows, sortable=False,
            note=f"Chiusure giornaliere di {fmt_num(study['companies'])} società quotate negli Stati Uniti {il_day(study['from'], 'da')} {il_day(study['to'], 'a')}: "
                 f"{times(study['events'], 'giorno', 'giorni')} in cui una società si muove di almeno {fmt_num(q['threshold'], 1)} deviazioni standard rispetto alla media di tutte. "
                 "Un caso = uno di quei giorni e una società collegata a quella che si è mossa. Una riga passa se il movimento medio delle collegate è più lontano da quello di "
                 f"{fmt_num(q['runs'])} estrazioni di società a caso di quanto lo sia una quota {fmt_num(100 * q['alpha'])}% diviso {fmt_num(q['rows'])} delle estrazioni; "
                 f"con meno di {fmt_num(q['min_pairs'])} casi non è giudicata. I legami sono quelli noti {il_day(study.get('generated'), 'a')}, dai bilanci letti "
                 "e dai file caricati, applicati a tutto il periodo: un legame nato o finito nel frattempo conta lo stesso. "
                 "Le società sono quelle dell'elenco di quel giorno con i prezzi di tutto il periodo: "
                 "chi è uscito dal listino nel frattempo non c'è. Lo stesso giorno dice che due società si muovono insieme, non chi si è mossa per prima."))
    else:
        out.append(B.notice("La prova sui prezzi (quando una società si muove molto, le collegate la seguono?) non è ancora stata eseguita: "
                            "la fa il passo «Legami e prezzi (Yahoo)» ogni notte e dopo ogni lettura dei bilanci, appena ci sono dei legami.", "info"))

    if summary:
        crows = []
        short = 0
        for r in summary.get("companies", []):
            chars = r.get("chars")
            brief = not r.get("error") and r.get("filed") and isinstance(chars, int) and chars < SHORT_TEXT
            short += bool(brief)
            crows.append({"ticker": r["ticker"], "name": names.get(r["ticker"], r["name"]),
                          "state": r["error"] or (f"{r['state']}, testo breve ({fmt_num(chars)} caratteri)" if brief else r["state"]), "form": r.get("form"),
                          "filed": r.get("filed"), "links": r["links"] if r.get("filed") else None,
                          "_tone": "bad" if r.get("error") else "warn" if brief else None})
        missing = sum(1 for r in summary.get("companies", []) if r["state"] == "non in elenco alla SEC")
        out.append(B.table("Le società dell'elenco e il loro bilancio", [
            B.col("ticker", "Ticker", "mono"), B.col("name", "Società"), B.col("state", "Stato"), B.col("form", "Modulo", hide_mobile=True),
            B.col("filed", "Depositato il", "date"), B.col("links", "Legami letti", "int"),
        ], crows, search=True, page=20, sort="links",
            note="Chi non deposita un bilancio alla SEC (molte società estere) può solo essere nominato dagli altri."
                 + (f" {times(missing, 'ticker non è', 'ticker non sono')} nell'elenco della SEC: da controllare nella tabella delle società." if missing else "")
                 + (f" «Testo breve»: il documento letto ha meno di {fmt_num(SHORT_TEXT)} caratteri ({times(short, 'società', 'società')}). Un bilancio annuale "
                    "è di solito molto più lungo: il documento può rimandare a un allegato che qui non è letto, e allora i suoi legami mancano."
                    if short else "")))
    return out


# ------------------------------------------------------------------------------------------
# Rete
# ------------------------------------------------------------------------------------------
def network_blocks(net: dict | None, names: dict[str, str], sector_label: dict[str, str]) -> list[dict]:
    """net: what r/na2_links.R writes (None when the links are too few)."""
    if not net:
        return [B.notice("Troppo pochi legami per misurare una rete: servono i bilanci letti dal passo «Legami dai bilanci (SEC)» o un file caricato nella scheda Legami.", "info")]
    f = net["facts"]
    name = lambda t: names.get(t, t)                                               # noqa: E731
    rec = {r["kind"]: r for r in net["reciprocity"]}
    comp = rec.get("competitor") or {}
    sm = net["sectors"]
    out: list[dict] = [B.kpis([
        B.kpi("Società in rete", fmt_num(f["nodes"]), f"{fmt_num(f['filers'])} con un bilancio letto, le altre solo nominate"),
        B.kpi("Legami", fmt_num(f["links"]), f"tra {times(f['ties'], 'coppia', 'coppie')} di società"),
        B.kpi("Concorrenza ricambiata", fmt_pct(comp.get("share"), 0) if comp.get("share") is not None else "n.d.",
              (f"in reti casuali con gli stessi settori {fmt_pct(comp['sector_mean'], 0)}" if comp.get("sector_mean") is not None
               else f"in reti casuali {fmt_pct(comp['null_mean'], 0)}" if comp.get("null_mean") is not None else "tra società che scrivono tutte e due")),
        B.kpi("Gruppi", fmt_num(f["groups"]), (f"accordo con i settori {fmt_num(sm['nmi'], 2)} (a caso {fmt_num(sm['null_mean'], 2)})"
                                              if sm.get("nmi") is not None and sm.get("null_mean") is not None else "trovati sui soli legami")),
    ])]

    nodes_in = sorted(net["nodes"], key=lambda n: (-n["degree"], n["id"]))
    shown = {n["id"] for n in nodes_in[:SHOWN_LABELS]}
    size = dict(zip((n["id"] for n in nodes_in), B.unit([n["degree"] for n in nodes_in])))
    groups = {int(g["group"]): g for g in net["groups"]}
    nodes = [{"id": n["id"], "label": name(n["id"]), "x": n["x"], "y": n["y"], "size": 0.12 + 0.88 * size[n["id"]], "group": int(n.get("group") or 0),
              "show": n["id"] in shown,
              "title": f"{name(n['id'])} ({n['id']}): nomina {times(n['names'], 'società', 'società')}, è nominata da {fmt_num(n['named'])}"
                       + ("" if n.get("filer") else "; bilancio non letto")} for n in nodes_in]
    edges_in = sorted(net["edges"], key=lambda e: (-e["w"], e["s"], e["t"]))
    drawn = edges_in[:MAX_EDGES]
    weight = B.unit([e["w"] for e in drawn], power=1.0, floor=0.15)
    legend = []
    for k in sorted(groups)[:8]:
        g = groups[k]
        label = sector_label.get(str(g.get("sector") or ""), "") if (g.get("share") or 0) >= 0.5 else ""
        legend.append({"label": f"gruppo {k} · {times(g['size'], 'società', 'società')}" + (f" · {label.lower()}" if label else ""), "group": k})
    out.append(B.network("Chi nomina chi", nodes, [{"s": e["s"], "t": e["t"], "w": weight[i]} for i, e in enumerate(drawn)], legend=legend, id="na2-links",
                         note="Nodo = società, grande quanto il numero di società con cui ha un legame. Linea = almeno una delle due nomina l'altra come cliente, "
                              "fornitore o concorrente; spessore = numero di dichiarazioni tra le due. Colore = gruppo trovato sui soli legami. "
                              "Sono scritti i nomi delle società con più legami, dove c'è posto; gli altri compaiono fermandosi sul nodo."
                              + (f" Sono disegnate le {fmt_num(MAX_EDGES)} coppie con più dichiarazioni delle {fmt_num(len(edges_in))}." if len(edges_in) > MAX_EDGES else "")))

    text = []
    if comp.get("share") is not None:
        s = (f"Concorrenza: una società nomina come concorrente un'altra di cui si è letto il bilancio {times(comp['links'], 'volta', 'volte')}, "
             f"e la nomina è ricambiata {times(comp['mutual'], 'volta', 'volte')} ({fmt_pct(comp['share'], 0)})")
        if comp.get("null_mean") is not None:
            s += (f"; in reti casuali in cui ognuna nomina ed è nominata lo stesso numero di volte lo sarebbe {il_pct(comp['null_mean'], 0, 'in')} dei casi"
                  + (f" ({fmt_num(comp['z'], 1)} deviazioni standard di distanza)" if comp.get("z") is not None else ""))
        if comp.get("sector_mean") is not None:
            same = comp.get("same_sector")
            s += ((f". {times(same, 'di quelle dichiarazioni è', 'di quelle dichiarazioni sono')} tra società dello stesso settore, dove ricambiarsi è più facile: "
                   if same is not None else ". Il confronto più severo tiene conto del settore: ")
                  + f"in reti casuali in cui ognuna nomina anche lo stesso numero di società di ciascun settore lo sarebbe {il_pct(comp['sector_mean'], 0, 'in')} dei casi"
                  + (f" ({fmt_num(comp['sector_z'], 1)} deviazioni standard di distanza)" if comp.get("sector_z") is not None else ""))
        text.append(s + ".")
    c = net.get("confirmed") or {}
    cu, su = c.get("customer") or {}, c.get("supplier") or {}
    if cu.get("said") or su.get("said"):
        # "A sells to B" confirmed by B is the same pair as "B buys from A" confirmed by A: one count, seen from both sides
        if cu.get("confirmed", 0) == su.get("confirmed", 0):
            n = cu.get("confirmed", 0)
            s = ("Due bilanci a confronto: una società scrive che un'altra è sua cliente, e l'altra la nomina tra i propri fornitori. "
                 + (f"Succede per {times(n, 'coppia', 'coppie')}" if n else "Non succede per nessuna coppia")
                 + f", su {times(cu.get('said', 0), 'cliente dichiarato', 'clienti dichiarati')} e "
                 f"{times(su.get('said', 0), 'fornitore dichiarato', 'fornitori dichiarati')} che depositano a loro volta "
                 "un bilancio" + (" (una coppia conta una volta, vista dai due lati)." if n else "."))
        else:
            s = ("Due bilanci a confronto: tra i clienti dichiarati che depositano a loro volta un bilancio, quelli che nominano chi scrive tra i propri "
                 f"fornitori sono {fmt_num(cu.get('confirmed', 0))} su {fmt_num(cu.get('said', 0))}; tra i fornitori dichiarati, quelli che lo nominano tra i "
                 f"propri clienti sono {fmt_num(su.get('confirmed', 0))} su {fmt_num(su.get('said', 0))}.")
        text.append(s + " Una dichiarazione senza conferma non è per questo sbagliata: il bilancio dell'altra società può non nominare una controparte "
                    "che per lei pesa poco.")
    if sm.get("nmi") is not None:
        s = (f"Settori: {i_num(f['groups'])} gruppi trovati sui soli legami e i settori di {fmt_num(sm['nodes'])} società con un bilancio hanno un accordo di "
             f"{fmt_num(sm['nmi'], 2)} su una scala da 0 a 1 (informazione mutua normalizzata)")
        if sm.get("null_mean") is not None:
            s += (f"; i gruppi di reti casuali con gli stessi numeri di legami per società danno {fmt_num(sm['null_mean'], 2)}"
                  + (f", a {fmt_num(sm['z'], 1)} deviazioni standard" if sm.get("z") is not None else ""))
        text.append(s + ".")
    if text:
        out.append(B.text("Che cosa dice la rete", text))

    named = [{"kind": badge(r["kind"]), "company": name(r["id"]), "n": r["n"]} for r in net["named"] if r["kind"] in KINDS]
    out.append(B.table("Le più nominate", [B.col("kind", "Nominata come", "badge"), B.col("company", "Società"),
                                           B.col("n", "Da quante società", "int")], named, sortable=False,
                       note="Le dieci società che più bilanci nominano, per ogni tipo di legame."))
    grows = [{"group": int(g["group"]), "size": g["size"], "sector": sector_label.get(str(g.get("sector") or ""), None),
              "share": round(100 * g["share"], 0) if g.get("share") is not None else None, "top": ", ".join(name(t) for t in g.get("top") or [])} for g in net["groups"]]
    out.append(B.table("I gruppi", [
        B.col("group", "Gruppo", "int"), B.col("size", "Società", "int"), B.col("sector", "Settore più presente", hide_mobile=True),
        B.col("share", "Quota del gruppo", "pct", digits=0, hide_mobile=True, help="tra le società del gruppo con un bilancio letto"),
        B.col("top", "Le più collegate"),
    ], grows, sortable=False, note="Il settore è il gruppo principale del codice SIC che la SEC assegna a chi deposita un bilancio."))
    return out
