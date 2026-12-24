"""Names of companies in the title of a news item, for the companies UGT does not recognise by itself.

UGT tags about a hundred companies; a world fund holds more than a thousand. This module finds the others,
with the same rule of UGT: a missed article is better than a wrong tag.

A name of two words or more is searched as it is written, with capital initials ("Union Pacific"): in
a million financial titles the names of companies almost never appear as common phrases in small
letters. A name of one word is searched alone only when it can hardly be anything else: at least five
letters, not seen in small letters in those titles (xn/data/common_words.txt), not a surname, a place or
a market word of the lists below. Every other name of one word (Target, Williams, 3M) counts only when the
next word says that the title is about a company (shares, earnings, CEO...); a market word (Dow, News) only
in front of a legal form (Dow Inc). When two names fit the same
words, the longer wins: "Siemens Energy" is not Siemens; and a one-word name followed by the rest of another
name ("Samsung SDI", "Tencent Music", "Siemens Gamesa") is not the company. A name that is a phrase of the
language (Best Buy, New Gold) is treated like an ambiguous word.

With the list of a whole portfolio (Matcher): a name shared by several companies goes to the one much larger
than the others or to nobody, and only the companies that weigh enough are searched with one word.

Measured on the million titles of 2021-2023 collected for SMWA 2, with 230 and with 4,608 names: see
docs/na1.md (Checks of the daily part).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .na1 import display_name

WORDS = Path(__file__).resolve().parent / "data" / "common_words.txt"
# Legal forms and share classes: dropped at the end of a name. Group, Holdings and the like are kept here
# ("Booking Holdings" is a better name to search than "Booking").
LEGAL = frozenset("INC INCORPORATED CORP CORPORATION CO COMPANY LTD LIMITED PLC LLC LP SA AG NV SE SPA AB ASA OYJ AS KGAA GMBH "
                  "THE CLASS CL SERIES ADR ADS GDR REG ORD COM NPV NEW SHS SHARES".split())
LINKING = frozenset("of and the de la le du van von for & e di del della".split())
# One-word names that are also a surname or a place: never alone, only in front of a word about companies
# ("Williams shares": a person has none).
AMBIGUOUS = frozenset("""
    williams lincoln jackson ross marsh franklin jacobs edison dover corning hartford chase morgan wells carter kennedy
    johnson howard graham hess lilly deere cummins paris london boston texas phoenix aurora victoria orange sage reliance
    fortune mosaic illinois norfolk zurich mitsubishi kimberly tyson warner huntington constellation marathon monster
    phillips dominion sirius delta southwest carrier discover vertex liberty sterling summit pioneer frontier legacy
    paramount carnival eaton emerson schneider hilton marriott prudential
    vale core apple amazon oracle intel meta
    motorola powell abbott mccormick cooper miller cohen adams evans brady marcus santos celsius compass genesis
    atlas apollo pandora olympus orion kronos matador endurance ribbon spire meridian bridgewater mercantile
    peoples comstock apache aspen nextgen berkshire trinity permian chesapeake
""".split())
# Among them, the surnames and the places: ambiguous also inside a sentence of a report, where the other
# one-word names written with a capital letter (Apple, Target, Visa) can only be the company.
PERSONS_PLACES = frozenset("""
    williams lincoln jackson ross marsh franklin jacobs howard graham carter kennedy johnson morgan wells paris london
    boston texas phoenix aurora victoria orange illinois norfolk zurich kimberly warner powell cooper miller cohen adams
    evans brady marcus santos dover hartford huntington sterling summit liberty pioneer frontier legacy trinity
