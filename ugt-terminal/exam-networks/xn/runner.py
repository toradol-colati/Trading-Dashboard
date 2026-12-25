"""Scheduler of the service.

Each project is made of steps. A step is a Python module run as a separate process, with a time
limit and a log of its own: when one fails, the others go on and the page keeps showing the last
valid result of the failed one, with its date.

Two lanes run side by side. The light lane holds the daily steps and the ones that react to
a value entered by hand in the page (they start within seconds of the change). The heavy lane holds
the weekly downloads and the studies made on them, so that a long download never delays a recalculation.

Schedule: daily steps at 02:30 UTC (two hours after the exam-projects service), weekly steps
on Sunday at 02:30 UTC. A step that has never run is due at once. A step with period "after" has no
time of its own: it runs each time one of the steps or inputs it follows changes. After an update that
changes how the pages are written (PAGES_VERSION) every step runs once more, whatever its schedule.

A failed step is tried again after a pause: a daily one after 30 minutes, then 1, 2 and 4 hours;
a heavy one twice, three hours apart. When the pauses are over a daily step waits for its next night,
and a weekly one is tried once a night until it succeeds (a source down for a day must not leave a
project empty for a week).

A step can also end "waiting" (xn.util.Waiting, exit code 3): it lacks something it cannot get by
itself, such as the contact for the SEC typed in the page or the result of another step. That is not
a failure: the page says what is missing, and the step runs again at its schedule or as soon as what
it follows changes, without the pauses above.

A step that was running when the service stopped (the machine lost power, the container was
restarted) is taken up again as soon as the service is back, twice in a row at most: what it had
already downloaded is on disk. After that it waits like any failed step.

    python3 -m xn.runner                 service loop
    python3 -m xn.runner --once [steps]  run the given steps (default: all) once, in order
    python3 -m xn.runner --list          list of the steps
"""
from __future__ import annotations

import os
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import config
from .http import sec_user_agent
from .util import DISK_ERRORS, UTC, iso, log, now, parse_ts, read_json, write_json

RUN_HOUR, RUN_MINUTE = 2, 30          # UTC
WEEKLY_WEEKDAY = 6                    # Sunday (Monday is 0)
POLL_SECONDS = 15
MAX_RESUMES = 2                       # times in a row a step interrupted by a stop of the service is taken up again at once
INPUT_KINDS = ("positions", "forecasts", "candidates", "tokens", "files", "settings")
# How the pages are written. Raised when an update changes the sentences or the numbers that the steps write
# (2: numbers as the rest of UGT writes them, 1.234,5; 3: in NA 3 a scenario whose effect is under a dollar is
# one sentence and not tables of zeros, in NA 2 the test on prices says the day of its links): every step then
# runs once more at the start of the service, so that no page keeps the old form until its next night or its
# next Sunday.
PAGES_VERSION = 3


@dataclass(frozen=True)
class Step:
    name: str
    project: str                       # one of config.PROJECTS, or "common"
    title: str                         # shown in the page
    lane: str = "light"                # light | heavy
    period: str = "daily"              # daily | weekly | after (only when a trigger changes)
    timeout: int = 600                 # seconds
    triggers: tuple[str, ...] = ()     # input kinds, or "step:<name>" (a success of that step)
    sec: bool = False                  # reads the SEC: runs again as soon as the contact it lacked is typed in the page

    @property
    def module(self) -> str:
        return f"xn.steps.{self.name}"


