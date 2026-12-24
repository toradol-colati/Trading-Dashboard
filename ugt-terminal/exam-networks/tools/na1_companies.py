"""Writes xn/data/ugt_companies.csv: the companies recognised in the news by UGT (worker-nlp/src/nlp/companies.py)
with the names under which they appear in the reports of the funds.

UGT writes a company the way headlines do (Costco, IBM); a fund report writes the name of the issuer (Costco
Wholesale Corp, International Business Machines Corp). The table joins the two: for every ticker of UGT, the
cleaned names (xn.na1.clean_name) that the issuer can have in a report. The names of UGT are taken as they are;
the ones in REPORT_NAMES are added by hand where the report differs. A test fails when UGT gains a company that
is not here.

    python3 tools/na1_companies.py            rewrites the table
"""
from __future__ import annotations

import ast
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xn.na1 import clean_name  # noqa: E402

WORKER = ROOT.parent / "worker-nlp" / "src" / "nlp" / "companies.py"
TABLE = ROOT / "xn" / "data" / "ugt_companies.csv"

# Names of the issuer in the reports, where they differ from the ones used in headlines. country: only for the
# names shared by different companies (xn.na1.HOMONYMS).
REPORT_NAMES: dict[str, list[str]] = {
    "AAPL": ["Apple"], "INTC": ["Intel"], "ORCL": ["Oracle"], "V": ["Visa"], "CRCL": ["Circle Internet Group", "Circle Internet"],
    "MRK": ["Merck|US"], "G": ["Assicurazioni Generali", "Generali"], "LDO": ["Leonardo"],
    "AMZN": ["Amazon.com"], "TSM": ["Taiwan Semiconductor Manufacturing"], "IBM": ["International Business Machines"],
    "CSCO": ["Cisco Systems"], "COST": ["Costco Wholesale"], "UBER": ["Uber Technologies"], "PLTR": ["Palantir Technologies"],
    "COIN": ["Coinbase Global"], "HOOD": ["Robinhood Markets"], "SPOT": ["Spotify Technology"], "MSTR": ["Strategy"],
    "TMO": ["Thermo Fisher Scientific"], "PM": ["Philip Morris International"], "VZ": ["Verizon Communications"],
    "GE": ["General Electric"], "HON": ["Honeywell International"], "BMPS": ["Banca Monte dei Paschi di Siena"],
    "CAT": ["Caterpillar"], "DE": ["Deere"], "RTX": ["RTX"], "F": ["Ford Motor"], "GM": ["General Motors"],
    "DIS": ["Walt Disney"], "C": ["Citigroup"], "META": ["Meta Platforms"], "GOOGL": ["Alphabet"], "NKE": ["Nike"],
    "MARA": ["MARA"], "ARM": ["Arm"], "TIT": ["Telecom Italia"], "QCOM": ["Qualcomm"],
}
# Names of UGT that are brands or products, not the issuer: left out of the table.
NOT_ISSUERS = {"GOOGL": {"Google", "YouTube"}, "META": {"Facebook", "Instagram", "WhatsApp"}, "AMZN": {"Amazon Web Services"},
               "JPM": {"JP Morgan", "J.P. Morgan"}, "GS": {"Goldman"}, "XOM": {"Exxon"}, "LMT": {"Lockheed"}, "RTX": {"Raytheon"},
               "BAC": {"BofA"}, "C": {"Citibank"}, "JNJ": {"J&J"}, "PG": {"P&G"}, "SMCI": {"Super Micro", "Supermicro"},
               "TSM": {"TSMC"}, "MU": {"Micron"}, "DELL": {"Dell"}, "MARA": {"Marathon Digital"}, "DE": {"John Deere"}}


# Companies whose name in a report is the same as the ticker.
NAMED_AS_TICKER = {"IBM", "SAP", "ASML", "RTX", "MARA", "ARM", "ENI", "ENEL"}


def ugt_companies(path: Path = WORKER) -> tuple[dict[str, list[str]], set[str]]:
    """(names by ticker, tickers recognised only through a pattern), read from the source without running it."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: dict[str, dict] = {}
    for node in tree.body:
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target if isinstance(node, ast.AnnAssign) else None
        if isinstance(target, ast.Name) and target.id in ("COMPANY_NAMES", "COMPANY_PATTERNS") and node.value is not None:
            found[target.id] = ast.literal_eval(node.value)
    if set(found) != {"COMPANY_NAMES", "COMPANY_PATTERNS"}:
        raise SystemExit(f"{path}: tabelle delle società non trovate")
    return found["COMPANY_NAMES"], set(found["COMPANY_PATTERNS"]) - set(found["COMPANY_NAMES"])


def rows() -> list[tuple[str, str]]:
    names, pattern_only = ugt_companies()
    out = []
    for ticker in sorted(set(names) | pattern_only):
        keys: list[str] = []
        for n in REPORT_NAMES.get(ticker, []) + [n for n in names.get(ticker, []) if n not in NOT_ISSUERS.get(ticker, ())]:
            base, _, country = n.partition("|")
            k = clean_name(base)
            if not k or k == ticker and ticker not in NAMED_AS_TICKER:
                continue                      # a ticker listed among the names (MSFT, GOOGL): never the name of an issuer
            k = f"{k}|{country}" if country else k
            if k not in keys:
                keys.append(k)
        if not keys:
            raise SystemExit(f"{ticker}: nessun nome con cui cercarla nei rendiconti (aggiungerlo a REPORT_NAMES)")
        out.append((ticker, ";".join(keys)))
    return out


def main() -> None:
    table = rows()
    with open(TABLE, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["ticker", "names"])
        w.writerows(table)
    print(f"{len(table)} società scritte in {TABLE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
