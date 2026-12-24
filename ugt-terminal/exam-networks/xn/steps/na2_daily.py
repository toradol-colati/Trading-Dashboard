"""NA 2 - the news of the day and the companies tied to the one in the news.

After the news are read, after the portfolio of NA 1 is opened, and whenever a file of links is uploaded
or the reports are read again:
  1. the links of the reports (step na2_links) and of the uploaded files are put together and read both
     ways: for every company, who is its customer, its supplier, its competitor, and who says so;
  2. the titles of the last week are searched for the companies of the list: with the tags of UGT for the
     companies UGT recognises, and with their names for all. A bank that a title names only as the author
     of a judgement on something else (xn.authors) is not a company of that news;
  3. for each news of the last day and each company it names: the linked companies and the share of the
     portfolio that is in them, as the step na1_daily opened it (work/na1/exposure.json);
  4. the network of the links goes to R (xn.na2_net).
Tabs Legami, Notizie, Verifica and Rete. The order of the News page of UGT is not changed: the tab Notizie
shows what the links would add.
"""
from __future__ import annotations

from datetime import timedelta

from .. import authors, blocks as B
from .. import config, funds, inputs, links, na2, na2_net, news
from .. import na2_pages as pages
from ..na1 import HOMONYMS, clean_name
from ..names import Matcher
from ..util import StepError, day as day_of, finish, fmt_num, iso, log, now, read_json, run_step

STEP = "na2_daily"
NEWS_DAYS = 7
MAX_WEEK = 40                 # rows of the table of the week
MAX_PARTNERS = 12             # linked companies kept for a row
MAX_STATEMENTS = 2            # statements shown for each linked company
# Found only through the tag of UGT: the name is a common word of the titles ("Strategy": the four recognitions
# read by hand were all something else), and the recogniser of UGT wants Saylor or MicroStrategy beside it.
TAG_ONLY = frozenset({"MSTR"})
# The companies of the list whose name another company has too (xn.na1.HOMONYMS): the country that tells them apart
# in the reports of the funds.
HOMONYM_COUNTRY = {"MRK": "US", "SIEGY": "DE"}


# ------------------------------------------------------------------------------------------
# the portfolio
# ------------------------------------------------------------------------------------------
def portfolio(universe: dict[str, tuple[str, ...]]) -> tuple[dict[str, float], bool]:
    """(share of the portfolio in each company of the list that is in it, whether there is a portfolio).

    The step na1_daily writes every company the portfolio holds, funds opened, with the names the reports
    give it. A company of the list is found by the name of its issuer (the first of its names: a brand is not
    the name of a security) or by a name UGT knows it by."""
    try:
        body = read_json(config.work("na1") / "exposure.json", None)
    except ValueError:
        body = None
    issuers = [e for e in (body or {}).get("issuers") or [] if isinstance(e, dict) and e.get("share")]
    if not issuers:
        return {}, False
    by_name: dict[str, int] = {}
    for n, e in enumerate(issuers):
        for ident in e.get("ids") or []:
            kind, _, value = str(ident).partition("|")
            if kind == "N":
                by_name.setdefault(value, n)
    ugt = funds.ugt_companies()
    out: dict[str, float] = {}
    for ticker, names in universe.items():
        found = set()
        for name in [clean_name(names[0])] + list(ugt.get(ticker, ())):
            if name in HOMONYMS:
                if ticker not in HOMONYM_COUNTRY:
                    continue
                name = f"{name}|{HOMONYM_COUNTRY[ticker]}"
            if name in by_name:
                found.add(by_name[name])
        if found:
            out[ticker] = sum(float(issuers[n]["share"]) for n in found)
    return out, True


