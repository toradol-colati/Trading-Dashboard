"""NA 3, weekly: who holds what among the largest protocols, and what falls with each token.

The list of the protocols and, for each of the largest, what it holds today are read from DefiLlama
(one request a protocol, kept on disk so that a run that stops half-way resumes). xn/na3.py turns them
into the tables of the network; r/na3_contagion.R measures the network and runs, for every token held
for at least a million dollars, the scenarios of a loss of 10, 25, 50 and 100%. A map is published only
when it is whole: until then the pages keep the previous one, with its date.

Written here: the tabs Rete and Verifica, and one file per token read by the tab Scenario (which the
daily step writes, with prices and positions).
"""
from __future__ import annotations

import shutil
import time
from datetime import timedelta

from .. import blocks as B
from .. import config, defi, na3, rscript
from .. import na3_pages as pages
from ..http import HttpError
from ..util import StepError, day, finish, fmt_num, fmt_pct, fmt_usd, i_num, il_pct, iso, log, now, parse_ts, read_json, run_step, write_json, times

STEP = "na3_map"
TOP = 300                    # protocols of the map
FRESH_HOURS = 36             # a protocol downloaded within this time is not downloaded again when the step resumes
STALE_DAYS = 3               # a composition older than this is not used
MAX_MISSING = 0.01           # share of the value of the selection that may be missing for a map to be published
MIN_HOLDINGS = 500           # a map with fewer positions than this is not credible (the source changed its format?)
LOSSES = (0.10, 0.25, 0.50, 1.00)
REFERENCE_LOSS = 0.25        # the loss of the tables that compare tokens (the same of r/na3_contagion.R)
MIN_SCENARIO_USD = 1e6       # dollars held by the protocols for a token to have its scenarios
SHOW_SHARE, SHOW_USD = 0.001, 100_000.0   # a protocol is listed in a scenario above one of the two
KEEP_MAPS = 2
BLIND_USD = 100e6            # a token held for this much whose issuer has no usable composition is reported
MEASURES = {"held": "dollari tenuti dai protocolli", "holders": "numero di protocolli che lo tengono",
            "share_sum": "somma delle quote nei portafogli", "pagerank": "PageRank sulla rete delle dipendenze",
            "betweenness": "intermediazione (betweenness)", "reach": "nodi raggiungibili"}


def snap_dir():
    p = config.work("na3") / "snap"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ------------------------------------------------------------------------------------------
# download
# ------------------------------------------------------------------------------------------
def snapshot(m: dict) -> dict:
    """What a protocol holds at its last point; reused when it was read a short time ago."""
    path = snap_dir() / f"{m['slug']}.json"
    try:
        old = read_json(path, None)
    except ValueError:
        old = None
    fetched = parse_ts((old or {}).get("fetched"))
    if fetched and now() - fetched < timedelta(hours=FRESH_HOURS):
        return old
    last = defi.latest(defi.fetch_detail(m["slug"])) or {"t": None, "tvl": None, "tokens": {}, "small": 0.0}
    snap = {"slug": m["slug"], "fetched": iso(now()), **last}
    write_json(path, snap, digits=2)
    return snap


def snapshots(chosen: list[dict]) -> tuple[list[dict], list[dict]]:
    """One dict per protocol for xn.na3.build, and the protocols that could not be read."""
    got: dict[str, dict] = {}
    failed = list(chosen)
    for attempt in (1, 2):                                     # a second pass over what failed
        todo, failed = failed, []
        for i, m in enumerate(todo, start=1):
            try:
                got[m["slug"]] = snapshot(m)
            except HttpError as e:
                log(f"  {m['slug']}: {e}")
                failed.append(m)
            if i % 50 == 0:
                log(f"  protocolli letti: {i} di {len(todo)}")
        if not failed:
            break
        if attempt == 1:
            time.sleep(60)
    t = now().timestamp()
    out = []
    for m in chosen:
        s = got.get(m["slug"])
        if s is None:
            continue
        stale = s.get("t") is not None and t - s["t"] > STALE_DAYS * 86400
        out.append({**m, "t": s.get("t"), "tvl": s.get("tvl") if s.get("tvl") and not stale else m["tvl"], "tokens": s.get("tokens") or {},
                    "small": s.get("small") or 0.0, "stale": defi.ts_day(s["t"]) if stale else None})
    return out, failed


