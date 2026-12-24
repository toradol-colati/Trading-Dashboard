"""SMWA 2: the tabs written from the study of the history (results/smwa2/study.json), from the table of
the topics (results/smwa2/topics.json) and from the news UGT collected in the last two days.

Nothing here downloads or computes a lead: the numbers are those of tools/smwa2_build.py, and every
sentence is written from them."""
from __future__ import annotations

from . import blocks as B
from . import config, news, smwa2
from .util import fmt_num, fmt_pct, i_num, il_pct, read_json

SAME_MIN = 20                       # judged pairs a type needs for its row of the table "same thing"
MAIN = "regola principale"
READ = "ora di lettura di GDELT"
FRESH_HOURS = 48                    # UGT lets the freshness of a news item fall to zero in two days
MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")
SOURCES = ("Fonti. Messaggi: raccolta pubblica di StockTwits che accompagna Li, Alansari e Kaufman, «StockTwits: Comprehensive records of a "
           "financial social media platform from 2008 to 2022», Journal of Quantitative Description: Digital Media, 2025 "
           "(doi:10.51685/jqd.2025.020; archivio stocktwits-nyu), tabelle con l'ora e i simboli di ogni messaggio e con le sue tre parole più "
           "importanti; nessun testo e nessun autore è letto. Titoli: elenchi degli articoli di The GDELT Project (www.gdeltproject.org), file GAL, testate "
           "finanziarie classificate a mano (una volta sola, dall'assistente AI che ha costruito il progetto). Le attività sono quelle che il "
           "riconoscitore della UGT assegna ai titoli.")


def study() -> dict | None:
    """The study computed once by tools/smwa2_build.py, or None when the package does not hold it whole."""
    s = read_json(config.RESULTS / "smwa2" / "study.json", None)
    ok = isinstance(s, dict) and s.get("main") and s.get("rule") and s.get("variants") and s.get("words")
    return s if ok else None


def topics() -> dict | None:
    t = read_json(config.RESULTS / "smwa2" / "topics.json", None)
    return t if isinstance(t, dict) and t.get("topics") else None


def pct(x: float | None, digits: int = 0) -> str:
    return fmt_pct(x, digits)


def p100(x: float | None) -> float | None:
    return None if x is None else 100.0 * x


def month(day: str) -> str:
    """2023-08-31 -> agosto 2023."""
    return f"{MONTHS[int(day[5:7]) - 1]} {day[:4]}"


def period(s: dict) -> str:
    return f"{month(s['period'][0])} – {month(s['period'][1])}"


def between(s: dict) -> str:
    return f"tra {month(s['period'][0])} e {month(s['period'][1])}"


def until(day: str) -> str:
    """fino ad agosto 2023, fino a dicembre 2023."""
    m = month(day)
    return ("fino ad " if m[0] in "aeiou" else "fino a ") + m


def type_label(t: str) -> str:
    return "Tutte" if t == "tutte" else smwa2.TYPE_LABEL.get(t, t)


def variant(s: dict, name: str) -> dict | None:
    return next((v for v in s["variants"] if v["name"] == name), None)


def words_variant(s: dict, name: str) -> dict | None:
    return next((v for v in s["words"]["variants"] if v["name"] == name), None)


def verdict(whole: dict, h1: dict, h2: dict, min_row: int) -> str:
    """The outcome of the test for a type, in words."""
    if not whole["judged"]:
        return f"troppo poche raffiche ({fmt_num(whole['n'])}, ne servono {min_row})"
    if not whole["passes"]:
        return "non supera la prova"
    if h1["passes"] and h2["passes"]:
        return "supera la prova, anche nelle due metà"
    if not (h1["judged"] and h2["judged"]):
        return f"supera la prova sull'intero periodo; le due metà hanno {fmt_num(h1['n'])} e {fmt_num(h2['n'])} raffiche, meno delle {min_row} richieste"
    return "supera la prova sull'intero periodo, non in entrambe le metà"


def passes_word(x: dict) -> str:
    return "troppo pochi" if not x["judged"] else ("sì" if x["passes"] else "no")


def correction(s: dict, t: str) -> float:
    """Hours added to the age of a news item of this type (zero when the type did not pass)."""
    r = (s.get("rule") or {}).get(t) or {}
    return float(r.get("hours") or 0.0) if r.get("applies") else 0.0


def any_correction(s: dict) -> bool:
    return any(correction(s, t) > 0 for t in smwa2.TYPES)


