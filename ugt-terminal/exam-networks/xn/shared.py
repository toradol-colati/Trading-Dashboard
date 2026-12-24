"""What the common step «Notizie e posizioni» wrote, as the other steps read it.

A file that cannot be read is never taken for an empty one (no news, no positions): the step that needs
it stops and says so. The common step writes every file again at each run."""
from __future__ import annotations

import json
from typing import Any, Iterator

from . import config
from .util import StepError, read_json


def _damaged(name: str) -> StepError:
    return StepError(f"dati comuni illeggibili ({name} danneggiato): li riscrive il passo «Notizie e posizioni dalla UGT» alla prossima esecuzione")


def read(name: str) -> Any:
    """Content of a JSON file of the common step; None when it was never written."""
    try:
        return read_json(config.work("feed") / name, None)
    except ValueError:
        raise _damaged(name) from None


def table(name: str, key: str) -> list[dict]:
    """The rows under a key of a file of the common step; [] when the file was never written."""
    body = read(name)
    if body is None:
        return []
    rows = body.get(key) if isinstance(body, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise _damaged(name)
    return rows


def values(name: str, key: str) -> list:
    """A plain list under a key of a file of the common step; [] when the file was never written."""
    body = read(name)
    if body is None:
        return []
    rows = body.get(key) if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise _damaged(name)
    return rows


def rows(name: str) -> Iterator[dict]:
    """Rows of a file of the common step written one JSON object a line; none when it was never written."""
    try:
        with open(config.work("feed") / name, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("riga inattesa")
                yield row
    except FileNotFoundError:
        return
    except ValueError:                       # a line that is not JSON, or bytes that are not text
        raise _damaged(name) from None