# ------------------------------------------------------------------------------------------
# the companies of a news item
# ------------------------------------------------------------------------------------------
class Reader:
    """Finds the companies of the list in the news of UGT."""

    def __init__(self, universe: dict[str, tuple[str, ...]]):
        self.matcher = Matcher({t: list(n) for t, n in universe.items()})
        self.tagged = set(funds.ugt_companies()) & set(universe)
        self.judges = authors.judges({t: list(n) for t, n in universe.items()})

    def companies(self, article: dict) -> tuple[set[str], set[str]]:
        """(companies the news is about, judges left out).

        UGT tags a company named in the title or in the summary. For a judge only the title counts: a bank
        named in a summary is the source of a view more often than not, and the rule that tells the two
        apart was measured on titles. In the title, a judge named only as an author is left out."""
        title = str(article.get("title") or "")
        spans = [s for s in self.matcher.locate(title) if s[0] not in TAG_ONLY]
        in_title = {k for k, _, _ in spans}
        by_tag = {str(t).upper() for t in article.get("tickers") or []} & self.tagged
        left_out = authors.author_only(title, spans, self.judges) | ((by_tag & self.judges) - in_title)
        return (by_tag | in_title) - left_out, left_out


# ------------------------------------------------------------------------------------------
# the linked companies
# ------------------------------------------------------------------------------------------
def statement(s: dict, names: dict[str, str]) -> dict:
    """One statement of a link in words: what the linked company is, who says so and where."""
    link = s["link"]
    role = links.ROLE[s["role"]].capitalize()
    by = names.get(s["by"], s["by"])
    if link.get("origin") == "file":
        note = str(link.get("note") or "").strip()
        return {"label": role, "text": f"Secondo il file {link.get('file') or ''}".strip() + (f": {note}" if note else "") + ".", "url": None}
    where = f"{link.get('form') or 'bilancio'} del {link.get('filed')}"
    return {"label": role, "text": f"Secondo il bilancio di {by} ({where}): «{pages.clip(link.get('sentence') or '', link.get('named') or '')}»", "url": link.get("url")}


def linked(company: str, partners: dict[str, dict[str, list[dict]]], share: dict[str, float], names: dict[str, str], held_only: bool) -> list[dict]:
    """The companies linked to one, the ones the portfolio holds most first: ticker, name, roles (what each
    is for the company), share of the portfolio, statements."""
    out = []
    for other, said in (partners.get(company) or {}).items():
        x = share.get(other, 0.0)
        if held_only and not x > 0:
            continue
        out.append({"ticker": other, "name": names.get(other, other), "roles": links.roles(said), "share": x,
                    "statements": [statement(s, names) for s in said[:MAX_STATEMENTS]], "said": len(said)})
    out.sort(key=lambda p: (-p["share"], -p["said"], p["name"]))
    return out


def news_rows(reader: Reader, partners: dict, share: dict[str, float], has: bool, names: dict[str, str]) -> tuple[list[dict], list[dict], dict]:
    try:
        articles = news.load(days=NEWS_DAYS)
    except StepError as e:
        return [], [], {"empty": str(e)}
    if not partners:
        return [], [], {"empty": "Nessun legame ancora: servono i bilanci letti dal passo «Legami dai bilanci» o un file caricato nella scheda Legami."}
    cutoff = now() - timedelta(hours=24)
    rows: list[dict] = []
    count: dict[str, list[int]] = {}
    read = named = only_links = left_out = 0
    for a in articles:
        about, authors_only = reader.companies(a)
        with_links = sorted(k for k in about if k in partners)
        recent = a["first_seen"] >= cutoff
        for k in with_links:
            c = count.setdefault(k, [0, 0])
            c[1] += 1
            c[0] += recent
        if not recent:
            continue
        read += 1
        left_out += len(authors_only)
        named += bool(with_links)
        mine = []
        for k in with_links:
            found = linked(k, partners, share, names, has)
            if found:
                mine.append({"when": iso(a["first_seen"]), "source": news.label(a["source"]), "url": a.get("url"), "title": a["title"],
                             "company": names.get(k, k), "direct": share.get(k, 0.0), "indirect": sum(p["share"] for p in found),
                             "linked": len(found), "partners": found[:MAX_PARTNERS]})
        rows += mine
        # the portfolio holds none of the companies the news is about, and holds one linked to them
        only_links += has and bool(mine) and not any(share.get(k, 0.0) > 0 for k in about)
    rows.sort(key=lambda r: r["when"], reverse=True)         # the most recent first; with a portfolio, the largest linked share first
    if has:
        rows.sort(key=lambda r: -r["indirect"])
    week = []
    for k, c in count.items():
        mine = partners.get(k) or {}
        held = [o for o in mine if share.get(o, 0.0) > 0]
        week.append({"company": names.get(k, k), "day": c[0], "week": c[1], "links": len(mine), "held": len(held) if has else None,
                     "indirect": round(100 * sum(share[o] for o in held), 2) if has else None})
    # the most named first; with the same news, the one with more portfolio in its linked companies
    week.sort(key=lambda r: (-r["week"], -r["day"], -(r["indirect"] or 0.0), r["company"]))
    return rows, week[:MAX_WEEK], {"read": read, "named": named, "only_links": only_links, "top": max((r["indirect"] for r in rows), default=0.0),
                                    "left_out": left_out, "portfolio": has}