def outcome(s: dict) -> str:
    """One sentence with the outcome of the rule, read from the study."""
    m, mr = s["main"], s["design"]["min_row"]
    got = [t for t in smwa2.TYPES if correction(s, t) > 0]
    parts = [f"{smwa2.TYPE_LABEL[t].lower()}: {verdict(m['off'][t], m['half1'][t], m['half2'][t], mr)}" for t in smwa2.TYPES]
    if not got:
        head = ("Con la regola fissata prima di guardare i risultati nessun tipo di notizia ottiene una correzione, "
                "e la freschezza delle notizie nella UGT resta com'è.")
    else:
        head = "Ottengono una correzione: " + ", ".join(f"{smwa2.TYPE_LABEL[t].lower()} ({fmt_num(correction(s, t), 1)} ore)" for t in got) + "."
    return head + " Per tipo: " + "; ".join(parts) + "."


# ------------------------------------------------------------------------------------------
# tab Regola
# ------------------------------------------------------------------------------------------
def type_table(s: dict) -> dict:
    m, mr = s["main"], s["design"]["min_row"]
    rows = []
    for t in ("tutte",) + smwa2.TYPES:
        w, h1, h2 = m["off"][t], m["half1"][t], m["half2"][t]
        rows.append({
            "type": type_label(t), "n": w["n"], "social": p100(w["share"]["social"]), "moved": p100(w["moved"]["social"]),
            "max": p100(w["moved_max_social"]), "news": p100(w["share"]["news"]), "moved_news": p100(w["moved"]["news"]),
            "lead": w["lead_median"], "test": verdict(w, h1, h2, mr) if t != "tutte" else passes_word(w),
            "hours": None if t == "tutte" else correction(s, t),
            "_tone": "good" if t != "tutte" and correction(s, t) > 0 else None,
        })
    for r in rows:
        if r["_tone"] is None:
            del r["_tone"]
    return B.table("Per tipo di notizia", [
        B.col("type", "Tipo"), B.col("n", "Raffiche di notizie", "int"),
        B.col("social", "Messaggi prima", "pct", digits=0, help="raffiche di notizie con una raffica di messaggi partita nelle 24 ore precedenti"),
        B.col("moved", "A orari spostati", "pct", digits=0, help="media delle sedici copie in cui l'inizio delle notizie è spostato da una a otto settimane"),
        B.col("max", "Copia più alta", "pct", digits=0, hide_mobile=True),
        B.col("news", "Notizie prima", "pct", digits=0, hide_mobile=True),
        B.col("moved_news", "A orari spostati", "pct", digits=0, hide_mobile=True),
        B.col("lead", "Anticipo mediano (ore)", "int"), B.col("test", "Prova"), B.col("hours", "Correzione (ore)", "num", digits=1),
    ], rows, sortable=False,
        note=f"Regola principale, raffiche fuori calendario, {period(s)}. La prova è superata quando la quota «messaggi prima» sta sopra "
             f"tutte le sedici copie a orari spostati; servono almeno {mr} raffiche. Un tipo ottiene una correzione solo se la supera "
             f"sull'intero periodo e in ciascuna delle due metà.")


def same_table(s: dict) -> dict | None:
    w = s["words"]
    rows = []
    for name, label in ((MAIN, "Ora dichiarata (regola principale)"), (READ, "Ora di lettura di GDELT"),
                        ("tutte le testate tenute, anche quelle lette solo a tratti", "Ora dichiarata, tutte le testate")):
        v = words_variant(s, name)
        if not v:
            continue
        for t in ("tutte",) + smwa2.TYPES:
            x = v["off"][t]
            so = x["social"]
            if so["judged"] < (1 if t == "tutte" else SAME_MIN):
                continue
            rows.append({"series": label, "type": type_label(t), "judged": so["judged"], "same": p100(so["share"]), "moved": p100(so["moved_share"]),
                         "episodes": x["n"], "first": p100(x["first_and_same"]), "first_moved": p100(x["moved_first_and_same"]),
                         "first_max": p100(x["moved_max_first_and_same"]), "lead": so.get("lead_median_same"), "test": passes_word(x)})
    if not rows:
        return None
    return B.table("Parlano della stessa cosa?", [
        B.col("series", "Serie"), B.col("type", "Tipo"),
        B.col("judged", "Coppie giudicate", "int", help="raffiche di notizie precedute da una raffica di messaggi di cui si conoscono le parole"),
        B.col("same", "Stessa cosa", "pct", digits=0), B.col("moved", "A orari spostati", "pct", digits=0),
        B.col("episodes", "Raffiche di notizie", "int", hide_mobile=True),
        B.col("first", "Precedute da messaggi sulla stessa cosa", "pct", digits=1),
        B.col("first_moved", "A orari spostati", "pct", digits=1), B.col("first_max", "Copia più alta", "pct", digits=1, hide_mobile=True),
        B.col("lead", "Anticipo mediano (ore)", "int"), B.col("test", "Prova", hide_mobile=True),
    ], rows, sortable=False,
        note=f"Parole dei titoli delle prime {w['hours']} ore della raffica di notizie contro le parole dei messaggi delle prime {w['hours']} ore "
             f"della raffica di messaggi; ogni parola pesa quanto è rara tra le raffiche della stessa attività. Una coppia «parla della stessa "
             f"cosa» quando si somiglia più {il_pct(w['quantile'], prep='di')} dei confronti tra gli stessi titoli e le raffiche di messaggi "
             f"della stessa attività lontane più di {w['other_days']} giorni: per costruzione lo fa {il_pct(1 - w['quantile'])} delle coppie "
             f"senza legame. Sono mostrati i tipi con almeno {SAME_MIN} coppie giudicate. Le parole sono note per {fmt_num(w['messages_with_words'])} "
             f"{i_num(w['messages'], 'di')} messaggi delle raffiche ({il_pct(w['messages_with_words'] / w['messages'])}): la raccolta le riporta "
             f"solo per una parte dei messaggi.")