# Order matters inside a lane: a step comes after the steps whose output it reads.
STEPS: tuple[Step, ...] = (
    Step("feed", "common", "Notizie e posizioni dalla UGT", timeout=300),
    # weekly downloads and analyses (heavy lane): they never delay a recalculation; the quicker ones first
    Step("na3_map", "na3", "Mappa dei protocolli e scenari (DefiLlama)", lane="heavy", period="weekly", timeout=2 * 3600),
    Step("na4_outlets", "na4", "Rete delle testate (GDELT)", lane="heavy", period="weekly", timeout=3 * 3600),
    # the first run reads some three hundred annual reports from the SEC (an hour or two, within its own budget of
    # time); afterwards only the reports of the year. No value entered in the page starts it: the page waits for the
    # steps that read what was entered, and this one can take hours
    Step("na2_links", "na2", "Legami dai bilanci (SEC)", lane="heavy", period="weekly", timeout=4 * 3600, sec=True),
    # daily steps and reactions to a value entered in the page (light lane)
    Step("na3_daily", "na3", "Parità delle stablecoin e posizioni", timeout=600, triggers=("positions", "step:feed", "step:na3_map")),
    Step("na4_copies", "na4", "Copie tra le notizie della UGT", timeout=600, triggers=("step:feed",)),
    Step("smwa1_daily", "smwa1", "Registro delle previsioni e punteggi", timeout=600, triggers=("forecasts",)),
    Step("smwa3_daily", "smwa3", "Archivio dei pump e segni di oggi (Binance)", timeout=1200, triggers=("tokens", "positions", "step:feed")),
    Step("smwa2_daily", "smwa2", "Notizie di oggi contro la regola misurata sullo storico", timeout=300, triggers=("step:feed",)),
    # the first run reads every report from the SEC and asks OpenFIGI for the tickers (minutes); afterwards
    # both are on disk and the step only looks for new reports
    Step("na1_funds", "na1", "Composizione dei fondi (SEC, file caricati)", timeout=1800, triggers=("positions", "candidates", "files"),
         sec=True),
    Step("na1_daily", "na1", "Portafoglio aperto, notizie e versamento", timeout=900,
         triggers=("positions", "candidates", "files", "settings", "step:feed", "step:na1_funds")),
    # after the portfolio of NA 1 (its shares), the reports and the test on prices: the four tabs of NA 2 in seconds
    Step("na2_daily", "na2", "Legami, notizie e rete", timeout=600,
         triggers=("files", "step:feed", "step:na1_daily", "step:na2_links", "step:na2_study")),
    # the network of funds follows the portfolio of the night: in the heavy lane because its first run reads
    # some seven hundred reports from the SEC (up to an hour); afterwards a couple of minutes
    Step("na1_study", "na1", "Rete dei fondi (SEC)", lane="heavy", period="after", timeout=3 * 3600, triggers=("step:na1_daily",)),
    # two years of prices of the companies of the list. Every night and after every reading of the reports: the step
    # itself keeps its result while the links (reports and uploaded files) are the same and the prices less than six
    # days old, so most nights it costs a second. No uploaded file starts it (see na2_links): its links enter the
    # test the night after
    Step("na2_study", "na2", "Legami e prezzi (Yahoo)", lane="heavy", period="daily", timeout=1800, triggers=("step:na2_links",)),
)
BY_NAME = {s.name: s for s in STEPS}


# ------------------------------------------------------------------------------------------
# schedule
# ------------------------------------------------------------------------------------------
def last_boundary(period: str, t: datetime) -> datetime:
    """Most recent scheduled time not after t."""
    b = t.astimezone(UTC).replace(hour=RUN_HOUR, minute=RUN_MINUTE, second=0, microsecond=0)
    if b > t:
        b -= timedelta(days=1)
    if period == "weekly":
        b -= timedelta(days=(b.weekday() - WEEKLY_WEEKDAY) % 7)
    return b


def next_boundary(period: str, t: datetime) -> datetime | None:
    if period == "after":
        return None
    return last_boundary(period, t) + timedelta(days=7 if period == "weekly" else 1)


def retry_wait(step: Step, fails: int) -> timedelta | None:
    """Pause before trying again a failed step; None when the retries of this period are over."""
    if step.lane == "heavy":
        return timedelta(hours=3) if fails <= 2 else None
    return timedelta(minutes=30 * 2 ** (fails - 1)) if fails <= 4 else None


