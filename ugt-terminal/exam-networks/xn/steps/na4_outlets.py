"""NA 4, weekly: who publishes the same text as whom among the outlets read by GDELT.

For every complete day the English and Italian articles are grouped into copies of the same
text (xn/copies.py). A day is read together with the day before and with the first 12 hours of
the day after: a group belongs to the day of its first article, so a group that started the day
before is left to that day, and the copies that arrive during the night are not lost (96% of
the copies arrive within 12 hours). For each day four small tables are written (groups,
memberships, outlets, citations); the raw files are deleted as soon as no day needs them.
The network analysis is in R (r/na4_outlets.R, igraph) on the last 14 days at most; this module
then turns its results into the tabs Fonti, Rete and Verifica.
"""
from __future__ import annotations

import csv
import gzip
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from .. import blocks as B
from .. import cites as cite_rules
from .. import config, gdelt, rscript
from ..copies import group_by_keys, h64, keys_of, wire_of
from ..util import StepError, UTC, cap, finish, iso, fmt_num, fmt_pct, i_num, il_day, il_pct, log, times, now, read_json, run_step, write_json

STEP = "na4_outlets"
# who read: said where the hand check is reported
READER = ("La lettura è stata fatta una volta sola, dall'assistente AI che ha scritto la regola: una seconda lettura fatta da un'altra persona manca, "
          "e lo stesso campione si può estrarre di nuovo per farla.")
LANGS = ("en", "it")
LOOKAHEAD_HOURS = 12
FIRST_RUN_DAYS = 7
KEEP_DAYS = 14                     # measured: 1.8 GB of memory in R on 14 days, 1.2 GB on 7
MAX_DAYS_PER_RUN = 10
MIN_FILES = 150                    # of 192: below this the day is not counted
# Measured on 16-22 December 2026: 304 to 492 thousand articles a day, 94 to 172 thousand in the two languages read.
# Far below, the files are not what they were (fields renamed, another content): the day is not counted.
MIN_ARTICLES = 50_000
MIN_ARTICLES_LANG = 10_000

# a signed copy of these agencies is a copy, not a citation of the brand with the same name
WIRE_BRAND = {"Reuters": "Reuters", "AP": "AP", "AFP": "AFP", "Bloomberg": "Bloomberg", "CNN Newsource": "CNN", "ANSA": "ANSA",
              "Radiocor": "Il Sole 24 Ore"}
# words of reporting: a text without any of them cites nobody (cheap filter before the full rule)
CITE_HINTS = ("according to", "report", "told", "citing", "cited by", "wrote", "writes", "interview", "secondo", "riporta", "scrive",
              "riferisce", "rivela", "intervista", "ha scritto")
WIRE_LABEL = {"Comunicati": "Comunicati stampa e testi sponsorizzati"}
NAN = float("nan")


def days_dir():
    p = config.work("na4") / "days"
    p.mkdir(parents=True, exist_ok=True)
    return p


def ready_days(t: datetime) -> list[str]:
    """Complete days whose 12 hours of look-ahead are published, oldest first, KEEP_DAYS at most."""
    last = (t - timedelta(hours=LOOKAHEAD_HOURS + 1)).date() - timedelta(days=1)
    return [(last - timedelta(days=k)).isoformat() for k in range(KEEP_DAYS - 1, -1, -1)]


def shift(day: str, n: int) -> str:
    return (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=n)).strftime("%Y-%m-%d")


class Batch:
    """The articles of one day with their neighbours, as parallel lists (one entry per article
    that has at least one key). Times are hours from the start of the day."""

    def __init__(self, day: str):
        self.day = day
        self.site_ids: dict[str, int] = {}
        self.site_names: list[str] = []
        self.outlet_names: dict[int, str] = {}
        self.sites: list[int] = []
        self.tks: list[int] = []
        self.oks: list[int] = []
        self.crawl: list[float] = []
        self.declared: list[float] = []        # NaN when the page declares no usable time
        self.wires: list[str] = []
        self.fin: list[bool] = []
        self.langs: list[str] = []
        self.titles: list[str] = []            # only for the articles of the day itself
        self.texts: list[tuple[str, str, str, str]] | None = None   # (title, opening, author, url): only for the hand check
        self.n_articles: Counter = Counter()
        self.n_fin: Counter = Counter()
        self.cites: Counter = Counter()
        self.cites_fin: Counter = Counter()
        self.files_ok = self.files_missing = self.files_bad = self.total = self.kept = 0