def sensitivity_table(s: dict) -> dict:
    rows = []
    for v in s["variants"]:
        x = v["off"]["tutte"]
        signs = []
        for t in smwa2.TYPES:
            y = v["off"][t]
            if y["judged"]:
                signs.append(f"{smwa2.TYPE_LABEL[t].lower()} {'sì' if y['passes'] else 'no'}")
        rows.append({"name": v["name"][0].upper() + v["name"][1:], "n": x["n"], "social": p100(x["share"]["social"]), "moved": p100(x["moved"]["social"]),
                     "max": p100(x["moved_max_social"]), "lead": x["lead_median"], "test": passes_word(x), "types": ", ".join(signs) or "nessun tipo con abbastanza raffiche"})
    return B.table("Cambiando le scelte", [
        B.col("name", "Variante"), B.col("n", "Raffiche di notizie", "int"), B.col("social", "Messaggi prima", "pct", digits=0),
        B.col("moved", "A orari spostati", "pct", digits=0), B.col("max", "Copia più alta", "pct", digits=0, hide_mobile=True),
        B.col("lead", "Anticipo mediano (ore)", "int"), B.col("test", "Prova"), B.col("types", "Per tipo", hide_mobile=True),
    ], rows, sortable=False, note="Ogni riga cambia una sola scelta della regola principale. Tutte le righe erano scritte prima di calcolare la prima.")


