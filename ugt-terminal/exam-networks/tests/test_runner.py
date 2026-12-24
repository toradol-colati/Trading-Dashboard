"""Scheduler: when a step is due, how failures are recorded, what the status file holds."""
from __future__ import annotations

import os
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

    def test_a_step_that_reads_the_sec_runs_again_when_the_contact_appears(self):
        t = at(2026, 12, 24, 12, 0)
        reader = runner.Step("x", "na2", "x", lane="heavy", period="weekly", sec=True)
        ran_without = {"start": iso(at(2026, 12, 20, 2, 30)), "end": iso(at(2026, 12, 20, 2, 31)), "ok": False, "fails": 3, "seen": {}, "contact": False}
        self.assertIsNone(runner.is_due(reader, ran_without, t, {"sec_contact": 0}))                 # retries over, still no contact
        self.assertEqual(runner.is_due(reader, ran_without, t, {"sec_contact": 1}), "contatto per la SEC inserito")
        self.assertEqual(runner.is_due(reader, dict(ran_without, ok=True, fails=0), t, {"sec_contact": 1}), "contatto per la SEC inserito")
        self.assertIsNone(runner.is_due(reader, dict(ran_without, contact=True), t, {"sec_contact": 1}))   # it already ran with it
        before = {k: v for k, v in ran_without.items() if k != "contact"}                               # state written before this rule
        self.assertIsNone(runner.is_due(reader, before, t, {"sec_contact": 1}))
        other = runner.Step("y", "na4", "y", lane="heavy", period="weekly")                             # a step that does not read the SEC
        self.assertIsNone(runner.is_due(other, ran_without, t, {"sec_contact": 1}))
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

    def test_crash_shows_last_line(self):
        st = self.run_mode("crash")
        self.assertFalse(st["ok"])
        self.assertIn("guasto imprevisto", st["message"])

    def test_timeout_kills_the_step(self):
        quick = runner.Step("selftest", "common", "Prova", timeout=1)
        st = self.run_mode("sleep", quick)
        self.assertFalse(st["ok"])
        self.assertIn("tempo massimo superato", st["message"])
        self.assertLess(st["seconds"], 20)

    def test_failure_keeps_previous_valid_date(self):
        self.run_mode("ok")
        st = self.run_mode("fail")
        self.assertFalse(st["ok"])
        self.assertEqual(st["data_through"], "2026-01-02")
        self.assertIsNotNone(st["last_ok"])
