"""Small helpers shared by every step: time, JSON files written atomically, logging."""
from __future__ import annotations

import errno
import json
import math
import os
import sys
import tempfile
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

UTC = timezone.utc


# ------------------------------------------------------------------------------------------
# time
# ------------------------------------------------------------------------------------------
def now() -> datetime:
    return datetime.now(UTC)


def iso(t: datetime | None) -> str | None:
    """UTC instant as 2026-12-24T02:30:00Z (seconds)."""
    if t is None:
        return None
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s: Any) -> datetime | None:
    """ISO instant (with Z, an offset or nothing: nothing means UTC), or None if unreadable."""
    if isinstance(s, datetime):
        return s if s.tzinfo else s.replace(tzinfo=UTC)
    if not isinstance(s, str) or not s.strip():
        return None
    v = s.strip().replace("Z", "+00:00")
    if " " in v and "T" not in v:
        v = v.replace(" ", "T", 1)
    try:
        t = datetime.fromisoformat(v)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def day(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%d")


MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")


def _ymd(value: str | datetime | None) -> tuple[int, int, int] | None:
    if isinstance(value, datetime):
        value = day(value)
    try:
        y, m, d = (int(x) for x in str(value or "")[:10].split("-"))
        return (y, m, d) if 1 <= m <= 12 and 1 <= d <= 31 else None
    except ValueError:
        return None


def fmt_day(value: str | datetime | None) -> str:
    """A day as a sentence writes it: 2026-12-24 (or an instant of that day) as 24 dicembre 2026, the first of a
    month as 1° gennaio 2026. The tables of the page write their dates by themselves, from the ISO form: this
    is for the text around them."""
    t = _ymd(value)
    return f"{'1°' if t[2] == 1 else t[2]} {MONTHS[t[1] - 1]} {t[0]}" if t else "n.d."


def il_day(value: str | datetime | None, prep: str = "") -> str:
    """A day with the article Italian wants before it: il 24 dicembre 2026, l'8 marzo, l'11 settembre, il 1°
    gennaio; with a preposition (di, a, da, in, su): del 24, dell'8, all'11, dal 1°."""
    t = _ymd(value)
    if t is None:
        return "n.d."
    forms = _ARTICLE.get(prep)
    if forms is None:
        return f"{prep} {il_day(value)}"
    return forms[1 if t[2] in (8, 11) else 0] + fmt_day(value)


def days_back(n: int, end: datetime | None = None) -> list[str]:
    """The n calendar days (UTC) before `end`'s day, oldest first, `end`'s day excluded."""
    e = (end or now()).astimezone(UTC).date()
    return [(e - timedelta(days=k)).isoformat() for k in range(n, 0, -1)]


# ------------------------------------------------------------------------------------------
# numbers written inside sentences, as the UGT pages write them (Italian): 1.234,5
# ------------------------------------------------------------------------------------------
_ITALIAN = str.maketrans(",.", ".,")      # a point between the thousands, a comma before the decimals
NBSP = "\u00a0"                           # between a number and its unit, so that they stay on one line


def fmt_num(x: float | int | None, digits: int = 0) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n.d."
    text = f"{x:,.{digits}f}".translate(_ITALIAN)
    if text.startswith("-"):
        # the minus of the pages, and none before a zero ("-0,0" is what a tiny negative number rounds to)
        text = text[1:] if not text.strip("-0.,") else "\u2212" + text[1:]
    return text


def num_of(text: str) -> float:
    """The number written by fmt_num, read back: 1.234,5 is 1234.5."""
    return float(text.replace(".", "").replace(",", ".").replace("\u2212", "-"))


def fmt_pct(x: float | None, digits: int = 0) -> str:
    """Share in [0, 1] as a percentage."""
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n.d."
    return fmt_num(100 * x, digits) + "%"


def cap(text: str) -> str:
    """The first letter as a capital, the rest as it is."""
    return text[:1].upper() + text[1:]


def times(n: int | float, one: str, many: str) -> str:
    """A count with its noun: 1 voce, 3 voci. The noun follows the number as it is written (1,04 is written 1)."""
    text = fmt_num(n)
    return f"{text} {one if text == '1' else many}"


def _vowel(whole: str) -> bool:
    """True when a whole number written in digits is read with a vowel first: uno, otto, undici, ottanta,
    ottocento, ottomila, undicimila."""
    return whole in ("1", "11") or whole.startswith("8") or (len(whole) == 5 and whole.startswith("11"))


_ARTICLES = {"": ("i ", "gli "), "di": ("dei ", "degli "), "a": ("ai ", "agli "), "in": ("nei ", "negli "),
             "da": ("dai ", "dagli "), "su": ("sui ", "sugli ")}


def i_num(n: int, prep: str = "") -> str:
    """A count with the plural article Italian wants before it: i 58, gli 83, dei 420, degli 8, sugli 11.
    Other prepositions stay apart (tra i 42, per gli 8)."""
    text = fmt_num(n)
    kind = 1 if _vowel(text.replace(".", "")) else 0
    if prep in _ARTICLES:
        return _ARTICLES[prep][kind] + text
    return f"{prep} {_ARTICLES[''][kind]}{text}"


_ARTICLE = {"": ("il ", "l'", "lo "), "di": ("del ", "dell'", "dello "), "a": ("al ", "all'", "allo "), "in": ("nel ", "nell'", "nello "),
            "da": ("dal ", "dall'", "dallo "), "su": ("sul ", "sull'", "sullo ")}


def il_pct(x: float | None, digits: int = 0, prep: str = "") -> str:
    """Share in [0, 1] as a percentage with the article Italian wants before it: il 46%, l'8%, l'11%,
    lo 0,5%; with a preposition: nel 46%, dell'80%, allo 0,4%. Other prepositions stay apart
    (contro il 46%, per l'8%)."""
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n.d."
    text = fmt_num(abs(100 * x), digits)
    whole = text.split(",")[0].replace(".", "")
    kind = 2 if whole == "0" else 1 if _vowel(whole) else 0
    sign = "−" if x < 0 and num_of(text) != 0 else ""
    if sign:
        kind = 0                                            # "meno otto"
    if prep in _ARTICLE:
        return _ARTICLE[prep][kind] + sign + text + "%"
    return f"{prep} {_ARTICLE[''][kind]}{sign}{text}%"


def fmt_usd(x: float | int | None) -> str:
    """Dollars as the tables of the page write them: 3,05 mld $, 12,3 mln $, 45 mila $, 820 $."""
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n.d."
    a = abs(x)
    if a >= 1e9:
        body = fmt_num(x / 1e9, 2) + " mld"
    elif a >= 1e6:
        body = fmt_num(x / 1e6, 1) + " mln"
    elif a >= 1e4:
        body = fmt_num(x / 1e3) + " mila"
    else:
        body = fmt_num(x)
    return body + NBSP + "$"


# ------------------------------------------------------------------------------------------
# JSON
# ------------------------------------------------------------------------------------------
def clean(x: Any, digits: int | None = None) -> Any:
    """Makes a value safe for strict JSON: NaN and infinities become null, numpy scalars become
    Python numbers, floats are rounded to `digits` significant decimals if given."""
    if x is None or isinstance(x, (str, bool, int)):
        return x
    if isinstance(x, float):
        if not math.isfinite(x):
            return None
        return round(x, digits) if digits is not None else x
    if isinstance(x, dict):
        return {str(k): clean(v, digits) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [clean(v, digits) for v in x]
    if isinstance(x, datetime):
        return iso(x)
    if isinstance(x, Path):
        return str(x)
    item = getattr(x, "item", None)          # numpy scalar
    if callable(item):
        try:
            return clean(item(), digits)
        except (TypeError, ValueError):
            pass
    tolist = getattr(x, "tolist", None)      # numpy array
    if callable(tolist):
        return clean(tolist(), digits)
    return str(x)


def write_bytes_atomic(path: Path | str, data: bytes) -> None:
    """Readers (the API, other steps) never see a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_json(path: Path | str, obj: Any, digits: int | None = 6) -> None:
    text = json.dumps(clean(obj, digits), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    write_bytes_atomic(path, text.encode("utf-8"))


def read_json(path: Path | str, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValueError(f"file JSON illeggibile: {path} ({e})") from e


def read_kept(path: Path | str, default: Any = None) -> Any:
    """A file the service keeps only to save work (answers of a source, results that can be computed
    again). When it cannot be read it counts as absent, with a line in the log: a damaged copy must not
    stop a step at every run."""
    try:
        return read_json(path, default)
    except ValueError as e:
        log(f"file tenuto dal servizio illeggibile, sarà rifatto: {e}")
        return default


def write_jsonl(path: Path | str, rows: Iterable[dict]) -> int:
    n = 0
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(clean(r), ensure_ascii=False, allow_nan=False, separators=(",", ":")))
                f.write("\n")
                n += 1
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return n


def read_jsonl(path: Path | str) -> Iterator[dict]:
    try:
        f = open(path, "r", encoding="utf-8")
    except FileNotFoundError:
        return
    with f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


# ------------------------------------------------------------------------------------------
# log and outcome of a step
# ------------------------------------------------------------------------------------------
def log(*parts: Any) -> None:
    print(now().strftime("%H:%M:%S"), *parts, flush=True)


class StepError(Exception):
    """A failure with a message meant for the UGT page (in Italian, no stack trace needed)."""


class Waiting(StepError):
    """The step cannot work yet because something it needs has not arrived: a value typed in the page, the
    result of another step. Not a malfunction: the page says the step is waiting, and the runner tries it
    again at its schedule or when what it follows changes, not after a pause."""


# What the disk of the server answers when it cannot take a write: full, over a quota, mounted read-only, faulty.
DISK_ERRORS = {errno.ENOSPC: "spazio esaurito", errno.EDQUOT: "spazio esaurito", errno.EROFS: "disco in sola lettura",
               errno.EIO: "errore del disco"}


def disk_message(e: OSError) -> str:
    return f"scrittura sul disco del server non riuscita ({DISK_ERRORS.get(e.errno, e.strerror or type(e).__name__)}): il passo non ha salvato il suo lavoro"


def finish(step: str, message: str, data_through: str | None = None, warnings: list[str] | None = None) -> None:
    """Outcome of a successful step, read by the runner and shown in the UGT page."""
    from . import config
    write_json(config.work("_results") / f"{step}.json",
               {"message": message, "data_through": data_through, "warnings": warnings or []})
    log(f"[{step}] {message}")


def run_step(step: str, main) -> None:
    """Entry point of a step module: turns a StepError, or a source that does not answer, into a
    clean message and exit code 2 (3 for a step that is only waiting for something). A failure nobody
    foresaw leaves its trace in the log of the step and one line for the page, exit code 1."""
    from .http import HttpError
    try:
        main()
    except Waiting as e:
        print(f"STEP_WAITS: {e}", flush=True)
        sys.exit(3)
    except StepError as e:
        print(f"STEP_ERROR: {e}", flush=True)
        sys.exit(2)
    except HttpError as e:
        print(f"STEP_ERROR: lettura da una fonte non riuscita ({e})", flush=True)
        sys.exit(2)
    except Exception as e:
        if isinstance(e, OSError) and e.errno in DISK_ERRORS:
            print(f"STEP_ERROR: {disk_message(e)}", flush=True)
            sys.exit(2)
        traceback.print_exc()
        sys.stderr.flush()
        what = " ".join(str(e).split())[:160]
        print(f"STEP_ERROR: errore inatteso ({type(e).__name__}{': ' + what if what else ''}); i dettagli sono nel registro del passo", flush=True)
        sys.exit(1)