def rule_blocks(s: dict, topics_table: dict | None = None) -> list[dict]:
    m, d, src = s["main"], s["design"], s["sources"]
    off = m["off"]["tutte"]
    wm = words_variant(s, MAIN)
    wr = words_variant(s, READ)
    out: list[dict] = [B.kpis([
        B.kpi("Raffiche di notizie", fmt_num(m["all"]["tutte"]["n"]), f"regola principale, {period(s)}"),
        B.kpi("Messaggi prima", pct(off["share"]["social"]), f"{pct(off['moved']['social'])} a orari spostati"),
        B.kpi("Anticipo mediano", f"{fmt_num(off['lead_median'])} ore" if off["lead_median"] is not None else "n.d.", "quando i messaggi arrivano prima"),
        B.kpi("Stessa cosa", pct(wm["off"]["tutte"]["social"]["share"]) if wm else "n.d.",
              f"delle coppie con i messaggi prima; {pct(wm['off']['tutte']['social']['moved_share'])} a orari spostati" if wm else None),
        B.kpi("Correzione della freschezza", "applicata" if any_correction(s) else "nessuna", f"regola misurata {until(s['period'][1])}",
              "good" if any_correction(s) else "muted"),
    ]), B.notice(outcome(s), "info")]

    out.append(B.text("Che cosa si misura", [
        f"Per ogni attività che la UGT riconosce nei titoli si contano, ora per ora, i titoli della stampa finanziaria letti da GDELT e i messaggi di "
        f"StockTwits che la nominano ({fmt_num(src['messages'])} messaggi e {fmt_num(src['titles_kept'])} titoli {between(s)}). Una raffica è un'ora "
        f"con almeno {fmt_num(d['floor'])} titoli (o messaggi) e almeno {fmt_num(d['ratio'])} volte il livello solito di quell'ora della settimana, misurato "
        f"sulle {d['base_weeks']} settimane precedenti; ore di raffica a non più di {d['merge_gap']} ore l'una dall'altra sono una raffica sola.",
        f"Per ogni raffica di notizie si cerca la raffica di messaggi più vicina sulla stessa attività entro {d['window']} ore, prima o dopo. Il termine "
        f"di paragone sono le stesse notizie con l'inizio spostato da una a otto settimane, avanti e indietro ({d['shifts']} copie): dicono quanto "
        f"spesso una raffica di messaggi cade lì vicino senza alcun legame.",
        f"L'ora di un titolo è quella dichiarata dalla pagina, quando GDELT la riporta e l'orologio della testata supera un controllo "
        f"({fmt_num(src['outlets_clock'])} testate su {fmt_num(src['outlets_kept'])}); la riga «ora di lettura di GDELT» ripete il conto con l'ora in cui "
        f"GDELT ha letto il titolo, che è in ritardo per costruzione. Le serie usano solo le testate lette in ogni mese a livello stabile "
        f"({len(src['panel']['a'])} per l'ora dichiarata, {len(src['panel']['b'])} per l'ora di lettura): una testata che entra a metà periodo "
        f"sembrerebbe una raffica.",
    ]))
    out.append(type_table(s))

    h = m["histogram"]
    out.append(B.series("Distanza tra la raffica di notizie e quella di messaggi", [fmt_num(x) for x in h["lead"]], [
        {"name": "osservate", "values": h["observed"]},
        {"name": "a orari spostati (media)", "values": [round(x, 2) for x in h["moved"]], "tone": "muted"}],
        note="Ore di anticipo dei messaggi sull'inizio delle notizie: a destra dello zero i messaggi arrivano prima, a sinistra dopo. "
             "Numero di raffiche di notizie per ogni distanza.", digits=1))
    p = m["profile"]["tutte"]
    if p.get("observed"):
        out.append(B.series("Messaggi attorno all'inizio delle notizie, senza soglie", [fmt_num(x) for x in p["hour"]], [
            {"name": "osservati", "values": [round(x, 3) for x in p["observed"]]},
            {"name": "a orari spostati", "values": [round(x, 3) for x in p["moved"]], "tone": "muted"}],
            note=f"Messaggi di ogni ora, da 24 ore prima a 24 dopo l'inizio di una raffica di notizie, divisi per il livello solito di quell'ora; "
                 f"mediana su {fmt_num(p['n'])} raffiche. Uno vuol dire «come al solito».", digits=2))

    if off["lead_median"] is not None:
        within = variant(s, "finestra di 12 ore")
        lines = [
            f"Con la regola principale le raffiche di notizie sono {fmt_num(m['all']['tutte']['n'])} in tutto il periodo, {fmt_num(off['n'])} fuori calendario. "
            f"{il_pct(off['share']['social'], prep='in').capitalize()} dei casi una raffica di messaggi era partita nelle {d['window']} ore prima, "
            f"{il_pct(off['moved']['social'], prep='contro')} a orari spostati (la copia più alta arriva {il_pct(off['moved_max_social'], prep='a')}); "
            f"l'anticipo mediano è di {fmt_num(off['lead_median'])} ore (metà dei casi tra {fmt_num(off['lead_q1'])} e {fmt_num(off['lead_q3'])}).",
        ]
        if within:
            x = within["off"]["tutte"]
            line = (f"Restringendo la ricerca a 12 ore i messaggi arrivano prima {il_pct(x['share']['social'], prep='in')} dei casi, "
                    f"{il_pct(x['moved']['social'], prep='contro')} a orari spostati: {'la prova è superata' if x['passes'] else 'la prova non è superata'}.")
            if off["passes"] and not x["passes"]:
                line += (" L'eccesso sta quindi nelle distanze lunghe. È quanto ci si aspetta da testate di commento, che scrivono il giorno dopo "
                         "di ciò che è successo la sera prima: tali sono in gran parte quelle con un'ora dichiarata affidabile.")
            lines.append(line)
        out.append(B.text("Lettura", lines))

    st = same_table(s)
    if st:
        out.append(st)
        lines = []
        if wm:
            a = wm["off"]["tutte"]
            lines.append(
                f"Con l'ora dichiarata, delle {fmt_num(a['social']['judged'])} coppie giudicate in cui i messaggi arrivano prima, {fmt_num(a['social']['same'])} "
                f"parlano della stessa cosa ({il_pct(a['social']['share'])}, {il_pct(a['social']['moved_share'], prep='contro')} a orari spostati). Sono "
                f"{il_pct(a['first_and_same'], 1)} delle raffiche di notizie, {il_pct(a['moved_first_and_same'], 1, prep='contro')} a orari spostati.")
        if wr:
            b = wr["off"]
            eq, ma, co = b.get("azioni"), b.get("macro"), b.get("materie prime")
            line = (f"Con l'ora di lettura, che dà molte più raffiche ({fmt_num(b['tutte']['n'])}), la quota è {il_pct(b['tutte']['social']['share'])} "
                    f"{il_pct(b['tutte']['social']['moved_share'], prep='contro')}.")
            if eq and ma and co and min(eq["social"]["judged"], ma["social"]["judged"], co["social"]["judged"]) >= SAME_MIN and eq["first_and_same"]:
                line += (f" La differenza è tra i tipi: per le azioni una raffica di notizie su {fmt_num(1 / eq['first_and_same'], 0)} era preceduta da "
                         f"messaggi sulla stessa cosa ({il_pct(eq['first_and_same'], 1)} {il_pct(eq['moved_first_and_same'], 1, prep='contro')}); per macro e "
                         f"materie prime {il_pct(ma['first_and_same'], 1)} e {il_pct(co['first_and_same'], 1)}.")
            lead = b["tutte"]["social"].get("lead_median_same")
            if lead is not None:
                line += (f" In quelle coppie l'anticipo mediano sull'ora di lettura è di {fmt_num(lead)} ore, e GDELT legge un articolo in mediana "
                         f"due o tre ore dopo l'uscita: sull'ora vera resta poco.")
            lines.append(line)
        if lines:
            out.append(B.text(None, lines))

    out.append(sensitivity_table(s))

    on = m["on"]["tutte"]
    cal = [f"Una raffica di notizie è «sul calendario» quando almeno metà dei suoi titoli nomina un fatto con data nota (risultati trimestrali, "
           f"riunione di una banca centrale, dato macro): i messaggi che la precedono aspettano la notizia, non la anticipano, e la regola usa le altre. "
           f"Con la regola principale sono sul calendario {fmt_num(on['n'])} raffiche su {fmt_num(m['all']['tutte']['n'])}."]
    known = [x for x in (topics_table or {}).get("topics", []) if x["on_calendar"]]
    if known:
        x = max(known, key=lambda x: (x["on_calendar"], x["episodes"]))
        cal.append(f"Con l'ora di lettura, il tema con più raffiche sul calendario è «{topic_label(x, 3)}»: {fmt_num(x['on_calendar'])} su "
                   f"{fmt_num(x['episodes'])} (scheda Temi).")
    out.append(B.text("Notizie attese", cal))

    pa, pb = set(src["panel"]["a"]), set(src["panel"]["b"])
    rows = [{"outlet": o["outlet"], "class": "finanza" if o["class"] == "finance" else "cripto", "titles": o["titles"], "own": o["own"],
             "clock": "sì" if o["clock"] else "no", "a": "sì" if o["outlet"] in pa else "no", "b": "sì" if o["outlet"] in pb else "no"}
            for o in src["outlets"]]
    out.append(B.table("Le testate", [
        B.col("outlet", "Testata", "mono"), B.col("class", "Classe", hide_mobile=True), B.col("titles", "Titoli", "int"),
        B.col("own", "Con ora dichiarata", "int", hide_mobile=True), B.col("clock", "Orologio affidabile", hide_mobile=True),
        B.col("a", "Nella serie con ora dichiarata"), B.col("b", "Nella serie con ora di lettura")], rows, sort="titles", page=15, search=True,
        note=f"Le {len(rows)} testate tenute con più titoli, su {fmt_num(src['outlets_kept'])}. GDELT non legge le stesse testate per tutto il periodo: "
             f"entrano nelle serie solo quelle con almeno {src['panel']['min']} titoli in ogni mese e nessun mese oltre {fmt_num(src['panel']['band'])} volte "
             f"il mese mediano o sotto un terzo; le altre restano nelle righe «tutte le testate» della tabella delle varianti."))
    mo = src["months"]
    keys = sorted(mo["panel_b"])
    out.append(B.series("Titoli al mese delle testate usate", keys, [
        {"name": "ora di lettura", "values": [mo["panel_b"].get(k) for k in keys]},
        {"name": "ora dichiarata", "values": [mo["panel_a"].get(k) for k in keys], "tone": "muted"}],
        note="Una serie stabile mese per mese è la condizione perché una raffica sia un fatto e non una testata che entra o esce.", digits=0))

    out.append(B.text("Limiti", [
        "L'ora di un titolo non è mai precedente alla prima pubblicazione, in nessuna delle due definizioni: ogni anticipo misurato è un massimo.",
        f"La serie con l'ora dichiarata è sottile ({fmt_num(src['panel']['titles_a'])} titoli di {len(src['panel']['a'])} testate, per lo più di commento) e "
        f"due testate ne fanno la maggior parte; quella con l'ora di lettura è più larga ma in ritardo per costruzione.",
        "GDELT legge solo in piccola parte la stampa cripto e non legge Financial Times, Wall Street Journal, CoinDesk e The Block: ai feed della UGT "
        "la regola arriva per analogia.",
        "Una raffica di messaggi può essere la reazione a un prezzo e non la conoscenza della notizia: per la freschezza di una notizia le due cose "
        "coincidono, per tutto il resto no.",
        f"Lo studio arriva {until(s['period'][1])}, ultimo mese intero della raccolta di StockTwits: la regola descrive quel periodo.",
        SOURCES,
    ]))
    return out


