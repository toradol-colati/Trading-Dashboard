"""Hand check of the links read in the annual reports (NA 2): how often a link the rules state is true.

The rules of xn/na2.py were written reading reports. Their precision is measured on reports that were never
read while writing them, with the protocol below, fixed in this file before any sentence of the test half was
looked at (the commit that adds this file comes before the one that adds results/na2/check.json).

Reports. The annual reports of fiscal year 2020 collected in EDGAR-CORPUS (Zenodo, record 5589195, file
2020.zip: 6,955 reports already cut into their items). Of each report the items 1 (business), 1A (risk
factors), 7 (management discussion) and 8 (financial statements with their notes) are read.

Two halves. Development: the 120 large companies listed in SEEN and every other company whose CIK has an
even crc32 ("cik:" + number). Test: the 125 large companies listed in LARGE_UNSEEN and every other company
with an odd crc32. The two lists are the split of the companies known when the work began, made on the crc32
of the name used then; the companies added to xn/data/na2_universe.csv later follow the rule of the CIK. Of
the development half the links of more than 2,000 reports were drawn in samples and read while the rules
were written; of the test half not one sentence.

Sample. Two groups of reports of the test half:
  large   the companies of the universe (xn.na2.universe), recognised by the name under which they file:
          the ones UGT reads on the server
  other   600 other companies drawn at random (seed 2020) among those with at least 150,000 characters in
          the four items and no "trust" in the name (a shell or a trust of securities describes no business):
          smaller companies, to see whether the rules hold outside the reports they will be used on
From the links of each group, each link (who writes, who is named, kind) counted once: 40 links per kind drawn
at random in the first group (all of them where there are fewer), 20 per kind in the second (seed 2020).
Several links can come from one sentence (a list of customers) and then stand or fall together: the result
gives, beside the links judged, how many different sentences they come from.

Judgement. Each link is read in its sentence and is right when
  customer    the sentence says that the named company buys from the one that writes, pays it (also as a
              licensee or a partner that pays for what it receives), or is one of its customers or distributors
  supplier    the sentence says that the one that writes buys or licenses from the named company, or relies
              on it for something that company does or provides (goods, a service, a platform, a network)
  competitor  the sentence says that the one that writes, or one of its businesses, competes with the named
              company or with its products
and the name is that company (a division, a subsidiary or a brand of it count; a homonym does not). The sale
of a business, an investment, a lawsuit, the competitors or the customers of someone else, a relation that the
sentence gives as ended are wrong. A link in doubt is wrong. Nothing is changed in the rules after the sample
has been read: what is found is written in docs/na2.md and in the tab Verifica.

    python3 tools/na2_check.py links <2020.zip> <work dir> [dev]   links of the test half (or of the other one)
    python3 tools/na2_check.py sample <work dir>                    draws the sample -> sample.tsv, to be judged
    python3 tools/na2_check.py score <work dir>                     judged.tsv -> results/na2/check.json
    python3 tools/na2_check.py reports <2020.zip>                   the reports of the companies of the universe, kept as the
                                                                    step na2_links keeps them (work/na2/reports under XN_DATA):
                                                                    the pages and the network of that year, without the SEC

The work directory holds sentences of the reports and stays out of the repository; check.json keeps the
counts and, for every judged link, who wrote, who was named, the kind and the verdict, so that a verdict can
be checked again by opening the report.

Found afterwards (24 December 2026, writing the command `reports`); the protocol and the result stay as they
were. The first group is recognised by name: three of its 142 reports are of a small company with the cleaned
name of a large one (Chase Corp, Target Group Inc., American International Holdings Corp.); none of the three
states a link, so no link read or judged comes from them. One link of the first group was drawn twice, from
the two registrants of one report (United Airlines Holdings, Inc. and United Airlines, Inc. -> Boeing,
supplier, right): the links judged in that group are 107 different ones. The command `reports` takes, among
the registrants with the cleaned name of a company, the one whose full name is the one of the list.
"""
from __future__ import annotations

import csv
import json
import random
import re
import sys
import zipfile
import zlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xn import na2, names  # noqa: E402
from xn.na1 import clean_name  # noqa: E402

