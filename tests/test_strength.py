"""The strength log. Invented data."""
import datetime as dt
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from invented import TODAY, ago, base, ride, run  # noqa: E402
from test_app import Case  # noqa: E402
from test_reference import season  # noqa: E402

from dashboard import builder, strength  # noqa: E402

GYM = json.loads((HERE.parent / "config.json").read_text())["gym"]
CLEAR = dict(stop=[], missing=[], reduce=[], hold=[])
EX = dict(name="Row", body="upper", low=8, high=10, step=2.5)


def done(reps, weight=50, left=2, good=True, target=3, days=4, exercise="row", routine="B"):
    return [dict(day=ago(days), routine=routine, exercise=exercise, n=i + 1, weight=weight, reps=r, left=left, good=good, target=target, at=f"{ago(days)}T10:0{i}") for i, r in enumerate(reps)]


def note(during=0, morning=0, building=False, flags=()):
    return dict(during=during, morning=morning, building=building, flags=list(flags), at="2026-06-01")


class Progress(unittest.TestCase):
    def go(self, *logs, count=3, frozen=True, pain=CLEAR, **ex):
        rows = [r for x in logs for r in x]
        a = strength.advise(EX | ex, count, strength.sessions(rows, "row"), frozen, pain, ago(0))
        return a["state"], a["weight"], a["reps"]

    def test_reps_first_then_weight(self):
        self.assertEqual(self.go(done([8, 8, 8])), ("up", 50, 9))
        self.assertEqual(self.go(done([10, 9, 9])), ("up", 50, 10))
        self.assertEqual(self.go(done([10, 10, 10])), ("up", 52.5, 8))

    def test_no_progress_without_all_sets_good_form_and_a_rep_left(self):
        for log in (done([10, 10]), done([10, 10, 10], good=False), done([10, 10, 10], left=0), done([10, 10, 7])):
            state, weight, _ = self.go(log)
            self.assertEqual((state, weight), ("hold", 50))
        self.assertEqual(self.go(done([10, 10, 7]))[2], 8)

    def test_one_bad_set_is_enough_to_hold(self):
        self.assertEqual(self.go(done([10, 10]) + [dict(done([10])[0], n=3, good=False)])[0], "hold")

    def test_lighter_sets_do_not_count(self):
        self.assertEqual(self.go(done([10, 10, 10]) + [dict(done([15], weight=30)[0], n=4)]), ("up", 52.5, 8))
        self.assertEqual(self.go(done([10, 10]) + [dict(done([10], weight=30)[0], n=3)])[1], 32.5)  # only 30 kg was done three times

    def test_a_short_session_does_not_count(self):
        self.assertEqual(self.go(done([10, 10, 10], days=7), done([10, 10], target=2, days=2)), ("up", 52.5, 8))
        self.assertEqual(self.go(done([10, 10], target=2, days=2))[0], "hold")

    def test_first_time_and_after_a_break(self):
        self.assertEqual(self.go(), ("first", None, 8))
        self.assertEqual(self.go(done([10, 10, 10], days=22)), ("less", 45, 8))
        self.assertEqual(self.go(done([10, 10, 10], days=21))[0], "up")

    def test_frozen_legs_gain_reps_but_no_weight(self):
        for body in ("legs", "calf"):
            self.assertEqual(self.go(done([8, 8, 8]), body=body), ("up", 50, 9))
            self.assertEqual(self.go(done([10, 10, 10]), body=body), ("hold", 50, 10))
            self.assertEqual(self.go(done([10, 10, 10]), body=body, frozen=False), ("up", 52.5, 8))

    def test_no_weight_to_add(self):
        self.assertEqual(self.go(done([10, 10, 10], weight=0), step=0), ("hold", 0, 10))

    # ---- pain

    def test_calf_work_follows_the_pain_check(self):
        log = done([8, 8, 8])
        for pain, state in (("reduce", "skip"), ("missing", "ask"), ("hold", "hold")):
            got = self.go(log, body="calf", pain=CLEAR | {pain: ["x"]})
            self.assertEqual(got, (state, 50, 8))
            self.assertEqual(self.go(log, body="upper", pain=CLEAR | {pain: ["x"]})[0], "up")

    def test_a_warning_sign_stops_legs_and_calves_only(self):
        pain = CLEAR | dict(stop=["x"])
        for body in ("legs", "calf"):
            self.assertEqual(self.go(done([8, 8, 8]), body=body, pain=pain), ("stop", None, None))
        self.assertEqual(self.go(done([8, 8, 8]), pain=pain)[0], "up")

    def test_calf_days_and_runs_need_a_score(self):
        s = season(base() | dict(activities=[run("r", ago(3), km=3)]))
        rows = done([12] * 3, exercise="calf_seated", days=5) + done([5] * 3, exercise="squat", days=2)
        go = lambda notes: strength.signs(s, rows, GYM["exercises"], notes, {}, ago(0))
        self.assertEqual(len(go({})["missing"]), 4)
        self.assertEqual(go({ago(3): note(), ago(5): note()}), CLEAR)
        self.assertEqual(len(go({ago(3): note(), ago(5): note(morning=1)})["reduce"]), 1)

    def test_calf_work_shows_up_in_the_pain_check(self):
        s = season(base() | dict(activities=[run("r", ago(3), km=3)]))
        p = builder.overview(s, {}, {}, TODAY, {ago(1), ago(3)})
        self.assertEqual([x[2] for x in p["dates"]], [None, "calf work", "3.0 km and calf work"])
        self.assertEqual(p["latest"], ago(1))


