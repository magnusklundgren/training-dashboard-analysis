"""The rules carried over from the first dashboard (build.py).

tests/test_reference.py checks that these give the same numbers.
"""
import datetime as dt
import math
import statistics as st
from collections import defaultdict
from functools import cached_property

LEGACY_KM = {"1000": 1, "3000": 3, "5000": 5, "10000": 10}


def day(s):
    return dt.date.fromisoformat(s[:10])


def monday(d):
    return d - dt.timedelta(d.weekday())


def mean(v):
    return sum(v) / len(v) if v else None


def rnd(v, n=1):
    return None if v is None else round(v, n)


def nice(d):
    return f"{d.day} {d:%b}"


def mmss(s):
    s = int(round(s))
    return f"{s // 60}:{s % 60:02d}"


def is_indoor(a):
    return bool(a.get("trainer")) or a["type"] == "VirtualRide"


def dedupe(acts):
    """The same ride is sometimes recorded by both the watch and MyWhoosh. Keep the one with power."""
    kept, dropped = [], 0
    for a in sorted(acts, key=lambda a: a["start_date_local"]):
        p = kept[-1] if kept else None
        if p and p["type"] == a["type"]:
            gap = (dt.datetime.fromisoformat(a["start_date_local"]) - dt.datetime.fromisoformat(p["start_date_local"])).total_seconds()
            if gap < 0.8 * p["elapsed_time"]:
                dropped += 1
                if a.get("icu_weighted_avg_watts") and not p.get("icu_weighted_avg_watts"):
                    kept[-1] = a
                continue
        kept.append(a)
    return kept, dropped