ITEMS = ("item_1", "item_1A", "item_7", "item_8")
SEED = 2020
OTHERS = 600                     # reports of other companies read in the test half
PER_KIND = {"large": 40, "other": 20}
RESULT = ROOT / "results" / "na2" / "check.json"
# CIK of the large companies of the first list whose reports were read while writing the rules...
SEEN = frozenset({
    2488, 4447, 6951, 8670, 12927, 14272, 18230, 21076, 21344, 21665, 26172, 27904, 29534, 31462, 32604, 35527, 37996,
    40545, 40704, 47111, 47217, 49826, 63908, 64040, 66740, 70858, 72971, 73309, 76334, 77476, 78003, 80424, 89800,
    91576, 96021, 100493, 100885, 104169, 277948, 315293, 318154, 319201, 320193, 713676, 723125, 731766, 732717,
    764478, 796343, 798354, 815097, 815556, 820313, 865752, 866787, 872589, 874766, 878927, 883241, 895728, 896159,
    896878, 899051, 909832, 916365, 927628, 935703, 946581, 1002047, 1018724, 1035002, 1035267, 1039684, 1041061,
    1045610, 1048286, 1053507, 1058090, 1060391, 1067983, 1075531, 1101239, 1108524, 1123360, 1137774, 1137789,
    1156375, 1166691, 1262039, 1300514, 1321655, 1326160, 1341439, 1370637, 1393612, 1393818, 1397187, 1403161,
    1413329, 1466258, 1467373, 1467858, 1506293, 1506307, 1510295, 1524472, 1534701, 1543151, 1551152, 1564408,
    1564708, 1585521, 1596532, 1618921, 1633917, 1707925, 1744489, 1754301, 1783180, 1792789,
})
# ...and of those of the same list that were kept aside.
LARGE_UNSEEN = frozenset({
    1800, 2969, 4962, 4977, 6201, 6281, 7084, 16918, 19617, 24741, 29905, 34088, 40533, 45012, 49071, 49196, 50863,
    51143, 55785, 56873, 59478, 60667, 62709, 64803, 68505, 75362, 80661, 86312, 87347, 92122, 92230, 92380, 93410,
    93751, 97476, 97745, 100517, 106040, 107263, 109198, 310158, 310764, 313616, 313927, 315189, 320187, 354950,
    702165, 707549, 712515, 723254, 723531, 726728, 732712, 745732, 753308, 764180, 766704, 773840, 789019, 797468,
    804328, 823768, 829224, 831259, 833444, 858877, 875045, 882095, 884887, 885725, 886982, 891103, 927653, 936468,
    1001250, 1045810, 1048911, 1050446, 1059556, 1065088, 1065280, 1071739, 1090727, 1099219, 1103982, 1121788,
    1133421, 1141391, 1163165, 1164727, 1281761, 1283699, 1300524, 1318605, 1327567, 1327811, 1364742, 1373715,
    1375365, 1393311, 1418135, 1428439, 1494877, 1535527, 1551182, 1555280, 1559720, 1561550, 1571949, 1571996,
    1585689, 1586554, 1601712, 1613103, 1637459, 1645590, 1652044, 1666700, 1682852, 1713683, 1730168, 1739940,
    1751788, 1781335,
})
_STATE = re.compile(r"\s*/[A-Z]{2,3}/?\s*$")          # "DANAHER CORP /DE/": the state the SEC adds to a name


def half(cik: int) -> str:
    if cik in SEEN:
        return "dev"
    if cik in LARGE_UNSEEN:
        return "test"
    return "test" if zlib.crc32(f"cik:{cik}".encode()) % 2 else "dev"


def reports(z: zipfile.ZipFile) -> list[dict]:
    """One row per report of the archive, read from the names of its files: <year>/<cik>_<form>_<year>_<accession>.json."""
    out = []
    for name in sorted(z.namelist()):
        m = re.fullmatch(r"\d{4}/(\d+)_(10K\w*)_\d{4}_([\d-]+)\.json", name)
        if m:
            out.append({"file": name, "cik": int(m.group(1)), "form": m.group(2), "accession": m.group(3)})
    return out


def owner(company: str, matcher: names.Matcher, by_name: dict[str, str]) -> set[str]:
    """Companies of the universe that the filer is, or carries in its name (Duke Energy Ohio): never a target."""
    plain = _STATE.sub("", company or "")
    keys = {key for key, _, _ in matcher.locate(plain)} | {key for key, _, _ in matcher.locate(f"We are {plain}.", prose=True)}
    if clean_name(plain) in by_name:
        keys.add(by_name[clean_name(plain)])
    return keys


