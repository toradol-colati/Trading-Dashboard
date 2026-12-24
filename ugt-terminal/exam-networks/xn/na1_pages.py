"""NA 1: the blocks of the tabs Portafoglio, Notizie, Versamento and Controllo, written from the numbers
computed by xn/steps/na1_daily.py, and of the tab Rete, from those of xn/steps/na1_study.py. Nothing is
computed here beyond changes of unit."""
from __future__ import annotations

from . import blocks as B
from .http import NO_CONTACT_SHORT
from .util import fmt_num, fmt_usd, i_num, il_day, il_pct
from .util import times as _times

SOURCE = {"sec": "rendiconto alla SEC", "twin": "fondo gemello", "file": "file dell'emittente"}
SOURCES = ("Fonti. Composizione dei fondi: rendiconti trimestrali N-PORT depositati alla SEC (EDGAR, www.sec.gov), pubblici, e file degli "
           "emittenti caricati a mano. Codici dei titoli: OpenFIGI (www.openfigi.com). Prezzi e cambi: Yahoo Finance. Notizie e posizioni: UGT.")
KIND = {"etf": "ETF", "stock": "azione", "crypto": "cripto", "other": "altro"}
ASSET = {"GOLD": "oro"}     # what a fund without companies holds (column asset of xn/data/na1_twins.csv)
MAX_ISSUERS = 400          # rows of the table of the true exposure; the rest is added up in the note
MAX_NEWS = 150


def two_parts(total: float, a: float, b: float, digits: int = 1) -> tuple[str, str]:
    """Two shares that make a total, written so that they add up to the total as written: 5.36% and 5.18% of a
    10.54% are 5.3% and 5.2%, not 5.4% and 5.2% beside a 10.5%. The part farther from its rounding gives way."""
    unit = 10 ** digits
    t = round(float(fmt_num(100 * total, digits).replace("\u202f", "")) * unit)       # the total as it is written beside them
    x, y = 100 * a * unit, 100 * b * unit
    rx, ry = round(x), round(y)
    if rx + ry != t and abs(rx + ry - t) == 1:
        step = t - rx - ry
        if abs(rx + step - x) <= abs(ry + step - y):
            rx += step
        else:
            ry += step
    return fmt_num(rx / unit, digits) + "%", fmt_num(ry / unit, digits) + "%"


def pct(x: float | None, digits: int = 1) -> str:
    return "n.d." if x is None else fmt_num(100 * x, digits) + "%"


def eur(x: float | None) -> str:
    return "n.d." if x is None else fmt_num(x) + "\u202f€"


def source_text(c) -> str:
    """How a fund was opened, in a few words."""
    if c is None:
        return "non aperto"
    if c.source == "twin":
        return f"{c.of}, stesso indice ({c.index})" if c.exact else f"{c.of}, indice vicino ({c.index})"
    return SOURCE.get(c.source, c.source)


# ------------------------------------------------------------------------------------------
# Portafoglio
# ------------------------------------------------------------------------------------------
def portfolio_blocks(look: dict, vals: list[dict], comps: dict, alerts: list[dict], threshold: float, stats: dict) -> list[dict]:
    if not vals:
        return [B.notice("Nessuna posizione inserita. Aggiungere le posizioni qui sopra: gli ETF vengono aperti nei titoli che "
                         "contengono e sommati alle azioni tenute direttamente.", "info")]
    out: list[dict] = []
    total = look["total"]
    top10 = sum(e["share"] for e in look["issuers"][:10])
    out.append(B.kpis([
        B.kpi("Valore del portafoglio", eur(total), f"{_times(len(vals) - len(look['unvalued']), 'posizione', 'posizioni')} con un valore"),
        B.kpi("Aperto in società", pct(look["opened_share"]), "il resto è cripto, liquidità o fondi non aperti"),
        B.kpi("Società diverse", fmt_num(len(look["issuers"])), f"contano come {fmt_num(stats['effective'], 0)} di pari peso"),
        B.kpi("Prime 10 società", pct(top10), "quota del portafoglio intero", "warn" if top10 >= 0.35 else None),
    ]))
    for a in alerts[:8]:
        direct, indirect = two_parts(a["share"], a["direct"], a["indirect"])
        if a["hidden"]:
            text = (f"{a['name']} pesa {il_pct(a['share'], 1)} del portafoglio: {direct} tenuto direttamente, "
                    f"{indirect} dentro {a['funds']} {'fondo' if a['funds'] == 1 else 'fondi'}. Guardando le sole posizioni non si vede.")
        else:
            text = f"{a['name']} pesa {il_pct(a['share'], 1)} del portafoglio ({direct} diretto, {indirect} nei fondi)."
        out.append(B.notice(text, "warn"))
    if not alerts and look["issuers"]:
        out.append(B.notice(f"Nessuna società supera la soglia {il_pct(threshold, 0, 'di')} del portafoglio.", "info"))

    rows = []
    for e in look["issuers"][:MAX_ISSUERS]:
        detail = [{"label": f"{q['symbol']}" + (f" ({q['broker']})" if q["broker"] else ""),
                   "text": (f"{eur(q['value'])}: {pct(q['weight'], 2)} del fondo, che vale {eur(q['position'])}" if q["via"]
                            else f"{eur(q['value'])} tenuti direttamente")} for q in e["paths"][:12]]
        rows.append({"name": e["name"], "share": round(100 * e["share"], 3), "value": e["value"],
                     "direct": round(100 * e["direct"] / total, 3) if total else 0.0,
                     "indirect": round(100 * e["indirect"] / total, 3) if total else 0.0,
                     "funds": len({q["symbol"] for q in e["paths"] if q["via"]}), "_detail": detail,
                     "_tone": "warn" if e["share"] >= threshold else None})
    rest = look["issuers"][MAX_ISSUERS:]
    note = "Quota del portafoglio intero. Una società con più classi di azioni (Alphabet A e C) conta una volta. Aprire una riga per vedere da quali posizioni arriva."
    if rest:
        note += f" Altre {fmt_num(len(rest))} società, in tutto {il_pct(sum(e['share'] for e in rest), 2)}, non sono elencate."
    out.append(B.table("Esposizione vera per società", [
        B.col("name", "Società"), B.col("share", "Quota", "bar", digits=2), B.col("value", "Valore", "eur", hide_mobile=True),
        B.col("direct", "Diretta", "pct", digits=2, hide_mobile=True), B.col("indirect", "Nei fondi", "pct", digits=2, hide_mobile=True),
        B.col("funds", "Fondi", "int", help="in quanti fondi del portafoglio compare", hide_mobile=True),
    ], rows, note=note, sort="share", search=True, page=25, empty="Nessuna società: le posizioni non hanno un valore o nessun fondo è stato aperto."))

    prow = []
    for p in vals:
        c = comps.get(p["symbol"])
        prow.append({"symbol": p["symbol"], "kind": KIND.get(p["shown_kind"], p["shown_kind"]), "broker": p["broker"] or "",
                     "value": p["value"], "share": round(100 * p["value"] / total, 2) if p["value"] and total else None,
                     "how": p["how"] or p["why"], "open": p.get("open_note") or (source_text(c) if p["shown_kind"] == "etf" else ""),
                     "as_of": c.as_of if c else None, "_tone": None if p["value"] else "bad"})
    out.append(B.table("Posizioni", [
        B.col("symbol", "Sigla", "mono"), B.col("kind", "Tipo", hide_mobile=True), B.col("broker", "Dove", hide_mobile=True),
        B.col("value", "Valore", "eur"), B.col("share", "Quota", "pct", digits=1), B.col("how", "Come è valutata", hide_mobile=True),
        B.col("open", "Aperto con", hide_mobile=True), B.col("as_of", "Portafoglio del", "date", hide_mobile=True),
    ], prow, sort="value", note="Una posizione senza valore resta fuori da ogni quota: manca il prezzo, o la quantità."))

    closed = [{"what": f"{e['symbol']}" + (f" ({e['broker']})" if e["broker"] else ""), "why": e["why"], "value": e["value"],
               "share": round(100 * e["share"], 2)} for e in look["unopened"]]
    closed += [{"what": f"{e['symbol']}" + (f" ({e['broker']})" if e["broker"] else ""), "why": ASSET.get(e["tag"]) or KIND.get(e["kind"], "non è una società"),
                "value": e["value"], "share": round(100 * e["share"], 2)} for e in look["other"]]
    if closed:
        out.append(B.table("Cosa non è aperto in società", [
            B.col("what", "Posizione"), B.col("why", "Perché"), B.col("value", "Valore", "eur"), B.col("share", "Quota", "pct", digits=2),
        ], closed, sort="value", note="Ogni euro del portafoglio sta in una sola delle due tabelle: in una società, oppure qui."))
    out.append(B.text("Come leggere", [
        "Ogni ETF è aperto nei titoli che contiene; il peso di una società è la somma di quello che arriva da ogni fondo e "
        "di quello tenuto direttamente. La composizione di un fondo europeo viene dal rendiconto alla SEC del fondo "
        "statunitense che segue lo stesso indice, oppure dal file dell'emittente caricato nella scheda Controllo.",
        stats.get("weights_note") or "",
    ]))
    return out