def versions(state: dict) -> dict[str, int]:
    """Current version of everything a step can react to."""
    v: dict[str, int] = {}
    for kind in INPUT_KINDS:
        try:
            body = read_json(config.INPUT / f"{kind}.json", None)
            v[kind] = int(body.get("version", 0) or 0) if isinstance(body, dict) else 0
        except (ValueError, TypeError, OSError):       # unreadable: the steps that read it say so
            v[kind] = 0
    for name, st in state.get("steps", {}).items():
        v[f"step:{name}"] = int(st.get("runs_ok", 0))
    v["sec_contact"] = 1 if sec_user_agent() else 0
    v["pages"] = PAGES_VERSION
    return v


def is_due(step: Step, st: dict, t: datetime, v: dict[str, int]) -> str | None:
    """Reason why the step must run now, or None."""
    start = parse_ts(st.get("start"))
    if start is None:
        return "prima esecuzione"
    if "pages" in v and (v["pages"] > int(st.get("pages", 1)) or st.get("pages_start") != st.get("start")):
        # the last run was made before the last change of the pages, or by an older version put back for a while
        return "nuova forma delle pagine"
    if step.period != "after" and start < last_boundary(step.period, t):
        return "esecuzione programmata"
    seen = st.get("seen", {})
    changed = [k for k in step.triggers if v.get(k, 0) > int(seen.get(k, 0))]
    if changed:
        return "aggiornamento di " + ", ".join(changed)
    if step.sec and st.get("contact") is False and v.get("sec_contact"):
        return "contatto per la SEC inserito"
    if st.get("ok") is False and not st.get("waits"):   # a step that waits for something follows its schedule and its triggers
        if 0 < int(st.get("cut", 0)) <= MAX_RESUMES:
            return "ripresa dopo un'interruzione"
        wait = retry_wait(step, int(st.get("fails", 1)))
        end = parse_ts(st.get("end")) or start
        if wait is not None and t >= end + wait:
            return "nuovo tentativo"
        waits_for_contact = step.sec and st.get("contact") is False and not v.get("sec_contact")
        if step.period == "weekly" and start < last_boundary("daily", t) and not waits_for_contact:
            return "nuovo tentativo notturno"       # not a week later: a source down for a day would leave the project empty for seven
    return None


def next_try(step: Step, st: dict, t: datetime) -> datetime | None:
    """When the step is tried next: at its schedule, or sooner after a failure."""
    b = next_boundary(step.period, t)
    if st.get("ok") is not False or st.get("waits"):
        return b
    times = [b] if b is not None else []
    wait = retry_wait(step, int(st.get("fails", 1)))
    end = parse_ts(st.get("end")) or parse_ts(st.get("start"))
    if wait is not None and end is not None:
        times.append(max(end + wait, t))
    if step.period == "weekly" and not (step.sec and st.get("contact") is False and not sec_user_agent()):
        times.append(next_boundary("daily", t))
    return min(times) if times else None