# ------------------------------------------------------------------------------------------
# one file per token
# ------------------------------------------------------------------------------------------
def loss_label(loss: float) -> str:
    return f"−{round(100 * loss)}%"


def token_files(m: pages.Map, scenarios: list[dict]) -> list[str]:
    """Writes out/na3/token-<id>.json for every token with scenarios; returns the ids written."""
    by_token: dict[str, list[dict]] = {}
    for sc in scenarios:
        if sc.get("token"):
            by_token.setdefault(sc["token"], []).append(sc)
    ids = []
    for sym, group in by_token.items():
        info = m.tokens.get(sym)
        if not info:
            continue
        group.sort(key=lambda sc: sc["loss"])
        B.write_data("na3", f"token-{info['id']}", {
            "generated": iso(now()), "token": sym, "blocks": pages.token_facts(m, sym), "variant_label": f"Se {sym} perde",
            "variants": [{"id": str(round(100 * sc["loss"])), "label": loss_label(sc["loss"]), "blocks": pages.scenario_blocks(m, sc)} for sc in group],
            "default_variant": "25"})
        ids.append(info["id"])
    keep = {f"token-{i}.json" for i in ids}
    for p in config.out("na3").glob("token-*.json"):           # tokens that left the map
        if p.name not in keep:
            p.unlink(missing_ok=True)
    return ids


# ------------------------------------------------------------------------------------------
# tab Rete
# ------------------------------------------------------------------------------------------
def figure(m: pages.Map, r: dict) -> dict | None:
    nodes, edges = r["figure"]["nodes"], r["figure"]["edges"]
    if len(nodes) < 3:
        return None
    toks = [n for n in nodes if n["kind"] == "token"]
    pros = [n for n in nodes if n["kind"] != "token"]
    # colours: the communities with most value among the drawn nodes; the others in grey
    value: dict[int, float] = {}
    for n in nodes:
        if n.get("community") is not None:
            value[n["community"]] = value.get(n["community"], 0.0) + (n.get("value") or 0.0)
    order = [c for c, _ in sorted(value.items(), key=lambda kv: -kv[1])][:9]
    group = {c: i for i, c in enumerate(order)}
    tsize = B.unit([n.get("value") for n in toks], floor=0.22)
    psize = B.unit([n.get("value") for n in pros])
    big = {n["id"] for n in sorted(pros, key=lambda n: -(n.get("value") or 0.0))[:12]}
    out = [{"id": n["id"], "label": n["label"], "x": n["x"], "y": n["y"], "size": tsize[i], "group": group.get(n.get("community"), -1), "show": True,
            "title": f"{n['label']}: {fmt_usd(n.get('value'))} tenuti da {fmt_num((m.tokens.get(n['label']) or {}).get('holders'))} protocolli"}
           for i, n in enumerate(toks)]
    symbols = set(m.tokens)                                    # a protocol can carry the name of the token it issues
    for n in pros:
        if n["label"].upper() in symbols:
            n["label"] += " (protocollo)"
    out += [{"id": n["id"], "label": n["label"], "x": n["x"], "y": n["y"], "size": 0.03 + 0.45 * psize[i], "group": group.get(n.get("community"), -1),
             "show": n["id"] in big, "title": f"{n['label']} ({n.get('category') or 'protocollo'}): {fmt_usd(n.get('value'))}"
             + (", ponte" if n.get("bridge") else "")} for i, n in enumerate(pros)]
    w = B.unit([e.get("share") for e in edges], power=1.0, floor=0.08)
    tops: dict[int, list[str]] = {}
    for n in sorted(toks, key=lambda n: -(n.get("value") or 0.0)):
        if n.get("community") in group:
            tops.setdefault(group[n["community"]], []).append(n["label"])
    legend = [{"label": ", ".join(tops.get(i, [])[:3]) or "altri", "group": i} for i in range(len(order)) if tops.get(i)]
    p = r["params"]
    return B.network(
        "Chi tiene cosa: i token più tenuti e i protocolli che li tengono", out, [{"s": e["s"], "t": e["t"], "w": w[i]} for i, e in enumerate(edges)],
        directed=True, id="na3-map", legend=legend,
        note=f"In maiuscolo i token, gli altri nodi sono protocolli (il nome compare passando sul nodo; scritto per i dodici più grandi). "
             f"Area del nodo = dollari tenuti (token) o valore (protocollo). Legame dal token al protocollo che lo tiene, nel verso in cui passa "
             f"una perdita; spessore = quota del valore del protocollo. Colore = comunità. Sono disegnati {i_num(p['map_tokens'])} token più tenuti e i "
             f"legami che pesano almeno {il_pct(p['map_share'])} del valore del protocollo o {fmt_usd(p['map_usd'])}; la rete completa ha "
             f"{fmt_num(r['desc']['protocols_with_holdings'])} protocolli, {fmt_num(r['desc']['tokens'])} token e {fmt_num(r['desc']['links'])} legami.")


