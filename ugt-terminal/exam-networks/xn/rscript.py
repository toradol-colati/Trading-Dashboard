"""Runs the R scripts of the service and says why one did not finish."""
from __future__ import annotations

import subprocess

from . import config
from .util import StepError


def run(what: str, script: str, *args) -> None:
    """Runs a script of r/ and waits for it. `what` names the calculation in the message of a failure;
    the script writes its own reason in the log of the step."""
    try:
        r = subprocess.run([config.RSCRIPT, script, *[str(a) for a in args]], cwd=str(config.R_DIR))
    except FileNotFoundError:
        raise StepError(f"{what}: R non è nell'immagine del servizio ({config.RSCRIPT} non trovato)") from None
    if r.returncode < 0:
        raise StepError(f"{what}: R è stato terminato dal sistema (segnale {-r.returncode}; memoria esaurita?)")
    if r.returncode != 0:
        raise StepError(f"{what}: lo script R è fallito (codice {r.returncode}), il motivo è nel registro del passo")