# ------------------------------------------------------------------------------------------
# the step
# ------------------------------------------------------------------------------------------
def main() -> None:
    universe = na2.universe()
    names = {t: pages.short_name(n) for t, n in universe.items()}
    tickers = {clean_name(n): t for t, ns in universe.items() for n in ns}
    stored = links.reports()
    extra, files = links.imported()
    every = links.all_links(stored, extra)
    partners = links.partners(every)
    try:
        summary = read_json(config.work("na2") / "summary.json", None)
    except ValueError:
        summary = None
    last = max((str(r.get("filed")) for r in stored.values() if r.get("filed")), default=None)
    versions = {"inputs_version": {"files": inputs.version("files")}}

    B.write_tab("na2", "legami", pages.links_blocks(every, stored, summary, files, names), data_through=last, extra=versions)

    share, has = portfolio(universe)
    rows, week, stats = news_rows(Reader(universe), partners, share, has, names)
    B.write_tab("na2", "notizie", pages.news_blocks(rows, week, stats), data_through=day_of(now()), extra=versions)

    measures = {}
    for name in ("check", "authors", "names"):
        try:
            measures[name] = read_json(config.RESULTS / "na2" / f"{name}.json", None)
        except ValueError:
            measures[name] = None
    try:
        study = read_json(config.work("na2") / "study.json", None)
    except ValueError:
        study = None
    B.write_tab("na2", "verifica", pages.check_blocks(measures, summary, study, names, tickers), data_through=last, extra=versions)

    net = na2_net.network(every, universe, stored)          # a failure of R stops the step here, with the other tabs written
    B.write_tab("na2", "rete", pages.network_blocks(net, names, na2_net.sectors(stored)[1]), data_through=last, extra=versions)

    companies = {x["source"] for x in every} | {x["target"] for x in every}
    if not every:
        message = "nessun legame: nessun bilancio letto e nessun file caricato"
    else:
        message = f"{pages.times(len(every), 'legame', 'legami')} tra {fmt_num(len(companies))} società"
        if stats.get("empty"):
            message += "; notizie non lette"
        else:
            message += f"; oggi {pages.times(stats['named'], 'notizia', 'notizie')} su società con legami"
            if has:
                message += f", {pages.times(stats['only_links'], 'tocca', 'toccano')} il portafoglio solo per un legame"
    warnings = [f"{f['filename']}: {f['error']}" for f in files if f["error"]]
    warnings += [f"{f['filename']}: {pages.times(len(f['refused']), 'riga scartata', 'righe scartate')}" for f in files if f["refused"]]
    if stats.get("empty") and every:
        warnings.append(stats["empty"])
    if every and net is None:
        warnings.append(f"meno di {na2_net.MIN_LINKS} legami: nessuna rete da misurare")
    log(f"legami {len(every)}, file {len(files)}, notizie con legami {stats.get('named', 0)}, righe {len(rows)}, portafoglio {'sì' if has else 'no'}")
    finish(STEP, message, data_through=day_of(now()), warnings=warnings[:20])


if __name__ == "__main__":
    run_step(STEP, main)