def tab_rete(m: pages.Map, r: dict) -> list[dict]:
    d, co = r["desc"], r["communities"]
    nl = co["null"]
    out = [B.kpis([
        B.kpi("Protocolli", d["protocols"], f"i più grandi per valore, borse centralizzate escluse; {fmt_num(d['protocols_with_holdings'])} con composizione nota"),
        B.kpi("Token", d["tokens"], f"tenuti da almeno un protocollo per almeno {fmt_usd(na3.MIN_HOLDING)}"),
        B.kpi("Legami", d["links"], f"densità {fmt_pct(d['density'], 1)}: un protocollo tiene in mediana {fmt_num(d['deg_p']['median'])} token"),
        B.kpi("Valore", fmt_usd(d["value"]), f"di cui {fmt_usd(d['in_tokens'])} in token identificati; stablecoin {fmt_pct(d['stable_share'])}", "info"),
    ])]
    fig = figure(m, r)
    if fig:
        out.append(fig)
    out.append(B.kpis([
        B.kpi("Peso del primo token", fmt_pct(d["conc_p"]["top_median"]), f"in mediana, sul valore del protocollo; {fmt_pct(d['conc_p']['one_token'])} "
                                                                            "dei protocolli ha almeno il 90% in un solo token", "warn"),
        B.kpi("Token tenuti da un solo protocollo", fmt_pct(d["deg_t"]["single"]), f"il più diffuso è tenuto da {fmt_num(d['deg_t']['max'])} protocolli"),
        B.kpi("Primi dieci token", fmt_pct(d["top10_tokens"]), "del valore tenuto dai protocolli"),
        B.kpi("Portafogli simili", fmt_num(co["overlap"]["mean"], 3), f"somiglianza media tra due protocolli; in reti rimescolate "
                                                                        f"{fmt_num(nl['overlap_mean'], 3)} (z = {fmt_num(nl['overlap_z'], 1)})"),
    ]))

    # centrality against simulated damage
    stress = {s["token"]: s for s in r["stress"]}
    rows = []
    for c in r["central_tokens"]:
        s = stress.get(c["token"])
        info = m.tokens.get(c["token"]) or {}
        rows.append({"token": c["token"], "kind": {"label": "stablecoin", "tone": "info"} if info.get("stable") else None,
                     "held": c["held"], "holders": c["holders"], "share_sum": c["share_sum"], "pagerank": 100 * c["pagerank"] if c.get("pagerank") is not None else None,
                     "reach": c["reach"], "total": s["total"] if s else None, "indirect": s["indirect"] if s else None,
                     "over": s["protocols_over"] if s else None})
    loss = il_pct(r["params"]["loss"])
    out.append(B.table(
        "Token: centralità e danno simulato",
        [B.col("token", "Token"), B.col("kind", "", "badge"), B.col("held", "Tenuto", "usd"), B.col("holders", "Protocolli", "int"),
         B.col("share_sum", "Somma delle quote", "num", digits=1, help="somma, sui protocolli, della quota del loro valore tenuta in questo token", hide_mobile=True),
         B.col("pagerank", "PageRank", "num", digits=2, help="per cento; calcolato risalendo le dipendenze, dal protocollo ai token che tiene", hide_mobile=True),
         B.col("reach", "Raggiunge", "int", help="nodi che una sua perdita può toccare lungo i legami", hide_mobile=True),
         B.col("total", f"Danno a −{fmt_pct(r['params']['loss'])}", "usd", help="perdita dei protocolli, primo e secondo giro, ponti esclusi"),
         B.col("indirect", "Secondo giro", "usd", hide_mobile=True), B.col("over", "Protocolli oltre il 5%", "int", hide_mobile=True)],
        rows, sort="held", search=True, page=15,
        note=f"Il danno è simulato per i token tenuti per almeno {fmt_usd(r['params']['min_stress'])}."))
    trows = [{"target": t["target"], "token": t.get("token") or "", "total": t["total"], "indirect": t["indirect"],
              "over": fmt_num(t["protocols_over"], 0 if t.get("token") else 1), "unpaid": t["unpaid"]} for t in r["targeted"]]
    out.append(B.table(
        f"Colpi mirati: quale token fa più danno se perde {loss}",
        [B.col("target", "Token scelto come"), B.col("token", "Token"), B.col("total", "Perdita dei protocolli", "usd"),
         B.col("indirect", "Di cui al secondo giro", "usd"), B.col("over", "Protocolli oltre il 5%", "mono", align="right"),
         B.col("unpaid", "Debito non coperto", "usd", hide_mobile=True)],
        trows, sortable=False,
        note="La centralità dice dove passa il rischio; quanto ne passa dipende dai dollari tenuti e dai legami tra token. Per questo i criteri "
             "non indicano sempre lo stesso token."))
    rrows = [{"measure": MEASURES.get(x["measure"], x["measure"]), "total": x["rho_total"], "indirect": x["rho_indirect"], "over": x["rho_over"]}
             for x in r["rho"]]
    n_second = r["rho"][0]["n_second"] if r["rho"] else 0
    out.append(B.table(
        "Quanto la centralità di un token anticipa il danno simulato",
        [B.col("measure", "Misura"), B.col("total", "Danno totale", "num", digits=2), B.col("indirect", "Secondo giro", "num", digits=2),
         B.col("over", "Protocolli oltre il 5%", "num", digits=2)],
        rrows, sortable=False,
        note=f"Correlazione di Spearman tra la misura e il danno, su {fmt_num(r['rho'][0]['n'] if r['rho'] else 0)} token; per il secondo giro, sui "
             f"{fmt_num(n_second)} token che ne hanno uno."))

    crow = [{"tokens": c["top_tokens"], "protocols": c["protocols"], "n_tokens": c["tokens"], "value": c["value"], "names": c["top_protocols"],
             "category": f"{c['top_category']} ({fmt_pct(c['top_category_share'])})" if c.get("top_category") else ""}
            for c in co["table"] if c["protocols"] >= 2][:20]
    out.append(B.table(
        "Comunità: protocolli che tengono gli stessi token",
        [B.col("tokens", "Token principali"), B.col("protocols", "Protocolli", "int"), B.col("n_tokens", "Token", "int", hide_mobile=True),
         B.col("value", "Valore", "usd"), B.col("names", "Protocolli più grandi", hide_mobile=True), B.col("category", "Categoria prevalente", hide_mobile=True)],
        crow, sort="value",
        note=f"{fmt_num(co['n'])} comunità trovate con il metodo di Louvain sulla rete protocolli-token pesata con le quote; modularità "
             f"{fmt_num(co['modularity'], 3)}. In {fmt_num(nl['runs'])} reti con gli stessi gradi e i legami rimescolati la modularità media è "
             f"{fmt_num(nl['modularity_mean'], 3)} (z = {fmt_num(nl['modularity_z'], 1)}): nella rete vera i pesi maggiori cadono sugli stessi "
             f"pochi token più spesso che nelle reti rimescolate, e le comunità risultano meno separate. Accordo tra comunità e categoria dei "
             f"protocolli (NMI): "
             f"{fmt_num(co['nmi_category'], 2)}."))
    prow = [{"a": m.name(p["a"]), "b": m.name(p["b"]), "cos": p["cosine"], "size": p["size"]} for p in r["top_pairs"]]
    if prow:
        out.append(B.table(
            "Protocolli con lo stesso portafoglio",
            [B.col("a", "Protocollo"), B.col("b", "Protocollo"), B.col("cos", "Somiglianza", "num", digits=3),
             B.col("size", "Valore del più piccolo", "usd")],
            prow, sort="size", page=10,
            note="Coppie con somiglianza (coseno tra le quote dei portafogli) di almeno 0,9: una perdita che colpisce l'uno colpisce l'altro "
                 "nella stessa misura."))
    cyc = r.get("cycles") or []
    cat = [{"category": c["category"] or "senza categoria", "protocols": c["protocols"], "value": c["value"],
            "stable": 100 * c["in_stable"] / c["in_tokens"] if c["in_tokens"] > 0 else None} for c in d["by_category"]]
    out.append(B.table(
        "Categorie di protocolli",
        [B.col("category", "Categoria"), B.col("protocols", "Protocolli", "int"), B.col("value", "Valore", "usd"),
         B.col("stable", "In stablecoin", "bar", digits=0, max=100, help="quota dei token tenuti che sono stablecoin")],
        cat, sort="value", page=12))
    out.append(B.text("Definizioni", [
        "Nodi: protocolli (i primi per valore secondo DefiLlama, senza borse centralizzate né catene) e token. Legami: A) il protocollo tiene il "
        "token, peso in dollari e come quota del valore del protocollo; B) il token è un diritto sul valore di un protocollo, come quota o come "
        "debito garantito; C) un token si crea alla pari consegnandone un altro, e non può valere di più. Una perdita passa dal token al "
        "protocollo che lo tiene (A), dal protocollo al token che lo rappresenta (B), dal token a quello che se ne crea (C).",
        "Pulizia: simboli in maiuscolo; i nomi diversi dello stesso asset (WETH ed ETH) sono uniti secondo una tabella scritta a mano; una "
        f"posizione sotto {fmt_usd(na3.MIN_HOLDING)} è sommata nel resto del protocollo; un protocollo non tiene il token che emette; i ponti "
        "restano nella rete ma non nelle somme delle perdite.",
        "Catene circolari nella rete delle dipendenze: " + (
            "; ".join(" ↔ ".join(c["nodes"][:6]) for c in cyc[:5]) + "." if cyc else "nessuna.")
        + " Dentro una catena circolare una perdita torna a chi l'ha passata: il calcolo si ferma al punto fermo.",
    ]))
    return out