# ------------------------------------------------------------------------------------------
# Notizie
# ------------------------------------------------------------------------------------------
def news_blocks(rows: list[dict], names: list[dict], stats: dict) -> list[dict]:
    if stats.get("empty"):
        return [B.notice(stats["empty"], "info")]
    out: list[dict] = [B.kpis([
        B.kpi("Notizie delle ultime 24 ore", fmt_num(stats["read"]), "lette dalla pagina News di UGT"),
        B.kpi("Toccano il portafoglio", fmt_num(stats["touching"]), f"{pct(stats['touching'] / stats['read'], 0) if stats['read'] else 'n.d.'} delle notizie lette"),
        B.kpi("Quota più alta toccata", pct(stats["top"]), stats.get("top_title") or ""),
        B.kpi("Società riconoscibili", pct(stats["recognisable"], 0), "del peso in società del portafoglio"),
    ])]
    table = []
    for r in rows[:MAX_NEWS]:
        table.append({"share": round(100 * r["share"], 2), "title": {"href": r["url"], "label": r["title"]}, "source": r["source"],
                      "when": r["when"], "names": r["names"][:6],
                      "_detail": [{"label": "Tenuto direttamente", "text": eur(r["direct"])}, {"label": "Dentro i fondi", "text": eur(r["indirect"])},
                                  {"label": "Riconosciuta da", "text": r["by"]}]})
    out.append(B.table("Notizie delle ultime 24 ore, per quota di portafoglio toccata", [
        B.col("share", "Quota", "bar", digits=2), B.col("title", "Notizia", "link"), B.col("source", "Testata", hide_mobile=True),
        B.col("when", "Quando", "when", hide_mobile=True), B.col("names", "Tocca", "chips", hide_mobile=True),
    ], table, sort="share", page=25, search=True, empty="Nessuna notizia delle ultime 24 ore nomina qualcosa che è in portafoglio.",
        note="Ogni euro conta una volta: una notizia su Apple e sull'S&P 500 tocca il fondo sull'indice intero e, del resto, la sola Apple."))
    if names:
        out.append(B.table("Società del portafoglio più nominate negli ultimi 7 giorni", [
            B.col("name", "Società"), B.col("share", "Quota", "pct", digits=2), B.col("day", "24 ore", "int"), B.col("week", "7 giorni", "int"),
        ], names[:40], sort="week"))
    out.append(B.text("Come è calcolata", [
        "Una notizia tocca una società quando il titolo la nomina. Le società riconosciute da UGT (circa un centinaio) portano "
        "già la loro etichetta; le altre sono cercate per nome nel titolo, con regole prudenti: un nome di una parola che è anche "
        "una parola comune, un cognome o un luogo conta solo se seguito da una parola che parla di società (azioni, utili, CEO). "
        + (f"Con il nome di una sola parola sono cercate le società che pesano almeno {il_pct(stats['short_floor'], 2)} del "
           "portafoglio; le più piccole solo con il nome intero, perché il loro nome corto nei titoli è quasi sempre altro."
           if stats.get("short_floor") else ""),
        "Una notizia sull'S&P 500 o sul Nasdaq tocca per intero i fondi che seguono quell'indice; una sull'oro o su una "
        "criptovaluta tocca le posizioni corrispondenti.",
        "Essere nominata non vuol dire essere l'argomento. Una banca, un'agenzia di rating o un grande gestore che il titolo nomina "
        "solo come autore di un giudizio su altro non conta tra le società della notizia: la regola e quanto sbaglia sono nella scheda "
        "Verifica di NA 2. Per le altre società la distinzione non è fatta: una società nominata di passaggio conta come l'argomento."
        + (f" Nelle ultime 24 ore la regola ha tolto una società del portafoglio da {_times(stats['authors_only'], 'notizia', 'notizie')}."
           if stats.get("authors_only") else ""),
        "L'ordine della pagina News di UGT non cambia: questa scheda affianca alla notizia quanto portafoglio riguarda.",
    ]))
    return out