# ------------------------------------------------------------------------------------------
# tab Temi
# ------------------------------------------------------------------------------------------
def topic_label(t: dict, n: int = 4) -> str:
    return ", ".join(w for w, _ in t["words"][:n])


def topic_test(t: dict) -> str:
    return "troppo pochi" if not t["judged"] else ("sì" if t["passes"] else "no")


def topics_blocks(t: dict, s: dict | None) -> list[dict]:
    rows = []
    for x in t["topics"]:
        kinds = [k for k, n in sorted(x["types"].items(), key=lambda kv: -kv[1]) if n]
        rows.append({
            "topic": topic_label(x, 6), "titles": x["titles"], "episodes": x["episodes"], "kind": smwa2.TYPE_LABEL.get(kinds[0], kinds[0]) if kinds else None,
            "social": p100(x["social"]), "moved": p100(x["moved"]), "max": p100(x["moved_max"]), "lead": x["lead_median"], "test": topic_test(x),
            "_detail": [{"label": "Parole del tema", "text": ", ".join(w for w, _ in x["words"])},
                        {"label": "Raffiche per tipo", "text": ", ".join(f"{smwa2.TYPE_LABEL[k].lower()} {fmt_num(n)}" for k, n in x["types"].items() if n) or "nessuna"},
                        {"label": "Sul calendario", "text": f"{fmt_num(x['on_calendar'])} raffiche su {fmt_num(x['episodes'])}"}],
        })
        if x["judged"] and x["passes"]:
            rows[-1]["_tone"] = "good"
    judged = [x for x in t["topics"] if x["judged"]]
    passing = sorted((x for x in judged if x["passes"]), key=lambda x: -(x["social"] - x["moved"]))
    bw = t.get("by_words") or {}
    c = t["config"]
    out: list[dict] = [B.kpis([
        B.kpi("Temi", fmt_num(len(t["topics"])), f"da {fmt_num(t['titles'])} titoli di {fmt_num(t['episodes'])} raffiche di notizie"),
        B.kpi("Titoli fuori da ogni tema", pct(t["titles_outside"] / t["titles"]) if t["titles"] else "n.d.", f"{fmt_num(t['titles_outside'])} titoli"),
        B.kpi("Temi giudicabili", fmt_num(len(judged)), f"con almeno {s['design']['min_row'] if s else 30} raffiche fuori calendario"),
        B.kpi("Messaggi prima più del caso", fmt_num(len(passing)), "temi che superano la prova", "good" if passing else "muted"),
    ])]
    out.append(B.text("Come sono fatti", [
        f"I temi sono costruiti con BERTopic sui titoli delle prime due ore di ogni raffica di notizie della serie con l'ora di lettura di GDELT "
        f"({month(t['period'][0])} – {month(t['period'][1])}): la serie con l'ora dichiarata ha troppo poche raffiche per formare dei temi. Dai titoli sono "
        f"tolti i nomi delle attività (un tema è che cosa succede, non a chi) e le parole che una testata mette in almeno un quinto dei suoi titoli.",
        f"Dove gira questo calcolo non si può scaricare un modello linguistico: i titoli sono rappresentati con TF-IDF ridotto a {c['svd']} dimensioni, "
        f"una configurazione prevista dalla libreria; riduzione (UMAP), raggruppamento (HDBSCAN, tema più piccolo di {c['min_cluster_size']} titoli) e "
        f"parole dei temi (c-TF-IDF) sono quelli della libreria. Una raffica prende il tema della maggior parte dei suoi titoli, se almeno metà ne ha uno.",
        "Ogni tema è giudicato come un tipo di notizia: quota di raffiche precedute da messaggi contro le sedici copie a orari spostati, sulle "
        "raffiche fuori calendario. L'ora di lettura è in ritardo per costruzione: conta la distanza dalle copie spostate e tra i temi, non le ore.",
    ]))
    out.append(B.table("I temi delle raffiche di notizie", [
        B.col("topic", "Tema (parole più pesanti)"), B.col("titles", "Titoli", "int", hide_mobile=True), B.col("episodes", "Raffiche", "int"),
        B.col("kind", "Tipo prevalente", hide_mobile=True), B.col("social", "Messaggi prima", "pct", digits=0),
        B.col("moved", "A orari spostati", "pct", digits=0), B.col("max", "Copia più alta", "pct", digits=0, hide_mobile=True),
        B.col("lead", "Anticipo mediano (ore)", "int", hide_mobile=True), B.col("test", "Prova")], rows, sort="episodes", page=20, search=True,
        note="Aprendo una riga si leggono tutte le parole del tema. Le parole sono quelle dei titoli, in inglese."))
    if judged:
        copies = int(((s or {}).get("design") or {}).get("shifts") or 16)
        lines = [f"Su {fmt_num(len(judged))} temi giudicabili, {fmt_num(len(passing))} superano la prova. Un tema senza alcun anticipo la supera "
                 f"una volta su {copies + 1} (il valore osservato è il più alto tra {copies + 1}): su {fmt_num(len(judged))} temi se ne attendono per "
                 f"caso {fmt_num(len(judged) / (copies + 1), 1)}."]
        if passing:
            lines[0] += (" Quelli con la distanza maggiore dalle copie spostate: "
                         + "; ".join(f"«{topic_label(x, 3)}» ({il_pct(x['social'])} {il_pct(x['moved'], prep='contro')})" for x in passing[:6]) + ".")
        lines.append("Un tema che supera la prova non dice da solo se i messaggi aspettavano una notizia annunciata (risultati, riunioni) o la "
                     "precedevano: nel dettaglio di ogni riga si legge quante delle sue raffiche nominano un fatto con data nota.")
        out.append(B.text("Lettura", lines))
    if bw:
        out.append(B.text("Il tema di una notizia di oggi", [
            f"Il passo notturno non ha la libreria: assegna a un titolo il tema con le parole più vicine (le {fmt_num(max(len(x.get('vector') or x['words']) for x in t['topics']))} parole più pesanti di ogni tema, "
            f"almeno due nel titolo, e un distacco netto dal secondo tema più vicino: un titolo a metà tra due temi resta senza). Sui titoli dello "
            f"studio ritrova il tema dato dalla libreria {il_pct(bw['same_topic'] / bw['titles_with_topic'], prep='in')} dei casi, ne dà un altro "
            f"{il_pct(bw['other_topic'] / bw['titles_with_topic'], prep='in')} e nessuno {il_pct(bw['no_topic'] / bw['titles_with_topic'], prep='in')}; "
            f"ai titoli che la libreria lascia fuori da ogni tema ne assegna uno {il_pct(bw['outside_given_a_topic'] / bw['titles_outside'], prep='in')} "
            f"dei casi. Nella scheda Oggi il tema è «il più vicino», non una certezza.",
        ]))
    return out