# ------------------------------------------------------------------------------------------
# tab Verifica
# ------------------------------------------------------------------------------------------
def tab_verifica(m: pages.Map, r: dict, history: dict | None, failed: list[dict]) -> list[dict]:
    n = m.meta["notes"]
    out = pages.history_blocks(history)
    rows = [{"label": v["label"], "tokens": v["tokens"], "rho": v["rho_total"], "rho2": v["rho_indirect"], "top": f"{v['top10_kept']} su 10",
             "ratio": v["indirect_ratio"]} for v in r["robust"]]
    out.append(B.table(
        "La classifica del danno regge se cambia la rete?",
        [B.col("label", "Variante"), B.col("tokens", "Token", "int", hide_mobile=True),
         B.col("rho", "Stessa classifica", "num", digits=2, help="Spearman tra il danno totale della variante e quello di riferimento"),
         B.col("rho2", "Secondo giro", "num", digits=2, help="lo stesso, per le perdite al secondo giro", hide_mobile=True),
         B.col("top", "Primi dieci confermati"), B.col("ratio", "Secondo giro, rapporto", "num", digits=2,
                                                     help="perdite al secondo giro della variante divise per quelle di riferimento")],
        rows, sortable=False,
        note=f"Riferimento: perdita {il_pct(r['params']['loss'], 0, 'di')}, debito valutato a conti fatti, creazione alla pari inclusa. La classifica "
             "dei token cambia poco; la dimensione del secondo giro dipende invece dalle regole: è la parte meno certa del risultato."))
    total = n["total"] or 1.0
    out.append(B.kpis([
        B.kpi("Valore con composizione nota", fmt_pct(1 - n["unusable_value"] / total), f"{fmt_usd(n['unusable_value'])} in {times(len(n['unusable']), 'protocollo', 'protocolli')} "
                                                                                           "senza composizione utilizzabile"),
        B.kpi("Valore in token identificati", fmt_pct(n["in_tokens"] / total), f"il resto ({fmt_usd(n['other'])}) è in posizioni piccole o non pubblicate"),
        B.kpi("Token con un legame noto", fmt_usd(n["linked_value"]), f"{n['claims']} diritti e {n['par']} creazioni alla pari"),
        B.kpi("Stablecoin con riserve fuori catena", fmt_usd(n["fiat_value"]), "tenute dai protocolli: la loro garanzia non è nella mappa", "muted"),
    ]))
    if failed:
        out.append(B.notice("Protocolli non letti in questa esecuzione e assenti dalla mappa: " + ", ".join(f["name"] or f["slug"] for f in failed) + ".", "warn"))
    urows = [{"name": u["name"], "tvl": u["tvl"], "why": u["why"]} for u in n["unusable"]]
    out.append(B.table(
        "Protocolli senza composizione utilizzabile",
        [B.col("name", "Protocollo"), B.col("tvl", "Valore", "usd"), B.col("why", "Motivo")], urows, sort="tvl", page=10,
        note="Restano nella mappa con il loro valore, ma non perdono né trasmettono perdite: il danno simulato è sottostimato per questa parte.",
        empty="Tutti i protocolli hanno una composizione utilizzabile."))
    lrows = []
    for c in m.meta["claims"]:
        blind = not (m.protocols.get(c["issuer"]) or {}).get("usable")
        lrows.append({"token": c["token"], "kind": "quota di" if c["type"] == "share" else "debito garantito da", "target": m.name(c["issuer"]),
                      "state": {"label": "non trasmette", "tone": "warn"} if blind else None,
                      "origin": c["origin"], "debt": c.get("debt"), "_detail": _link_detail(c.get("note"), c.get("source"))})
    for p in m.meta["par"]:
        lrows.append({"token": p["token"], "kind": "si crea alla pari da", "target": p["source"], "origin": "tabella", "debt": None,
                      "_detail": _link_detail(p.get("note"), p.get("ref"))})
    out.append(B.table(
        "Legami tra token usati nella mappa",
        [B.col("token", "Token"), B.col("kind", "Legame"), B.col("target", "Con"),
         B.col("state", "", "badge", help="l'emittente non ha una composizione utilizzabile: il legame c'è ma non trasmette perdite"),
         B.col("origin", "Origine", hide_mobile=True), B.col("debt", "Debito in circolazione", "usd", hide_mobile=True)],
        lrows, sort="token", desc=False, search=True, page=15,
        note="Origine «tabella»: scritto a mano dai documenti dei protocolli (xn/data/na3_links.csv), con la fonte nella riga aperta; "
             "«fonte»: dichiarato da DefiLlama. Un legame mancante significa che la mappa non lo conosce, non che non esista."))
    amb = [{"symbol": k, "names": ", ".join(v[:6])} for k, v in n["ambiguous"].items()]
    if amb:
        out.append(B.table("Simboli usati da più stablecoin", [B.col("symbol", "Simbolo"), B.col("names", "Stablecoin")], amb, sortable=False, page=10,
                           note="La fonte elenca i token per simbolo: questi non sono trattati come stablecoin, perché non si sa quale siano."))
    if n["dropped"]:
        out.append(B.table("Legami dichiarati dalla fonte e non usati", [B.col("what", "Caso")], [{"what": x} for x in n["dropped"]],
                           sortable=False, page=10))
    out.append(B.text("Come è provato il calcolo", [
        "La propagazione è provata su una rete di quattro protocolli risolta a mano (tests/test_na3.R, 29 controlli): valori, regola della "
        "creazione alla pari, debito a conti fatti, DebtRank, quota, insolvenza con debito scoperto, catena circolare, scenario nullo.",
        "Limiti: la fonte vede ciò che sta nei contratti, non i prestiti e le riserve fuori dalla catena; i token sono riconosciuti dal simbolo; "
        "i tetti alla creazione alla pari non sono modellati (un token creabile alla pari segue per intero quello da cui si crea); i prezzi "
        "di mercato possono scendere più o meno di quanto dice il valore delle garanzie. Nessun numero qui è una previsione: sono conti su "
        "un'ipotesi dichiarata.",
        "Fonti. Protocolli, token, prezzi e stablecoin: DefiLlama (defillama.com). Legami tra token: scritti a mano dai documenti dei protocolli; "
        "ogni riga datata porta il suo documento.",
    ]))
    return out


