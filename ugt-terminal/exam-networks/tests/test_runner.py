"""Scheduler: when a step is due, how failures are recorded, what the status file holds."""
from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from xn import config, runner
from xn.util import iso, read_json, write_json

from .support import DataCase

UTC = timezone.utc
SELF = runner.Step("selftest", "common", "Prova", timeout=30, triggers=("positions", "step:feed"))


def at(*a) -> datetime:
    return datetime(*a, tzinfo=UTC)


class Schedule(DataCase):
    def test_daily_boundary(self):
        self.assertEqual(runner.last_boundary("daily", at(2026, 12, 24, 1, 0)), at(2026, 12, 23, 2, 30))
        self.assertEqual(runner.last_boundary("daily", at(2026, 12, 24, 2, 30)), at(2026, 12, 24, 2, 30))
        self.assertEqual(runner.next_boundary("daily", at(2026, 12, 24, 3, 0)), at(2026, 12, 25, 2, 30))

    def test_weekly_boundary_is_sunday(self):
        b = runner.last_boundary("weekly", at(2026, 12, 24, 12, 0))          # a Thursday
        self.assertEqual(b, at(2026, 12, 20, 2, 30))
        self.assertEqual(b.weekday(), 6)
        self.assertEqual(runner.last_boundary("weekly", at(2026, 12, 20, 2, 29)), at(2026, 12, 13, 2, 30))
        self.assertEqual(runner.next_boundary("weekly", at(2026, 12, 24, 12, 0)), at(2026, 12, 27, 2, 30))

    def test_due_reasons(self):
        t = at(2026, 12, 24, 12, 0)
        v = {"positions": 3, "step:feed": 5}
        self.assertEqual(runner.is_due(SELF, {}, t, v), "prima esecuzione")
        old = {"start": iso(at(2026, 12, 23, 2, 31)), "ok": True, "seen": v}
        self.assertEqual(runner.is_due(SELF, old, t, v), "esecuzione programmata")
        done = {"start": iso(at(2026, 12, 24, 2, 31)), "ok": True, "seen": dict(v)}
        self.assertIsNone(runner.is_due(SELF, done, t, v))
        self.assertEqual(runner.is_due(SELF, done, t, {"positions": 4, "step:feed": 5}), "aggiornamento di positions")
        self.assertEqual(runner.is_due(SELF, done, t, {"positions": 3, "step:feed": 6}), "aggiornamento di step:feed")

    def test_after_a_change_of_the_pages_every_step_runs_once_more(self):
        t = at(2026, 12, 24, 12, 0)
        v = {"positions": 3, "step:feed": 5, "pages": runner.PAGES_VERSION}
        before = {"start": iso(at(2026, 12, 24, 2, 31)), "end": iso(at(2026, 12, 24, 2, 33)), "ok": True, "seen": dict(v)}     # written by the service before the update
        self.assertEqual(runner.is_due(SELF, before, t, v), "nuova forma delle pagine")
        written = {"pages": runner.PAGES_VERSION, "pages_start": before["start"]}      # what a run of this version records
        self.assertIsNone(runner.is_due(SELF, dict(before, **written), t, v))
        # whatever its schedule and its last outcome: a weekly step in the middle of its week, one that only follows others,
        # one whose retries are over, one that waits for something
        for step in (runner.Step("x", "common", "Prova", lane="heavy", period="weekly"), runner.Step("y", "common", "Prova", period="after", triggers=("step:feed",))):
            for st in (before, dict(before, ok=False, fails=9), dict(before, ok=False, waits=True, fails=0)):
                self.assertEqual(runner.is_due(step, st, t, v), "nuova forma delle pagine", (step.name, st))
                self.assertNotEqual(runner.is_due(step, dict(st, **written), t, v), "nuova forma delle pagine")
        self.assertEqual(runner.is_due(SELF, {}, t, v), "prima esecuzione")                      # a new installation has nothing to rewrite
        # the older version put back for a night runs the step again and knows nothing of the form of the pages:
        # it leaves the record as it was, so the record no longer belongs to the last run
        put_back = dict(before, **written, start=iso(at(2026, 12, 25, 2, 31)), end=iso(at(2026, 12, 25, 2, 33)))
        self.assertEqual(runner.is_due(SELF, put_back, at(2026, 12, 25, 12, 0), v), "nuova forma delle pagine")
        self.assertEqual(runner.versions({})["pages"], runner.PAGES_VERSION)

    def test_a_step_that_follows_others_has_no_time_of_its_own(self):
        after = runner.Step("x", "na1", "x", lane="heavy", period="after", triggers=("step:feed",))
        t = at(2026, 12, 24, 12, 0)
        self.assertEqual(runner.is_due(after, {}, t, {"step:feed": 5}), "prima esecuzione")
        done = {"start": iso(at(2026, 12, 20, 2, 31)), "end": iso(at(2026, 12, 20, 2, 33)), "ok": True, "seen": {"step:feed": 5}}
        self.assertIsNone(runner.is_due(after, done, t, {"step:feed": 5}))                        # four nights later: still nothing to follow
        self.assertEqual(runner.is_due(after, done, t, {"step:feed": 6}), "aggiornamento di step:feed")
        failed = dict(done, ok=False, fails=1)
        self.assertIsNone(runner.is_due(after, failed, at(2026, 12, 20, 5, 0), {"step:feed": 5}))
        self.assertEqual(runner.is_due(after, failed, at(2026, 12, 20, 5, 34), {"step:feed": 5}), "nuovo tentativo")
        self.assertIsNone(runner.next_boundary("after", t))

    def test_the_test_on_prices_of_na2_starts_every_night_and_after_the_reports(self):
        # an uploaded file of links cannot start it (heavy lane, see the order below): it starts every night and decides
        # by itself whether there is something to compute, so the links of a file wait one night at most
        study = runner.BY_NAME["na2_study"]
        self.assertEqual((study.lane, study.period, study.triggers), ("heavy", "daily", ("step:na2_links",)))
        v = {"step:na2_links": 2}
        done = {"start": iso(at(2026, 12, 24, 2, 31)), "end": iso(at(2026, 12, 24, 2, 33)), "ok": True, "seen": dict(v)}
        self.assertIsNone(runner.is_due(study, done, at(2026, 12, 24, 12, 0), v))
        self.assertEqual(runner.is_due(study, done, at(2026, 12, 25, 2, 30), v), "esecuzione programmata")
        self.assertEqual(runner.is_due(study, done, at(2026, 12, 24, 12, 0), {"step:na2_links": 3}), "aggiornamento di step:na2_links")
        # while it waits for the first links (no report read, no file) it is tried again every night, without the pauses of a failure
        waiting = dict(done, ok=False, waits=True, fails=0)
        self.assertIsNone(runner.is_due(study, waiting, at(2026, 12, 24, 23, 0), v))
        self.assertEqual(runner.is_due(study, waiting, at(2026, 12, 25, 2, 30), v), "esecuzione programmata")
        self.assertEqual(runner.next_try(study, waiting, at(2026, 12, 24, 12, 0)), at(2026, 12, 25, 2, 30))
        # in its lane it comes after the reading of the reports: on the night of the weekly reading it finds the new links
        heavy = [s.name for s in runner.STEPS if s.lane == "heavy"]
        self.assertLess(heavy.index("na2_links"), heavy.index("na2_study"))

    def test_failed_step_waits_longer_each_time_then_stops(self):
        t = at(2026, 12, 24, 12, 0)
        failed = {"start": iso(at(2026, 12, 24, 11, 0)), "end": iso(at(2026, 12, 24, 11, 0)), "ok": False, "fails": 1, "seen": {}}
        self.assertEqual(runner.is_due(SELF, failed, t, {}), "nuovo tentativo")                  # 30 minutes passed
        self.assertIsNone(runner.is_due(SELF, dict(failed, fails=2), at(2026, 12, 24, 11, 59), {}))   # needs 60
        self.assertEqual(runner.is_due(SELF, dict(failed, fails=2), t, {}), "nuovo tentativo")
        self.assertIsNone(runner.is_due(SELF, dict(failed, fails=5), at(2026, 12, 24, 23, 0), {}))    # retries over
        waits = [runner.retry_wait(SELF, n) for n in range(1, 6)]
        self.assertEqual(waits, [timedelta(minutes=30), timedelta(minutes=60), timedelta(minutes=120), timedelta(minutes=240), None])
        heavy = runner.Step("x", "na4", "x", lane="heavy", period="weekly")
        self.assertEqual([runner.retry_wait(heavy, n) for n in (1, 2, 3)], [timedelta(hours=3), timedelta(hours=3), None])

    def test_a_weekly_step_that_failed_is_tried_every_night(self):
        heavy = runner.Step("x", "na4", "x", lane="heavy", period="weekly")
        failed = {"start": iso(at(2026, 12, 24, 3, 0)), "end": iso(at(2026, 12, 24, 3, 2)), "ok": False, "fails": 3, "seen": {}}   # a Thursday, retries over
        self.assertIsNone(runner.is_due(heavy, failed, at(2026, 12, 24, 23, 0), {}))
        self.assertIsNone(runner.is_due(heavy, failed, at(2026, 12, 25, 2, 29), {}))
        self.assertEqual(runner.is_due(heavy, failed, at(2026, 12, 25, 2, 30), {}), "nuovo tentativo notturno")
        again = dict(failed, start=iso(at(2026, 12, 25, 2, 30)), end=iso(at(2026, 12, 25, 2, 33)), fails=4)
        self.assertIsNone(runner.is_due(heavy, again, at(2026, 12, 25, 23, 0), {}))                # once a night
        self.assertEqual(runner.is_due(heavy, again, at(2026, 12, 26, 2, 30), {}), "nuovo tentativo notturno")
        good = dict(again, ok=True, fails=0)
        self.assertIsNone(runner.is_due(heavy, good, at(2026, 12, 26, 2, 30), {}))                 # a good one waits for its Sunday
        self.assertEqual(runner.is_due(heavy, good, at(2026, 12, 27, 2, 30), {}), "esecuzione programmata")
        light = dict(failed, fails=5)
        self.assertIsNone(runner.is_due(SELF, light, at(2026, 12, 24, 23, 0), {}))                  # a daily step: its own next night
        self.assertEqual(runner.is_due(SELF, light, at(2026, 12, 25, 2, 30), {}), "esecuzione programmata")

    def test_the_next_try_of_a_failed_step_is_said(self):
        heavy = runner.Step("x", "na4", "x", lane="heavy", period="weekly")
        t = at(2026, 12, 24, 12, 0)                                                              # a Thursday
        self.assertEqual(runner.next_try(heavy, {}, t), at(2026, 12, 27, 2, 30))
        self.assertEqual(runner.next_try(heavy, {"ok": True, "end": iso(at(2026, 12, 24, 3, 0))}, t), at(2026, 12, 27, 2, 30))
        failed = {"start": iso(at(2026, 12, 24, 11, 0)), "end": iso(at(2026, 12, 24, 11, 2)), "ok": False, "fails": 1}
        self.assertEqual(runner.next_try(heavy, failed, t), at(2026, 12, 24, 14, 2))                # three hours after the failure
        self.assertEqual(runner.next_try(heavy, dict(failed, fails=3), t), at(2026, 12, 25, 2, 30))  # retries over: the next night
        self.assertEqual(runner.next_try(heavy, failed, at(2026, 12, 24, 15, 0)), at(2026, 12, 24, 15, 0))   # overdue: now
        self.assertEqual(runner.next_try(SELF, dict(failed, fails=2), t), at(2026, 12, 24, 12, 2))  # a daily step: an hour after
        self.assertEqual(runner.next_try(SELF, dict(failed, fails=5), t), at(2026, 12, 25, 2, 30))
        after = runner.Step("x", "na1", "x", lane="heavy", period="after", triggers=("step:feed",))
        self.assertIsNone(runner.next_try(after, {"ok": True}, t))
        self.assertEqual(runner.next_try(after, failed, t), at(2026, 12, 24, 14, 2))
        self.assertIsNone(runner.next_try(after, dict(failed, fails=3), t))                        # then it follows its trigger

    def test_a_step_cut_by_a_stop_of_the_service_is_taken_up_again(self):
        t = at(2026, 12, 24, 12, 0)
        heavy = runner.Step("x", "na2", "x", lane="heavy", period="weekly", timeout=4 * 3600)
        # the machine lost power one hour into the first run: the state holds a start and nothing else
        write_json(config.DATA / "state.json", {"steps": {"x": {"start": iso(at(2026, 12, 24, 9, 0)), "seen": {}},
                                                           "y": {"start": iso(at(2026, 12, 24, 2, 31)), "end": iso(at(2026, 12, 24, 2, 40)), "ok": True}}})
        state = runner.State()
        self.assertIsNone(runner.is_due(heavy, state.step("x"), t, {}))                  # before: nothing said it had to run again
        self.assertEqual(state.mark_interrupted(), ["x"])
        st = state.step("x")
        self.assertEqual((st["ok"], st["cut"], st["fails"], st["message"]), (False, 1, 1, "interrotto dallo spegnimento del servizio"))
        self.assertEqual(runner.is_due(heavy, st, t, {}), "ripresa dopo un'interruzione")
        self.assertEqual(state.mark_interrupted(), [])                                   # the end is written: not counted twice
        self.assertNotIn("cut", state.step("y"))
        # cut again and again: twice it is taken up at once, then it waits like a failed step (a heavy one: until its next time)
        for cut, due in ((2, "ripresa dopo un'interruzione"), (3, None)):
            st["end"], st["start"] = iso(at(2026, 12, 24, 9 + cut, 0)), iso(at(2026, 12, 24, 9 + cut, 1))      # taken up, and cut again
            state.mark_interrupted()
            self.assertEqual((st["cut"], runner.is_due(heavy, st, at(2026, 12, 24, 20, 0), {})), (cut, due))
        self.assertEqual(runner.is_due(heavy, st, at(2026, 12, 27, 2, 30), {}), "esecuzione programmata")

    def test_a_step_that_reads_the_sec_runs_again_when_the_contact_appears(self):
        t = at(2026, 12, 24, 12, 0)
        reader = runner.Step("x", "na2", "x", lane="heavy", period="weekly", sec=True)
        ran_without = {"start": iso(at(2026, 12, 20, 2, 30)), "end": iso(at(2026, 12, 20, 2, 31)), "ok": False, "fails": 3, "seen": {}, "contact": False}
        self.assertIsNone(runner.is_due(reader, ran_without, t, {"sec_contact": 0}))                 # retries over, still no contact
        self.assertEqual(runner.is_due(reader, ran_without, t, {"sec_contact": 1}), "contatto per la SEC inserito")
        self.assertEqual(runner.is_due(reader, dict(ran_without, ok=True, fails=0), t, {"sec_contact": 1}), "contatto per la SEC inserito")
        good = dict(ran_without, ok=True, fails=0)
        self.assertIsNone(runner.is_due(reader, dict(good, contact=True), t, {"sec_contact": 1}))       # it already ran with it
        self.assertEqual(runner.is_due(reader, dict(ran_without, contact=True), t, {"sec_contact": 1}), "nuovo tentativo notturno")   # failed for another reason
        before = {k: v for k, v in good.items() if k != "contact"}                                      # state written before this rule
        self.assertIsNone(runner.is_due(reader, before, t, {"sec_contact": 1}))
        other = runner.Step("y", "na4", "y", lane="heavy", period="weekly")                             # a step that does not read the SEC
        self.assertIsNone(runner.is_due(other, good, t, {"sec_contact": 1}))
        self.assertEqual(sorted(s.name for s in runner.STEPS if s.sec), ["na1_funds", "na2_links"])

    def test_order_feed_before_readers_and_names_unique(self):
        names = [s.name for s in runner.STEPS]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(names[0], "feed")
        for s in runner.STEPS:
            self.assertIn(s.project, config.PROJECTS + ("common",))
            self.assertIn(s.period, ("daily", "weekly", "after"))
            if s.period == "after":
                self.assertTrue(s.triggers, s.name)                     # without something to follow it would run once and never again
            for trig in s.triggers:
                if trig.startswith("step:"):
                    self.assertIn(trig[5:], names)
                    if runner.BY_NAME[trig[5:]].lane == s.lane:        # in a lane, who reads comes after who writes
                        self.assertLess(names.index(trig[5:]), names.index(s.name), s.name)
                else:
                    self.assertIn(trig, runner.INPUT_KINDS)
                    # after a value is entered the page waits for every step that reads it: none of them may take hours
                    self.assertEqual(s.lane, "light", s.name)

    def test_every_step_has_a_module(self):
        import importlib.util
        for s in runner.STEPS:
            self.assertIsNotNone(importlib.util.find_spec(s.module), s.module)


