"""SMWA 2 - is a news item new, or has it already been around on social networks for hours?

The rule comes from the study of the history (tools/smwa2_build.py, results/smwa2/study.json and
topics.json), computed once on the public StockTwits collection and on the article list of GDELT.
Every night the step writes the three tabs. Regola and Temi are written from the package and are the
same every night. Oggi reads the news UGT collected in the last 48 hours: for each one with an asset
of the study, its type (from the first asset), the nearest topic of the study (from the words of the
title, xn/smwa2.py topic_of), what the history says of that type and of that topic, its age and the
freshness as UGT computes it, corrected for the types the study gave a correction to.
"""
from __future__ import annotations

from .. import blocks as B
from .. import news, smwa2
from .. import smwa2_pages as pages
from ..util import StepError, finish, fmt_num, iso, now, run_step

STEP = "smwa2_daily"
HOURS = 48


def todays(rows: list[dict], t, table: dict | None) -> list[dict]:
    """The news with an asset of the study, the newest first."""
    index = smwa2.topic_index(table["topics"]) if table else []
    by_id = {x["id"]: x for x in table["topics"]} if table else {}
    out = []
    for r in rows:
        title = str(r.get("title") or "").strip()
        assets = smwa2.assets_of(r.get("tickers") or [], title)
        if not title or not assets:
            continue
        k = smwa2.topic_of(title, index) if index else None
        out.append({"when": iso(r["first_seen"]), "title": title, "url": r.get("url"), "source": str(r.get("source") or ""),
                    "assets": assets[:6], "type": smwa2.asset_type(assets[0]), "topic": by_id.get(k),
                    "age": max(0.0, (t - r["first_seen"]).total_seconds() / 3600)})
    out.sort(key=lambda x: x["when"], reverse=True)
    return out


def main() -> None:
    t = now()
    s = pages.study()
    table = pages.topics()
    if s is None:
        for tab in ("oggi", "regola", "temi"):
            B.write_tab("smwa2", tab, pages.missing_blocks())
        raise StepError("manca lo studio dello storico (results/smwa2/study.json): l'immagine del servizio va ricostruita")
    through = s["period"][1]
    B.write_tab("smwa2", "regola", pages.rule_blocks(s, table), data_through=through)
    B.write_tab("smwa2", "temi", pages.topics_blocks(table, s) if table else
                [B.notice("La tabella dei temi non è nel pacchetto del servizio (results/smwa2/topics.json).", "error")], data_through=through)

    rows = news.load(days=HOURS // 24, end=t)
    items = todays(rows, t, table)
    last = max((r["first_seen"] for r in rows), default=None)
    B.write_tab("smwa2", "oggi", pages.today_blocks(s, table, items, len(rows), HOURS), data_through=iso(last)[:10] if last else None)

    rule = "nessuna correzione della freschezza" if not pages.any_correction(s) else "correzione per " + ", ".join(
        smwa2.TYPE_LABEL[k].lower() for k in smwa2.TYPES if pages.correction(s, k) > 0)
    with_topic = sum(1 for x in items if x["topic"])
    msg = (f"{'1 notizia' if len(rows) == 1 else fmt_num(len(rows)) + ' notizie'} in {HOURS} ore, {fmt_num(len(items))} su un'attività dello studio, "
           f"{fmt_num(with_topic)} con un tema; "
           f"{rule} (regola misurata {pages.until(through)})")
    warnings = [] if table else ["tabella dei temi assente dal pacchetto: la scheda Temi è vuota"]
    finish(STEP, msg, data_through=iso(last)[:10] if last else None, warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