""".split())
# One-word names that are words of the language and, in a sentence of a report, are the company all the same
# when written with a capital letter. The other names of this kind (Block, Match, Strategy, Arm) are the
# title of a paragraph too often: in a sentence they need their legal form, as in a title.
PROSE_NAMES = frozenset("apple oracle meta visa target chase shell progressive facebook pfizer salesforce travelers snap".split())
# Among the one-word names, those that a report writes in front of the name of a product or of a division
# ("Apple App Store", "Amazon Prime Video", "Oracle Cloud"): for the others a capitalised word that follows
# makes another name ("Delta Dental", "Hess Midstream").
PROSE_BRANDS = frozenset("apple amazon oracle intel meta visa facebook sony nike ford dell ebay".split())
# Small words that tie the words of a title ("Risks Related to Reliance on Third Parties").
_SMALL = frozenset("to of on in for and the a an with by from at as or our".split())
# Words that follow a company at the start of a sentence ("Apple is our largest customer").
_AFTER_SUBJECT = frozenset("is are was were has have had accounted represented and or also remains remained continues".split())
# Countries, states, cities and regions: a name that starts with one ("Singapore Airlines", "Columbia Financial",
# "Carolina Financial") is never searched as that word alone.
GEOGRAPHY = frozenset("""
    alabama alaska arizona arkansas california carolina colorado connecticut dakota delaware florida georgia hawaii
    idaho indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi
    missouri montana nebraska nevada jersey mexico york ohio oklahoma oregon pennsylvania tennessee utah vermont
    virginia washington wisconsin wyoming columbia cambridge oxford brunswick manchester richmond lancaster
    hanover hamilton arlington charleston cincinnati cleveland dallas denver detroit houston atlanta chicago
    seattle portland pittsburgh philadelphia baltimore miami orlando tampa austin nashville memphis sacramento
    singapore tokyo osaka kyoto beijing shanghai shenzhen guangzhou hongkong taiwan korea vietnam thailand
    malaysia indonesia philippines australia sydney melbourne canada toronto montreal vancouver ontario quebec
    alberta britain england scotland ireland dublin wales france germany berlin munich frankfurt hamburg italy
    milan rome spain madrid barcelona portugal lisbon netherlands amsterdam belgium brussels switzerland geneva
    austria vienna sweden stockholm norway oslo denmark copenhagen finland helsinki poland warsaw russia moscow
    turkey istanbul greece athens israel egypt africa nigeria kenya brazil argentina chile peru colombia
    venezuela panama cuba america europe asia pacific atlantic arctic sahara siberia dubai qatar kuwait arabia
    india mumbai delhi bangalore pakistan china japan
""".split())
# One-word names that are words of the markets or of geography: "Dow stocks" and "American shares" are not a
# company. Only in front of a legal form ("Dow Inc", "News Corp").
MARKET_WORDS = frozenset("""
    dow nasdaq news global national american general united first international european pacific atlantic western
    eastern northern southern central royal imperial standard universal premier energy financial markets bank group
    holdings trust realty digital public capital equity partners china japan india swiss french german italian korean
    australian african asian canadian british deutsche banco continental commonwealth
    northwest northeast southeast midwest
""".split())
# All-capital words that are not companies.
ACRONYMS = frozenset("""
    CEO CFO COO CTO IPO ETF ETFS GDP FDA SEC ECB FED USA USD EUR GBP JPY NYSE ESG API CPI PPI PMI FOMC OPEC NATO WHO IMF
    COVID AES ICE CAT NOW ALL KEY NEW TOP BIG THE AND FOR WHY HOW EPS YOY QOQ ATH NFT DAO DEX AMM TVL KYC AML
    ASX MSCI SPX AGM PDF SBA PPC NCR DSP RPM CMS BOE FCC ISS CRISPR FTC DOJ EPA IRS CDC WTO LNG GPS DNA SUV
""".split())
# Words that, right after a name, say that the title is about a company. Verbs and words like "deal" are left
# out on purpose: in a title written with capital initials "Block Deal" is not about Block Inc.
CONTEXT = frozenset("inc corp co cos ltd plc corporation incorporated limited shares stock earnings ceo cfo dividend "
                    "shareholders stockholders".split())
# Names of two words that are also common phrases ("Which Is the Best Buy Now?", "A New Gold Rush"): as the
# one-word names above.
COMMON_PHRASES = frozenset(tuple(p.split()) for p in """
    best buy|waste management|global payments|public storage|realty income|extra space|new gold|first national|
    first bank|national bank|financial institutions|national security|natural gas|renewable energy|clean energy|
    healthcare services|information services|commercial vehicle|life time|american financial|black diamond|
    first community|gold standard|smart global|us energy|us gold|gold resource