# ------------------------------------------------------------------------------------------
# state
# ------------------------------------------------------------------------------------------
class State:
    def __init__(self) -> None:
        self.path = config.DATA / "state.json"
        self.lock = threading.Lock()
        try:
            self.data = read_json(self.path, None) or {}
        except ValueError as e:                    # every step runs again: what is on disk makes most of them short
            log(f"stato illeggibile, i passi ripartono da capo: {e}")
            self.data = {}
        if not isinstance(self.data, dict) or not isinstance(self.data.get("steps", {}), dict):
            log("stato in un formato inatteso, i passi ripartono da capo")
            self.data = {}
        self.data.setdefault("steps", {})
        self.running: dict[str, str] = {}          # lane -> step name
        self.started = iso(now())

    def step(self, name: str) -> dict:
        return self.data["steps"].setdefault(name, {})

    def forget_removed(self) -> list[str]:
        """Called when the service starts: drops what the state keeps about steps that no longer exist (renamed
        or removed by an update) and entries in a shape nobody wrote. Returns their names."""
        gone = [name for name, st in self.data["steps"].items() if name not in BY_NAME or not isinstance(st, dict)]
        for name in gone:
            del self.data["steps"][name]
        return gone

    def mark_interrupted(self) -> list[str]:
        """Called when the service starts: a run that began and never ended was cut by the stop of the
        service (a power cut leaves no time to write anything). It becomes a failed run with its reason,
        so that the page says it and the step is taken up again. Returns the names of the steps."""
        cut = []
        t = iso(now())
        for name, st in self.data["steps"].items():
            start, end = parse_ts(st.get("start")), parse_ts(st.get("end"))
            if start is not None and (end is None or end < start):
                st.update(ok=False, waits=False, end=t, seconds=None, message="interrotto dallo spegnimento del servizio",
                          cut=int(st.get("cut", 0)) + 1, fails=int(st.get("fails", 0)) + 1)
                cut.append(name)
        return cut

    def save(self) -> None:
        """State of the runner and the status file read by the API (both written atomically)."""
        t = now()
        write_json(self.path, self.data)
        v = versions(self.data)
        steps = []
        for s in STEPS:
            st = self.data["steps"].get(s.name, {})
            steps.append({
                "name": s.name, "project": s.project, "title": s.title, "lane": s.lane, "period": s.period,
                "running": s.name in self.running.values(),
                "start": st.get("start"), "end": st.get("end"), "ok": st.get("ok"), "seconds": st.get("seconds"),
                "waits": st.get("ok") is False and bool(st.get("waits")),
                "message": st.get("message"), "last_ok": st.get("last_ok"), "data_through": st.get("data_through"),
                "warnings": st.get("warnings", []), "seen": st.get("seen", {}), "triggers": list(s.triggers),
                "next": iso(next_try(s, st, t)),
            })
        write_json(config.DATA / "status.json", {
            "service": "exam-networks", "updated": iso(t), "started": self.started,
            "inputs": {k: v.get(k, 0) for k in INPUT_KINDS},
            "sec_contact": bool(v.get("sec_contact")),
            "steps": steps,
        })


# ------------------------------------------------------------------------------------------
# running one step
# ------------------------------------------------------------------------------------------
_children: set[subprocess.Popen] = set()
_stop = threading.Event()


def _log_file(step: Step):
    path = config.logs() / f"{step.name}.log"
    try:
        if path.stat().st_size > 1_000_000:
            os.replace(path, path.with_suffix(".log.1"))
    except FileNotFoundError:
        pass
    return open(path, "a", encoding="utf-8")


def _tail(path, n: int = 40) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 20_000))
            return f.read().decode("utf-8", "replace").splitlines()[-n:]
    except OSError:
        return []


