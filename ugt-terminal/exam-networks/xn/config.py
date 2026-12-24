"""Paths and settings. Everything comes from the environment, so that tests and a development
machine can point the service at temporary folders.

/data   volume of the service (read-only for the API): cache/, work/, out/, logs/, state
/input  values entered by hand in the UGT page, written by the API (read-only here)
"""
import os
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("XN_DATA", "/data"))
INPUT = Path(os.environ.get("XN_INPUT", "/input"))
API = os.environ.get("XN_API", "http://api:3001").rstrip("/")
RSCRIPT = os.environ.get("XN_RSCRIPT", "Rscript")
RESULTS = APP / "results"
R_DIR = APP / "r"

# Generic client name: no personal detail leaves the server with it.
USER_AGENT = "ugt-exam-networks/1.0"
# The SEC refuses automated requests without a declared contact ("Name email"). The address is typed in
# the page (NA 1, tab Controllo) and read from the volume of the inputs by xn.http.sec_user_agent; this
# variable of the untracked .env of the server is the other way to give it. Without either, the steps
# that read the SEC stop with a clear message.
SEC_USER_AGENT = os.environ.get("SEC_USER_AGENT", "").strip()

PROJECTS = ("na1", "na2", "na3", "na4", "smwa1", "smwa2", "smwa3")


def _dir(*parts: str) -> Path:
    p = DATA.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache(source: str) -> Path:
    """Raw downloads of one source."""
    return _dir("cache", source)


def work(name: str) -> Path:
    """Intermediate tables of one project or step."""
    return _dir("work", name)


def out(project: str) -> Path:
    """Files read by the API for one project."""
    return _dir("out", project)


def logs() -> Path:
    return _dir("logs")