# ------------------------------------------------------------------------------------------
# tab Oggi
# ------------------------------------------------------------------------------------------
def base_rates(s: dict) -> dict[str, dict]:
    """For each type: how often a burst of news was preceded by messages on the same thing (series with
    the time of reading, the only one with enough bursts for every type), and by any burst of messages
    (main rule)."""
    wr = words_variant(s, READ)
    out = {}
    for t in smwa2.TYPES:
        x = (wr or {}).get("off", {}).get(t) or {}
        m = s["main"]["off"][t]
        out[t] = {"same": x.get("first_and_same"), "same_moved": x.get("moved_first_and_same"), "same_passes": bool(x.get("passes")),
                  "same_n": x.get("n") or 0, "any": m["share"]["social"] if m["judged"] else None,
                  "any_moved": m["moved"]["social"] if m["judged"] else None, "hours": correction(s, t)}
    return out


def freshness(age_hours: float) -> float:
    return max(0.0, 1.0 - age_hours / FRESH_HOURS)


def today_blocks(s: dict, t: dict | None, items: list[dict], total: int, hours: int) -> list[dict]:
    """items: news of the last `hours` with an asset of the study, each {when, title, url, source, assets,
    type, topic (row of the table of the topics or None), age}; total: all the news of the window."""
    rates = base_rates(s)
    corrected = any_correction(s)
    with_topic = sum(1 for x in items if x["topic"])
    out: list[dict] = [B.kpis([
        B.kpi(f"Notizie delle ultime {hours} ore", fmt_num(total), f"{fmt_num(len(items))} con un'attività dello studio"),
        B.kpi("Con un tema", fmt_num(with_topic), "tema più vicino tra quelli dello studio" if t else "tabella dei temi non disponibile"),
        B.kpi("Correzione della freschezza", "applicata" if corrected else "nessuna", "per i tipi che superano la prova" if corrected else "nessun tipo supera la prova",
              "good" if corrected else "muted"),
        B.kpi("Regola misurata su", period(s), "ultimo mese intero della raccolta di StockTwits", "warn"),
    ]), B.notice(outcome(s) + " Le colonne «già discussa» riportano quanto spesso, nello storico, una raffica di notizie dello stesso tipo o dello "
                              "stesso tema era preceduta da messaggi: descrivono il tipo di notizia, non la singola notizia di oggi.", "info")]

    rows = []
    for t_ in smwa2.TYPES:
        r = rates[t_]
        rows.append({"type": smwa2.TYPE_LABEL[t_], "today": sum(1 for x in items if x["type"] == t_), "same": p100(r["same"]), "same_moved": p100(r["same_moved"]),
                     "any": p100(r["any"]), "any_moved": p100(r["any_moved"]), "hours": r["hours"]})
    out.append(B.table("Per tipo di notizia", [
        B.col("type", "Tipo"), B.col("today", "Notizie", "int"),
        B.col("same", "Già discussa: stessa cosa", "pct", digits=1,
              help="raffiche di notizie precedute, entro 24 ore, da una raffica di messaggi che parla della stessa cosa (serie con l'ora di lettura)"),
        B.col("same_moved", "Per caso", "pct", digits=1), B.col("any", "Messaggi prima, qualunque argomento", "pct", digits=0, hide_mobile=True,
                                                               help="regola principale; vuoto quando le raffiche sono meno di quelle richieste"),
        B.col("any_moved", "Per caso", "pct", digits=0, hide_mobile=True), B.col("hours", "Correzione (ore)", "num", digits=1)], rows, sortable=False,
        note="Quote dello storico. Valgono per le raffiche di notizie (almeno cinque titoli in un'ora sulla stessa attività), non per ogni singolo articolo."))

    if not items:
        out.append(B.notice(f"Nelle ultime {hours} ore la UGT non ha raccolto notizie su un'attività dello studio.", "info"))
        return out
    news_rows = []
    for x in items:
        r = rates[x["type"]]
        tp = x["topic"]
        detail = [{"label": "Tipo", "text": f"{smwa2.TYPE_LABEL[x['type']]}: nello storico {il_pct(r['same'], 1)} delle raffiche di notizie era preceduto "
                                            f"da messaggi sulla stessa cosa ({il_pct(r['same_moved'], 1)} per caso)"}]
        if tp:
            detail.append({"label": "Tema più vicino", "text": f"«{topic_label(tp, 6)}»: " + (
                f"messaggi prima {il_pct(tp['social'], prep='in')} delle raffiche, {il_pct(tp['moved'], prep='contro')} a orari spostati "
                f"({'supera la prova' if tp['passes'] else 'non supera la prova'}; {fmt_num(tp['off_calendar'])} raffiche)" if tp["judged"]
                else f"{fmt_num(tp['off_calendar'])} raffiche fuori calendario, troppo poche per un giudizio")})
        row = {"when": x["when"], "title": {"href": x["url"], "label": x["title"]} if str(x.get("url") or "").startswith("https://") else None,
               "plain": None if str(x.get("url") or "").startswith("https://") else x["title"],
               "source": news.label(x["source"]), "assets": x["assets"], "type": smwa2.TYPE_LABEL[x["type"]], "same": p100(r["same"]),
               "topic": topic_label(tp, 3) if tp else None,
               "topic_social": p100(tp["social"]) if tp and tp["judged"] else None,
               "age": round(x["age"], 1), "fresh": round(100 * freshness(x["age"]), 0), "_detail": detail}
        if corrected:
            row["fixed"] = round(100 * freshness(x["age"] + r["hours"]), 0)
        if tp and tp["judged"] and tp["passes"]:
            row["_tone"] = "warn"
        news_rows.append(row)
    has_plain = any(r["plain"] for r in news_rows)
    cols = [B.col("when", "Raccolta", "when"), B.col("title", "Notizia", "link")]
    if has_plain:
        cols.append(B.col("plain", "Notizia senza indirizzo"))
    else:
        for r in news_rows:
            del r["plain"]
    cols += [B.col("source", "Fonte", hide_mobile=True), B.col("assets", "Attività", "chips"), B.col("type", "Tipo", hide_mobile=True),
             B.col("same", "Già discussa (tipo)", "pct", digits=1, help="quota storica del tipo: raffiche precedute da messaggi sulla stessa cosa"),
             B.col("topic", "Tema più vicino", hide_mobile=True),
             B.col("topic_social", "Messaggi prima (tema)", "pct", digits=0, help="quota storica del tema; vuoto quando il tema ha troppo poche raffiche"),
             B.col("age", "Età (ore)", "num", digits=1), B.col("fresh", "Freschezza", "pct", digits=0, hide_mobile=True,
                                                              help=f"come la calcola la UGT: scende a zero in {FRESH_HOURS} ore")]
    if corrected:
        cols.append(B.col("fixed", "Freschezza corretta", "pct", digits=0))
    out.append(B.table("Le notizie", cols, news_rows, sort="when", page=25, search=True,
                       note="In evidenza le notizie il cui tema, nello storico, è preceduto dai messaggi più del caso. Aprendo una riga si legge il motivo."))
    return out


def missing_blocks() -> list[dict]:
    return [B.notice("Lo studio dello storico non è nel pacchetto del servizio (results/smwa2/study.json): senza, la scheda non ha una regola da mostrare.", "error")]