# ------------------------------------------------------------------------------------------
# Versamento
# ------------------------------------------------------------------------------------------
def contribution_blocks(effects: list[dict], look: dict, amount: float, stats: dict) -> list[dict]:
    if not look["issuers"]:
        return [B.notice("Il confronto parte dal portafoglio aperto in società: servono le posizioni con un valore (scheda Portafoglio).", "info")]
    out: list[dict] = [B.kpis([
        B.kpi("Versamento ipotizzato", eur(amount), "si cambia qui sopra"),
        B.kpi("Società di pari peso, oggi", fmt_num(stats["effective"], 0), "più è alto, più il portafoglio è distribuito"),
        B.kpi("Prima società, oggi", pct(look["issuers"][0]["share"]), look["issuers"][0]["name"]),
    ])]
    if not effects:
        out.append(B.notice("Nessun fondo da confrontare: aggiungere qui sopra gli ETF candidati.", "info"))
        return out
    rows = []
    for e in effects:
        if e.get("error"):
            why = NO_CONTACT_SHORT if e["error"].startswith(NO_CONTACT_SHORT) else e["error"]      # the whole sentence is in the tab Controllo
            rows.append({"fund": e["symbol"], "held": "", "open": why, "_tone": "bad"})
            continue
        rows.append({"fund": e["symbol"], "held": "posseduto" if e["held"] else "candidato", "open": e["open"],
                     "overlap": round(100 * e["overlap"], 1), "new_weight": round(100 * e["new_weight"], 1), "new": e["new_issuers"],
                     "effective": round(e["effective_after"], 1), "top": round(100 * e["top_after"]["share"], 2),
                     "top_name": e["top_after"]["name"],
                     "_detail": [{"label": m["name"], "text": f"+{eur(m['add'])}: {il_pct(m['share_before'], 2, 'da')} {il_pct(m['share_after'], 2, 'a')} del portafoglio"}
                                 for m in e["moves"]]})
    out.append(B.table(f"Cosa cambia versando {eur(amount)} in ciascun fondo", [
        B.col("fund", "Fondo", "mono"), B.col("held", "", hide_mobile=True), B.col("open", "Aperto con", hide_mobile=True),
        B.col("overlap", "Già in portafoglio", "pct", digits=1, help="parte del fondo che coincide con le società già possedute, a parità di pesi"),
        B.col("new_weight", "In società nuove", "pct", digits=1, help="peso del fondo in società oggi assenti dal portafoglio"),
        B.col("new", "Società nuove", "int", hide_mobile=True),
        B.col("effective", "Società di pari peso, dopo", "num", digits=1, help=f"oggi {fmt_num(stats['effective'], 1)}"),
        B.col("top", "Prima società, dopo", "pct", digits=2), B.col("top_name", "", hide_mobile=True),
    ], rows, sort="overlap", desc=False, note="Aprire una riga per le dieci società che crescono di più con quel versamento."))
    out.append(B.text("Come leggere", [
        "La tabella dice quanto di ciascun fondo è già in portafoglio e come cambierebbe la concentrazione dopo il versamento. "
        "Confronta i fondi sulla sola diversificazione: costi, rendimenti attesi e fisco non entrano, e la tabella non dice quale comprare.",
        "«Già in portafoglio» è la somma, società per società, del minore tra il peso nel fondo e il peso nel portafoglio, "
        "entrambi riportati a cento. «Società di pari peso» è l'inverso della somma dei quadrati delle quote.",
    ]))
    return out