def run_step(step: Step, state: State, reason: str) -> bool:
    result_path = config.work("_results") / f"{step.name}.json"
    try:
        result_path.unlink()
    except FileNotFoundError:
        pass
    t0 = now()
    with state.lock:
        st = state.step(step.name)
        st["start"] = iso(t0)
        v = versions(state.data)
        st["seen"] = {k: v.get(k, 0) for k in step.triggers}
        st["pages"] = v["pages"]
        st["pages_start"] = st["start"]              # an older version leaves this behind when it runs the step
        if step.sec:
            st["contact"] = bool(v.get("sec_contact"))
        state.running[step.lane] = step.name
        state.save()
    log(f"[{step.name}] inizio ({reason})")
    env = dict(os.environ, PYTHONUNBUFFERED="1", XN_STEP=step.name)
    logf = _log_file(step)
    logf.write(f"\n=== {iso(t0)} {step.name} ({reason}) ===\n")
    logf.flush()
    proc = subprocess.Popen([sys.executable, "-m", step.module], cwd=str(config.APP), stdout=logf,
                            stderr=subprocess.STDOUT, env=env, start_new_session=True,
                            preexec_fn=lambda: os.nice(10))
    _children.add(proc)
    timed_out = False
    try:
        deadline = time.monotonic() + step.timeout
        while proc.poll() is None:
            if _stop.is_set() or time.monotonic() > deadline:
                timed_out = not _stop.is_set()
                _kill(proc)
                break
            time.sleep(0.5)
        rc = proc.wait()
    finally:
        _children.discard(proc)
        logf.close()
    t1 = now()
    ok = rc == 0 and not timed_out
    waits = rc == 3 and not timed_out and not _stop.is_set()       # the step says it lacks something it cannot get by itself
    with state.lock:
        st = state.step(step.name)
        st["end"] = iso(t1)
        st["seconds"] = round((t1 - t0).total_seconds(), 1)
        st["ok"] = ok
        if ok:
            res = {}
            try:
                res = read_json(result_path, None) or {}
            except ValueError:
                pass
            st["waits"] = False
            st["message"] = res.get("message") or "eseguito"
            st["data_through"] = res.get("data_through") or st.get("data_through")
            st["warnings"] = res.get("warnings") or []
            st["last_ok"] = iso(t1)
            st["fails"] = 0
            st["cut"] = 0
            st["runs_ok"] = int(st.get("runs_ok", 0)) + 1
        else:
            st["waits"] = waits
            st["fails"] = 0 if waits else int(st.get("fails", 0)) + 1
            st["cut"] = int(st.get("cut", 0)) + 1 if _stop.is_set() else 0
            if _stop.is_set():
                st["message"] = "interrotto dall'arresto del servizio"
            elif timed_out:
                st["message"] = f"tempo massimo superato ({step.timeout // 60} min)"
            else:
                tail = _tail(config.logs() / f"{step.name}.log")
                mark = "STEP_WAITS: " if waits else "STEP_ERROR: "
                err = [ln for ln in tail if ln.startswith(mark)]
                last = next((ln for ln in reversed(tail) if ln.strip()), "")
                st["message"] = err[-1][len(mark):] if err else (
                    "terminato dal sistema (memoria esaurita?)" if rc < 0 else f"errore: {last.strip()[:200]}")
        state.running.pop(step.lane, None)
        state.save()
    log(f"[{step.name}] {'riuscito' if ok else 'in attesa' if waits else 'FALLITO'} in {st['seconds']} s: {st['message']}")
    return ok


def service_error(e: Exception) -> str:
    """What went wrong around a step (not inside it), in words for the page."""
    if isinstance(e, OSError) and e.errno in DISK_ERRORS:
        return f"scrittura sul disco del server non riuscita ({DISK_ERRORS[e.errno]}): il passo non è partito"
    return f"errore del servizio: {e}"


def _kill(proc: subprocess.Popen) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            proc.wait(timeout=10)
            return
        except subprocess.TimeoutExpired:
            continue


# ------------------------------------------------------------------------------------------
# service loop
# ------------------------------------------------------------------------------------------
def lane_loop(lane: str, state: State) -> None:
    steps = [s for s in STEPS if s.lane == lane]
    said: dict[str, str] = {}
    while not _stop.is_set():
        ran = False
        for s in steps:
            if _stop.is_set():
                break
            try:
                with state.lock:
                    reason = is_due(s, state.step(s.name), now(), versions(state.data))
            except Exception as e:          # a state or an input in a shape nobody foresaw: said once, the lane goes on
                reason = None
                if said.get(s.name) != repr(e):
                    said[s.name] = repr(e)
                    log(f"[{s.name}] errore del servizio nel decidere se eseguirlo: {e!r}")
            if reason:
                try:
                    run_step(s, state, reason)
                except Exception as e:      # the lane must survive anything a step does
                    log(f"[{s.name}] errore del servizio: {e!r}")
                    with state.lock:
                        st = state.step(s.name)
                        st.update(ok=False, end=iso(now()), message=service_error(e),
                                  fails=int(st.get("fails", 0)) + 1, cut=0)
                        state.running.pop(lane, None)
                        try:
                            state.save()
                        except Exception as e2:      # a disk that cannot be written: said in the log, tried again at the next change
                            log(f"stato non scritto: {e2!r}")
                ran = True
                break                        # re-evaluate from the top: order and triggers may have changed
        if not ran:
            _stop.wait(POLL_SECONDS)


