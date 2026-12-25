"""Storage, sync and login. Intervals.icu is replaced by invented data, so nothing touches the network."""
import datetime as dt
import pathlib
import re
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from fastapi.testclient import TestClient  # noqa: E402
from invented import TODAY, scenario  # noqa: E402
from test_reference import season  # noqa: E402

from dashboard import pages, web  # noqa: E402
from dashboard.settings import Settings  # noqa: E402
from dashboard.store import Store  # noqa: E402
from dashboard.sync import Syncer, SyncError  # noqa: E402

PASSWORD = "invented password"


class FakeClient:
    def __init__(self):
        raw = season(scenario()).raw
        day = lambda x: x["start_date_local"][:10]
        self.rows = {k: [(x["id"], x["id"], x) if k == "wellness" else (i, "2026-01-01", x) if k == "settings" else (x.get("id", i), day(x), x)
                         for i, x in enumerate(raw[k])] for k in raw}
        self.error, self.calls = None, []

    def fetch(self, oldest, today):
        self.calls.append(oldest)
        if self.error:
            raise self.error
        return {k: [r for r in v if r[1] >= oldest or k == "settings"] for k, v in self.rows.items()}

    def streams(self, id):
        self.calls.append(id)
        return dict(time=list(range(300)), watts=[200] * 300, heartrate=[140] * 300)


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = pathlib.Path(tmp.name)
        config = dict(scenario()["config"], coaching_dir=tmp.name, run_start=dict(runs=2, km=3))
        (self.data / "log.md").write_text("2026-06-01 | body | <b>tired</b> legs\n")
        self.settings = Settings(self.data, PASSWORD, None, None, config)
        self.store, self.client = Store(self.settings.database), FakeClient()
        self.syncer = Syncer(self.store, self.client, 3)

    def browser(self, login=True):
        b = TestClient(web.create(self.settings, self.syncer), follow_redirects=False)
        if login:
            self.assertEqual(b.post("/login", data=dict(password=PASSWORD)).status_code, 303)
        return b


class Sync(Case):
    def test_everything_first_then_only_recent_days(self):
        self.syncer.run(TODAY)
        before = self.store.read()
        self.syncer.run(TODAY)
        self.assertEqual(self.client.calls, ["2025-01-01", (TODAY - dt.timedelta(60)).isoformat()])
        self.assertEqual(self.store.read(), before)

    def test_a_failed_sync_leaves_the_data_and_says_why(self):
        self.syncer.run(TODAY)
        before = self.store.read()
        for error, text in ((SyncError("Intervals.icu answered 500."), "answered 500"), (KeyError("curves"), "Unexpected data")):
            self.client.error = error
            with self.assertLogs("dashboard.sync"):
                self.syncer.run(TODAY)
            self.assertEqual(self.store.read(), before)
            self.assertIn(text, self.store.last()["note"])
            self.assertFalse(self.syncer.running)

    def test_an_empty_answer_does_not_wipe_anything(self):
        self.syncer.run(TODAY)
        self.client.rows["wellness"] = []
        with self.assertLogs("dashboard.sync"):
            self.syncer.run(TODAY)
        self.assertTrue(self.store.read()["wellness"])

    def test_a_half_written_sync_is_undone(self):
        self.syncer.run(TODAY)
        before = self.store.read()
        with self.assertRaises(TypeError):
            self.store.replace(dict(activities=[], wellness=[("x", "2026-06-01", object())]), "2025-01-01", True, "")
        self.assertEqual(self.store.read(), before)

    def test_removed_activities_disappear(self):
        self.syncer.run(TODAY)
        gone = self.client.rows["activities"].pop(0)[0]
        self.syncer.run(TODAY)
        self.assertNotIn(gone, [a["id"] for a in self.store.read()["activities"]])

    def test_data_survives_a_restart_and_a_backup_has_all_of_it(self):
        self.syncer.run(TODAY)
        self.assertEqual(Store(self.settings.database).read(), self.store.read())
        copy = self.data / "copy.sqlite3"
        self.store.backup(copy)
        self.assertEqual(Store(copy).read(), self.store.read())
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)