class Tidy(DataCase):
    def test_what_a_cut_write_left_behind_is_removed_after_a_day(self):
        import time
        old = time.time() - 2 * 86400
        folder = config.DATA / "work" / "na4" / "days"
        folder.mkdir(parents=True)
        gone = [config.DATA / ".status.json.k3j2x9ab", folder / "2026-12-16.groups.csv.gz.tmp", folder / ".2026-12-16.meta.json.a_b0c1d2"]
        kept = [config.DATA / "state.json", folder / "2026-12-16.meta.json", config.DATA / ".hidden", folder / "ABCBTC-1m-2026-01-01.zip.missing",
                config.DATA / ".note.TOOLONGX9"]
        fresh = [config.DATA / ".status.json.zzzzzzzz", folder / "2026-12-24.sites.csv.gz.tmp"]      # a write in course
        for path in gone + kept + fresh:
            path.write_text("x")
        for path in gone + kept:
            os.utime(path, (old, old))
        (folder / ".dir.abcdefgh").mkdir()
        os.utime(folder / ".dir.abcdefgh", (old, old))
        self.assertEqual(runner.sweep(config.DATA), len(gone))
        self.assertEqual([p.exists() for p in gone], [False] * len(gone))
        self.assertTrue(all(p.exists() for p in kept + fresh) and (folder / ".dir.abcdefgh").is_dir())
        self.assertEqual(runner.sweep(config.DATA), 0)
        self.assertEqual(runner.sweep(config.DATA / "nothing-here"), 0)

    def test_the_temporary_name_of_an_atomic_write_is_one_the_sweep_knows(self):
        import tempfile
        fd, tmp = tempfile.mkstemp(prefix=".status.json.", dir=str(config.DATA))       # as util.write_bytes_atomic names it
        os.close(fd)
        self.assertRegex(os.path.basename(tmp), runner._LEFTOVER)

    def test_steps_that_no_longer_exist_leave_the_state(self):
        real = runner.STEPS[0].name
        write_json(config.DATA / "state.json", {"steps": {real: {"start": iso(at(2026, 12, 24, 2, 31)), "end": iso(at(2026, 12, 24, 2, 40)), "ok": True},
                                                           "na1_network": {"start": iso(at(2026, 12, 24, 0, 39)), "ok": False, "message": "No module named"},
                                                           "na2_daily": "damaged"}})
        state = runner.State()
        self.assertEqual(sorted(state.forget_removed()), ["na1_network", "na2_daily"])
        self.assertEqual(list(state.data["steps"]), [real])
        self.assertEqual(state.mark_interrupted(), [])
        state.save()
        self.assertEqual(state.forget_removed(), [])