# ------------------------------------------------------------------------------------------
# Controllo
# ------------------------------------------------------------------------------------------
def check_blocks(funds_rows: list[dict], checks: dict, tolerance: float) -> list[dict]:
    out: list[dict] = []
    if checks.get("missing"):
        out.append(B.notice(checks["missing"], "warn"))
    rows = []
    for f in funds_rows:
        chk = f.get("check") or {}
        upd = f.get("update") or {}
        if f.get("asset"):
            rows.append({"fund": f["symbol"], "open": "oro: nessuna società dentro", "why": f.get("why")})
            continue
        gap = chk.get("gap")
        rows.append({
            "fund": f["symbol"], "why": f.get("why"), "open": f.get("open") or "non aperto", "as_of": f.get("as_of"), "filed": f.get("filed"),
            "lines": f.get("lines") or None, "opened": round(100 * f["opened"], 1) if f.get("opened") else None,
            "priced": round(100 * upd["priced"], 1) if upd.get("priced") else None,
            "gap": round(100 * gap, 2) if gap is not None else None,
            "ok": ({"label": "torna", "tone": "good"} if chk.get("within") else {"label": "non torna", "tone": "bad"}) if chk.get("within") is not None else None,
            "_tone": "bad" if f.get("errors") and not f.get("as_of") else None,
            "_detail": [{"label": "Fonte non letta" if f.get("open") else "Problema", "text": e} for e in f.get("errors") or []]
            + ([{"label": "Verifica sui rendiconti", "text": f"{il_day(chk.get('from'), 'da')} {il_day(chk.get('to'), 'a')}: rendimento ricostruito dai pesi {pct(chk.get('rebuilt'), 2)}, "
                 f"dichiarato dal fondo {pct(chk.get('stated'), 2)}; titoli ritrovati {pct(chk.get('matched'), 1)} del fondo"}] if chk.get("rebuilt") is not None else [])
            + ([{"label": "Pesi portati a oggi", "text": f"{pct(upd.get('priced'), 1)} del fondo con il suo prezzo; rendimento ricostruito {pct(upd.get('rebuilt'), 2)}"
                 + (f", quello del fondo {pct(upd.get('fund_return'), 2)}" if upd.get("fund_return") is not None else "") + f"; prezzi {il_day(upd.get('day'), 'di')}"}]
               if upd.get("priced") else []),
        })
    out.append(B.table("Da dove viene la composizione di ogni fondo", [
        B.col("fund", "Fondo", "mono"), B.col("why", "Serve per", hide_mobile=True), B.col("open", "Aperto con"),
        B.col("as_of", "Portafoglio del", "date"),
        B.col("filed", "Pubblicato il", "date", hide_mobile=True), B.col("lines", "Righe", "int", hide_mobile=True),
        B.col("opened", "Aperto in società", "pct", digits=1, hide_mobile=True),
        B.col("priced", "Aggiornato con i prezzi", "pct", digits=1, help="quota del fondo i cui pesi sono stati portati a oggi con il prezzo di ogni titolo", hide_mobile=True),
        B.col("gap", "Scarto", "pct", digits=2, help=f"rendimento dichiarato dal fondo meno quello ricostruito dai pesi del rendiconto precedente; soglia {pct(tolerance, 0)}", hide_mobile=True),
        B.col("ok", "Verifica", "badge"),
    ], rows, sortable=False, empty="Nessun fondo tra posizioni e candidati.",
        note=f"Verifica: i pesi di un rendiconto, con i prezzi del successivo, devono ridare il rendimento che il fondo dichiara per quel trimestre, {il_pct(tolerance, 0, 'entro')} "
             "(soglia fissata prima di leggere i dati). Il rendimento ricostruito non ha i dividendi, quello dichiarato sì: circa 0.3 punti a trimestre per l'S&P 500."))
    ov = checks.get("overlap")
    if ov:
        pub = ov["published"]
        ok = ov["share_ok"] and ov["overlap_ok"]
        out.append(B.text("QQQ e l'S&P 500: il conto rifatto sui rendiconti", [
            f"Nei rendiconti {il_day(ov['qqq_as_of'], 'di')} (QQQ) e {il_day(ov['ivv_as_of'], 'di')} (IVV), {il_pct(ov['share'], 1)} del peso di QQQ è in società "
            f"che stanno anche nell'S&P 500 ({ov['common']} società su {ov['qqq_names']}) e i due portafogli hanno in comune {il_pct(ov['overlap'], 1)}.",
            f"Valori pubblicati da altri: circa {il_pct(pub['share'], 0)} ({pub['share_source']}); {il_pct(pub['overlap'], 1)} con {pub['common']} titoli in comune "
            f"({pub['overlap_source']}; conta i titoli, qui si contano le società: le due classi di Alphabet sono una). "
            f"Scarti ammessi, fissati prima di leggere i rendiconti: {fmt_num(100 * pub['share_limit'])} e {fmt_num(100 * pub['overlap_limit'])} punti, "
            "larghi perché le date sono diverse e i pesi si muovono con i prezzi.",
        ]))
        out.append(B.notice("Il conto sui rendiconti coincide con i valori pubblicati, entro gli scarti ammessi." if ok else
                            "Il conto sui rendiconti NON coincide con i valori pubblicati: "
                            + "; ".join(x for x, good in ((f"la quota di QQQ nell'S&P 500 è {il_pct(ov['share'], 1)} contro {il_pct(pub['share'], 0)} pubblicato", ov["share_ok"]),
                                                          (f"la parte in comune è {il_pct(ov['overlap'], 1)} contro {il_pct(pub['overlap'], 1)} pubblicato", ov["overlap_ok"])) if not good)
                            + ". Prima di fidarsi delle altre schede va capito perché.", "info" if ok else "error"))
    if checks.get("unknown_ugt"):
        out.append(B.text("Società di UGT non trovate nel fondo sull'S&P 500", [
            "Sono riconosciute nelle notizie da UGT ma il loro nome non coincide con nessun emittente del rendiconto: "
            + ", ".join(checks["unknown_ugt"]) + ". Se una di queste è nell'indice, va aggiunto il nome usato nei rendiconti alla tabella delle società.",
        ]))
    out.append(B.text("File dell'emittente", [
        "Per un ETF che non ha un gemello negli Stati Uniti si carica qui sopra il file dei titoli pubblicato dall'emittente "
        "(CSV o Excel, come si scarica dal suo sito). Il lettore cerca da solo la riga delle intestazioni e le colonne del nome, "
        "dell'ISIN e del peso. Con più fonti per lo stesso fondo vale il portafoglio più recente.",
        SOURCES,
    ]))
    return out


# ------------------------------------------------------------------------------------------
# Rete
# ------------------------------------------------------------------------------------------
MAX_EDGES = 600            # links drawn, the strongest first; the table has them all
MAX_CROWD = 150            # rows of the table of the companies


def _signed(x: float, digits: int = 1) -> str:
    """A share as a percentage with its sign: +1.2%, −0.3%, and 0.0% without a sign."""
    body = fmt_num(abs(100 * x), digits)
    return ("" if float(body.replace("\u202f", "")) == 0 else "+" if x > 0 else "−") + body + "%"


