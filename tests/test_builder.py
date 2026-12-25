"""The run mileage builder. Invented data. Each hold and stop rule has its own test."""
import datetime as dt
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from invented import TODAY, ago, base, run  # noqa: E402
from test_app import Case  # noqa: E402
from test_reference import season  # noqa: E402

from dashboard import builder  # noqa: E402
from dashboard.builder import overview, suggest  # noqa: E402

MONDAY = TODAY - dt.timedelta(2)  # TODAY is a Wednesday
OK = dict(growth=10, pain=2, runs=3, km=10.0)


def note(during=0, morning=0, building=False, flags=(), at="2026-06-01"):
    return dict(during=during, morning=morning, building=building, flags=list(flags), at=at)


def runs(*weeks, extra=()):
    """Two equal runs in each finished week, newest first. The last one was on Friday, 5 days ago."""
    d = base()
    d["activities"] = [run(f"{i}{j}", ago(5 + j * 2 + 7 * i), km=km / 2) for i, km in enumerate(weeks) for j in (0, 1) if km] + list(extra)
    d["activities"].append(run("old", ago(90), km=1))
    return season(d)


def fine(s):
    """No pain after any run"""
    return {r["d"]: note() for r in s.runs}


class Rules(unittest.TestCase):
    def go(self, s, notes=None, today=TODAY, target=MONDAY, **prefs):
        return suggest(s, fine(s) if notes is None else notes, OK | prefs, today, target)

    def last(self, s, **pain):
        return fine(s) | {ago(5): note(**pain)}

    def test_build_adds_the_approved_rate_to_what_was_run(self):
        p = self.go(runs(10, 10, 10, 10))
        self.assertEqual((p["state"], p["runs"], p["total"]), ("build", [3.7] * 3, 11.1))

    def test_the_start_is_the_lower_average(self):
        self.assertEqual(self.go(runs(20, 10, 4, 2))["base"], 9)
        self.assertEqual(self.go(runs(4, 6, 20, 20))["base"], 5)

    # ---- stop

    def test_each_warning_sign_stops_everything(self):
        s = runs(10, 10, 10, 10)
        for flag, words in (("spot", "one bony spot"), ("hop", "hopping"), ("night", "night")):
            p = self.go(s, self.last(s, flags=[flag]))
            self.assertEqual((p["state"], p["runs"], p["total"], p["left"], p["note"], p["before"]), ("stop", [], None, None, None, []))
            self.assertIn(words, p["why"][0])

    def test_a_stop_stays_until_it_is_cleared(self):
        s = runs(10, 10, 10, 10)
        old = fine(s) | {ago(40): note(flags=["night"], at="2026-05-01T10")}
        self.assertEqual(self.go(s, old)["state"], "stop")
        self.assertEqual(self.go(s, old, cleared="2026-04-30T10")["state"], "stop")
        self.assertEqual(self.go(s, old, cleared="2026-05-02T10")["state"], "build")

    # ---- ask

    def test_missing_pain_data_asks_and_never_increases(self):
        s = runs(10, 10, 10, 10)
        for notes in ({}, self.last(s, during=None), self.last(s, morning=None)):
            p = self.go(s, notes)
            self.assertEqual((p["state"], p["total"]), ("ask", 9.9))  # 3 x 3.3
        only_old = self.go(runs(0, 10, 10, 10), {})
        self.assertEqual(only_old["state"], "ask")

    def test_a_run_today_waits_for_tomorrow_morning(self):
        s = runs(10, 10, 10, 10, extra=[run("today", ago(0), km=3)])
        p = self.go(s, fine(s) | {ago(0): note(morning=None)})
        self.assertEqual(p["state"], "ask")
        self.assertIn("tomorrow morning", p["why"][0])

    # ---- hold and reduce

    def test_pain_over_the_limit_holds(self):
        s = runs(10, 10, 10, 10)
        self.assertEqual(self.go(s, self.last(s, during=2))["state"], "build")
        self.assertEqual(self.go(s, self.last(s, during=3))["state"], "hold")
        self.assertEqual(self.go(s, self.last(s, during=3))["total"], 9.9)
        self.assertEqual(self.go(s, self.last(s, during=1), pain=0)["state"], "hold")

    def test_building_pain_holds(self):
        s = runs(10, 10, 10, 10)
        self.assertEqual(self.go(s, self.last(s, during=1, building=True))["state"], "hold")

    def test_pain_the_next_morning_reduces(self):
        s = runs(10, 10, 10, 10)
        p = self.go(s, self.last(s, morning=1))
        self.assertEqual((p["state"], p["total"]), ("reduce", 8.1))  # 3 x 2.7
        self.assertIn("until it's gone", p["why"][0])

    def test_strong_pain_or_two_signs_reduce(self):
        s = runs(10, 10, 10, 10)
        for pain in (dict(during=5), dict(during=3, building=True)):
            self.assertEqual(self.go(s, self.last(s, **pain))["state"], "reduce")

    def test_known_pain_counts_even_if_an_answer_is_missing(self):
        s = runs(10, 10, 10, 10)
        self.assertEqual(self.go(s, self.last(s, during=None, morning=3))["state"], "reduce")

    def test_pain_without_a_synced_run_counts_too(self):
        s = runs(10, 10, 10, 10)
        self.assertEqual(self.go(s, fine(s) | {ago(1): note(during=4)})["state"], "hold")

    def test_nothing_grows_before_the_rate_is_approved(self):
        p = self.go(runs(10, 10, 10, 10), growth=None)
        self.assertEqual((p["state"], p["total"]), ("hold", 9.9))

    def test_level_week_after_three_increases(self):
        self.assertEqual(self.go(runs(13, 12, 11, 10))["state"], "hold")
        self.assertEqual(self.go(runs(13, 12, 12, 10))["state"], "build")

    # ---- where the ramp starts

    def test_the_ramp_starts_at_two_times_three(self):
        s = runs(3, 7, 10, 14)  # an average of 5 km
        s.cfg["run_start"] = dict(runs=2, km=3)
        two = dict(runs=2, km=5.0)
        for pain in ({}, dict(during=3), dict(morning=None)):  # build, hold, ask
            p = self.go(s, self.last(s, **pain), **two)
            self.assertEqual((p["runs"], p["total"], p["start"]), ([3, 3], 6, True))
        self.assertEqual(self.go(s, runs=2, km=2.5)["runs"], [2.5, 2.5])  # a lower limit wins
        self.assertEqual(self.go(runs(3, 5, 7, 9), runs=1, km=2.5)["runs"], [2.5])

    def test_the_start_never_overrides_pain_or_a_break(self):
        s = runs(3, 7, 10, 14)
        s.cfg["run_start"] = dict(runs=2, km=3)
        p = self.go(s, self.last(s, morning=1), runs=2, km=5.0)
        self.assertEqual((p["state"], p["runs"], p["start"]), ("reduce", [2.0, 2.0], False))
        rest = runs(0, 0, 10, 10)
        rest.cfg["run_start"] = dict(runs=2, km=3)
        self.assertEqual(self.go(rest)["runs"], [2.5])

    def test_the_start_doesnt_hold_back_a_higher_average(self):
        s = runs(10, 10, 10, 10)
        s.cfg["run_start"] = dict(runs=2, km=3)
        self.assertEqual((self.go(s)["total"], self.go(s)["start"]), (11.1, False))

    # ---- limits and missed distance

    def test_never_over_the_limits(self):
        p = self.go(runs(20, 20, 20, 20), runs=2, km=5.0)
        self.assertEqual((p["runs"], "one more run" in p["note"]), ([5.0, 5.0], True))
        self.assertEqual(self.go(runs(5, 5, 5, 5), runs=2, km=5.0)["runs"], [2.8, 2.8])

    def test_more_runs_come_before_longer_ones(self):
        self.assertEqual(len(self.go(runs(10, 10, 10, 10), runs=4)["runs"]), 4)
        self.assertEqual(self.go(runs(4, 4, 4, 4), runs=4)["runs"], [2.2, 2.2])  # too little for more

    def test_no_run_is_longer_than_the_longest_recent_one(self):
        s = runs(5, 5, 5, 5)  # 2.5 km each
        for prefs, pain, longest in ((dict(runs=1), {}, 2.8), (dict(runs=1), dict(during=3), 2.5), (dict(runs=1), dict(morning=1), 2.0), (dict(runs=2), dict(morning=1), 2.0)):
            got = self.go(s, self.last(s, **pain), **prefs)["runs"]
            self.assertEqual(got, [longest] * prefs["runs"])

    def test_less_means_shorter_runs_and_not_one_long_one(self):
        """A small week after pain once became a single run, longer than any before it."""
        s = runs(3, 7, 10, 14)
        p = self.go(s, self.last(s, morning=2), runs=2, km=5.0)
        self.assertEqual((p["state"], p["runs"]), ("reduce", [2.0, 2.0]))

    def test_missed_distance_is_not_made_up(self):
        full, missed = self.go(runs(10, 10, 10, 10)), self.go(runs(4, 10, 10, 10))
        self.assertLess(missed["total"], full["total"])

    def test_what_is_left_of_the_week(self):
        def left(km):
            s = runs(10, 10, 10, 10, extra=[run("now", ago(1), km=km)])
            return self.go(s)["left"]
        self.assertEqual(left(3), dict(done=3.0, runs=[3.7, 3.7]))  # a short run does not make the others longer
        self.assertEqual(left(6), dict(done=6.0, runs=[2.5, 2.5]))  # a long one makes them shorter
        self.assertEqual(left(12), dict(done=12.0, runs=[]))

    def test_after_two_empty_weeks(self):
        s = runs(0, 0, 10, 10)
        p = self.go(s)
        self.assertEqual((p["state"], p["runs"]), ("restart", [2.5]))  # half of 5 km
        self.assertEqual(self.go(runs(0, 0, 0, 0))["runs"], [])

    def test_the_calendar_is_never_used(self):
        s = runs(10, 10, 10, 10)
        before = self.go(s)
        s.raw["events"] = [dict(category="WORKOUT", type="Run", name="30 km", distance=30000, start_date_local=ago(-1), icu_training_load=300)]
        self.assertEqual(self.go(s), before)

    def test_next_week_only_on_sunday(self):
        s = runs(10, 10, 10, 10)
        self.assertIsNone(overview(s, fine(s), OK, TODAY)["next"])
        p = overview(s, fine(s), OK, MONDAY + dt.timedelta(6))["next"]
        self.assertEqual((p["week"], p["before"]), (MONDAY + dt.timedelta(7), [0, 10, 10, 10]))