""".replace("\n", " ").split("|"))
_HYPHEN = "\\-\u2010\u2011"                     # the hyphen and its two typographic forms, inside a character class
_NAME_GAP = re.compile(rf"[\s{_HYPHEN}&./'\u2019+]*")       # what may stand between two words of one name
# Words that follow the name proper in the name of a company: "Toyota Motor", "Abbott Laboratories".
DESCRIPTORS = frozenset("""
    laboratories pharmaceuticals pharmaceutical international energy motor motors electronics worldwide petroleum
    technology technologies holdings holding group financial industries systems solutions networks communications
    corporation enterprises brands foods stores resources therapeutics biosciences sciences semiconductor software
    platforms interactive automotive airlines cruises beverage entertainment global health healthcare insurance
    bancorp bancshares bank electric mexican grill markets
""".split())
# Listed companies whose name starts with the name of a larger one. When a fund of the portfolio holds them the
# list itself keeps them apart (the longer name wins); this table does it when no fund does.
OTHER_NAMES = {
    "samsung": frozenset("sdi sds biologics heavy securities life fire electro".split()),
    "hitachi": frozenset("construction chemical metals capital zosen".split()),
    "toyota": frozenset("industries tsusho boshoku".split()),
    "hyundai": frozenset("heavy steel engineering mobis glovis".split()),
    "lucid": frozenset("diagnostics software energy".split()),
    "tencent": frozenset({"music"}), "vodafone": frozenset({"idea"}), "siemens": frozenset({"energy"}),
    "alibaba": frozenset("health pictures".split()), "nissan": frozenset({"chemical"}), "sony": frozenset({"financial"}),
}
# Words that make a verb of the word that follows them: "Expected to Post Earnings" is not about Post Holdings.
BEFORE_A_VERB = frozenset("to will may might could would should can must".split())
# A short name that several companies of the list share goes to the one this many times larger than the others.
SHORT_NAME_RATIO = 5.0
LEGAL_NEXT = frozenset("inc corp co cos ltd plc sa ag nv company companies corporation incorporated limited".split())
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9&.'\u2019]*")
_STATE = re.compile(r"/(?:THE|[A-Z]{2})$", re.I)        # "Marriott International Inc/MD", "Home Depot Inc/The"


@lru_cache(maxsize=1)
def common_words() -> frozenset[str]:
    with open(WORDS, encoding="utf-8") as f:
        return frozenset(w.strip() for w in f if w.strip() and not w.startswith("#"))


def _norm(word: str) -> str:
    return re.sub(r"[^a-z0-9&]", "", word.lower().replace("\u2019", "'"))


def long_form(name: str) -> str:
    """Name of the issuer without the legal form: "Booking Holdings Inc" -> Booking Holdings."""
    parts = re.split(r"[\s/,]+", _STATE.sub("", re.sub(r"\s+", " ", str(name or "").replace("\u2019", "'")).strip()))
    while len(parts) > 1 and (parts[-1].upper().strip(".()-") in LEGAL or len(parts[-1].strip(".()-")) <= 1
                              or parts[-1].lower() == "and"):                # "Eli Lilly and Company" -> Eli Lilly
        parts.pop()
    if len(parts) > 1 and parts[0].upper() == "THE":
        parts = parts[1:]
    return " ".join(parts).strip(" .,&-")


def phrases(name: str) -> list[tuple[tuple[str, ...], str]]:
    """Ways to search a company in a title: (normalised words, rule). rule: "free" (the words alone are
    enough), "caps" (as free, but written in capitals), "context" (a word about companies must follow),
    "legal" (a legal form must follow: the names of the ambiguous list)."""
    return [(words, rule) for words, rule, _ in _forms(name)]


def _generic(word: str) -> bool:
    return word in common_words() or word in DESCRIPTORS or word in MARKET_WORDS or word in GEOGRAPHY


def _forms(name: str) -> list[tuple[tuple[str, ...], str, bool]]:
    """As phrases, with a mark for the form that is not the name itself but its first word alone."""
    out: dict[tuple[str, ...], tuple[str, bool]] = {}
    full = long_form(name)
    forms = [(full, False), (display_name(_STATE.sub("", str(name or "").strip())), False)]
    head = [n for n in (_norm(w) for w in re.split(rf"[\s{_HYPHEN}]+", full)) if n and n != "&"]
    if len(head) >= 2 and all(w in DESCRIPTORS for w in head[1:]):
        forms.append((re.split(rf"[\s{_HYPHEN}]+", full)[0], True))          # the name proper alone: Toyota, Abbott
    whole = None
    for form, derived in forms:
        raw = [w for w in re.split(rf"[\s{_HYPHEN}]+", form) if w]
        words = tuple(n for n in (_norm(w) for w in raw) if n and n != "&")
        if not words or words in out:
            continue
        whole = whole or words
        if len(words) >= 2:
            # the name without Group or Holdings, when what is left is made of common words only ("Renewable Energy"
            # for Renewable Energy Group), is a phrase of the language: the full name stays
            if words != whole and all(_generic(w) for w in words):
                continue
            out[words] = ("context" if words in COMMON_PHRASES else "free", derived)
            continue
        w = words[0]
        # an acronym (KLA, HSBC) is recognised when the report writes it in capitals among words that are not
        first = (full.split() or [""])[0]
        if first.isupper() and first.isalpha() and len(first) >= 3 and str(name) != str(name).upper() and _norm(first) == w:
            # ...unless the capitals spell a word of the language (SMART, EXACT) or an acronym that is something else
            out[words] = ("context" if first in ACRONYMS or w in common_words() else "caps", derived)
        elif w in DESCRIPTORS or w.upper() in LEGAL:    # "The Bancorp Inc": the word closes the names of many others
            continue
        elif len(w) >= 5 and w.isalpha() and w not in common_words() and w not in AMBIGUOUS and w not in GEOGRAPHY \
                and w not in MARKET_WORDS:
            out[words] = ("free", derived)
        elif not derived:                             # the first word alone is used only when it is distinctive
            out[words] = ("legal" if w in MARKET_WORDS else "context", derived)
    return [(words, rule, derived) for words, (rule, derived) in out.items()]


_RULE_ORDER = ["free", "caps", "context", "legal"]


def _all_forms(names: list[str]) -> list[tuple[tuple[str, ...], str, bool]]:
    """Forms of a company known under several names (the name of the report, a brand, an acronym): each once,
    the name itself before the first word of another of its names."""
    out: dict[tuple[str, ...], tuple[str, bool]] = {}
    for name in names:
        for words, rule, derived in _forms(name):
            if words not in out:
                out[words] = (rule, derived)
            else:                 # "NVIDIA Corp" asks for capitals, the brand "Nvidia" does not: the wider rule
                was, d = out[words]
                out[words] = (min(was, rule, key=_RULE_ORDER.index), d and derived)
    return [(words, rule, derived) for words, (rule, derived) in out.items()]


def _largest(keys: set[str], size: dict[str, float] | None) -> str | None:
    """The company that is SHORT_NAME_RATIO times larger than each of the others, if there is one."""
    if not size:
        return None
    ranked = sorted(keys, key=lambda k: (-size.get(k, 0.0), k))
    top, second = size.get(ranked[0], 0.0), size.get(ranked[1], 0.0)
    return ranked[0] if top > 0 and top >= SHORT_NAME_RATIO * second else None


class Matcher:
    """Finds in a title the companies of a list. companies: key -> name as written in the reports.

    size: how large each company is, in any unit (in NA 1, what the portfolio holds of it through its funds).
    A name that several companies share (Toyota Motor and Toyota Industries; Siemens of Germany and its listed
    subsidiary in India) goes to the one at least five times larger than each of the others; without sizes,
    or without such a company, it names nobody.

    short: the companies that may be searched with a name of one word (None: all). With a list as long as
    a fund on a whole market, the one-word names of small companies are those of other things more often
    than not (Powell Industries and the chairman of the Federal Reserve, Carolina Financial and the state):
    measured on a million titles, see docs/na1.md. The others are searched with their full name only."""

    def __init__(self, companies: dict[str, str | list[str]], size: dict[str, float] | None = None, short: set[str] | None = None):
        self.first: dict[str, list[tuple[tuple[str, ...], str, str]]] = {}
        self.rules: dict[str, str] = {}
        # first word of a name -> second word -> the companies whose name goes on like that
        self.second: dict[str, dict[str, set[str]]] = {}
        # names that are acronyms themselves (IBM, UPS, AWS), as written in the list
        self.acronyms: set[str] = set()
        for name in companies.values():
            for one in ([name] if isinstance(name, str) else name):
                if one.isupper() and 2 <= len(one) <= 5 and one.replace("&", "").isalnum():
                    self.acronyms.add(_norm(one))
        forms = {key: _all_forms([name] if isinstance(name, str) else list(name)) for key, name in companies.items()}
        for key, rows in forms.items():
            for words, _, derived in rows:
                if len(words) >= 2 and not derived:
                    self.second.setdefault(words[0], {}).setdefault(words[1], set()).add(key)
            if short is not None and key not in short:
                forms[key] = [r for r in rows if len(r[0]) >= 2]
        # the same words for two companies (Constellation Brands, Constellation Energy) name neither; but the
        # full name of one (Siemens) wins over the first word of another (Siemens Energy)
        owners: dict[tuple[str, ...], dict[bool, set[str]]] = {}
        for key, rows in forms.items():
            for words, _, derived in rows:
                owners.setdefault(words, {False: set(), True: set()})[derived].add(key)
        for key, rows in forms.items():
            best = "context"
            for words, rule, derived in rows:
                own, heads = owners[words][False], owners[words][True]
                rivals = heads if derived else own
                if (derived and own) or (len(rivals) > 1 and _largest(rivals, size) != key):
                    continue
                self.first.setdefault(words[0], []).append((words, rule, key))
                if rule in ("free", "caps"):
                    best = "free"
            self.rules[key] = best
        for rows in self.first.values():
            rows.sort(key=lambda r: -len(r[0]))

    def _another_name(self, key: str, word: str, follower: str, nxt: str) -> bool:
        """True when the word after a one-word name makes it the name of someone else: the second word of
        another company of the list or of the table OTHER_NAMES ("Tencent Music", "Samsung SDI"), or a
        capitalised word that is not a common one ("Siemens Gamesa", "Eaton Vance"). A word all in capitals
        says nothing: it is a product or a division ("Siemens PLM") as often as another company."""
        if nxt in OTHER_NAMES.get(word, ()):
            return True
        if nxt in CONTEXT or nxt in LINKING or nxt in LEGAL_NEXT:
            return False
        owners = self.second.get(word, {}).get(nxt)
        if owners and key not in owners:
            return True
        return follower[0].isupper() and not follower.isupper() and nxt not in common_words()

    def _plain(self, i: int, cand: str, bare: str, nxt: str, raw: list[str], spans: list[tuple[str, int, int]], text: str) -> bool:
        """In a sentence of a report: True when the one-word name at word i is the company without any word
        about companies after it. It must not be an acronym of something else, a surname, a place or a market
        word; if it is a word of the language it must be in the short list PROSE_NAMES or be an acronym of
        the list written as such (UPS, SAP); and its capital letter must not be the one of a title or of a
        longer name."""
        if bare.upper() in ACRONYMS or cand in PERSONS_PLACES or cand in GEOGRAPHY or cand in MARKET_WORDS:
            return False
        acronym = bare.isupper() and cand in self.acronyms
        if cand in common_words() and cand not in PROSE_NAMES and not acronym:
            return False

        def capital(j: int) -> bool:
            return 0 <= j < len(raw) and raw[j][0].isupper() and not (j == 0 and _norm(raw[0]) in common_words())

        def tied(a: int, b: int) -> bool:           # words a..b with nothing but one space between them
            return a >= 0 and b < len(raw) and all(text[spans[k][2]:spans[k + 1][1]] == " " for k in range(a, b))

        if i == 0 and cand in common_words():        # the first word of a sentence has a capital anyway
            return cand in PROSE_NAMES and nxt in _AFTER_SUBJECT and raw[1][0].islower()
        if i and tied(i - 1, i) and capital(i - 1):
            return False                             # "Adobe Target", "The Win Strategy": the end of a longer name
        if tied(i, i + 1) and raw[i + 1][0].isupper() and nxt not in CONTEXT and nxt not in LEGAL_NEXT \
                and not (cand in PROSE_BRANDS or acronym):
            return False                             # "Delta Dental", "Target Markets": the start of a longer name
        before = tied(i - 2, i) and raw[i - 1].lower() in _SMALL and capital(i - 2)
        after = tied(i, i + 2) and raw[i + 1].lower() in _SMALL and raw[i + 2][0].isupper()
        return not (before and after)                # "Related to Reliance on Third Parties": a title

    def recognisable(self, key: str) -> bool:
        """True when the company can be found without a word about companies after its name."""
        return self.rules.get(key) == "free"

    def find(self, title: str) -> list[str]:
        """Keys of the companies named in the title, each once, in order of appearance."""
        return list(dict.fromkeys(key for key, _, _ in self.locate(title)))

    def locate(self, title: str, prose: bool = False) -> list[tuple[str, int, int]]:
        """Every name found, with its place in the text: (key, first character, one past the last).

        prose: the text is a sentence of a report, not a title. There only names and titles of paragraphs
        are written with a capital letter, so a one-word name that in a title would need a word about
        companies after it (Apple, Target, Visa) is taken as it is when the rules of _plain allow."""
        text = str(title or "")
        spans = [(m.group(0), m.start(), m.end()) for m in _TOKEN.finditer(text)]
        raw = [t for t, _, _ in spans]
        # every word in two forms: as written, and without the possessive (Linde's -> Linde)
        norm = [(_norm(t), _norm(re.sub(r"['\u2019]s$", "", t))) for t in raw]
        found: list[tuple[str, int, int]] = []
        i = 0
        while i < len(raw):
            hit = None
            for cand in dict.fromkeys(norm[i]):
                for words, rule, key in self.first.get(cand, ()):
                    n = len(words)
                    if i + n > len(raw) or any(words[j] not in norm[i + j] for j in range(n)):
                        continue
                    if any(not (raw[i + j][0].isupper() or raw[i + j][0].isdigit()) for j in range(n) if words[j] not in LINKING):
                        continue                           # written in small letters: a common phrase, not the name
                    if any(not _NAME_GAP.fullmatch(text[spans[i + j][2]:spans[i + j + 1][1]]) for j in range(n - 1)):
                        continue                           # "RF-SMART, Global Cash Card": two names of a list, not one
                    bare = re.sub(r"['\u2019]s$", "", raw[i])
                    if rule == "caps" and (not bare.isupper() or _norm(bare) != words[0]):
                        continue                           # "GM's" is not GMS
                    before = text[spans[i][1] - 1] if spans[i][1] else " "
                    after = text[spans[i][2]:spans[i][2] + 2]
                    if n == 1 and (before in ":$" or (bare.isupper() and after[:1] == ":" and after[1:].isalnum())):
                        continue                           # a ticker (NASDAQ:IDEX, $TTM) or an exchange (ASX:NVX), not a name
                    if n == 1 and rule == "free" and bare.isupper():
                        rule = "context"                   # BARCLAYS in capitals is the name of an index, of a fund, of a ticker
                    nxt = _norm(raw[i + n]) if i + n < len(raw) else ""
                    if rule in ("context", "legal"):
                        plain = prose and rule == "context" and (n > 1 or self._plain(i, cand, bare, nxt, raw, spans, text))
                        if nxt not in (CONTEXT if rule == "context" else LEGAL_NEXT) and not plain:
                            continue
                        if rule == "context" and not prose and i and norm[i - 1][0] in BEFORE_A_VERB:
                            continue                       # in a sentence "sales to Apple" is the rule, not the exception
                    elif n == 1 and nxt and text[spans[i][2]:spans[i + 1][1]] == " " and self._another_name(key, cand, raw[i + 1], nxt):
                        continue                           # "Siemens Gamesa", "Samsung SDI": the first word of another name
                    hit = (key, n)
                    break
                if hit:
                    break
            if hit:
                end = spans[i + hit[1] - 1][2]
                while end > spans[i][1] + 1 and text[end - 1] in ".'\u2019":
                    end -= 1                               # the full stop that closes the sentence is not in the name
                found.append((hit[0], spans[i][1], end))
                i += hit[1]
            else:
                i += 1
        return found