class Season:
    """Everything derived from one set of synced data. Values are computed once, when first used."""

    def __init__(self, raw, config, log=""):
        self.raw, self.cfg, self.log = raw, config, log
        self.well = raw["wellness"]
        self.today = day(self.well[-1]["id"])
        self.acts, self.dropped = dedupe([a for a in raw["activities"] if a.get("type")])
        self.hidden = [a for a in raw["activities"] if not a.get("type")]
        self.by_id = {str(a["id"]): a for a in self.acts}

    @cached_property
    def runs(self):
        """Runs, including hidden Strava ones, whose best efforts give a minimum distance."""
        runs = []
        for a in self.acts:
            if a["type"] != "Run" or not a.get("distance"):
                continue
            hr, mx = a.get("average_heartrate"), a.get("max_heartrate")
            ok = bool(hr and mx and hr >= 140 and mx - hr < 35)
            runs.append(dict(id=a["id"], d=a["start_date_local"][:10], km=round(a["distance"] / 1000, 1), min=round(a["moving_time"] / 60),
                             pace=round(1000 / a["average_speed"]) if a.get("average_speed") else None,
                             hr=round(hr) if hr else None, max=mx, ok=ok, hidden=False,
                             mpb=a["average_speed"] * 60 / hr if ok and a.get("average_speed") else None))
        hidden = {str(a["id"]) for a in self.hidden}
        for c in self.raw["pace"]:
            done = [(km, c["best"][m]) for m, km in LEGACY_KM.items() if m in c["best"]]
            if str(c["id"]) in hidden and done:
                km, secs = done[-1]
                runs.append(dict(id=c["id"], d=c["start_date_local"][:10], km=km, min=round(secs / 60), pace=round(secs / km),
                                 hr=None, max=None, ok=False, hidden=True, mpb=None))
        return sorted(runs, key=lambda r: r["d"])

    @cached_property
    def weeks(self):
        if not self.runs:
            return []
        wk = defaultdict(lambda: [0, 0])
        for r in self.runs:
            wk[monday(day(r["d"]))][r["hidden"]] += r["km"]
        out, w = [], min(wk)
        while w <= self.today:
            out.append(dict(d=w.isoformat(), km=round(wk[w][0], 1), hidden=round(wk[w][1], 1)))
            w += dt.timedelta(7)
        return out

    @cached_property
    def week_totals(self):
        """Run distance of every full week."""
        return [w["km"] + w["hidden"] for w in self.weeks if day(w["d"]) + dt.timedelta(7) <= self.today]

    def series(self, key, scale=1, start=None):
        """[date, value, 7-day mean, usual low, usual high, readings in 7 days, usual mean] for each day.

        7-day means need 3 nights. The usual range is one standard deviation around the mean of the 60 days before that week.
        """
        start = start or self.cfg["real_wellness_from"]
        vals = {day(x["id"]): x[key] / scale for x in self.well if x.get(key) is not None and x["id"] >= start}
        out, d = [], dt.date.fromisoformat(start)
        while d <= self.today:
            wk = [vals[k] for i in range(7) if (k := d - dt.timedelta(i)) in vals]
            base = [vals[k] for i in range(7, 67) if (k := d - dt.timedelta(i)) in vals]
            m, s = (mean(base), st.stdev(base)) if len(base) >= 20 else (None, None)
            out.append([d.isoformat(), rnd(vals.get(d)), rnd(mean(wk)) if len(wk) >= 3 else None,
                        rnd(m - s) if m else None, rnd(m + s) if m else None, len(wk), rnd(m)])
            d += dt.timedelta(1)
        return out

    @cached_property
    def hrv(self):
        return self.series("hrv")

    @cached_property
    def rhr(self):
        return self.series("restingHR", start=self.cfg["real_resting_hr_from"])

    @cached_property
    def sleep(self):
        return self.series("sleepSecs", 3600)

    @cached_property
    def ctl(self):
        """[date, fitness, fatigue]"""
        return [[x["id"], round(x["ctl"], 1), round(x["atl"], 1)] for x in self.well
                if x["id"] >= "2025-06-01" and x.get("ctl") is not None and x.get("atl") is not None]

    @cached_property
    def eftp(self):
        out = []
        for x in self.well:
            v = next((s.get("eftp") for s in x.get("sportInfo") or [] if s.get("type") == "Ride"), None)
            if v and x["id"] >= self.cfg["outdoor_power_from"]:
                out.append([x["id"], round(v)])
        return out

    @cached_property
    def best_power(self):
        """Best 5 and 20 minutes per month, indoor (i) and outdoor (o) kept apart."""
        best = defaultdict(dict)
        for c in self.raw["power"]:
            a = self.by_id.get(str(c["id"]))
            if not a:
                continue
            for secs, name in (("300", "p5"), ("1200", "p20")):
                watts = c["best"].get(secs)
                k, m = name + ("i" if is_indoor(a) else "o"), best[c["start_date_local"][:7]]
                if watts and watts > m.get(k, (0,))[0]:
                    m[k] = (watts, c["start_date_local"][:10])
        return best

    @cached_property
    def months(self):
        out = []
        for m in sorted({a["start_date_local"][:7] for a in self.acts}):
            acts = [a for a in self.acts if a["start_date_local"][:7] == m]
            col = lambda s: rnd(mean([x[1] for x in s if x[0][:7] == m and x[1] is not None]))  # noqa: B023
            b, mp = self.best_power.get(m, {}), [r["mpb"] for r in self.runs if r["d"][:7] == m and r["mpb"] and r["km"] >= 3]
            p5k = [c["best"]["5000"] for c in self.raw["pace"] if c["start_date_local"][:7] == m and "5000" in c["best"]]
            out.append(dict(m=m, ride=rnd(sum(a["moving_time"] for a in acts if "Ride" in a["type"]) / 3600),
                            gym=sum(a["type"] == "WeightTraining" for a in acts),
                            km=rnd(sum(r["km"] for r in self.runs if r["d"][:7] == m)), ctl=rnd(mean([x[1] for x in self.ctl if x[0][:7] == m]), 0),
                            **{k: b.get(k) for k in ("p5o", "p20o", "p5i", "p20i")},
                            mpb=rnd(st.median(mp), 2) if len(mp) >= 2 else None, k5=min(p5k) if p5k else None,
                            hrv=col(self.hrv), rhr=col(self.rhr), sleep=col(self.sleep)))
        return out

    @cached_property
    def plan(self):
        """Recent and highest weekly load, and load per outdoor hour, for the planner."""
        loads = [x.get("ctlLoad") or 0 for x in self.well]
        six = [sum(loads[i:i + 42]) / 6 for i in range(max(1, len(loads) - 41))]
        rides = [a for a in self.acts if a["type"] == "Ride" and not a.get("trainer") and a.get("icu_weighted_avg_watts")
                 and a["start_date_local"] >= "2026-04"]
        hours = sum(a["moving_time"] for a in rides) / 3600
        return dict(recent=round(sum(loads[-28:]) / 4), max=int(math.ceil(max(six) / 25) * 25),
                    perHour=round(sum(a["icu_training_load"] or 0 for a in rides) / hours) if hours else None)

    @cached_property
    def checks(self):
        checks, today = [], self.today

        def check(name, state, text):
            checks.append(dict(name=name, state=state, text=text))

        def baseline(name, s, unit, bad):
            x = s[-1] if s else [None] * 7
            if x[2] is None or x[6] is None:
                return check(name, "none", f"Only {x[5] or 0} nights recorded in the last 7 days, too few to judge.")
            check(name, "watch" if bad(x) else "ok",
                  f"{x[2]:g} {unit} over the last 7 days ({x[5]} readings), against {x[6]:g} {unit} in the 60 days before.")
        baseline("HRV", self.hrv, "ms", lambda x: x[2] < x[3])
        baseline("Resting heart rate", self.rhr, "bpm", lambda x: x[2] >= x[6] + 5)
        sl = [x[1] for x in self.sleep[-7:] if x[1] is not None]
        if len(sl) < 3:
            check("Sleep", "none", f"Only {len(sl)} nights recorded in the last 7 days.")
        else:
            short = sum(v < 6.5 for v in sl)
            check("Sleep", "watch" if short >= 3 else "ok",
                  f"{mean(sl):.1f} h a night on average. {short} of {len(sl)} recorded nights under 6.5 h.")
        wt = [(day(x["id"]), x["weight"]) for x in self.well if x.get("weight")]
        old = [v for d, v in wt if 45 <= (wt[-1][0] - d).days <= 135] if wt else []
        if old and (today - wt[-1][0]).days <= 45:
            ch = (wt[-1][1] / mean(old) - 1) * 100
            check("Unplanned weight loss", "watch" if ch < -2 else "ok",
                  "Down more than 2% on the autumn or earlier average. Think fuelling first." if ch < -2
                  else f"None. Stable within {abs(ch):.0f}% of the average 2 to 4 months earlier.")
        else:
            check("Unplanned weight loss", "none", "No recent weight to compare.")
        good = [r for r in self.runs if r["mpb"] and r["km"] >= 3]
        if len(good) >= 9:
            ch = (st.median(r["mpb"] for r in good[-3:]) / st.median(r["mpb"] for r in good[-13:-3]) - 1) * 100
            check("Suppressed heart rate", "watch" if ch > 10 else "ok",
                  f"Speed per heartbeat is {abs(ch):.0f}% {'above' if ch > 0 else 'below'} your earlier runs. "
                  "A jump of over 10% upwards can be a sign of underfuelling.")
        cap = self.cfg["easy_hr_cap"]
        last = [r for r in self.runs if r["ok"]][-4:]
        over = sum(r["hr"] > cap for r in last)
        check("Easy-run heart rate", "watch" if over >= 2 else "ok",
              f"{over} of the last {len(last)} runs with usable heart rate averaged over {cap} bpm. Structured runs count too.")
        tot = self.week_totals
        if len(tot) >= 2:
            check("Run volume jump", "watch" if tot[-1] > 1.1 * max(tot[-5:-1]) else "ok",
                  f"{tot[-1]:.1f} km last full week. The highest of the four weeks before was {max(tot[-5:-1]):.1f} km.")
        return checks

    @cached_property
    def upcoming(self):
        horizon = (self.today + dt.timedelta(14)).isoformat()
        return [dict(d=e["start_date_local"][:10], name=e["name"]) for e in sorted(self.raw["events"], key=lambda e: e["start_date_local"])
                if e.get("category") == "WORKOUT" and self.today.isoformat() <= e["start_date_local"][:10] <= horizon
                and not e.get("paired_activity_id")]

    @cached_property
    def notes(self):
        notes = []
        for line in self.log.splitlines():
            p = [s.strip() for s in line.split("|", 2)]
            if len(p) == 3 and p[1] == "body":
                notes.append(dict(d=p[0], text=p[2]))
        return sorted(notes, key=lambda n: n["d"], reverse=True)

    @cached_property
    def goals(self):
        out, ftp, marathon = [], self.cfg["ftp_goal"], self.cfg["marathon_goal"]
        outdoor = [(v["p20o"][0], v["p20o"][1]) for v in self.best_power.values() if "p20o" in v]
        if self.eftp and outdoor:
            now, weeks = self.eftp[-1][1], (day(ftp["date"]) - self.today).days / 7
            peak, b20 = max(self.eftp, key=lambda x: x[1]), max(outdoor)
            out.append(dict(name=f"{ftp['watts']} W FTP by {day(ftp['date']):%B %Y}", now=f"{now} W estimated",
                            gap=f"+{ftp['watts'] - now} W, or {(ftp['watts'] - now) / weeks:.1f} W a week" if weeks > 0 else "The date has passed",
                            note=f"Highest estimate so far: {peak[1]} W on {nice(day(peak[0]))}. Best outdoor 20 minutes: {b20[0]} W on "
                                 f"{nice(day(b20[1]))}; {ftp['watts']} W FTP usually needs about {ftp['watts'] / .95:.0f} W."))
        thr = next((s["threshold_pace"] for s in self.raw["settings"] if "Run" in s["types"]), None)
        race = marathon["hours"] * 3600 / 42.195
        out.append(dict(name=marathon["text"], now=f"Threshold pace {mmss(1000 / thr)}/km" if thr else "No threshold pace set",
                        gap=f"Race pace {mmss(race)}/km",
                        note="Marathon pace has to be slower than threshold pace, so threshold must first become faster than race pace. "
                             "Steady weekly distance comes before that."))
        return out