class Calendar(unittest.TestCase):
    def test_heavy_legs_at_a_bad_time(self):
        def go(offset, **event):
            d = base() | dict(activities=[run(f"r{i}", ago(i), km=4) for i in (5, 9, 13)] + [ride("x", ago(20))])
            s = season(d)
            s.raw["events"] = [dict(dict(category="WORKOUT", name="It", start_date_local=ago(-offset)), **event)]
            return len(strength.clashes(s, ago(0)))
        self.assertEqual(go(0, type="Run", distance=2000), 1)
        self.assertEqual((go(1, type="Run", distance=5000), go(1, type="Run", distance=4000), go(2, type="Run", distance=9000)), (1, 0, 0))
        self.assertEqual((go(1, type="VirtualRide", icu_intensity=85), go(1, type="Ride", icu_training_load=120), go(1, type="Ride", icu_intensity=61, icu_training_load=37)), (1, 1, 0))
        self.assertEqual(go(1, type="Run", distance=9000, category="NOTE"), 0)

    def test_home_sessions_never_set_the_weight_for_the_gym(self):
        used = lambda k: {e for e, _ in GYM["routines"][k]["exercises"]}
        self.assertFalse(used("home") & (used("A") | used("B")))

    def test_no_weight_is_not_written_as_zero(self):
        self.assertEqual(strength.text(done([15, 14], weight=0), GYM["exercises"]["tibialis"]), "15, 14 reps")
        self.assertEqual(strength.text(done([5, 5]) + done([4], weight=2.5), GYM["exercises"]["pullup"]), "+50 kg × 5, 5; +2.5 kg × 4")

    def test_the_routines_only_use_known_exercises(self):
        for r in GYM["routines"].values():
            self.assertLessEqual({k for k, _ in r["exercises"]}, set(GYM["exercises"]))
        self.assertEqual([strength.heavy(GYM, k) for k in ("A", "B", "home")], [True, True, False])


class App(Case):
    def setUp(self):
        super().setUp()
        self.settings.config = self.settings.config | dict(gym=GYM)
        self.syncer.run(TODAY)
        self.b, self.day = self.browser(), dt.date.today().isoformat()
        self.url = f"/gym/{self.day}/B"

    def set(self, n=1, exercise="row", hx=True, **more):
        data = dict(exercise=exercise, n=n, weight="50", reps="8", left="2", target="3") | more
        return self.b.post(self.url + "/set", data=data, headers={"HX-Request": "true"} if hx else {})

    def test_a_full_session_ends_up_in_history(self):
        self.assertNotIn("Logged sessions", self.b.get("/strength").text)
        for key, count in GYM["routines"]["B"]["exercises"]:
            for n in range(1, count + 1):
                r = self.set(n, key)
                self.assertIn(f"{n} of {count} sets", r.text)
        page = self.b.get("/strength").text
        for words in ("Logged sessions", "Continue Gym B", "Barbell row 50 kg × 8, 8, 8", self.url):
            self.assertIn(words, page)

    def test_a_double_tap_is_one_set(self):
        self.set(1)
        self.set(1)
        self.assertEqual(len(self.store.sets()), 1)

    def test_undo(self):
        self.set(1)
        self.set(2)
        self.b.post(self.url + "/undo", data=dict(exercise="row", n=2))
        self.assertEqual([r["n"] for r in self.store.sets()], [1])

    def test_works_without_javascript(self):
        r = self.set(hx=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, self.url + "#ex-row"))

    def test_sets_survive_a_sync_and_a_restart(self):
        self.set(slipped="true")
        self.syncer.run(TODAY)
        r = type(self.store)(self.settings.database).sets()[0]
        self.assertEqual((r["weight"], r["reps"], r["left"], r["good"]), (50, 8, 2, 0))

    def test_bad_values_are_refused(self):
        for bad in (dict(weight="-1"), dict(weight="nan"), dict(weight="501"), dict(reps="x"), dict(left="5"), dict(n="0"), dict(exercise="nope")):
            self.assertEqual(self.set(**bad).status_code, 422, bad)
        ahead = (dt.date.today() + dt.timedelta(1)).isoformat()
        self.assertEqual(self.b.post(f"/gym/{ahead}/B/set", data=dict(exercise="row", n=1, weight=1, reps=1, left=1, target=3)).status_code, 422)
        self.assertEqual(self.store.sets(), [])

    def test_leg_weights_start_frozen(self):
        self.assertIn('name="frozen" value="true" checked', self.b.get("/strength").text)
        self.b.post("/gym-limits")
        self.assertIs(self.store.prefs()["frozen"], False)

    def test_a_warning_sign_hides_the_leg_exercises_form(self):
        self.store.save_pain((dt.date.today() - dt.timedelta(1)).isoformat(), 1, False, 0, ["spot"])
        page = self.b.get(self.url).text
        self.assertIn(builder.STOP, page)
        self.assertEqual(page.count('name="left" value="0"'), 3)  # row, incline and lateral raise

    def test_login_is_needed(self):
        out = self.browser(login=False)
        self.assertEqual([out.post(p).status_code for p in (self.url + "/set", self.url + "/undo", "/gym-limits")], [401] * 3)


if __name__ == "__main__":
    unittest.main()