def read_batch(day: str, keep_text: bool = False) -> Batch:
    b = Batch(day)
    if keep_text:
        b.texts = []
    d0 = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC)
    main = set(gdelt.stamps(day))
    stamps = gdelt.stamps(shift(day, -1)) + gdelt.stamps(day) + [s for s in gdelt.stamps(shift(day, 1)) if int(s[8:10]) < LOOKAHEAD_HOURS]
    with ThreadPoolExecutor(max_workers=8) as ex:
        for stamp, raw in zip(stamps, ex.map(lambda s: gdelt.fetch_file(s, keep=True), stamps)):
            is_main = stamp in main
            if raw is None:
                b.files_missing += is_main
                continue
            c_hours = (gdelt.crawl_time(stamp) - d0).total_seconds() / 3600
            try:
                rows = list(gdelt.parse(raw))
            except gdelt.BadFile as e:
                gdelt.drop(stamp)                        # a transfer damaged on the way: asked once more at once
                try:
                    again = gdelt.fetch_file(stamp, keep=True)
                    rows = list(gdelt.parse(again)) if again else None
                except gdelt.BadFile:
                    rows = None
                if rows is None:                         # damaged at the source: counted with the files GDELT skipped, never kept
                    gdelt.drop(stamp)
                    log(f"  {e} dopo due letture: {stamp}")
                    b.files_bad += is_main
                    continue
            b.files_ok += is_main
            for r in rows:
                b.total += is_main
                if r.get("lang") not in LANGS:
                    continue
                site = str(r["domain"]).lower()
                title = str(r["title"])
                desc = str(r.get("desc") or "")
                sid = b.site_ids.get(site)
                if sid is None:
                    sid = b.site_ids[site] = len(b.site_names)
                    b.site_names.append(site)
                if is_main and sid not in b.outlet_names and r.get("outletName"):
                    b.outlet_names[sid] = str(r["outletName"])[:80]
                w = wire_of(desc, r.get("author")) or ""
                is_fin = False
                if is_main:
                    b.kept += 1
                    b.n_articles[sid] += 1
                    text = f"{title} {desc[:400]}"
                    is_fin = cite_rules.is_finance(text)
                    b.n_fin[sid] += is_fin
                    low = text.lower()
                    if any(h in low for h in CITE_HINTS):
                        for brand, _ in cite_rules.find(text):
                            if WIRE_BRAND.get(w) == brand or cite_rules.own_site(site, brand):
                                continue
                            b.cites[(sid, brand)] += 1
                            b.cites_fin[(sid, brand)] += is_fin
                tk, ok = keys_of(title, desc, r.get("outletName"), site)
                if not tk and not ok:
                    continue
                dh = NAN
                dt = gdelt.declared_time(r)
                if dt is not None:
                    dh = (dt - d0).total_seconds() / 3600
                    # a page without a time gets the time of the reading (minute of a file, second 00);
                    # a time after the reading, or days before it, is not a time of publication
                    if (dt.second == 0 and dt.minute in gdelt.MINUTES) or dh > c_hours + 0.25 or dh < c_hours - 48:
                        dh = NAN
                b.sites.append(sid)
                b.tks.append(h64(tk) if tk else 0)
                b.oks.append(h64(ok) if ok else 0)
                b.crawl.append(c_hours)
                b.declared.append(dh)
                b.wires.append(w)
                b.fin.append(is_fin)
                b.langs.append(r["lang"])
                b.titles.append(title[:160] if is_main else "")
                if b.texts is not None:
                    b.texts.append((title[:200], desc[:300], str(r.get("author") or "")[:80], str(r.get("url") or "")[:300]))
    return b


def groups_of(b: Batch):
    """Groups of copies that start on the day of the batch. Returns a list of
    (first article of each site: {site id: index}, every index of the group, hour of the first
    article) and the rest needed by the tables: discarded openings and the two groupings made
    with one rule only."""
    n = len(b.sites)
    uf, bad = group_by_keys(b.sites, b.tks, b.oks)
    zeros = [0] * n
    uf_t, _ = group_by_keys(b.sites, b.tks, zeros)
    uf_o, _ = group_by_keys(b.sites, zeros, b.oks)
    comp: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        if b.tks[i] or (b.oks[i] and b.oks[i] not in bad):
            comp[uf.find(i)].append(i)
    out = []
    for idx in comp.values():
        first: dict[int, int] = {}
        for i in idx:                                      # one article per site: the first read
            j = first.get(b.sites[i])
            if j is None or b.crawl[i] < b.crawl[j]:
                first[b.sites[i]] = i
        if len(first) < 2:
            continue
        start = min(b.crawl[i] for i in first.values())
        if not 0 <= start < 24:                            # started the day before, or first seen in the look-ahead
            continue
        out.append((first, idx, start))
    out.sort(key=lambda g: (g[2], min(g[1])))
    return out, bad, uf_t, uf_o


