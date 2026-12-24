"""Step used only by the tests of the scheduler (tests/test_runner.py): it is not in the list of
the service. XN_SELFTEST chooses what it does: ok, fail, wait, crash, sleep."""
from __future__ import annotations

import os
import time

from ..util import StepError, Waiting, finish, run_step

STEP = "selftest"


def main() -> None:
    mode = os.environ.get("XN_SELFTEST", "ok")
    if mode == "fail":
        raise StepError("dato mancante")
    if mode == "wait":
        raise Waiting("manca un valore da scrivere nella pagina")
    if mode == "crash":
        raise RuntimeError("guasto imprevisto")
    if mode == "sleep":
        time.sleep(60)
    finish(STEP, "prova riuscita", data_through="2026-01-02", warnings=["avviso di prova"])


if __name__ == "__main__":
    run_step(STEP, main)
