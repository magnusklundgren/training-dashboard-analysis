"""The page for the training coach. Invented data."""
import datetime as dt
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from invented import TODAY, ago, run  # noqa: E402
from test_app import Case  # noqa: E402
from test_strength import GYM  # noqa: E402

from dashboard import builder, coach  # noqa: E402


class Coach(Case):
    def setUp(self):
        super().setUp()
        self.settings.config["gym"] = GYM
        runs = [run(f"r{i}", ago(i), km=4) for i in (2, 5, 9, 12, 16, 19, 23, 26)]
        self.client.rows["activities"] = [(a["id"], a["start_date_local"][:10], a) for a in runs]
        self.client.rows["pace"] = []
        self.syncer.run(TODAY)

    def page(self):
        return coach.report(self.store, self.settings.config, TODAY, dt.datetime(2026, 6, 3, 9, 5))

    def test_before_the_first_sync(self):
        with self.store._open() as db:
            db.execute("DELETE FROM docs")
        self.assertIn("Nothing has been synced", self.page())

    def test_nothing_entered_says_so(self):
        text = self.page()
        self.assertTrue(text.startswith(coach.TITLE))
        for part in ("Written: 2026-06-03 09:05", "not approved yet", "defaults, not confirmed", ": ask", "None in the last 28 days", "No sets logged"):
            self.assertIn(part, text)

    def test_pain_and_missing_answers(self):
        self.store.save_pain(ago(2), 3, True, None, [])
        self.assertIn(f"| {ago(2)} | run 4 km | 3/10 | yes | not answered | none |", self.page())

    def test_a_warning_sign_gives_no_distances(self):
        self.store.save_pain(ago(2), 1, False, 0, ["hop"])
        text = self.page()
        self.assertIn(builder.STOP, text)
        self.assertIn("when hopping", text)
        self.assertNotIn("Suggested runs", text)

    def test_it_says_the_same_as_the_app(self):
        self.store.save_prefs(growth=8, pain=2, runs=2, km=5.0)
        for i in (2, 5):
            self.store.save_pain(ago(i), 0, False, 0, [])
        text = self.page()
        self.assertIn("8% a week, approved", text)
        self.assertNotIn("not confirmed)\n\n###", text)
        s = coach.Season(self.store.read(), self.settings.config)
        now = builder.overview(s, self.store.pain(), self.store.prefs(), TODAY)["now"]
        self.assertIn(f"Suggested runs: {coach.km(now['runs'])}", text)

    def test_gym_sets_and_what_is_next(self):
        for n in (1, 2, 3):
            self.store.save_set(ago(3), "B", "row", n, 50, 10, 2, n != 3, 3)
        text = self.page()
        self.assertIn("- Barbell row: 50 kg × 10, 10, 10. 3 of 3 sets, reps left 2, 2, 2, form slipped in 1", text)
        self.assertIn("- Barbell row: **hold**. 3 × 10 at 50 kg. Your form slipped last time.", text)
        self.assertNotIn("Back squat", text)

    def test_a_failed_sync_is_mentioned(self):
        self.store.failed("no answer")
        self.assertIn("sync with Intervals.icu failed", self.page())


if __name__ == "__main__":
    unittest.main()