def cmd_links(archive: str, work: Path, which: str = "test") -> None:
    universe = {t: list(n) for t, n in na2.universe().items()}
    by_name = {clean_name(n): t for t, ns in universe.items() for n in ns}
    matcher = names.Matcher(universe)
    work.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(SEED)
    with zipfile.ZipFile(archive) as z:
        rows = [r for r in reports(z) if half(r["cik"]) == which]
        rnd.shuffle(rows)                                # the order in which the other companies are drawn
        counts: Counter = Counter()
        done: set[tuple[int, str, str]] = set()          # a company with two reports in the year states a link once
        with open(work / f"links_{which}.jsonl", "w", encoding="utf-8") as out:
            for r in rows:
                d = json.loads(z.read(r["file"]))        # the name of the company is inside the file
                company = str(d.get("company") or "")
                key = by_name.get(clean_name(_STATE.sub("", company)))
                group = "large" if key else "other"
                text = "\n\n".join(str(d.get(i) or "") for i in ITEMS)
                if group == "other" and (counts["other reports"] >= OTHERS or len(text) < 150_000 or "trust" in company.lower()):
                    continue                             # enough of them; or a shell, a trust of securities: no business to describe
                counts[f"{group} reports"] += 1
                own = owner(company, matcher, by_name)
                for link in na2.links_of(text, key or f"cik:{r['cik']}", matcher):
                    if link.target in own or (r["cik"], link.target, link.kind) in done:
                        continue
                    done.add((r["cik"], link.target, link.kind))
                    counts[f"{group} {link.kind}"] += 1
                    out.write(json.dumps({"group": group, "cik": r["cik"], "company": company, "source": key or "", "target": link.target,
                                          "kind": link.kind, "named": link.named, "cue": link.cue, "sentence": link.sentence,
                                          "filed": d.get("filing_date"), "url": d.get("htm_filing_link")}) + "\n")
    (work / f"counts_{which}.json").write_text(json.dumps(dict(sorted(counts.items())), indent=1), encoding="utf-8")
    print(json.dumps(dict(sorted(counts.items()))))