class Names(unittest.TestCase):
    def test_a_step_named_in_a_sentence_is_named_as_in_the_list(self):
        import re
        from pathlib import Path
        titles = {s.title for s in runner.STEPS}
        root = Path(runner.__file__).parent
        quoted = set()
        for path in list(root.glob("*.py")) + list((root / "steps").glob("*.py")):
            quoted |= set(re.findall(r"pass[oi] «([^»]+)»", path.read_text(encoding="utf-8")))
        self.assertTrue(quoted)
        self.assertEqual(sorted(quoted - titles), [])


class Running(DataCase):
    def run_mode(self, mode: str, step: runner.Step = SELF) -> dict:
        state = runner.State()
        with mock.patch.dict(os.environ, {"XN_SELFTEST": mode, "XN_DATA": str(config.DATA), "XN_INPUT": str(config.INPUT)}):
            runner.run_step(step, state, "prova")
        return state.step(step.name)

    def test_success_records_message_and_counts(self):
        write_json(config.INPUT / "positions.json", {"version": 7, "items": []})
        st = self.run_mode("ok")
        self.assertTrue(st["ok"])
        self.assertEqual(st["message"], "prova riuscita")
        self.assertEqual(st["data_through"], "2026-01-02")
        self.assertEqual(st["warnings"], ["avviso di prova"])
        self.assertEqual(st["runs_ok"], 1)
        self.assertEqual(st["seen"]["positions"], 7)
        status = read_json(config.DATA / "status.json")
        self.assertEqual(status["inputs"]["positions"], 7)
        self.assertFalse(any(s["running"] for s in status["steps"]))
        self.assertEqual(len(status["steps"]), len(runner.STEPS))

    def test_a_run_records_the_form_of_the_pages_it_wrote(self):
        after = runner.Step("selftest", "common", "Prova", timeout=30, period="after", triggers=("step:feed",))
        for mode in ("ok", "fail"):                        # a run that fails is not started again for this reason: its pauses apply
            st = self.run_mode(mode, after)
            self.assertEqual(st["pages"], runner.PAGES_VERSION)
            self.assertEqual(st["pages_start"], st["start"])
            self.assertNotEqual(runner.is_due(after, st, runner.now(), runner.versions(runner.State().data)), "nuova forma delle pagine")
        old = dict(st, ok=True, fails=0)
        del old["pages"]                                   # what the service wrote before the update
        self.assertEqual(runner.is_due(after, old, runner.now(), runner.versions(runner.State().data)), "nuova forma delle pagine")

    def test_status_says_whether_a_contact_is_set_and_never_which(self):
        # period "after": no time of its own, so the test does not depend on the hour it runs at
        reader = runner.Step("selftest", "common", "Prova", timeout=30, period="after", triggers=("step:feed",), sec=True)
        with mock.patch.object(config, "SEC_USER_AGENT", ""):
            self.assertNotIn("contact", self.run_mode("ok"))                   # only the steps that read the SEC record it
            st = self.run_mode("ok", reader)
            self.assertIs(st["contact"], False)
            self.assertIs(read_json(config.DATA / "status.json")["sec_contact"], False)
            write_json(config.INPUT / "settings.json", {"version": 1, "values": {"sec_contact_email": "prova.nome@example.org"}})
            self.assertEqual(runner.versions(runner.State().data)["sec_contact"], 1)
            self.assertEqual(runner.is_due(reader, st, runner.now(), runner.versions(runner.State().data)), "contatto per la SEC inserito")
            st = self.run_mode("ok", reader)
            self.assertIs(st["contact"], True)
            self.assertIsNone(runner.is_due(reader, st, runner.now(), runner.versions(runner.State().data)))
        self.assertIs(read_json(config.DATA / "status.json")["sec_contact"], True)
        for name in ("status.json", "state.json"):
            self.assertNotIn("prova.nome", (config.DATA / name).read_text(encoding="utf-8"))
        logs = "".join(p.read_text(encoding="utf-8") for p in config.logs().glob("*.log"))
        self.assertNotIn("prova.nome", logs)

    def test_clean_failure_shows_its_reason(self):
        st = self.run_mode("fail")
        self.assertFalse(st["ok"])
        self.assertEqual(st["message"], "dato mancante")
        self.assertEqual(st["fails"], 1)

    def test_a_step_that_waits_for_something_is_not_a_failed_step(self):
        st = self.run_mode("fail")
        self.assertEqual((st["waits"], st["fails"]), (False, 1))
        st = self.run_mode("wait")
        self.assertEqual((st["ok"], st["waits"], st["fails"], st["message"]), (False, True, 0, "manca un valore da scrivere nella pagina"))
        status = {s["name"]: s for s in read_json(config.DATA / "status.json")["steps"]}
        self.assertTrue(all(s["waits"] is False for s in status.values()))        # the step of the test is not in the list of the service
        end = runner.parse_ts(st["end"])
        v = runner.versions(runner.State().data)
        self.assertEqual(runner.is_due(SELF, st, runner.next_boundary("daily", end), v), "esecuzione programmata")
        self.assertEqual(runner.is_due(SELF, st, end, dict(v, positions=v.get("positions", 0) + 1)), "aggiornamento di positions")
        self.assertEqual(runner.next_try(SELF, st, end), runner.next_boundary("daily", end))
        st = self.run_mode("ok")
        self.assertEqual((st["ok"], st["waits"]), (True, False))

    def test_waiting_is_not_retried_after_a_pause(self):
        t = at(2026, 12, 24, 12, 0)
        waiting = {"start": iso(at(2026, 12, 24, 3, 0)), "end": iso(at(2026, 12, 24, 3, 0)), "ok": False, "waits": True, "fails": 0, "seen": {}}
        self.assertIsNone(runner.is_due(SELF, waiting, t, {}))                                    # nine hours later: a failed step would be tried
        self.assertEqual(runner.is_due(SELF, dict(waiting, waits=False, fails=1), t, {}), "nuovo tentativo")
        heavy = runner.Step("x", "na2", "x", lane="heavy", period="weekly", sec=True)
        held = dict(waiting, contact=False)
        self.assertIsNone(runner.is_due(heavy, held, at(2026, 12, 26, 3, 0), {"sec_contact": 0}))  # two nights later: still waiting
        self.assertEqual(runner.is_due(heavy, held, at(2026, 12, 26, 3, 0), {"sec_contact": 1}), "contatto per la SEC inserito")
        self.assertEqual(runner.next_try(heavy, held, t), at(2026, 12, 27, 2, 30))

    def test_a_waiting_step_cut_by_a_power_loss_is_a_cut_step(self):
        state = runner.State()
        st = state.step("selftest")
        st.update(start=iso(at(2026, 12, 24, 3, 0)), end=iso(at(2026, 12, 24, 2, 0)), ok=False, waits=True, fails=0)
        self.assertEqual(state.mark_interrupted(), ["selftest"])
        self.assertEqual((st["waits"], st["cut"], st["fails"]), (False, 1, 1))

    def test_a_crash_is_said_with_its_cause(self):
        st = self.run_mode("crash")
        self.assertFalse(st["ok"])
        self.assertEqual(st["message"], "errore inatteso (RuntimeError: guasto imprevisto); i dettagli sono nel registro del passo")
        self.assertIn("Traceback", (config.logs() / "selftest.log").read_text(encoding="utf-8"))

    def test_timeout_kills_the_step(self):
        quick = runner.Step("selftest", "common", "Prova", timeout=1)
        st = self.run_mode("sleep", quick)
        self.assertFalse(st["ok"])
        self.assertIn("tempo massimo superato", st["message"])
        self.assertLess(st["seconds"], 20)

    def test_a_stop_of_the_service_is_not_a_failure_of_the_step(self):
        runner._stop.set()
        try:
            st = self.run_mode("sleep")
        finally:
            runner._stop.clear()
        self.assertEqual((st["ok"], st["cut"], st["message"]), (False, 1, "interrotto dall'arresto del servizio"))
        self.assertEqual(runner.is_due(SELF, st, runner.now(), runner.versions(runner.State().data)), "ripresa dopo un'interruzione")
        st = self.run_mode("fail")                                   # a failure of its own: no more taken up at once
        self.assertEqual(st["cut"], 0)
        self.assertIsNone(runner.is_due(SELF, st, runner.now(), runner.versions(runner.State().data)))
        self.assertEqual(self.run_mode("ok")["cut"], 0)

    def test_a_disk_that_takes_no_write_is_said_in_words_and_stops_nothing(self):
        import errno
        full = OSError(errno.ENOSPC, "No space left on device")
        self.assertEqual(runner.service_error(full), "scrittura sul disco del server non riuscita (spazio esaurito): il passo non è partito")
        self.assertEqual(runner.service_error(RuntimeError("altro")), "errore del servizio: altro")
        # a manual run goes on to the next steps and ends with a failure, without a trace of the program
        with mock.patch.object(runner.State, "save", side_effect=full), mock.patch.object(runner, "BY_NAME", {"selftest": SELF}):
            self.assertEqual(runner.once(["selftest", "selftest"]), 1)

    def test_a_typed_list_in_an_odd_shape_never_stops_the_service(self):
        state = runner.State()
        for body in ('{"version": "abc"}', '{"version": null}', "[1, 2]", '{"version": 3, "items": [{"symb', "", '{"version": {"a": 1}}'):
            (config.INPUT / "positions.json").write_text(body)
            self.assertEqual(runner.versions(state.data)["positions"], 0, body)
        (config.INPUT / "positions.json").write_text('{"version": 4, "items": []}')
        self.assertEqual(runner.versions(state.data)["positions"], 4)

    def test_the_status_lists_what_each_step_follows(self):
        self.run_mode("ok")
        steps = {s["name"]: s for s in read_json(config.DATA / "status.json")["steps"]}
        self.assertEqual(steps["feed"]["triggers"], [])
        self.assertIn("step:feed", steps["na4_copies"]["triggers"])
        self.assertEqual(steps["na1_study"]["triggers"], ["step:na1_daily"])

    def test_failure_keeps_previous_valid_date(self):
        self.run_mode("ok")
        st = self.run_mode("fail")
        self.assertFalse(st["ok"])
        self.assertEqual(st["data_through"], "2026-01-02")
        self.assertIsNotNone(st["last_ok"])
