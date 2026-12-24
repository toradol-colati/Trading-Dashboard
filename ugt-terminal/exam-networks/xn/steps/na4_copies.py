"""NA 4, daily: copies inside the news archive of UGT and what they do to the News page.

Three questions, all answered on the articles UGT has collected:
    1. which articles carry the same text (same headline, same opening, or almost the same
       headline), within one source or across sources;
    2. when several sources cover the same story (the clusters of the News page), which source
       comes first;
    3. how the ranking of the News page would change if a story counted the independent voices
       (sources with a text of their own) instead of the articles.
The News page itself is not touched: the tab shows the difference.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import timedelta

from .. import blocks as B
from .. import news, shared
from ..copies import NEAR, UnionFind, group, wire_of
from ..util import finish, iso, fmt_num, fmt_pct, now, run_step, times, cap

STEP = "na4_copies"
WINDOW_DAYS = 14                 # groups listed in the tab
COPY_WINDOW_HOURS = 48           # two articles farther apart are not the same release
LEAD_MINUTES = 10                # below this gap the order of two sources is not decided
# weights of the News page (api/src/services/news-intelligence.ts): each article of a story after
# the first adds this much to the score of the card
W_CLUSTER = 0.75
W_CLUSTER_EXTREME = 1.3
EXTREME_MIN_SENTIMENT = 0.28
SECTION_MIN = 2.05
SECTION_TOP = 12
SECTION_LABEL = {"impact_tickers": "Impatto sui titoli seguiti", "macro_relevant": "Macro", "crypto_stablecoin": "Crypto e stablecoin",
                 "commodities": "Materie prime", "equities": "Azioni", "extreme_sentiment": "Sentiment estremo", "urgency": "Urgenza",
                 "keyword_specific": "Parole chiave"}


def as_articles(rows: list[dict]) -> list[dict]:
    return [{"site": r["source"], "title": r["title"], "text": (r.get("body") or "")[:600], "time": r["first_seen"]} for r in rows]


def copy_groups(rows: list[dict], near: float | None = NEAR, window: float = COPY_WINDOW_HOURS) -> list[dict]:
    """Groups of articles with the same text, oldest article first."""
    out = []
    for idx in group(as_articles(rows), near=near, window_hours=window):
        members = sorted((rows[i] for i in idx), key=lambda r: (r["first_seen"], r["id"]))
        sources = sorted({m["source"] for m in members})
        wire = next((w for w in (wire_of(m.get("body"), None) for m in members) if w), None)
        first, second = members[0], members[1]
        gap = (second["first_seen"] - first["first_seen"]).total_seconds() / 60
        if len(sources) == 1:
            origin = None
        elif wire:
            origin = wire
        elif gap >= LEAD_MINUTES and first["source"] != second["source"]:
            origin = news.label(first["source"])
        else:
            origin = "incerta"
        out.append({"members": members, "sources": sources, "wire": wire, "origin": origin, "gap_min": gap,
                    "first_seen": first["first_seen"]})
    out.sort(key=lambda g: g["first_seen"], reverse=True)
    return out


def stories(snapshot: dict) -> list[dict]:
    """Stories as the News page built them: one card = one story with its related articles."""
    out = []
    for c in snapshot.get("all_selected") or []:
        if not c.get("id"):
            continue
        arts = [{"id": c["id"], "source": str(c.get("source") or "").upper(), "title": c.get("title") or ""}]
        for rel in c.get("related_sources") or []:
            if rel.get("id"):
                arts.append({"id": rel["id"], "source": str(rel.get("source") or "").upper(), "title": rel.get("title") or ""})
        out.append({"card": c, "articles": arts})
    return out


def voices(articles: list[dict], group_of: dict[str, int]) -> int:
    """Independent voices of a story: sources with a text of their own. Articles of one source
    are one voice; articles that carry the same text are one voice whatever the source."""
    uf = UnionFind(len(articles))
    seen: dict[tuple[str, object], int] = {}
    for i, a in enumerate(articles):
        for key in (("s", a["source"]), ("g", group_of.get(a["id"]))):
            if key[1] is None:
                continue
            j = seen.setdefault(key, i)
            uf.union(i, j)
    return len({uf.find(i) for i in range(len(articles))})


def corrected(card: dict, n_voices: int) -> dict[str, float]:
    """Section scores of a card when the story counts its voices instead of its articles."""
    size = int(card.get("cluster_size") or 1)
    extra = max(size - 1, 0) - max(n_voices - 1, 0)
    scores = {k: float(v) for k, v in (card.get("section_scores") or {}).items() if isinstance(v, (int, float)) and math.isfinite(v)}
    if extra <= 0:
        return scores
    out = {}
    for code, s in scores.items():
        if code == "extreme_sentiment":
            if abs(float(card.get("sentiment_compound") or 0)) < EXTREME_MIN_SENTIMENT and n_voices <= 1:
                continue                                    # the card entered this section only because of its copies
            s -= W_CLUSTER_EXTREME * extra
        out[code] = s - W_CLUSTER * extra
    return out


def top(cards: list[tuple[str, float]]) -> list[str]:
    ranked = sorted((c for c in cards if c[1] >= SECTION_MIN), key=lambda c: -c[1])
    return [c[0] for c in ranked[:SECTION_TOP]]


def simulate(day: str, snapshot: dict, group_of: dict[str, int]) -> tuple[list[dict], dict]:
    """Ranking of each section as shown and as it would be. Returns the rows of the cards whose
    place changes and the counts of the day."""
    st = stories(snapshot)
    info = {}
    for s in st:
        c = s["card"]
        v = voices(s["articles"], group_of)
        info[c["id"]] = {"card": c, "voices": v, "size": int(c.get("cluster_size") or 1), "new": corrected(c, v),
                         "old": {k: float(x) for k, x in (c.get("section_scores") or {}).items() if isinstance(x, (int, float))}}
    rows = []
    sections = sorted({k for i in info.values() for k in i["old"]})
    changed_cards: set[str] = set()
    for code in sections:
        old = top([(cid, i["old"][code]) for cid, i in info.items() if code in i["old"]])
        new = top([(cid, i["new"][code]) for cid, i in info.items() if code in i["new"]])
        for cid in dict.fromkeys(old + new):
            ro = old.index(cid) + 1 if cid in old else None
            rn = new.index(cid) + 1 if cid in new else None
            if ro == rn:
                continue
            i = info[cid]
            changed_cards.add(cid)
            if ro is None:
                move = {"label": "entra", "tone": "good"}
            elif rn is None:
                move = {"label": "esce", "tone": "bad"}
            elif rn > ro:
                move = {"label": f"scende di {rn - ro}", "tone": "warn"}
            else:
                move = {"label": f"sale di {ro - rn}", "tone": "info"}
            rows.append({"day": day, "section": SECTION_LABEL.get(code, code), "title": i["card"].get("title") or "",
                         "source": news.label(str(i["card"].get("source") or "")), "old": ro, "new": rn, "move": move,
                         "size": i["size"], "voices": i["voices"],
                         "score_old": i["old"].get(code), "score_new": i["new"].get(code),
                         "_sort": (ro if ro is not None else 99)})
    multi = [i for i in info.values() if i["size"] >= 2]
    counts = {"day": day, "cards": len(info), "stories_multi": len(multi), "inflated": sum(1 for i in multi if i["voices"] < i["size"]),
              "one_voice": sum(1 for i in multi if i["voices"] == 1), "changed": len(changed_cards),
              "articles_extra": sum(i["size"] - i["voices"] for i in multi)}
    return rows, counts


def leads(snapshots: dict[str, dict], by_id: dict[str, dict]) -> tuple[list[dict], dict[tuple[str, str], int], int]:
    """Among the stories covered by at least two sources: who publishes first, and how often each source would
    be first if the order were random (once in m in a story of m sources)."""
    first_count: Counter = Counter()
    shared: Counter = Counter()
    by_chance: dict[str, float] = defaultdict(float)
    before: dict[tuple[str, str], int] = defaultdict(int)
    seen_stories: set[frozenset] = set()
    n = 0
    for snap in snapshots.values():
        for s in stories(snap):
            ids = frozenset(a["id"] for a in s["articles"])
            if ids in seen_stories:
                continue                                    # the same story appears in the snapshots of two days
            seen_stories.add(ids)
            t_first: dict[str, object] = {}
            for a in s["articles"]:
                r = by_id.get(a["id"])
                if not r:
                    continue
                if a["source"] not in t_first or r["first_seen"] < t_first[a["source"]]:
                    t_first[a["source"]] = r["first_seen"]
            if len(t_first) < 2:
                continue
            n += 1
            order = sorted(t_first.items(), key=lambda kv: kv[1])
            for src, _ in order:
                shared[src] += 1
                by_chance[src] += 1 / len(order)
            if (order[1][1] - order[0][1]).total_seconds() / 60 >= LEAD_MINUTES:
                first_count[order[0][0]] += 1
            for i, (a, ta) in enumerate(order):
                for b, tb in order[i + 1:]:
                    if (tb - ta).total_seconds() / 60 >= LEAD_MINUTES:
                        before[(a, b)] += 1
    rows = [{"source": news.label(s), "shared": shared[s], "first": first_count.get(s, 0), "chance": round(by_chance[s], 1),
             "share": 100 * first_count.get(s, 0) / shared[s] if shared[s] else None,
             "ahead": sum(v for (a, _), v in before.items() if a == s), "behind": sum(v for (_, b), v in before.items() if b == s)}
            for s in sorted(shared, key=lambda s: -shared[s])]
    return rows, before, n


def lead_network(before: dict[tuple[str, str], int]) -> dict | None:
    """Sources on a circle; an arrow from the source that publishes first to the one that follows,
    for the net number of stories."""
    srcs = sorted({s for pair in before for s in pair})
    if len(srcs) < 2:
        return None
    net = {}
    for (a, b), v in before.items():
        d = v - before.get((b, a), 0)
        if d > 0:
            net[(a, b)] = d
    if not net:
        return None
    out_w = Counter()
    for (a, _), v in net.items():
        out_w[a] += v
    top_w = max(net.values())
    top_n = max(out_w.values()) if out_w else 1
    nodes = []
    for i, s in enumerate(srcs):
        ang = 2 * math.pi * i / len(srcs) - math.pi / 2
        nodes.append({"id": s, "label": news.label(s), "x": round(0.5 + 0.36 * math.cos(ang), 4), "y": round(0.5 + 0.4 * math.sin(ang), 4),
                      "size": round(0.35 + 0.65 * out_w.get(s, 0) / top_n, 3), "group": i, "show": True,
                      "title": f"{news.label(s)}: prima delle altre in {times(out_w.get(s, 0), 'storia', 'storie')} (al netto)"})
    edges = [{"s": a, "t": b, "w": round(0.3 + 0.7 * v / top_w, 3)} for (a, b), v in net.items()]
    return B.network("Chi arriva prima tra le fonti di UGT", nodes, edges, directed=True, id="na4-lead",
                     note=f"Freccia dalla fonte che pubblica prima a quella che segue, sulla stessa storia; spessore = storie al netto di "
                          f"quelle in cui l'ordine è inverso. Conta solo un distacco di almeno {LEAD_MINUTES} minuti.")


def last_days(n: int) -> str:
    return "nell'ultimo giorno" if n == 1 else f"negli ultimi {n} giorni"


def main() -> None:
    t = now()
    meta = news.meta()
    rows_all = news.load()
    rows = [r for r in rows_all if r["first_seen"] >= t - timedelta(days=WINDOW_DAYS)]
    by_id = {r["id"]: r for r in rows_all}
    blocks: list[dict] = []
    if not rows_all:
        B.write_tab("na4", "copie", [B.notice("L'archivio delle notizie di UGT è vuoto: nessun articolo da confrontare.", "warn")])
        finish(STEP, "archivio delle notizie vuoto")
        return

    groups_all = copy_groups(rows_all)
    group_of = {m["id"]: k for k, g in enumerate(groups_all) for m in g["members"]}
    groups = [g for g in groups_all if g["first_seen"] >= t - timedelta(days=WINDOW_DAYS)]
    cross = [g for g in groups if len(g["sources"]) > 1]
    extra = sum(len(g["members"]) - 1 for g in groups)

    snapshots = {d: s for d in meta.get("ranking_days") or [] if (s := shared.read(f"intelligence-{d}.json"))}
    sim_rows: list[dict] = []
    counts: list[dict] = []
    for d in sorted(snapshots):
        r, c = simulate(d, snapshots[d], group_of)
        sim_rows += r
        counts.append(c)
    multi = sum(c["stories_multi"] for c in counts)
    inflated = sum(c["inflated"] for c in counts)
    changed = sum(c["changed"] for c in counts)

    blocks.append(B.kpis([
        B.kpi("Articoli in archivio", len(rows), f"ultimi {WINDOW_DAYS} giorni, {len({r['source'] for r in rows})} fonti"),
        B.kpi("Articoli che ripetono un testo", extra, f"{fmt_pct(extra / len(rows), 1) if rows else 'n.d.'} dell'archivio, in {times(len(groups), 'gruppo', 'gruppi')}",
              "warn" if extra else "good"),
        B.kpi("Storie contate più del dovuto", inflated,
              f"su {times(multi, 'storia', 'storie')} con più articoli {last_days(len(counts))}" if counts else "classifica della pagina News non disponibile",
              "warn" if inflated else "good"),
        B.kpi("Posti in classifica che cambierebbero", changed, "schede della pagina News che salgono, scendono, entrano o escono",
              "info" if changed else "muted"),
    ]))

    grows = []
    for g in groups:
        m = g["members"]
        kind = {"label": "fonti diverse", "tone": "warn"} if len(g["sources"]) > 1 else {"label": "stessa fonte", "tone": "muted"}
        grows.append({
            "title": m[0]["title"], "when": iso(m[0]["first_seen"]), "n": len(m), "sources": [news.label(s) for s in g["sources"]],
            "kind": kind, "origin": g["origin"] or "",
            "_detail": [{"label": f"{news.label(x['source'])} · {iso(x['first_seen'])[:16].replace('T', ' ')}", "text": x["title"], "href": x.get("url")}
                        for x in m]})
    blocks.append(B.table(
        "Articoli con lo stesso testo",
        [B.col("title", "Primo articolo"), B.col("when", "Uscito", "when"), B.col("n", "Articoli", "int"), B.col("sources", "Fonti", "chips"),
         B.col("kind", "", "badge"), B.col("origin", "Origine", help="agenzia che firma il testo, altrimenti la fonte uscita prima di almeno "
                                                                    f"{LEAD_MINUTES} minuti; incerta negli altri casi")],
        grows, page=12, search=True, empty=f"Nessun testo ripetuto negli ultimi {WINDOW_DAYS} giorni.",
        note="Stesso titolo (tolto il nome del sito), stesso attacco, oppure titoli con almeno otto parole su dieci in comune, entro "
             f"{COPY_WINDOW_HOURS} ore. Aprendo una riga si vedono gli articoli del gruppo. "
             f"Gruppi tra fonti diverse: {len(cross)}; dentro una stessa fonte: {len(groups) - len(cross)}."))

    if not snapshots:
        blocks.append(B.notice("La classifica della pagina News non è disponibile per gli ultimi giorni: l'effetto delle copie sul punteggio "
                               "non può essere calcolato.", "warn"))
    else:
        sim_rows.sort(key=lambda r: (r["section"], r["_sort"]))
        sim_rows.sort(key=lambda r: r["day"], reverse=True)          # stable: newest day first, sections in order inside
        for r in sim_rows:
            r.pop("_sort", None)
        blocks.append(B.table(
            "Classifica della pagina News: com'è e come sarebbe contando le voci",
            [B.col("day", "Giorno", "date"), B.col("section", "Sezione"), B.col("title", "Scheda"), B.col("source", "Fonte", hide_mobile=True),
             B.col("old", "Posto", "int"), B.col("new", "Sarebbe", "int"), B.col("move", "", "badge"),
             B.col("size", "Articoli", "int", help="articoli che la pagina News conta per la storia", hide_mobile=True),
             B.col("voices", "Voci", "int", help="fonti con un testo proprio", hide_mobile=True),
             B.col("score_old", "Punteggio", "num", digits=2, hide_mobile=True), B.col("score_new", "Sarebbe", "num", digits=2, hide_mobile=True)],
            sim_rows, page=12, sortable=False,
            empty="Nessuna scheda cambierebbe posto: nelle storie degli ultimi giorni ogni articolo è una voce diversa.",
            note=f"La pagina News aggiunge {fmt_num(W_CLUSTER, 2)} punti per ogni articolo di una storia oltre il primo "
                 f"({fmt_num(W_CLUSTER + W_CLUSTER_EXTREME, 2)} nella sezione Sentiment estremo), anche quando gli articoli sono della stessa fonte "
                 "o portano lo stesso testo. Qui lo stesso punteggio è ricalcolato contando le voci: fonti diverse con un testo proprio. "
                 "La pagina News non è modificata."))
        blocks.append(B.table(
            "Storie degli ultimi giorni",
            [B.col("day", "Giorno", "date"), B.col("cards", "Schede", "int"), B.col("stories_multi", "Storie con più articoli", "int"),
             B.col("inflated", "Contate più del dovuto", "int"), B.col("one_voice", "Con una sola voce", "int"),
             B.col("articles_extra", "Articoli in più", "int", help="articoli contati che non sono voci distinte"),
             B.col("changed", "Schede che cambiano posto", "int")],
            sorted(counts, key=lambda c: c["day"], reverse=True), sortable=False))
        lrows, before, n_shared = leads(snapshots, by_id)
        if lrows:
            blocks.append(B.table(
                "Stessa storia su più fonti: chi esce prima",
                [B.col("source", "Fonte"), B.col("shared", "Storie condivise", "int"), B.col("first", "Prima di tutte", "int"),
                 B.col("chance", "Per caso", "num", digits=1, help="quante volte sarebbe la prima se l'ordine fosse casuale: una su m in una storia con m fonti"),
                 B.col("share", "Quota", "bar", digits=0, max=100), B.col("ahead", "Davanti a un'altra", "int", hide_mobile=True),
                 B.col("behind", "Dietro a un'altra", "int", hide_mobile=True)],
                lrows, sort="shared",
                note=f"{cap(times(n_shared, 'storia coperta', 'storie coperte'))} da almeno due fonti {last_days(len(snapshots))}. L'ora è la più antica tra quella "
                     "dichiarata dalla fonte e quella di raccolta. «Prima di tutte» va letta accanto a «Per caso»: in una storia con due fonti "
                     f"una delle due è prima comunque. Sotto i {LEAD_MINUTES} minuti di distacco nessuna è prima. Con poche storie le quote sono indicative."))
            nb = lead_network(before)
            if nb:
                blocks.append(nb)
        else:
            blocks.append(B.notice("Negli ultimi giorni nessuna storia è stata coperta da due fonti: l'ordine di uscita non è calcolabile.", "info"))

    # how much the count depends on the rule
    vrows = []
    for label, near, window in (("regola di riferimento", NEAR, COPY_WINDOW_HOURS), ("titoli quasi uguali: 7 parole su 10", 0.7, COPY_WINDOW_HOURS),
                                ("titoli quasi uguali: 9 parole su 10", 0.9, COPY_WINDOW_HOURS), ("solo titolo o attacco identici", None, COPY_WINDOW_HOURS),
                                ("entro 24 ore", NEAR, 24), ("entro 96 ore", NEAR, 96)):
        gs = copy_groups(rows, near, window)
        vrows.append({"label": label, "groups": len(gs), "articles": sum(len(g["members"]) for g in gs),
                      "cross": sum(1 for g in gs if len(g["sources"]) > 1)})
    blocks.append(B.table(
        "Quanto dipende dalla regola",
        [B.col("label", "Regola"), B.col("groups", "Gruppi", "int"), B.col("articles", "Articoli nei gruppi", "int"),
         B.col("cross", "Tra fonti diverse", "int")], vrows, sortable=False))

    last = iso(rows_all[-1]["first_seen"])[:10]
    B.write_tab("na4", "copie", blocks, data_through=last)
    finish(STEP, f"{times(len(groups), 'gruppo', 'gruppi')} di articoli con lo stesso testo negli ultimi {WINDOW_DAYS} giorni, "
                 f"{times(changed, 'scheda che cambierebbe', 'schede che cambierebbero')} posto",
           data_through=last)


if __name__ == "__main__":
    run_step(STEP, main)
