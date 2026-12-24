"""Read-only sync from Intervals.icu. Only GET requests are ever made."""
import base64
import datetime as dt
import json
import logging
import threading
import urllib.error
import urllib.parse
import urllib.request

API = "https://intervals.icu/api/v1"
START = "2025-01-01"
RECENT = 60  # days fetched again every time; everything else once a week
SECS = (5, 15, 30, 60, 120, 300, 600, 1200, 1800, 3600, 5400, 7200)
METRES = (400, 1000, 1609, 3000, 5000, 10000, 21097)
STREAMS = "time,watts,heartrate,cadence,velocity_smooth,altitude,distance"
log = logging.getLogger("dashboard.sync")


class SyncError(Exception):
    """The message is safe to show on the page."""


class Client:
    def __init__(self, key, athlete):
        self.athlete = athlete
        self.auth = "Basic " + base64.b64encode(f"API_KEY:{key}".encode()).decode()

    def get(self, path, **query):
        url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
        request = urllib.request.Request(url, headers={"Authorization": self.auth, "User-Agent": "training-dashboard"})
        try:
            with urllib.request.urlopen(request, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            hint = " Check the API key and athlete ID." if e.code in (401, 403) else ""
            raise SyncError(f"Intervals.icu answered {e.code}.{hint}") from e
        except (OSError, ValueError) as e:
            raise SyncError(f"Could not reach Intervals.icu ({type(e).__name__}).") from e

    def fetch(self, oldest, today):
        base, newest = f"/athlete/{self.athlete}", today.isoformat()
        span = dict(oldest=oldest, newest=newest + "T23:59:59")
        ahead = (today + dt.timedelta(28)).isoformat()
        power = self.get(base + "/activity-power-curves", secs=",".join(map(str, SECS)), type="Ride", **span)["curves"]
        pace = self.get(base + "/activity-pace-curves", distances=",".join(map(str, METRES)), type="Run", **span)["curves"]
        day = lambda x: x["start_date_local"][:10]
        best = lambda c, key, at: dict(id=c["id"], start_date_local=c["start_date_local"],
                                       best={str(k): v for k, v in zip(at, c.get(key) or []) if v})
        return {
            "activities": [(a["id"], day(a), a) for a in self.get(base + "/activities", **span)],
            "wellness": [(w["id"], w["id"], w) for w in self.get(base + "/wellness", oldest=oldest, newest=newest)],
            "events": [(e["id"], day(e), e) for e in self.get(base + "/events", oldest=oldest, newest=ahead)],
            "power": [(c["id"], day(c), best(c, "watts", SECS)) for c in power],
            "pace": [(c["id"], day(c), best(c, "secs", METRES)) for c in pace],
            "settings": [(i, newest, s) for i, s in enumerate(self.get(base + "/sport-settings"))],
        }

    def streams(self, id):
        return {s["type"]: s["data"] for s in self.get(f"/activity/{urllib.parse.quote(id)}/streams.json", types=STREAMS)}


class Syncer:
    """Runs one sync at a time, on a schedule or when asked."""

    def __init__(self, store, client, hours):
        self.store, self.client, self.hours = store, client, hours
        self.lock, self.stopped, self.version = threading.Lock(), threading.Event(), 0

    @property
    def running(self):
        return self.lock.locked()

    def run(self, today=None):
        if not self.lock.acquire(blocking=False):
            return False
        try:
            self._run(today or dt.date.today())
        finally:
            self.lock.release()
        return True

    def _run(self, today):
        try:
            if not self.client:
                raise SyncError("No Intervals.icu key is set.")
            last = self.store.last(ok=True, full=True)
            full = not last or (dt.datetime.now() - dt.datetime.fromisoformat(last["at"])).days >= 7
            since = START if full else (today - dt.timedelta(RECENT)).isoformat()
            rows = self.client.fetch(since, today)
            if not rows["wellness"] or (full and not rows["activities"]):
                raise SyncError("Intervals.icu sent no data, so nothing was changed.")
            self.store.replace(rows, since, full, f"{len(rows['activities'])} activities and {len(rows['wellness'])} days since {since}")
            self.version += 1
        except SyncError as e:
            log.warning("Sync failed: %s", e)
            self.store.failed(str(e))
        except Exception as e:  # unexpected data: old data stays, and the schedule goes on
            log.exception("Sync failed")
            self.store.failed(f"Unexpected data from Intervals.icu ({type(e).__name__}). Details are in the log.")

    def start(self):
        def loop():
            last = self.store.last(ok=True)
            age = (dt.datetime.now() - dt.datetime.fromisoformat(last["at"])).total_seconds() if last else 1e9
            wait = max(0, self.hours * 3600 - age)
            while not self.stopped.wait(wait):
                self.run()
                wait = self.hours * 3600
        threading.Thread(target=loop, daemon=True, name="sync").start()