def _link_detail(note: str | None, source: str | None) -> list[dict]:
    out = []
    if note:
        out.append({"label": "Nota", "text": note})
    if source and source.startswith("https://"):
        out.append({"label": "Fonte", "text": source, "href": source})
    elif source:
        out.append({"label": "Fonte", "text": source})
    return out


# ------------------------------------------------------------------------------------------
# main
# ------------------------------------------------------------------------------------------
def run_r(folder, mode: str, *extra: str) -> None:
    rscript.run(f"calcolo della mappa ({mode})", "na3_contagion.R", folder, mode, *extra)


def publish(folder, failed: list[dict]) -> tuple[pages.Map, dict, int]:
    """Writes the pages from a finished map folder; returns the map, the results of R and the number of token files."""
    meta = read_json(folder / "map.json")
    r = read_json(folder / "map_r.json")
    sc = read_json(folder / "scenarios_r.json")
    if not meta or not r or not sc:
        raise StepError("risultati della mappa incompleti")
    m = pages.Map(folder, meta)
    ids = token_files(m, sc["scenarios"])
    history = read_json(config.RESULTS / "na3" / "history.json", None)
    B.write_tab("na3", "rete", tab_rete(m, r), data_through=m.day)
    B.write_tab("na3", "verifica", tab_verifica(m, r, history, failed), data_through=m.day)
    return m, r, len(ids)


