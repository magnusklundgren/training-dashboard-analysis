#!/usr/bin/env python3
"""Read-only pull from Intervals.icu into data/*.json. Only GET requests are made.

Credentials: INTERVALS_API_KEY / INTERVALS_ATHLETE_ID if set (e.g. on a server),
otherwise the existing "Intervals" entry in the Claude Desktop config.
"""
import base64, datetime as dt, json, os, pathlib, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data"
START = "2025-01-01"


def credentials():
    key, ath = os.getenv("INTERVALS_API_KEY"), os.getenv("INTERVALS_ATHLETE_ID")
    if key and ath:
        return key, ath
    cfg = json.loads((pathlib.Path.home() / ".config/Claude/claude_desktop_config.json").read_text())
    env = cfg["mcpServers"]["Intervals"]["env"]
    return env["API_KEY"], env["ATHLETE_ID"]


def main():
    key, ath = credentials()
    ath = ath if ath.startswith("i") else "i" + ath
    auth = "Basic " + base64.b64encode(f"API_KEY:{key}".encode()).decode()
    today = dt.date.today()

    def get(path, **q):
        url = f"https://intervals.icu/api/v1/athlete/{ath}{path}"
        if q:
            url += "?" + urllib.parse.urlencode(q)
        req = urllib.request.Request(url, headers={"Authorization": auth, "User-Agent": "training-dashboard"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    end = today.isoformat()
    out = {
        "activities": get("/activities", oldest=START, newest=end + "T23:59:59"),
        "wellness": get("/wellness", oldest=START, newest=end),
        "events": get("/events", oldest=(today - dt.timedelta(days=84)).isoformat(),
                      newest=(today + dt.timedelta(days=28)).isoformat()),
    }
    span = dict(oldest=START, newest=end)
    out["power"] = get("/activity-power-curves", secs="300,1200,3600", type="Ride", **span)["curves"]
    out["pace"] = get("/activity-pace-curves", distances="1000,3000,5000,10000", type="Run", **span)["curves"]
    out["settings"] = get("/sport-settings")
    DATA.mkdir(mode=0o700, exist_ok=True)
    for name, rows in out.items():  # written only after every request succeeded
        tmp = DATA / f"{name}.json.tmp"
        tmp.write_text(json.dumps(rows))
        tmp.chmod(0o600)
        tmp.replace(DATA / f"{name}.json")
        print(name, len(rows))


if __name__ == "__main__":
    main()