def network_blocks(study: dict) -> list[dict]:
    """The tab Rete. study: what xn/steps/na1_study.py writes in work/na1/study/study.json."""
    r, p = study["r"], study["params"]
    f = r["facts"]
    latest = f["latest"]
    cap = (study["level"].get("caps") or {}).get(latest)
    unit = p["outflow"] * p["m"] / cap if cap and f.get("has_pressure") else None     # numbers of R -> fall of a price, main rule
    severe = p["m_severe"] / p["m"]
    out_pct = il_pct(p["outflow"])                      # with its article: il 5%, l'8%
    info = {x["ticker"]: x for x in study["funds"]}
    funds = r["funds"]
    by_fund = {x["fund"]: x for x in funds}
    issuer = study.get("issuers") or {}
    last_row = next((d for d in r["dates"] if d["date"] == latest), {})
    purity = study.get("purity") or {}

    def fall(x: float | None) -> float | None:
        """Percent lost, main rule; None without the value of the market."""
        return None if x is None or unit is None else 100 * unit * x

    out: list[dict] = []
    all_sell = fall(last_row.get("all"))
    out.append(B.kpis([
        B.kpi("Fondi in rete", fmt_num(f["funds"]), f"{fmt_num(f['issuers'])} società; portafogli {il_day(latest, 'a')}"),
        B.kpi("Legami confermati", fmt_num(f["kept"]), f"su {fmt_num(f['pairs'])} coppie di fondi"
              + (f"; {fmt_num(f['placebo_mean'], 1)} in una rete casuale" if f.get("placebo_runs") else "")),
        B.kpi("Famiglie", fmt_num(f["families"]), (f"{_times(purity['agree'], 'fondo', 'fondi')} su {fmt_num(purity['counted'])} nella famiglia del loro mercato"
                                                  + (f" (a caso {fmt_num(purity['chance'], 1)})" if purity.get("chance") is not None else "")
                                                  if purity.get("counted") else "fondi con gli stessi titoli")),
        B.kpi(f"Se tutti rendono {out_pct}", ("−" + fmt_num(all_sell, 2) + "%") if all_sell is not None else "n.d.",
              (f"perdita media dei fondi; stima severa −{fmt_num(severe * all_sell, 1)}%" if all_sell is not None
               else "manca il valore del mercato o il fondo di misura"), "warn" if all_sell is not None and all_sell >= 1 else None),
    ]))
    failed = [x for x in study["funds"] if x.get("error")]
    if failed:
        out.append(B.notice(f"{_times(len(failed), 'fondo', 'fondi')} dell'elenco fuori dalla rete: " + ", ".join(x["ticker"] for x in failed[:12])
                            + ("…" if len(failed) > 12 else "") + ". Il motivo è nella tabella dei fondi.", "warn"))
    if not f.get("has_pressure"):
        out.append(B.notice(f"Manca il rendiconto di {p['base']}, il fondo che dà la grandezza di ogni società: le vendite forzate non sono calcolate.", "warn"))
    elif unit is None:
        out.append(B.notice("Le perdite non sono in percentuale: " + (study["level"].get("why") or "manca il valore del mercato")
                            + ". Le colonne delle vendite forzate danno un indice, 100 per il fondo con il valore più alto.", "warn"))

    # ---- the drawing
    size = B.unit([x["assets"] for x in funds])
    kept = sorted((k for k in r["pairs"] if k["keep"]), key=lambda k: -k["overlap"])
    drawn = kept[:MAX_EDGES]
    weight = B.unit([k["overlap"] for k in drawn], power=1.0)
    members: dict[int, list[dict]] = {}
    for x in funds:
        members.setdefault(int(x["family"]), []).append(x)
    market_of: dict[int, tuple[str, int]] = {}
    for k, rows in members.items():
        groups = [info[x["fund"]]["group"] for x in rows if info.get(x["fund"], {}).get("group")]
        if k and groups:
            top = max(sorted(set(groups)), key=groups.count)
            market_of[k] = (top, groups.count(top))
    nodes = [{"id": x["fund"], "label": x["fund"], "x": x["x"], "y": x["y"], "size": 0.1 + 0.9 * size[i], "group": int(x["family"]), "show": True,
              "title": f"{x['fund']} · {info.get(x['fund'], {}).get('name') or ''}: patrimonio {fmt_usd(x['assets'])}, {_times(x['issuers'], 'società', 'società')}, "
                       f"{_times(x['degree'], 'legame confermato', 'legami confermati')}"} for i, x in enumerate(funds)]
    legend = [{"label": f"famiglia {k} · {_times(len(members[k]), 'fondo', 'fondi')}" + (f" · {market_of[k][0]}" if k in market_of else ""), "group": k}
              for k in sorted(members) if k]
    if 0 in members:
        legend.append({"label": f"senza legami confermati · {len(members[0])}", "group": 0})
    captions = [{"x": c["x"], "y": c["y"], "text": f"famiglia {c['family']}" if c["family"] else "senza legami", "group": int(c["family"])} for c in r.get("cells") or []]
    out.append(B.network(
        "Quali fondi sono la stessa cosa", nodes, [{"s": k["a"], "t": k["b"], "w": weight[i]} for i, k in enumerate(drawn)],
        legend=legend, captions=captions, id="na1-funds",
        note=f"Nodo = fondo, grande quanto il patrimonio. Legame = i due fondi possiedono più società in comune di quante ne darebbe una rete casuale in cui "
             f"ogni fondo ha lo stesso numero di società e ogni società lo stesso numero di fondi (prova al livello {fmt_num(100 * f['alpha'])}% su tutte le coppie, "
             f"con la correzione di Benjamini-Hochberg); spessore = parte di portafoglio in comune. Colore = famiglia, trovata sui legami confermati."
             + (f" Sono disegnati i {fmt_num(MAX_EDGES)} legami più forti {i_num(len(kept), 'di')} confermati." if len(kept) > MAX_EDGES else "")))

    # ---- the funds of the portfolio
    similar: dict[str, list[tuple[float, str, bool]]] = {}
    for k in r["pairs"]:
        similar.setdefault(k["a"], []).append((k["overlap"], k["b"], bool(k["keep"])))
        similar.setdefault(k["b"], []).append((k["overlap"], k["a"], bool(k["keep"])))
    for v in similar.values():
        v.sort(key=lambda t: (-t[0], t[1]))

    def twins(fund: str, n: int) -> str:
        return ", ".join(f"{b} {fmt_num(100 * o, 1)}%" + ("" if keep else " (non confermato)") for o, b, keep in similar.get(fund, [])[:n] if o > 0)

    top_index = {key: max((x.get(key) or 0.0 for x in funds), default=0.0) for key in ("system", "exposed", "own", "on_me")}

    def shown(x: dict, key: str) -> float | None:
        """Forced sales in percent, or as an index (100 = the largest) without the value of the market."""
        v = x.get(key)
        if v is None:
            return None
        if unit is not None:
            return round(100 * unit * v, 4)
        return round(100 * v / top_index[key], 1) if top_index[key] else None

    loss_kind, loss_digits = ("pct", 2) if unit is not None else ("num", 0)
    mine = [x for x in study["funds"] if x.get("mine")]
    if mine:
        rows = []
        for x in mine:
            n = by_fund.get(x["ticker"])
            what = ", ".join(m["symbol"] + (" (candidato)" if m["why"] == "candidato" else "") for m in x["mine"])
            share = sum(m["share"] or 0.0 for m in x["mine"])
            if n is None:
                rows.append({"what": what, "fund": x["ticker"], "_tone": "bad", "_detail": [{"label": "Problema", "text": x.get("error") or "fuori dalla rete"}]})
                continue
            rows.append({"what": what, "fund": x["ticker"], "share": round(100 * share, 2) if share else None, "family": int(n["family"]) or None,
                         "links": n["degree"], "twin": twins(x["ticker"], 1) or None, "exposed": shown(n, "exposed"),
                         "_detail": [{"label": "I più simili", "text": twins(x["ticker"], 6) or "nessun fondo con società in comune"}]})
        out.append(B.table("I fondi del portafoglio e i candidati nella rete", [
            B.col("what", "Posizione", "mono"), B.col("fund", "Letto come", "mono"), B.col("share", "Quota del portafoglio", "pct", digits=1, hide_mobile=True),
            B.col("family", "Famiglia", "int"), B.col("links", "Legami", "int", hide_mobile=True, help="fondi dell'elenco con cui il legame è confermato"),
            B.col("twin", "Il più simile", help="fondo dell'elenco con la parte di portafoglio in comune più grande"),
            B.col("exposed", "Se gli altri vendono", loss_kind, digits=loss_digits, hide_mobile=True,
                  help=f"perdita del fondo se tutti gli altri fondi dell'elenco rendono {out_pct} del patrimonio" + ("" if unit is not None else " (indice)")),
        ], rows, sortable=False, note="Due fondi della stessa famiglia hanno in gran parte le stesse società. Aprire una riga per i sei fondi più simili."))
    pf = study.get("portfolio")
    if pf and f.get("has_portfolio"):
        like = sorted((x for x in funds if x.get("overlap_me")), key=lambda x: -x["overlap_me"])[:3]
        text = [f"Il portafoglio è in società per {il_pct(pf['equity'], 1)}; {il_pct(f['portfolio_matched'], 1)} del portafoglio è in società che i fondi della rete possiedono"
                + (f" ({_times(pf['found'], 'società trovata', 'società trovate')} su {fmt_num(pf['companies'])})." if pf.get("companies") else ".")]
        if like:
            text.append("Preso tutto insieme, il portafoglio somiglia soprattutto a " + ", ".join(f"{x['fund']} ({fmt_num(100 * x['overlap_me'], 1)}% in comune)" for x in like) + ".")
        total = sum(x.get("on_me") or 0.0 for x in funds)
        if unit is not None and total > 0:
            heavy = sorted((x for x in funds if x.get("on_me")), key=lambda x: -x["on_me"])[:3]
            text.append(f"Se tutti i fondi della rete rendono {out_pct}, il portafoglio perde {il_pct(unit * total, 2)} (stima severa {il_pct(severe * unit * total, 1)}); "
                        "la parte maggiore viene dalle vendite di " + ", ".join(f"{x['fund']} ({fmt_num(100 * unit * x['on_me'], 2)}%)" for x in heavy) + ".")
        if pf.get("missing"):
            text.append("Società del portafoglio che nessun fondo della rete possiede: " + ", ".join(f"{m['name']} ({fmt_num(100 * m['share'], 1)}%)" for m in pf["missing"])
                        + (f"; in tutto {il_pct(pf['missing_share'], 1)} del portafoglio." if len(pf["missing"]) > 1 else "."))
        out.append(B.text("Il portafoglio intero nella rete", text))

    # ---- all the funds
    rows = []
    for x in funds:
        i = info.get(x["fund"], {})
        press = []
        if x.get("system") is not None and unit is not None:
            press.append({"label": "Vendite forzate", "text": f"se rende {out_pct}: gli altri fondi perdono in media {il_pct(unit * x['system'], 3)}, il fondo stesso "
                          f"{il_pct(unit * x['own'], 3)}; se rendono tutti gli altri perde {il_pct(unit * x['exposed'], 2)}. "
                          f"Società con una grandezza: {il_pct(x.get('covered'), 1)} del fondo"})
        rows.append({"fund": x["fund"], "name": i.get("name") or None, "market": i.get("group") or ("portafoglio" if i.get("mine") else None),
                     "family": int(x["family"]) or None, "assets": x["assets"], "issuers": x["issuers"], "links": x["degree"],
                     "system": shown(x, "system"), "exposed": shown(x, "exposed"), "as_of": i.get("as_of"),
                     "_detail": [{"label": "Rendiconto", "text": f"portafoglio {il_day(i.get('as_of'), 'di')}, pubblicato {il_day(i.get('filed'))}, {_times(i.get('lines'), 'riga', 'righe')}; "
                                  f"in società {il_pct(x['equity'], 1)} del patrimonio"
                                  + (f"; flusso netto del trimestre {_signed(i['flow'])} del patrimonio" if i.get("flow") is not None else "")},
                                 {"label": "I più simili", "text": twins(x["fund"], 6) or "nessun fondo con società in comune"}] + press})
    for x in failed:
        rows.append({"fund": x["ticker"], "name": x.get("name") or None, "market": x.get("group") or None, "_tone": "bad",
                     "_detail": [{"label": "Problema", "text": x["error"]}]})
    index_note = "" if unit is not None else " (indice, 100 = il più alto)"
    out.append(B.table("I fondi della rete", [
        B.col("fund", "Fondo", "mono"), B.col("name", "Nome", hide_mobile=True), B.col("market", "Mercato", hide_mobile=True, help="scritto a mano nell'elenco, prima di leggere i rendiconti"),
        B.col("family", "Famiglia", "int"), B.col("assets", "Patrimonio", "usd"), B.col("issuers", "Società", "int", hide_mobile=True),
        B.col("links", "Legami", "int", hide_mobile=True, help="fondi con cui il legame è confermato"),
        B.col("system", "Pesa sugli altri", loss_kind, digits=loss_digits if unit is None else 3, hide_mobile=True,
              help=f"perdita media degli altri fondi se questo rende {out_pct} del patrimonio" + index_note),
        B.col("exposed", "Dipende dagli altri", loss_kind, digits=loss_digits,
              help=f"perdita del fondo se tutti gli altri rendono {out_pct}" + index_note),
        B.col("as_of", "Portafoglio del", "date", hide_mobile=True),
    ], rows, sort="assets", search=True, page=25,
        note="Patrimonio: quello del rendiconto. Per i fondi Vanguard il rendiconto riguarda il fondo intero, di cui l'ETF è una classe di quote. "
             "Aprire una riga per il rendiconto usato, i fondi più simili e il dettaglio delle vendite."))

    # ---- families
    rows = []
    for fam in r.get("families") or []:
        k = int(fam["family"])
        names = fam["funds"] if isinstance(fam["funds"], list) else [fam["funds"]]
        m = market_of.get(k)
        rows.append({"family": k, "n": len(names), "funds": names, "assets": fam["assets"],
                     "market": f"{m[0]} ({m[1]} su {len(names)})" if m else None,
                     "top": ", ".join(f"{issuer.get(str(t['issuer']), '?')} {fmt_num(100 * t['share'], 1)}%" for t in (fam.get("top") or [])[:6])})
    if rows:
        out.append(B.table("Le famiglie", [
            B.col("family", "Famiglia", "int"), B.col("n", "Fondi", "int"), B.col("funds", "Chi c'è", "chips"), B.col("assets", "Patrimonio", "usd", hide_mobile=True),
            B.col("market", "Mercato più frequente", hide_mobile=True, help="tra i mercati scritti a mano nell'elenco"),
            B.col("top", "Società più pesanti", hide_mobile=True, help="nel portafoglio che i fondi della famiglia formano insieme"),
        ], rows, sortable=False,
            note=(f"Comunità di Louvain sui legami confermati, pesati con la parte di portafoglio in comune (modularità {fmt_num(f.get('modularity'), 2)}). "
                  + (f"{_times(purity['agree'], 'fondo', 'fondi')} su {fmt_num(purity['counted'])} {'sta' if purity['agree'] == 1 else 'stanno'} in una famiglia in cui il mercato più frequente è il loro"
                     + (f"; con i mercati assegnati a caso agli stessi fondi sarebbero in media {fmt_num(purity['chance'], 1)}, perché in una famiglia piccola "
                        "il mercato più frequente è per forza quello di qualcuno." if purity.get("chance") is not None else ".")
                     if purity.get("counted") else ""))))

    # ---- pairs
    rows = [{"a": k["a"], "b": k["b"], "overlap": round(100 * k["overlap"], 2), "shared": k["shared"], "expected": k["expected"],
             "keep": {"label": "confermato", "tone": "good"} if k["keep"] else {"label": "no", "tone": "muted"}}
            for k in sorted(r["pairs"], key=lambda k: -k["overlap"]) if k["shared"]]
    out.append(B.table("Le coppie di fondi", [
        B.col("a", "Fondo", "mono"), B.col("b", "Fondo", "mono"), B.col("overlap", "In comune", "bar", digits=1, max=100.0, help="somma, società per società, del peso più piccolo dei due"),
        B.col("shared", "Società in comune", "int", hide_mobile=True), B.col("expected", "Attese per caso", "num", digits=0, hide_mobile=True),
        B.col("keep", "Legame", "badge"),
    ], rows, sort="overlap", search=True, page=20, filter={"key": "overlap", "label": "In comune almeno", "min": 0, "max": 100, "step": 5, "default": 0, "unit": "%"},
        note="Un legame può essere confermato anche con poca parte in comune (molte società piccole) e non esserlo con molta (poche società che tutti possiedono): "
             "la prova conta le società, la colonna pesa i soldi."))

    # ---- companies
    crowd = sorted(r.get("crowd") or [], key=lambda c: -c["held"])
    rows = []
    for c in crowd:
        if len(rows) >= MAX_CROWD and not c.get("mine"):
            continue
        owned = c["held"] / (c["size"] * cap) if cap and c.get("size") else None
        rows.append({"name": issuer.get(str(c["issuer"]), "?"), "funds": c["funds"], "share": round(100 * c["share"], 3),
                     "owned": round(100 * owned, 2) if owned is not None else None,
                     "fall": round(100 * p["outflow"] * p["m"] * owned, 3) if owned is not None else None,
                     "mine": round(100 * c["mine"], 2) if c.get("mine") else None})
    out.append(B.table("Le società in mano a tutti", [
        B.col("name", "Società"), B.col("funds", "Fondi", "int", help=f"quanti {i_num(f['funds'], 'di')} fondi la possiedono"),
        B.col("share", "Quota dei soldi", "bar", digits=2, help="parte del denaro investito in società da tutti i fondi della rete"),
        B.col("owned", "Flottante nei fondi", "pct", digits=1, hide_mobile=True, help="parte delle azioni in circolazione in mano ai fondi della rete"),
        B.col("fall", f"Prezzo se rendono {out_pct}", "pct", digits=2, hide_mobile=True, help="discesa del prezzo se ogni fondo vende quella fetta, regola principale"),
        B.col("mine", "Nel portafoglio", "pct", digits=2, hide_mobile=True, help="quota del portafoglio intero"),
    ], rows, sort="share", search=True, page=20,
        note=f"Le prime dieci società raccolgono {il_pct(last_row.get('top10_share'), 1)} del denaro investito in società dai fondi della rete, che conta come "
             f"{fmt_num(last_row.get('effective'), 0)} società di pari peso."
             + (f" Le {fmt_num(MAX_CROWD)} con più denaro, più quelle del portafoglio." if len(crowd) > MAX_CROWD else "")))

    # ---- over the dates
    dates = r["dates"]
    if len(dates) > 1:
        x = [d["date"] for d in dates]
        out.append(B.series("Che cosa cambia da un trimestre all'altro", x, [
            {"name": "coppie confermate", "values": [round(100 * d["kept"] / d["pairs"], 2) if d["pairs"] else None for d in dates]},
            {"name": "parte in comune media", "values": [round(100 * d["mean_overlap"], 2) if d.get("mean_overlap") is not None else None for d in dates]},
            {"name": "prime 10 società", "values": [round(100 * d["top10_share"], 2) if d.get("top10_share") is not None else None for d in dates]},
        ], unit="%", digits=1, note="Coppie confermate: quota delle coppie di fondi con un legame confermato. Parte in comune media: su tutte le coppie. "
                                    "Prime 10 società: quota del denaro di tutti i fondi."))
    caps = study["level"].get("caps") or {}
    rows = []
    for d in dates:
        c = caps.get(d["date"])
        rows.append({"date": d["date"], "funds": d["funds"], "issuers": d["issuers"], "kept": d["kept"], "families": d["families"],
                     "nmi": d.get("nmi_prev"), "top10": round(100 * d["top10_share"], 2) if d.get("top10_share") is not None else None,
                     "all": round(100 * p["outflow"] * p["m"] * d["all"] / c, 3) if c and d.get("all") is not None else None})
    out.append(B.table("Una rete per ogni fine trimestre", [
        B.col("date", "Fine trimestre", "date"), B.col("funds", "Fondi", "int"), B.col("issuers", "Società", "int", hide_mobile=True),
        B.col("kept", "Legami confermati", "int"), B.col("families", "Famiglie", "int"),
        B.col("nmi", "Come la precedente", "num", digits=2, hide_mobile=True, help="informazione mutua normalizzata tra le famiglie di due date vicine: 1 = le stesse"),
        B.col("top10", "Prime 10 società", "pct", digits=1, hide_mobile=True),
        B.col("all", f"Se tutti rendono {out_pct}", "pct", digits=2, help="perdita del dollaro medio dei fondi, regola principale"),
    ], rows, sortable=False,
        note=f"Un fondo entra in una data con l'ultimo rendiconto {i_num(p['window'], 'di')} giorni precedenti (i fondi chiudono i trimestri in mesi diversi); "
             f"una data è usata se ha il rendiconto di almeno {il_pct(p['coverage'])} dei fondi."))

    # ---- how to read
    fl = study.get("flows")
    sales = [f"Scenario: ogni fondo deve restituire {out_pct} del patrimonio e vende quella fetta di ogni titolo. La vendita di una società, divisa per il valore "
             f"di tutte le sue azioni in circolazione, è la parte del flottante messa in vendita; il prezzo scende di M volte quella parte, con M = {fmt_num(p['m'], 0)} "
             f"nella regola principale (quanto mostrano gli ingressi negli indici per una singola azione: Shleifer, 1986; Chang, Hong, Liskovich, 2015) e M = "
             f"{fmt_num(p['m_severe'], 0)} nella stima severa (quanto Gabaix e Koijen, 2021, trovano per il mercato intero). Un solo giro: nessuna vendita ulteriore "
             "provocata dalla prima discesa (Greenwood, Landier, Thesmar, 2015; Fricke e Fricke, 2021).",
             f"La grandezza di una società viene dal suo peso nei fondi che comprano un mercato intero in proporzione al flottante ({', '.join(p['sticks'])}), "
             f"riportati all'unità di {p['base']}."
             + (f" Il valore di tutto il mercato è quello dell'indice {study['level']['table']['index']} {il_day(study['level']['table']['date'], 'a')} "
                f"({fmt_num(study['level']['table']['cap'] / 1e12, 1)} migliaia di miliardi di dollari), portato {il_day(latest, 'a')} con il prezzo di {p['base']}: "
                f"{fmt_num(cap / 1e12, 1)} migliaia di miliardi." if cap and study["level"].get("table") else "")
             + (f" Società coperte da una grandezza: {il_pct(last_row.get('covered'), 1)} del denaro dei fondi." if last_row.get("covered") is not None else "")
             + (f" {_times(len(f['dropped']), 'società ha', 'società hanno')} una grandezza incoerente (i fondi ne avrebbero più di tutto il flottante): "
                f"{'è esclusa' if len(f['dropped']) == 1 else 'sono escluse'} dal conto." if f.get("dropped") else "")]
    if fl:
        sales.append(f"Quanto è lontano lo scenario da ciò che è successo: {i_num(fl['n'], 'in')} trimestri letti ({_times(fl['funds'], 'fondo', 'fondi')}) il flusso netto mediano è "
                     f"{_signed(fl['median'])} del patrimonio; i trimestri in uscita sono {fmt_num(fl['out'])}, "
                     f"quelli con un'uscita di almeno {out_pct} sono {fmt_num(fl['over'])}; l'uscita più grande è "
                     + (f"{il_pct(-fl['worst']['flow'], 1)} ({fl['worst']['fund']}, trimestre {il_day(fl['worst']['as_of'], 'a')})." if fl["worst"]["flow"] < 0 else "nessuna: tutti i trimestri sono in entrata."))
    else:
        sales.append("I rendiconti letti non riportano i flussi del trimestre: manca il confronto tra lo scenario e ciò che è successo.")
    out.append(B.text("Vendite forzate: come leggere", sales))
    diag = study.get("diagnostics") or {}
    out.append(B.text("Metodo", [
        f"Rete bipartita: da una parte i fondi, dall'altra le società; un legame pesa quanto la quota del patrimonio del fondo investita nella società "
        f"(le classi di azioni della stessa società sono sommate). I fondi sono {fmt_num(sum(1 for x in study['funds'] if x['listed']))} ETF azionari registrati negli Stati Uniti, "
        "scelti a mano per grandezza in modo da coprire ogni mercato, più quelli attraverso cui sono letti il portafoglio e i candidati. "
        "I portafogli vengono dai rendiconti trimestrali alla SEC (modulo N-PORT), pubblici sessanta giorni dopo la fine del trimestre.",
        f"Legame tra due fondi: la rete casuale di confronto è quella più casuale possibile tra le reti in cui, in media, ogni fondo possiede tante società quante ne possiede "
        f"davvero e ogni società è posseduta da tanti fondi quanti la possiedono davvero (Saracco e altri, 2015 e 2017; sui portafogli dei fondi, Gualdi e altri, 2016). "
        f"La stessa prova su {fmt_num(f.get('placebo_runs') or 0)} reti estratte da quel modello, dove nessun legame è vero, ne conferma in media "
        f"{fmt_num(f.get('placebo_mean'), 1)} (al più {fmt_num(f.get('placebo_max'))})." if f.get("placebo_runs") else
        "Legame tra due fondi: la rete casuale di confronto è quella più casuale possibile tra le reti con gli stessi numeri di società per fondo e di fondi per società "
        "(Saracco e altri, 2015 e 2017; sui portafogli dei fondi, Gualdi e altri, 2016).",
        "Riferimenti. Saracco, Di Clemente, Gabrielli, Squartini (2015), Scientific Reports 5, 10595; Saracco, Straka, Di Clemente, Gabrielli, Caldarelli, Squartini (2017), "
        "New Journal of Physics 19, 053022; Gualdi, Cimini, Primicerio, Di Clemente, Challet (2016), Scientific Reports 6, 39467; Greenwood, Landier, Thesmar (2015), "
        "Journal of Financial Economics 115, 471-485; Fricke, Fricke (2021), Journal of Financial Stability 52, 100800; Shleifer (1986), Journal of Finance 41, 579-590; "
        "Chang, Hong, Liskovich (2015), Review of Financial Studies 28, 212-246; Gabaix, Koijen (2021), NBER Working Paper 28967.",
    ]))
    out.append(B.text("Limiti", [
        "L'elenco dei fondi è scritto a mano: la rete casuale, i legami confermati e le famiglie dipendono da chi c'è nell'elenco. "
        "Dentro una stessa rete i portafogli possono distare fino a tre mesi, perché i fondi chiudono i trimestri in mesi diversi.",
        "I fondi indicizzati scambiano le quote con i propri intermediari in titoli, non in denaro: non sono venditori forzati come lo è una banca. "
        "La regola dice che cosa farebbe il prezzo se i titoli restituiti fossero venduti, e nessuno l'ha verificata su un episodio. "
        "I fondi della rete sono una parte di chi possiede le azioni: il resto del mercato qui non vende.",
        "Due società diverse con lo stesso nome restano separate solo quando i rendiconti ne riportano il codice LEI"
        + (f" ({_times(diag['homonyms'], 'nome è', 'nomi sono')} in questo caso)." if diag.get("homonyms") else ".")
        + (" Emittenti con troppi titoli sotto lo stesso codice, da controllare: " + ", ".join(f"{m['name']} ({m['securities']})" for m in diag["many"]) + "." if diag.get("many") else ""),
        SOURCES,
    ]))
    return out