def main() -> None:
    t = now()
    rows = defi.protocols(max_age_hours=6)
    links = na3.curated()
    chosen = defi.select(rows, TOP, also={ln.target for ln in links if ln.kind in ("share", "debt")})
    log(f"protocolli scelti: {len(chosen)}")
    snaps, failed = snapshots(chosen)
    total = sum(m["tvl"] for m in chosen) or 1.0
    missing = sum(m["tvl"] for m in failed) / total
    if missing > MAX_MISSING:
        raise StepError(f"{times(len(failed), 'protocollo non letto', 'protocolli non letti')} da DefiLlama ({fmt_pct(missing, 1)} del valore): la mappa resta quella precedente")
    stables = defi.stablecoins(max_age_hours=6)
    today = day(t)
    net = na3.build(today, snaps, stables, links)
    if len(net.protocols) < 0.8 * TOP or len(net.holdings) < MIN_HOLDINGS or not net.claims:
        raise StepError(f"mappa troppo piccola per essere credibile ({times(len(net.protocols), 'protocollo', 'protocolli')}, {times(len(net.holdings), 'posizione', 'posizioni')}, "
                        f"{len(net.claims)} diritti): la mappa resta quella precedente")

    folder = pages.maps_dir() / t.strftime("%Y%m%d-%H%M%S")
    na3.write_tables(net, folder)
    holdings: dict[str, list] = {}
    for h in net.holdings:
        holdings.setdefault(h["protocol"], []).append([h["token"], h["usd"]])
    write_json(folder / "map.json", {
        "day": today, "generated": iso(t), "protocols": net.protocols, "tokens": net.tokens, "claims": net.claims, "par": net.par,
        "holdings": holdings, "notes": net.notes, "alias_of": na3.aliases([ln for ln in links if ln.valid(today)]),
        "failed": [{"slug": f["slug"], "name": f["name"], "tvl": f["tvl"]} for f in failed]})
    tokens = [sym for sym, v in net.tokens.items() if v["held"] >= MIN_SCENARIO_USD]
    write_json(folder / "scenarios.json", {"tokens": tokens, "losses": list(LOSSES), "min_share": SHOW_SHARE, "min_usd": SHOW_USD})
    log(f"rete: {len(net.protocols)} protocolli, {len(net.tokens)} token, {len(net.holdings)} posizioni; scenari per {len(tokens)} token")
    run_r(folder, "map")
    run_r(folder, "scenarios")

    sc = read_json(folder / "scenarios_r.json")
    if not sc or not sc.get("scenarios"):
        raise StepError("nessuno scenario calcolato")
    falls: dict[str, list] = {}                                # who falls with whom, for the positions of the daily step
    for s in sc["scenarios"]:
        if s.get("token") and abs(s["loss"] - REFERENCE_LOSS) < 1e-9:
            main_rule = next((x for x in s["results"] if x["rule"] == pages.MAIN and x.get("par")), s["results"][0])
            for tk in main_rule["tokens"]:
                if tk["token"] != s["token"]:
                    falls.setdefault(tk["token"], []).append([s["token"], round(1 - tk["value"], 6)])
    write_json(folder / "falls.json", {k: sorted(v, key=lambda x: (-x[1], x[0])) for k, v in falls.items()})
    m, r, n_files = publish(folder, failed)
    open_ended = sum(1 for s in sc["scenarios"] for res in s["results"] if not res.get("converged", True))
    write_json(config.work("na3") / "current.json", {"dir": folder.name, "day": today, "generated": iso(now())})
    for old in sorted(p for p in pages.maps_dir().iterdir() if p.is_dir())[:-KEEP_MAPS]:
        shutil.rmtree(old, ignore_errors=True)
    keep = {m["slug"] for m in chosen}
    for p in snap_dir().glob("*.json"):                        # protocols that left the selection
        if p.stem not in keep:
            p.unlink(missing_ok=True)

    warnings = []
    blind = [c["token"] for c in net.claims if not m.protocols[c["issuer"]]["usable"] and c["token"] not in m.par
             and m.tokens[c["token"]]["held"] >= BLIND_USD]
    if blind:
        warnings.append(f"token il cui emittente non ha una composizione utilizzabile (non seguono le perdite): {', '.join(blind)}")
    if failed:
        warnings.append(f"protocolli non letti: {', '.join(f['slug'] for f in failed)}")
    if open_ended:
        warnings.append(f"{times(open_ended, 'scenario', 'scenari')} senza punto fermo")
    finish(STEP, f"mappa di {times(len(net.protocols), 'protocollo', 'protocolli')} e {fmt_num(r['desc']['tokens'])} token ({fmt_usd(net.notes['total'])}), "
                 f"scenari per {fmt_num(n_files)} token",
           data_through=today, warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