_LEFTOVER = re.compile(r"^\..+\.[a-z0-9_]{8}$|\.tmp$")


def sweep(root, age: float = 24 * 3600) -> int:
    """Removes what a write cut by a stop or by a power loss left behind: the temporary names of the atomic
    writes (".name.xxxxxxxx") and the ".tmp" files of the steps, when older than a day. Returns how many."""
    n, limit = 0, time.time() - age
    for folder, _, files in os.walk(root):
        for name in files:
            if not _LEFTOVER.search(name):
                continue
            path = os.path.join(folder, name)
            try:
                st = os.lstat(path)
                if stat.S_ISREG(st.st_mode) and st.st_mtime < limit:
                    os.unlink(path)
                    n += 1
            except OSError:
                pass
    return n


def serve() -> None:
    state = State()
    try:
        left = sweep(config.DATA)
        if left:
            log(f"rimossi {left} file temporanei lasciati da un'interruzione")
    except Exception as e:                   # tidying up must never stop the start
        log(f"file temporanei non controllati: {e!r}")
    # a step interrupted by a restart of the container is not "running" any more: it is recorded as cut and taken up again
    with state.lock:
        gone = state.forget_removed()
        if gone:
            log("passi che non esistono più, tolti dallo stato: " + ", ".join(sorted(gone)))
        cut = state.mark_interrupted()
        try:
            state.save()
        except Exception as e:               # a disk that cannot be written must not stop the start: said, tried again every minute
            log(f"stato non scritto: {e!r}")
    if cut:
        log("passi interrotti dallo spegnimento del servizio: " + ", ".join(cut))

    def stop(signum, frame):
        log(f"arresto richiesto (segnale {signum})")
        _stop.set()
        for p in list(_children):
            _kill(p)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log(f"exam-networks avviato: {len(STEPS)} passi, dati in {config.DATA}, API {config.API}, "
        f"contatto SEC {'configurato' if sec_user_agent() else 'assente'}")
    lanes = [threading.Thread(target=lane_loop, args=(lane, state), name=lane, daemon=True) for lane in ("light", "heavy")]
    for th in lanes:
        th.start()
    while not _stop.is_set():
        _stop.wait(60)
        with state.lock:                     # keeps "updated" fresh: the page tells a stopped service
            try:
                state.save()
            except Exception as e:           # the page will say that the state is old; the lanes go on
                log(f"stato non scritto: {e!r}")
    for th in lanes:
        th.join(timeout=30)
    log("exam-networks fermo")


def once(names: list[str]) -> int:
    state = State()
    todo = [BY_NAME[n] for n in names] if names else list(STEPS)
    bad = 0
    for s in todo:
        try:
            ok = run_step(s, state, "richiesta manuale")
        except Exception as e:               # around the step, not inside it: said in one line, the next steps are tried
            log(f"[{s.name}] FALLITO: {service_error(e)}")
            ok = False
        bad += not ok
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    if "--list" in argv:
        for s in STEPS:
            print(f"{s.name:14} {s.project:7} {s.lane:6} {s.period:7} {s.timeout:6}s  {s.title}")
        return 0
    if "--once" in argv:
        names = [a for a in argv if not a.startswith("--")]
        unknown = [n for n in names if n not in BY_NAME]
        if unknown:
            print("passi sconosciuti:", ", ".join(unknown))
            return 2
        return once(names)
    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