def cmd_sample(work: Path, which: str = "test") -> None:
    rows = [json.loads(line) for line in open(work / f"links_{which}.jsonl", encoding="utf-8")]
    rows.sort(key=lambda r: (r["group"], r["cik"], r["target"], r["kind"]))
    rnd = random.Random(SEED)
    picked = []
    for group, n in PER_KIND.items():
        for kind in na2.KINDS:
            pool = [r for r in rows if r["group"] == group and r["kind"] == kind]
            rnd.shuffle(pool)
            picked += pool[:n]
    with open(work / f"sample_{which}.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["id", "group", "kind", "cik", "company", "target", "named", "cue", "sentence", "url"])
        for i, r in enumerate(picked, 1):
            w.writerow([i, r["group"], r["kind"], r["cik"], r["company"], r["target"], r["named"], r["cue"], r["sentence"], r["url"]])
    print(len(picked), "links to judge:", dict(Counter((r["group"], r["kind"]) for r in picked)))


def cmd_score(work: Path) -> None:
    """judged.tsv: id, verdict (1 right, 0 wrong), reason (a few words when wrong). Written by hand next to sample_test.tsv."""
    sample = {r["id"]: r for r in csv.DictReader(open(work / "sample_test.tsv", encoding="utf-8"), delimiter="\t")}
    judged = {r["id"]: r for r in csv.DictReader(open(work / "judged.tsv", encoding="utf-8"), delimiter="\t")}
    if set(sample) != set(judged):
        raise SystemExit(f"giudizi mancanti o in più: {sorted(set(sample) ^ set(judged), key=int)[:10]}")
    table: dict[str, dict[str, dict[str, int]]] = {}
    sentences: set[tuple[str, str, str]] = set()
    links = []
    for i, r in sorted(sample.items(), key=lambda kv: int(kv[0])):
        verdict = int(judged[i]["verdict"])
        if verdict not in (0, 1):
            raise SystemExit(f"giudizio {i}: {verdict}")
        cell = table.setdefault(r["group"], {}).setdefault(r["kind"], {"judged": 0, "right": 0, "sentences": 0})
        cell["judged"] += 1
        cell["right"] += verdict
        if (r["group"], r["kind"], r["sentence"]) not in sentences:
            sentences.add((r["group"], r["kind"], r["sentence"]))
            cell["sentences"] += 1
        links.append({"group": r["group"], "cik": int(r["cik"]), "company": r["company"], "target": r["target"], "kind": r["kind"],
                      "right": bool(verdict), "reason": judged[i].get("reason") or ""})
    counts = json.loads((work / "counts_test.json").read_text(encoding="utf-8"))
    RESULT.parent.mkdir(parents=True, exist_ok=True)
    RESULT.write_text(json.dumps({
        "corpus": "EDGAR-CORPUS, annual reports of fiscal year 2020 (Zenodo 5589195, 2020.zip)", "seed": SEED,
        "test_half": counts, "precision": table, "links": links}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for group, kinds in table.items():
        for kind, c in kinds.items():
            print(f"{group:6s} {kind:10s} {c['right']:3d} / {c['judged']:3d} = {c['right'] / c['judged']:.0%}   ({c['sentences']} sentences)")


_ANY_STATE = re.compile(r"\s*[/\\][A-Z]{2,3}[/\\]?\s*$")     # also with the other bar: "US BANCORP \DE\"


def plain(name: str) -> str:
    """A name with its legal form, without the State, the punctuation and the case: "Target Corp" is not "Target Group Inc."."""
    return " ".join(re.sub(r"[^A-Z0-9&]+", " ", _ANY_STATE.sub("", name or "").upper()).split())


def cmd_reports(archive: str) -> None:
    """Of every company of the universe one report of the archive, with the links the rules state in the four
    items. A report counts with at least 50,000 characters in all its items (which leaves out the amendments).
    Several registrants can carry the cleaned name of a company (the two that sign one report; a small
    company with the name of a large one): first the one whose full name is a name of the list, then the last
    filed, then the longer report."""
    from xn import links as store
    from xn.steps import na2_links as step
    from xn.util import iso, now
    universe = {t: list(n) for t, n in na2.universe().items()}
    by_name = {clean_name(n): t for t, ns in universe.items() for n in ns}
    exact = {t: {plain(n) for n in ns} for t, ns in universe.items()}
    matcher = names.Matcher(universe)
    sign = step.signature(na2.universe())
    last: dict[str, tuple] = {}
    with zipfile.ZipFile(archive) as z:
        for r in reports(z):
            d = json.loads(z.read(r["file"]))
            company = str(d.get("company") or "")
            key = by_name.get(clean_name(_ANY_STATE.sub("", company)))
            whole = sum(len(str(v or "")) for k, v in d.items() if k.startswith("item_"))
            if not key or whole < 50_000:
                continue
            order = (plain(company) in exact[key], str(d.get("filing_date") or ""), whole, -r["cik"])
            if key not in last or order > last[key][0]:
                last[key] = (order, r, d, "\n\n".join(str(d.get(i) or "") for i in ITEMS))
    n_links = 0
    for key in sorted(last):
        _, r, d, text = last[key]
        company = str(d.get("company") or "")
        own = owner(company, matcher, by_name)
        filed = str(d.get("filing_date") or "")[:10]
        found = [{"target": x.target, "kind": x.kind, "named": x.named, "cue": x.cue, "sentence": x.sentence, "since": filed}
                 for x in na2.links_of(text, key, matcher) if x.target not in own]
        n_links += len(found)
        store.save_report({"ticker": key, "cik": r["cik"], "name": company, "sic": str(d.get("sic") or ""), "sector": "", "form": str(d.get("filing_type") or "10-K"),
                           "accession": r["accession"], "filed": filed, "period": str(d.get("period_of_report") or "")[:10], "url": d.get("htm_filing_link"),
                           "signature": sign, "chars": len(text), "links": found, "read_at": iso(now())})
    print(json.dumps({"reports": len(last), "links": n_links}))


def main(argv: list[str]) -> None:
    if len(argv) == 2 and argv[0] == "reports":
        cmd_reports(argv[1])
    elif len(argv) >= 3 and argv[0] == "links":
        cmd_links(argv[1], Path(argv[2]), argv[3] if len(argv) > 3 else "test")
    elif len(argv) >= 2 and argv[0] == "sample":
        cmd_sample(Path(argv[1]), argv[2] if len(argv) > 2 else "test")
    elif len(argv) == 2 and argv[0] == "score":
        cmd_score(Path(argv[1]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