class App(Case):
    def setUp(self):
        super().setUp()
        self.syncer.run(TODAY)
        self.settings.live = False
        self.b = self.browser()
        self.yesterday = (dt.date.today() - dt.timedelta(1)).isoformat()

    def post(self, path, **data):
        return self.b.post(path, data=data).status_code

    def test_pain_is_saved_and_survives_a_sync_and_a_restart(self):
        self.assertEqual(self.post("/pain", day=self.yesterday, during="2", morning="1", building="true", flags=["hop", "x"]), 303)
        self.syncer.run(TODAY)
        got = type(self.store)(self.settings.database).pain()[self.yesterday]
        self.assertEqual((got["during"], got["morning"], got["building"], got["flags"]), (2, 1, True, ["hop"]))

    def test_an_empty_score_is_unknown_and_not_zero(self):
        self.post("/pain", day=self.yesterday)
        got = self.store.pain()[self.yesterday]
        self.assertEqual((got["during"], got["morning"]), (None, None))

    def test_the_morning_after_today_is_not_known_yet(self):
        self.post("/pain", day=dt.date.today().isoformat(), during="1", morning="0")
        self.assertIsNone(self.store.pain()[dt.date.today().isoformat()]["morning"])

    def test_bad_values_are_refused(self):
        ahead = (dt.date.today() + dt.timedelta(1)).isoformat()
        for data in (dict(day=ahead), dict(day="x"), dict(day=self.yesterday, during="11"), dict(day=self.yesterday, morning="-1")):
            self.assertEqual(self.post("/pain", **data), 422)
        for data in (dict(growth=11), dict(pain=3), dict(runs=0), dict(km=0)):
            self.assertEqual(self.post("/limits", **(dict(growth=8, pain=2, runs=2, km=5) | data)), 422)
        self.assertEqual((self.store.pain(), self.store.prefs()), ({}, {}))

    def test_approving_the_rate(self):
        self.assertIn("Not approved yet", self.b.get("/running").text)
        self.assertEqual(self.post("/limits", growth=6, pain=1, runs=2, km=4.5), 303)
        self.assertEqual(self.store.prefs(), dict(growth=6, pain=1, runs=2, km=4.5))
        self.assertIn("Approved by you", self.b.get("/running").text)

    def test_a_stop_hides_every_suggestion_until_cleared(self):
        self.post("/pain", day=self.yesterday, during="1", flags=["spot"])
        for path in ("/", "/running", "/plan/run"):
            self.assertIn(builder.STOP, self.b.get(path).text)
        self.assertNotIn("weeks</b>", self.b.get("/plan/run").text)
        self.post("/cleared")
        self.assertIn(builder.STOP, self.b.get("/running").text)
        self.post("/cleared", sure="true")
        self.assertNotIn(builder.STOP, self.b.get("/running").text)

    def test_login_is_needed(self):
        out = self.browser(login=False)
        for path in ("/pain", "/limits", "/cleared"):
            self.assertEqual(out.post(path).status_code, 401)


if __name__ == "__main__":
    unittest.main()