class Web(Case):
    def test_nothing_is_shown_without_login(self):
        self.syncer.run(TODAY)
        b = self.browser(login=False)
        for path in ["/", *(f"/{k}" for k, _ in pages.NAV), "/activities/r1", "/plan/load", "/sync", "/healthz", "/health/", "/login/x"]:
            r = b.get(path)
            self.assertEqual((path, r.status_code, r.headers["location"]), (path, 303, "/login"))
        self.assertEqual(b.post("/sync").status_code, 401)
        self.assertEqual(b.get("/health").json(), dict(ok=True, synced=True))

    def test_wrong_passwords_are_limited(self):
        b = self.browser(login=False)
        self.assertEqual([b.post("/login", data=dict(password="no")).status_code for _ in range(6)], [401] * 5 + [429])
        self.assertEqual(b.post("/login", data=dict(password=PASSWORD)).status_code, 429)

    def test_a_short_password_stops_the_app(self):
        self.settings.password = "short"
        with self.assertRaises(SystemExit):
            web.create(self.settings, self.syncer)

    def test_logging_out(self):
        b = self.browser()
        b.post("/logout")
        self.assertEqual(b.get("/").status_code, 303)

    def test_every_page(self):
        self.syncer.run(TODAY)
        b = self.browser()
        for path in ["/", *(f"/{k}?range=all" for k, _ in pages.NAV), "/activities/outdoor1", "/activities/r1", "/plan/load", "/plan/run?growth=99", "/plan/load?target=x"]:
            with self.subTest(path):
                self.assertEqual(b.get(path).status_code, 200)
        self.assertIn("&lt;b&gt;tired", b.get("/").text)
        self.assertIn("came from Strava", b.get("/activities/hidden1").text)
        self.assertEqual(b.get("/activities/nope").status_code, 404)

    def test_ranges_and_season_start_are_remembered(self):
        self.syncer.run(TODAY)
        b = self.browser()
        on = lambda path: re.findall(r'aria-current="true">([^<]+)</a>', b.get(path).text.split("<h1>")[1])
        self.assertEqual(on("/history"), ["All time", "1 March"])
        self.assertEqual(on("/fitness?range=ytd"), ["Year to date"])
        self.assertEqual(on("/history"), ["All time", "1 March"])  # it has its own range
        self.assertEqual(on("/history?range=season"), ["This season", "1 March"])
        self.assertEqual(on("/history?season_start=04-01"), ["This season", "1 April"])
        self.assertEqual(on("/history?season_start=01-01"), ["Year to date", "1 January"])
        self.assertEqual(on("/history?range=x&season_start=x"), ["Year to date", "1 January"])

    def test_the_load_plan_shows_the_past_too(self):
        self.syncer.run(TODAY)
        self.assertRegex(self.browser().get("/plan/load").text, r'"name": "Fitness", "pts": \[\[')

    def test_curves_are_fetched_once(self):
        self.syncer.run(TODAY)
        b = self.browser()
        for _ in range(2):
            self.assertIn("Through the session", b.get("/activities/outdoor1").text)
        self.assertEqual(self.client.calls.count("outdoor1"), 1)

    def test_sync_errors_show_on_every_page(self):
        self.syncer.run(TODAY)
        self.client.error = SyncError("Intervals.icu answered 503.")
        with self.assertLogs("dashboard.sync"):
            self.syncer.run(TODAY)
        b = self.browser()
        for key, _ in pages.NAV:
            text = b.get(f"/{key}").text
            self.assertIn("answered 503", text)
            self.assertIn("Synced", text)

    def test_sync_now(self):
        b = self.browser()
        self.assertIn("No data yet", b.get("/").text)
        b.post("/sync")
        for _ in range(100):
            if self.store.last() and not self.syncer.running:
                break
            time.sleep(.02)
        self.assertEqual(b.get("/sync").headers["hx-refresh"], "true")
        self.assertNotIn("No data yet", b.get("/").text)

    def test_searching_activities(self):
        self.syncer.run(TODAY)
        b = self.browser()
        r = b.get("/activities?kind=Gym", headers={"hx-target": "rows"}).text
        self.assertRegex(r, r"2 sessions")
        self.assertNotIn("<nav", r)

    def test_scripts_only_from_this_server(self):
        b = self.browser()
        r = b.get("/data")
        self.assertIn("default-src 'self'", r.headers["content-security-policy"])
        self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertFalse(re.findall(r'(?:src|href)="https?:', b.get("/login").text))


if __name__ == "__main__":
    unittest.main()