def process_day(day: str) -> dict:
    """Reads the batch of one day and writes its tables. Returns the summary of the day."""
    t_start = time.time()
    b = read_batch(day)
    if b.files_ok < MIN_FILES:
        raise StepError(f"solo {b.files_ok} file leggibili su 192" + (f", {b.files_bad} illeggibili" if b.files_bad else ""))
    if b.total < MIN_ARTICLES or b.kept < MIN_ARTICLES_LANG:
        raise StepError(f"solo {times(b.total, 'articolo', 'articoli')} nei file, {fmt_num(b.kept)} in inglese e italiano: "
                        "i file di GDELT non sono più quelli di prima")
    groups, bad, uf_t, uf_o = groups_of(b)
    out = days_dir()
    members = 0
    in_groups: Counter = Counter()
    fin_in_groups: Counter = Counter()
    with gzip.open(out / f"{day}.groups.csv.gz.tmp", "wt", newline="", encoding="utf-8") as fg, \
            gzip.open(out / f"{day}.members.csv.gz.tmp", "wt", newline="", encoding="utf-8") as fm:
        wg, wm = csv.writer(fg), csv.writer(fm)
        wg.writerow(["gid", "n_sites", "wire", "fin", "lang", "start", "title"])
        wm.writerow(["gid", "site", "t", "declared", "signed", "lag", "g_title", "g_opening"])
        for k, (first, idx, start) in enumerate(groups):
            ws = Counter(b.wires[i] for i in idx if b.wires[i])
            wire = sorted(ws.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if ws else ""
            gid = f"{day}-{k}"
            lead = min(first.values(), key=lambda i: (b.crawl[i], i))
            g_fin = any(b.fin[i] for i in idx)             # articles of the neighbouring days carry no flag
            wg.writerow([gid, len(first), wire, int(g_fin), b.langs[lead], round(start, 2), b.titles[lead]])
            for sid, i in first.items():
                has = b.declared[i] == b.declared[i]
                wm.writerow([gid, b.site_names[sid], round(b.declared[i] if has else b.crawl[i], 3), int(has), b.wires[i],
                             round(b.crawl[i] - start, 2), uf_t.find(i) if b.tks[i] else "",
                             uf_o.find(i) if b.oks[i] and b.oks[i] not in bad else ""])
                members += 1
                in_groups[sid] += 1
                fin_in_groups[sid] += g_fin
    with gzip.open(out / f"{day}.sites.csv.gz.tmp", "wt", newline="", encoding="utf-8") as fs:
        w = csv.writer(fs)
        w.writerow(["site", "outlet", "articles", "fin_articles", "in_groups", "fin_in_groups"])
        for sid, k in b.n_articles.items():
            w.writerow([b.site_names[sid], b.outlet_names.get(sid, ""), k, b.n_fin.get(sid, 0), in_groups.get(sid, 0), fin_in_groups.get(sid, 0)])
    with gzip.open(out / f"{day}.cites.csv.gz.tmp", "wt", newline="", encoding="utf-8") as fc:
        w = csv.writer(fc)
        w.writerow(["site", "brand", "n", "n_fin"])
        for (sid, brand), k in b.cites.items():
            w.writerow([b.site_names[sid], brand, k, b.cites_fin.get((sid, brand), 0)])
    for kind in ("groups", "members", "sites", "cites"):
        os.replace(out / f"{day}.{kind}.csv.gz.tmp", out / f"{day}.{kind}.csv.gz")
    meta = {"day": day, "files": b.files_ok, "missing": b.files_missing, "unreadable": b.files_bad, "articles": b.total,
            "articles_lang": b.kept,
            "sites": len(b.n_articles), "groups": len(groups), "members": members, "boilerplate": len(bad),
            "seconds": round(time.time() - t_start, 1), "done": iso(now())}
    write_json(out / f"{day}.meta.json", meta)
    return meta


def drop_raw(before_day: str) -> None:
    """Deletes the raw files of the days before `before_day`."""
    limit = before_day.replace("-", "")
    for p in config.cache("gdelt").glob("*.gal.json.gz"):
        if p.name[:8] < limit:
            p.unlink(missing_ok=True)


# ----------------------------------------------------------------------------------------------
# tabs
# ----------------------------------------------------------------------------------------------
def _wire(name: str | None) -> str:
    return WIRE_LABEL.get(name or "", name or "")


def _slashed(day: str) -> str:
    """A day as the cells of the page write it: 17/12/2026."""
    return "/".join(reversed(day[:10].split("-")))


def _period(days: list[str]) -> str:
    return f"{len(days)} giorni, {il_day(days[0], 'da')} {il_day(days[-1], 'a')}" if len(days) > 1 else il_day(days[0])


def tab_fonti(r: dict) -> list[dict]:
    d, v, net = r["desc"], r["voices"], r["net"]
    per_voice = v["total_sites"] / max(1, v["total_voices"])
    out = [B.kpis([
        B.kpi("Testate lette", d["sites"], f"articoli in inglese e italiano, {_period(d['days'])}"),
        B.kpi("Articoli", d["articles"], f"di cui {fmt_num(d['fin_articles'])} di economia e mercati"),
        B.kpi("Articoli che sono copie", f"{fmt_pct(d['copy_share'])}", f"economia e mercati: {fmt_pct(d['fin_copy_share'])}", "warn"),
        B.kpi("Testate per voce", fmt_num(per_voice, 1), "testate che pubblicano uno stesso testo, per ogni gruppo editoriale distinto", "info"),
    ])]
    rows = [{"wire": _wire(w["wire"]), "outlets": w["outlets"], "share": 100 * w["outlets_share"], "groups": w.get("groups"),
             "placed": w["stories_placed"], "median": w.get("median_size"), "max": w.get("max_size"), "fin": w.get("fin")}
            for w in r["wires"]]
    out.append(B.table(
        "Agenzie: quante testate ne pubblicano i testi",
        [B.col("wire", "Agenzia"), B.col("outlets", "Testate", "int", help="testate che hanno pubblicato almeno un suo testo nel periodo"),
         B.col("share", "Quota", "bar", digits=1, help="sulle testate che hanno pubblicato almeno una copia"),
         B.col("groups", "Testi", "int", help="testi dell'agenzia usciti su almeno due testate"),
         B.col("placed", "Pubblicazioni", "int", help="testi per testate", hide_mobile=True),
         B.col("median", "Testate per testo", "num", digits=0, help="mediana", hide_mobile=True),
         B.col("max", "Massimo", "int", hide_mobile=True), B.col("fin", "Di economia", "int", hide_mobile=True)],
        rows, sort="outlets",
        note="Un testo è attribuito a un'agenzia quando almeno una delle copie ne porta la firma nell'attacco o nel campo autore. "
             "Le agenzie sono l'origine certa di una copia: per gli altri testi l'origine resta incerta."))
    ugt = set(cite_rules.UGT_SOURCES.values())
    crows = []
    seen = set()
    for c in r["cites"]:
        seen.add(c["brand"])
        crows.append({"brand": c["brand"], "ugt": {"label": "fonte di UGT", "tone": "info"} if c["brand"] in ugt else None,
                      "sites": c["sites"], "cites": c["cites"], "fin": c["cites_fin"], "top": c.get("top") or ""})
    for name in sorted(ugt - seen):                           # a source of UGT that nobody cites is a result, not a gap
        crows.append({"brand": name, "ugt": {"label": "fonte di UGT", "tone": "info"}, "sites": 0, "cites": 0, "fin": 0, "top": ""})
    out.append(B.table(
        "Testate citate come fonte dalle altre",
        [B.col("brand", "Testata"), B.col("ugt", "", "badge"), B.col("sites", "Testate che la citano", "int"),
         B.col("cites", "Citazioni", "int"), B.col("fin", "In articoli di economia", "int", hide_mobile=True),
         B.col("top", "Chi la cita di più", hide_mobile=True)],
        crows, sort="sites",
        note="Conta una citazione solo dove il titolo o l'attacco attribuiscono la notizia alla testata («secondo il Financial Times», "
             "«Reuters reported»); i testi d'agenzia firmati sono copie e non citazioni. UGT oggi dà a tutte le sue fonti lo stesso "
             "peso di credibilità (0,8): la colonna mostra quanto le altre testate le riprendono davvero."))
    orows = []
    for o in r["outlets"]:
        z = o.get("lead_z")
        timed = o.get("timed") or 0
        if z is None or timed < 20:
            lead = None
        elif z >= 2:
            lead = {"label": "prima", "tone": "good"}
        elif z <= -2:
            lead = {"label": "dopo", "tone": "warn"}
        else:
            lead = {"label": "nella media", "tone": "muted"}
        detail = []
        if timed:
            detail.append({"label": "Ordine di uscita", "text": f"prima in {fmt_num(o.get('first') or 0)} testi su {fmt_num(timed)} con l'ora dichiarata; "
                                                                 f"per caso sarebbero {fmt_num(o.get('first_expected') or 0, 1)}"})
        if o.get("comm_name"):
            detail.append({"label": "Gruppo", "text": f"{o['comm_name']} ({times(o.get('comm_size') or 0, 'testata che pubblica', 'testate che pubblicano')} gli stessi testi)"})
        if o.get("wires_used"):
            detail.append({"label": "Agenzie", "text": f"{fmt_num(o.get('wire_stories') or 0)} testi da {o['wires_used']} agenzie, soprattutto {_wire(o.get('main_wire'))}"})
        orows.append({"outlet": o.get("outlet") or o["site"], "site": o["site"], "articles": o["articles"],
                      "copy": 100 * o["copy_share"], "wire": 100 * o["wire_share"], "main": _wire(o.get("main_wire")),
                      "chain": o.get("comm_name") or "", "lead": lead, "fin": o.get("fin_articles") or 0,
                      "fin_copy": 100 * min(1.0, (o.get("fin_in_groups") or 0) / o["fin_articles"]) if o.get("fin_articles") else None,
                      "_detail": detail})
    out.append(B.table(
        "Testate: quanto di ciò che pubblicano è una copia",
        [B.col("outlet", "Testata"), B.col("site", "Sito", "mono", hide_mobile=True), B.col("articles", "Articoli", "int"),
         B.col("copy", "Copie", "bar", digits=0, max=100, help="articoli il cui testo esce anche su un'altra testata"),
         B.col("wire", "Da agenzie", "pct", digits=0, hide_mobile=True), B.col("main", "Agenzia principale", hide_mobile=True),
         B.col("chain", "Gruppo", help="testate che pubblicano gli stessi testi (comunità della rete)", hide_mobile=True),
         B.col("lead", "Esce", "badge", help="rispetto alle altre testate con lo stesso testo, dove la pagina dichiara l'ora"),
         B.col("fin", "Economia", "int", help="articoli di economia e mercati", hide_mobile=True),
         B.col("fin_copy", "Copie in economia", "pct", digits=0, hide_mobile=True)],
        orows, sort="articles", search=True, page=25,
        filter={"key": "fin", "label": "Articoli di economia e mercati, almeno", "min": 0, "max": 200, "step": 10, "default": 0, "unit": ""},
        note=f"Le prime {fmt_num(len(orows))} testate per numero di articoli, su {fmt_num(r.get('n_outlets') or len(orows))} con almeno "
             f"{r['params']['min_articles']} articoli nel periodo. "
             f"L'ora di uscita è dichiarata dalla pagina solo {il_pct(d['declared_share'], 0, 'per')} delle copie: l'ordine è calcolato solo lì, "
             "e solo se l'ordine di lettura di GDELT non lo smentisce."))
    out.append(B.text("Come leggere la scheda", [
        f"Due articoli sono copie quando portano lo stesso testo, non quando parlano dello stesso fatto: stesso titolo (tolto il nome "
        f"del sito) oppure stesso attacco. Nel periodo {il_pct(d['copy_share'])} degli articoli è una copia e un testo copiato esce in "
        f"media su {fmt_num(per_voice, 1)} testate per ogni gruppo editoriale distinto: contare le testate come conferme indipendenti "
        "gonfia il peso di una notizia.",
        f"Tra i testi usciti su almeno cinque testate, {il_pct(v['one_voice_share_5'])} resta dentro un solo gruppo di testate "
        f"(mediana: {times(v['median_sites_5'], 'testata', 'testate')}, {times(v['median_voices_5'], 'voce', 'voci')}). "
        f"La rete validata conta {times(net['nodes'], 'testata', 'testate')} in {times(net['communities'], 'gruppo', 'gruppi')}.",
    ]))
    return out


def _edges(edges: list[dict], floor: float = 0.0) -> list[dict]:
    w = B.unit([e["w"] for e in edges], floor=floor)
    return [{"s": e["s"], "t": e["t"], "w": w[i]} for i, e in enumerate(edges)]


def tab_rete(r: dict) -> list[dict]:
    d, net, wn = r["desc"], r["net"], r["wire_net"]
    out = [B.kpis([
        B.kpi("Testate collegate", net["nodes"], f"su {fmt_num(d['sites_in_groups'])} con almeno una copia"),
        B.kpi("Legami validati", net["edges"], f"su {times(net['n_pairs'], 'coppia', 'coppie')} con un testo in comune"),
        B.kpi("Gruppi di testate", net["communities"], f"modularità {fmt_num(net['modularity'], 2)}", "info"),
        B.kpi("Chiusura dei triangoli", fmt_num(net["transitivity"], 2), f"attesa a parità di gradi: {fmt_num(net['null']['transitivity_mean'], 2)}"),
    ])]
    f1 = r["fig1"]
    if f1["nodes"]:
        wires = f1["wires"]
        hubs = [n for n in f1["nodes"] if n["wire"]]
        leaves = [n for n in f1["nodes"] if not n["wire"]]
        hsize = B.unit([n.get("outlets") for n in hubs], floor=0.25)
        lsize = B.unit([n.get("s") for n in leaves])
        nodes = [{"id": n["id"], "label": _wire(n["label"]), "x": n["x"], "y": n["y"], "size": hsize[i], "group": n["group"], "show": True,
                  "title": f"{_wire(n['label'])}: testi su {times(n.get('outlets'), 'testata', 'testate')} nel periodo"} for i, n in enumerate(hubs)]
        nodes += [{"id": n["id"], "label": n.get("outlet") or n["id"], "x": n["x"], "y": n["y"], "size": 0.02 + 0.1 * lsize[i], "group": n["group"],
                   "show": False,
                   "title": f"{n['id']}: {fmt_num(n.get('s'))} testi d'agenzia da {fmt_num(n.get('k'))} agenzie"} for i, n in enumerate(leaves)]
        out.append(B.network(
            "Agenzie e testate che ne pubblicano i testi", nodes, _edges(f1["edges"]), directed=True, id="na4-wires",
            legend=[{"label": _wire(w), "group": i} for i, w in enumerate(wires) if any(n["label"] == w for n in hubs)],
            note=f"Legame orientato dall'agenzia alla testata; spessore = numero di testi; il colore di una testata è quello dell'agenzia "
                 f"che le dà più testi. Fuori dall'anello le testate servite da una sola delle agenzie disegnate, dentro quelle servite da "
                 f"più agenzie. Sono disegnate le agenzie con almeno 20 testate, le dieci testate più servite da ciascuna e quelle servite "
                 f"da almeno cinque agenzie; la rete completa ha {times(wn['outlets'], 'testata', 'testate')}, {times(wn['edges'], 'legame', 'legami')} e "
                 f"{times(wn['outlets_multi'], 'testata servita', 'testate servite')} da più di un'agenzia."))
    f3 = r["fig3"]
    if f3["nodes"]:
        size = B.unit([n.get("s") for n in f3["nodes"]])
        nodes = [{"id": n["id"], "label": n.get("outlet") or n["id"], "x": n["x"], "y": n["y"], "size": 0.04 + 0.22 * size[i], "group": n["group"],
                  "show": False, "title": f"{n['id']}: {fmt_num(n.get('s'))} testi in comune con le testate collegate"}
                 for i, n in enumerate(f3["nodes"])]
        names = {i: c for i, c in enumerate(f3["legend"])}
        caps = [{"x": c["x"], "y": c["y"], "group": c["group"],
                 "text": f"{names[c['group']]['name']} · {fmt_num(names[c['group']]['size'])}"} for c in f3.get("captions", []) if c["group"] in names]
        out.append(B.network(
            "I gruppi più grandi visti dall'interno", nodes, _edges(f3["edges"]), directed=False, id="na4-chains", captions=caps,
            note="Un riquadro per ognuno dei dieci gruppi più grandi, con il nome e il numero di testate; per ogni gruppo sono disegnate le "
                 "12 testate più collegate. Legame = le due testate pubblicano gli stessi testi più spesso di quanto accadrebbe per caso; "
                 "spessore = quota di testi in comune. Dentro un gruppo sono disegnati i quattro legami più forti di ogni testata, tra "
                 "gruppi i 150 più forti."))
    f2 = r["fig2"]
    if len(f2["nodes"]) >= 3:
        size = B.unit([n["size"] for n in f2["nodes"]])
        many = len(f2["nodes"]) > 30
        nodes = [{"id": n["id"], "label": n["label"], "x": n["x"], "y": n["y"], "size": 0.08 + 0.92 * size[i], "group": i % 10,
                  "show": (not many) or n["size"] >= 30,
                  "title": f"{n['label']}: {times(n['size'], 'testata', 'testate')} ({n['top']})"} for i, n in enumerate(f2["nodes"])]
        out.append(B.network(
            "I gruppi tra loro", nodes, _edges(f2["edges"], floor=0.35), directed=False, id="na4-groups",
            note="Un nodo è un gruppo di almeno tre testate, grande quanto il numero di testate; un legame unisce due gruppi con testate "
                 "che pubblicano gli stessi testi, spessore = numero di testi."
                 + ("" if not f2["n_alone"] else f" {cap(i_num(f2['n_big'], 'di'))} gruppi, "
                    + ("1 non ha legami con altri gruppi e non è disegnato." if f2["n_alone"] == 1
                       else f"{fmt_num(f2['n_alone'])} non hanno legami con altri gruppi e non sono disegnati."))))
    crows = [{"name": c["name"], "size": c["size"], "articles": c["articles"], "groups": c["groups"], "wire": _wire(c.get("main_wire")),
              "inside": 100 * c["inside"] if c.get("inside") is not None else None, "top": c["top"],
              "_detail": [{"label": "Siti", "text": c["top_sites"]}]} for c in r["communities"] if c["size"] >= 3]
    out.append(B.table(
        "Gruppi di testate che pubblicano gli stessi testi",
        [B.col("name", "Gruppo"), B.col("size", "Testate", "int"), B.col("articles", "Articoli", "int", hide_mobile=True),
         B.col("groups", "Copie", "int", help="presenze delle testate del gruppo in testi copiati", hide_mobile=True),
         B.col("wire", "Agenzia prevalente", hide_mobile=True),
         B.col("inside", "Legami interni", "pct", digits=0, help="quota dei testi in comune che resta dentro il gruppo"),
         B.col("top", "Testate più collegate", hide_mobile=True)],
        crows, sort="size", search=True, page=15,
        note="Comunità trovate con il metodo di Louvain sulla rete validata. Il nome è il dominio comune, se più di metà delle testate lo "
             "condivide, altrimenti la testata più collegata. Sono catene editoriali, reti di stazioni radio e tv, circuiti di siti locali."))
    srows = [{"title": s["title"], "day": s["day"], "wire": _wire(s.get("wire")), "sites": s["n_sites"], "voices": s["voices"],
              "ratio": s["n_sites"] / max(1, s["voices"]), "fin": {"label": "economia", "tone": "info"} if s.get("fin") else None,
              "lang": s.get("lang")} for s in r["stories"]]
    out.append(B.table(
        "Testi più ripresi: testate e voci indipendenti",
        [B.col("title", "Titolo"), B.col("day", "Giorno", "date", hide_mobile=True), B.col("wire", "Agenzia", hide_mobile=True),
         B.col("sites", "Testate", "int"), B.col("voices", "Voci", "int", help="gruppi di testate distinti che lo pubblicano"),
         B.col("ratio", "Testate per voce", "num", digits=1, hide_mobile=True), B.col("fin", "", "badge"),
         B.col("lang", "Lingua", hide_mobile=True)],
        srows, sort="voices", page=15, search=True,
        note="Una voce è un gruppo di testate (o una testata fuori dai gruppi): 200 stazioni della stessa rete che pubblicano lo stesso "
             "testo sono una voce sola."))
    return out


def tab_verifica(r: dict, hand: dict | None) -> list[dict]:
    d, net, nl, wn = r["desc"], r["net"], r["null_links"], r["wire_net"]
    variants = r["variants"]
    rhos = [v["rho_sites"] for v in variants if v.get("rho_sites") is not None]
    out: list[dict] = []
    k = []
    if hand and hand.get("precision"):
        p = hand["precision"]
        k.append(B.kpi("Copie giuste nel controllo a mano", f"{p['members_same']} su {p['members_checked']}",
                       f"{p['groups']} gruppi estratti a caso e letti; {p['groups_all_same']} senza errori",
                       "good" if p["members_same"] >= 0.9 * p["members_checked"] else "bad"))
    if hand and hand.get("recall"):
        q = hand["recall"]
        k.append(B.kpi("Copie trovate", f"{q['pairs_found']} su {q['pairs_same']}",
                       f"cercate con una regola più larga e lette; in più {q['rewrites']} riscrittura non trovata e {q['uncertain']} coppie dubbie",
                       "good" if q["pairs_found"] >= 0.9 * (q["pairs_same"] + q["rewrites"] + q["uncertain"]) else "warn"))
    k.append(B.kpi("Legami validati per caso", nl["links"], f"con le appartenenze rimescolate; osservati {fmt_num(net['edges'])}",
                   "good" if nl["links"] <= 0.01 * net["edges"] else "bad"))
    if rhos:
        k.append(B.kpi("Stabilità della classifica", fmt_num(min(rhos), 2), "correlazione per ranghi più bassa tra le varianti provate",
                       "good" if min(rhos) >= 0.8 else "warn"))
    out.append(B.kpis(k))
    if not hand:
        out.append(B.notice("Il controllo a mano dei gruppi non è ancora stato registrato.", "warn"))
    out.append(B.table("Dati del periodo", [B.col("what", "Voce"), B.col("value", "Valore", "mono", align="right")], [
        {"what": "Giorni analizzati", "value": f"{len(d['days'])} ({_slashed(d['days'][0])} – {_slashed(d['days'][-1])})"},
        {"what": "Testate (siti) con articoli in inglese o italiano", "value": fmt_num(d["sites"])},
        {"what": "Articoli", "value": fmt_num(d["articles"])},
        {"what": "Testi usciti su almeno due testate (gruppi di copie)", "value": fmt_num(d["groups"])},
        {"what": "Presenze di una testata in un gruppo", "value": fmt_num(d["memberships"])},
        {"what": "Testate per gruppo: mediana, 90° e 99° percentile, massimo",
         "value": f"{fmt_num(d['size_median'])} · {fmt_num(d['size_p90'])} · {fmt_num(d['size_p99'])} · {fmt_num(d['size_max'])}"},
        {"what": "Gruppi con la firma di un'agenzia", "value": f"{fmt_num(d['groups_signed'])} ({fmt_pct(d['groups_signed'] / max(1, d['groups']))})"},
        {"what": "Gruppi in italiano", "value": fmt_num(d["groups_it"])},
        {"what": "Gruppi di economia e mercati", "value": fmt_num(d["groups_fin"])},
        {"what": "Copie con l'ora dichiarata dalla pagina", "value": fmt_pct(d["declared_share"])},
        {"what": "Rete agenzia-testata: nodi, legami, peso totale", "value": f"{fmt_num(wn['nodes'])} · {fmt_num(wn['edges'])} · {fmt_num(wn['weight'])}"},
        {"what": "Rete testata-testata validata: nodi, legami, densità",
         "value": f"{fmt_num(net['nodes'])} · {fmt_num(net['edges'])} · {fmt_num(net['density'], 4)}"},
        {"what": "Grado: medio, mediano, 90° percentile, massimo",
         "value": f"{fmt_num(net['mean_degree'], 1)} · {fmt_num(net['degree_median'])} · {fmt_num(net['degree_p90'])} · {fmt_num(net['degree_max'])}"},
        {"what": "Componenti connesse e quota della maggiore", "value": f"{fmt_num(net['components'])} · {fmt_pct(net['giant_share'])}"},
        {"what": "Distanza media nella componente maggiore", "value": fmt_num(net.get("mean_distance"), 2)},
        {"what": "Assortatività per grado", "value": fmt_num(net["assortativity"], 2)},
        {"what": "Nucleo più interno (k-core)", "value": fmt_num(net["max_core"])},
    ], sortable=False))
    out.append(B.table(
        "Prova sui legami, per ampiezza del gruppo",
        [B.col("label", "Testate nel gruppo"), B.col("groups", "Gruppi", "int"), B.col("pairs", "Coppie osservate", "int"),
         B.col("valid", "Legami validati", "int"), B.col("share", "Quota", "pct", digits=1)],
        [{"label": c["label"], "groups": c["groups"], "pairs": c.get("pairs") or 0, "valid": c.get("valid") or 0,
          "share": 100 * (c.get("valid") or 0) / c["pairs"] if c.get("pairs") else None} for c in net["classes"]],
        sortable=False,
        note=f"Per ogni coppia di testate si calcola la probabilità di avere per caso almeno tanti testi in comune (distribuzione "
             f"ipergeometrica, dentro ogni classe di ampiezza). Il legame è tenuto se la probabilità è sotto {fmt_num(r['params']['alpha'], 2)} diviso "
             f"per il numero di confronti possibili ({fmt_num(net['n_tests'])}). Con la soglia meno severa del tasso di falsi positivi i legami "
             f"sarebbero {fmt_num(net['n_fdr'])}."))
    nu = net["null"]
    out.append(B.table(
        "Confronto con il caso",
        [B.col("what", "Misura"), B.col("obs", "Osservato", "mono", align="right"), B.col("exp", "Atteso per caso", "mono", align="right")],
        [{"what": "Legami validati, con le appartenenze rimescolate tra i gruppi dello stesso giorno",
          "obs": fmt_num(net["edges"]), "exp": fmt_num(nl["links"])},
         {"what": f"Chiusura dei triangoli, contro {nu['n']} reti con gli stessi gradi", "obs": fmt_num(net["transitivity"], 3),
          "exp": f"{fmt_num(nu['transitivity_mean'], 3)} ± {fmt_num(nu['transitivity_sd'], 3)}"},
         {"what": f"Modularità (legami non pesati), contro {nu['n']} reti con gli stessi gradi", "obs": fmt_num(nu["modularity_obs"], 3),
          "exp": f"{fmt_num(nu['modularity_mean'], 3)} ± {fmt_num(nu['modularity_sd'], 3)}"}],
        sortable=False,
        note="Il rimescolamento conserva l'ampiezza di ogni gruppo e il numero di gruppi di ogni testata: è il modello nullo della prova."))
    vrows = [{"label": v["label"], "groups": v["groups"], "links": v["links"], "rho": v.get("rho_sites"), "rho_w": v.get("rho_wires"),
              "top": 100 * v["top100"] if v.get("top100") is not None else None,
              "kept": 100 * v["links_kept"] if v.get("links_kept") is not None else None, "nmi": v.get("nmi")} for v in variants]
    f = r["fdr"]
    vrows.append({"label": "soglia meno severa (tasso di falsi positivi)", "groups": d["groups"], "links": f["links"], "rho": None, "rho_w": None,
                  "top": None, "kept": 100.0, "nmi": f.get("nmi")})
    out.append(B.table(
        "Robustezza: cosa cambia se cambia la regola",
        [B.col("label", "Variante"), B.col("groups", "Gruppi", "int", hide_mobile=True), B.col("links", "Legami", "int", hide_mobile=True),
         B.col("rho", "Classifica testate", "num", digits=2, help="correlazione per ranghi del numero di copie per testata con la regola di riferimento"),
         B.col("rho_w", "Classifica agenzie", "num", digits=2, help="correlazione per ranghi delle testate raggiunte da ogni agenzia"),
         B.col("top", "Prime 100 in comune", "pct", digits=0, hide_mobile=True),
         B.col("kept", "Legami confermati", "pct", digits=0, help="legami della rete di riferimento presenti anche nella variante"),
         B.col("nmi", "Gruppi uguali", "num", digits=2, help="informazione mutua normalizzata tra le due divisioni in gruppi (1 = identiche)")],
        vrows, sortable=False,
        note="Regola di riferimento: stesso titolo oppure stesso attacco; contano le copie lette fino a 12 ore dopo la fine del giorno in cui "
             "il testo è uscito. Nella riga delle due metà "
             "del periodo il confronto è tra la prima e la seconda metà dei giorni."))
    a = r["algorithms"]
    out.append(B.table(
        "Gruppi con altri metodi",
        [B.col("m", "Metodo"), B.col("n", "Gruppi", "int"), B.col("nmi", "Accordo con Louvain", "num", digits=2)],
        [{"m": "Louvain (riferimento)", "n": a["louvain"], "nmi": 1.0}, {"m": "Infomap", "n": a.get("infomap"), "nmi": a.get("infomap_nmi")},
         {"m": "Propagazione delle etichette", "n": a.get("label_prop"), "nmi": a.get("label_prop_nmi")}], sortable=False))
    if hand and hand.get("precision", {}).get("classes"):
        out.append(B.table(
            f"Controllo a mano {il_day(hand.get('day'), 'di')}: i gruppi letti",
            [B.col("label", "Testate nel gruppo"), B.col("groups", "Gruppi letti", "int"), B.col("checked", "Articoli confrontati col primo", "int"),
             B.col("same", "Stesso testo", "int"), B.col("share", "Quota", "pct", digits=0)],
            [{"label": c["label"], "groups": c["groups"], "checked": c["checked"], "same": c["same"],
              "share": 100 * c["same"] / c["checked"] if c["checked"] else None} for c in hand["precision"]["classes"]],
            sortable=False, note=" ".join(x for x in (hand.get("note"), READER) if x)))
    if hand and hand.get("cases"):
        out.append(B.table(
            "Controllo a mano: i casi che contano",
            [B.col("what", "Caso"), B.col("verdict", "Esito", "badge")],
            [{"what": c["what"], "verdict": {"label": c["verdict"], "tone": c.get("tone") or "info"},
              "_detail": [{"label": "Nota", "text": c["note"]}] if c.get("note") else []} for c in hand["cases"]],
            sortable=False))
    out.append(B.text("Definizioni", [
        "Nodi: testate (un sito è una testata) e agenzie di stampa. Legame agenzia-testata, orientato: la testata ha pubblicato un testo "
        "dell'agenzia; peso = numero di testi. Legame testata-testata, non orientato: le due testate hanno pubblicato lo stesso testo; "
        "peso = numero di testi in comune, tenuto solo se supera la prova.",
        "Pulizia: solo articoli in inglese e italiano; un titolo conta se ha almeno cinque parole dopo aver tolto il nome del sito; un "
        "attacco conta dalle prime 14 parole dopo firma e luogo; un attacco ripetuto sotto tre o più titoli diversi dello stesso sito è una "
        "descrizione del sito e viene ignorato; per ogni testata conta il primo articolo del gruppo.",
        "Limiti: GDELT non legge le testate a pagamento (Financial Times, Wall Street Journal, Bloomberg), che compaiono solo come citazioni; "
        "dell'articolo sono disponibili titolo e attacco, non il testo intero; l'ora di uscita manca per più di metà delle copie, quindi "
        "la direzione è certa solo per i testi d'agenzia.",
        "Fonti. Elenchi degli articoli di The GDELT Project (www.gdeltproject.org), file GAL: di ogni articolo titolo, attacco, sito, lingua e "
        "ora. La scheda Copie usa invece le notizie raccolte dalla UGT.",
    ]))
    return out


def publish(days: list[str]) -> None:
    r = read_json(config.work("na4") / "outlets_r.json")
    if not r:
        raise StepError("risultati dell'analisi di rete non trovati")
    hand = read_json(config.RESULTS / "na4" / "handcheck.json")
    B.write_tab("na4", "fonti", tab_fonti(r), data_through=days[-1])
    B.write_tab("na4", "rete", tab_rete(r), data_through=days[-1])
    B.write_tab("na4", "verifica", tab_verifica(r, hand), data_through=days[-1])


def main() -> None:
    t = now()
    out = days_dir()
    ready = ready_days(t)
    done = {d for d in ready if (out / f"{d}.meta.json").exists()}
    todo = [d for d in ready if d not in done]
    if not done:
        todo = todo[-FIRST_RUN_DAYS:]                       # first run: one week, the history grows week by week
    else:
        todo = [d for d in todo if d > min(done)]          # never before the first analysed day
    todo = todo[:MAX_DAYS_PER_RUN]
    failed: list[str] = []
    for d in todo:                                          # oldest first: each day leaves to the next the files they share
        drop_raw(shift(d, -1))
        try:
            m = process_day(d)
            log(f"{d}: {m['articles_lang']} articoli in inglese e italiano, {m['groups']} gruppi di copie, {m['seconds']} s")
        except StepError as e:
            log(f"{d}: giornata non conteggiata ({e})")
            failed.append(f"{d} ({e})")
    keep = set(ready)
    for p in out.iterdir():                                 # tables older than the window
        if p.name[:10] not in keep:
            p.unlink()
    drop_raw(ready[-1])                                     # the last day and its look-ahead stay for the next run
    days = sorted(d for d in ready if (out / f"{d}.meta.json").exists())
    if not days:
        raise StepError("nessuna giornata di GDELT disponibile")
    write_json(config.work("na4") / "outlets_days.json", {"days": days, "metas": [read_json(out / f"{d}.meta.json") for d in days]})

    log(f"analisi della rete su {len(days)} giorni ({days[0]} - {days[-1]})")
    rscript.run("analisi della rete delle testate", "na4_outlets.R", config.work("na4"))
    publish(days)
    warnings = [f"giornate non conteggiate: {'; '.join(failed)}"] if failed else []
    finish(STEP, f"rete delle testate su {times(len(days), 'giorno', 'giorni')} di GDELT", data_through=days[-1], warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
