#!/usr/bin/env python3
"""Turn data/*.json into one self-contained index.html. No network access."""
import datetime as dt, json, math, pathlib, statistics as st
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text())
load = lambda n: json.loads((ROOT / "data" / f"{n}.json").read_text())
day = lambda s: dt.date.fromisoformat(s[:10])
monday = lambda d: d - dt.timedelta(d.weekday())
mean = lambda v: sum(v) / len(v) if v else None
rnd = lambda v, n=1: None if v is None else round(v, n)
nice = lambda d: f"{d.day} {d:%b}"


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


def build():
    raw, well = load("activities"), load("wellness")
    today = day(well[-1]["id"])
    acts, dropped = dedupe([a for a in raw if a.get("type")])
    by_id = {str(a["id"]): a for a in acts}
    hidden = {str(a["id"]): a for a in raw if not a.get("type")}

    # Runs, including hidden Strava ones, whose best efforts give a minimum distance.
    runs = []
    for a in acts:
        if a["type"] != "Run" or not a.get("distance"):
            continue
        hr, mx = a.get("average_heartrate"), a.get("max_heartrate")
        ok = bool(hr and mx and hr >= 140 and mx - hr < 35)
        runs.append(dict(d=a["start_date_local"][:10], km=round(a["distance"] / 1000, 1), min=round(a["moving_time"] / 60),
                         pace=round(1000 / a["average_speed"]) if a.get("average_speed") else None,
                         hr=round(hr) if hr else None, max=mx, ok=ok, hidden=False,
                         mpb=a["average_speed"] * 60 / hr if ok else None))
    pace = load("pace")
    for c in pace:
        if str(c["id"]) in hidden and c["secs"]:
            n = len(c["secs"]) - 1
            km = [1, 3, 5, 10][n]
            runs.append(dict(d=c["start_date_local"][:10], km=km, min=round(c["secs"][n] / 60), pace=round(c["secs"][n] / km),
                             hr=None, max=None, ok=False, hidden=True, mpb=None))
    runs.sort(key=lambda r: r["d"])

    wk = defaultdict(lambda: [0, 0])
    for r in runs:
        wk[monday(day(r["d"]))][r["hidden"]] += r["km"]
    first = min(wk)
    weeks, w = [], first
    while w <= today:
        weeks.append(dict(d=w.isoformat(), km=round(wk[w][0], 1), hidden=round(wk[w][1], 1)))
        w += dt.timedelta(7)

    # Wellness: 7-day means need 3 nights; the usual range is the 60 days before that week.
    def series(key, scale=1, start=CFG["real_wellness_from"]):
        vals = {day(x["id"]): x[key] / scale for x in well if x.get(key) is not None and x["id"] >= start}
        out, d = [], dt.date.fromisoformat(start)
        while d <= today:
            wk7 = [vals[k] for i in range(7) if (k := d - dt.timedelta(i)) in vals]
            base = [vals[k] for i in range(7, 67) if (k := d - dt.timedelta(i)) in vals]
            m, s = (mean(base), st.stdev(base)) if len(base) >= 20 else (None, None)
            out.append([d.isoformat(), rnd(vals.get(d)), rnd(mean(wk7)) if len(wk7) >= 3 else None,
                        rnd(m - s) if m else None, rnd(m + s) if m else None, len(wk7), rnd(m)])
            d += dt.timedelta(1)
        return out
    hrv, rhr, sleep = series("hrv"), series("restingHR", start=CFG["real_resting_hr_from"]), series("sleepSecs", 3600)

    ctl = [[x["id"], round(x["ctl"], 1), round(x["atl"], 1)] for x in well if x["id"] >= "2025-06-01"]
    eftp = []
    for x in well:
        v = next((s.get("eftp") for s in x["sportInfo"] if s.get("type") == "Ride"), None)
        if v and x["id"] >= CFG["outdoor_power_from"]:
            eftp.append([x["id"], round(v)])

    # Best 5- and 20-minute power per month, indoor and outdoor kept apart.
    best = defaultdict(dict)
    for c in load("power"):
        a, ws = by_id.get(str(c["id"])), c.get("watts") or []
        if not a:
            continue
        ind = bool(a.get("trainer")) or a["type"] == "VirtualRide"
        for i, name in enumerate(("p5", "p20")):
            if len(ws) > i and ws[i]:
                k = name + ("i" if ind else "o")
                m = best[c["start_date_local"][:7]]
                if ws[i] > m.get(k, (0,))[0]:
                    m[k] = (ws[i], c["start_date_local"][:10])

    months = []
    for m in sorted({a["start_date_local"][:7] for a in acts}):
        A = [a for a in acts if a["start_date_local"][:7] == m]
        hrs = lambda t: sum(a["moving_time"] for a in A if t(a["type"])) / 3600
        col = lambda s: rnd(mean([x[1] for x in s if x[0][:7] == m and x[1] is not None]))
        b, mp = best.get(m, {}), [r["mpb"] for r in runs if r["d"][:7] == m and r["mpb"] and r["km"] >= 3]
        p5k = [c["secs"][2] for c in pace if c["start_date_local"][:7] == m and len(c["secs"]) > 2]
        months.append(dict(m=m, ride=rnd(hrs(lambda t: "Ride" in t)), gym=sum(a["type"] == "WeightTraining" for a in A),
                           km=rnd(sum(r["km"] for r in runs if r["d"][:7] == m)), ctl=rnd(mean([x[1] for x in ctl if x[0][:7] == m]), 0),
                           **{k: b.get(k) for k in ("p5o", "p20o", "p5i", "p20i")},
                           mpb=rnd(st.median(mp), 2) if len(mp) >= 2 else None, k5=min(p5k) if p5k else None,
                           hrv=col(hrv), rhr=col(rhr), sleep=col(sleep)))

    # Load history for the planner.
    loads = [x.get("ctlLoad") or 0 for x in well]
    six = [sum(loads[i:i + 42]) / 6 for i in range(len(loads) - 41)]
    recent = sum(loads[-28:]) / 4
    R = [a for a in acts if a["type"] == "Ride" and not a.get("trainer") and a.get("icu_weighted_avg_watts") and a["start_date_local"] >= "2026-04"]
    per_hour = sum(a["icu_training_load"] or 0 for a in R) / (sum(a["moving_time"] for a in R) / 3600)

    # ---- checks -------------------------------------------------------------------------
    checks = []
    def check(name, state, text):
        checks.append(dict(name=name, state=state, text=text))
    def baseline(name, s, unit, bad):
        x = s[-1]
        if x[2] is None or x[6] is None:
            return check(name, "none", f"Only {x[5]} nights recorded in the last 7 days, too few to judge.")
        check(name, "watch" if bad(x) else "ok", f"{x[2]:g} {unit} over the last 7 days ({x[5]} readings), against {x[6]:g} {unit} in the 60 days before.")
    baseline("HRV", hrv, "ms", lambda x: x[2] < x[3])
    baseline("Resting heart rate", rhr, "bpm", lambda x: x[2] >= x[6] + 5)
    sl = [x[1] for x in sleep[-7:] if x[1] is not None]
    if len(sl) < 3:
        check("Sleep", "none", f"Only {len(sl)} nights recorded in the last 7 days.")
    else:
        short = sum(v < 6.5 for v in sl)
        check("Sleep", "watch" if short >= 3 else "ok", f"{mean(sl):.1f} h a night on average. {short} of {len(sl)} recorded nights under 6.5 h.")
    wt = [(day(x["id"]), x["weight"]) for x in well if x.get("weight")]
    old = [v for d, v in wt if 45 <= (wt[-1][0] - d).days <= 135] if wt else []
    if old and (today - wt[-1][0]).days <= 45:
        ch = (wt[-1][1] / mean(old) - 1) * 100
        check("Unplanned weight loss", "watch" if ch < -2 else "ok", "Down more than 2% on the autumn or earlier average. Think fuelling first." if ch < -2 else f"None. Stable within {abs(ch):.0f}% of the average 2 to 4 months earlier.")
    else:
        check("Unplanned weight loss", "none", "No recent weight to compare.")
    good = [r for r in runs if r["mpb"] and r["km"] >= 3]
    if len(good) >= 9:
        ch = (st.median(r["mpb"] for r in good[-3:]) / st.median(r["mpb"] for r in good[-13:-3]) - 1) * 100
        check("Suppressed heart rate", "watch" if ch > 10 else "ok",
              f"Speed per heartbeat is {abs(ch):.0f}% {'above' if ch > 0 else 'below'} your earlier runs. A jump of over 10% upwards can be a sign of underfuelling.")
    cap = CFG["easy_hr_cap"]
    last = [r for r in runs if r["ok"]][-4:]
    over = sum(r["hr"] > cap for r in last)
    check("Easy-run heart rate", "watch" if over >= 2 else "ok", f"{over} of the last {len(last)} runs with usable heart rate averaged over {cap} bpm. Structured runs count too.")
    full = [w for w in weeks if day(w["d"]) + dt.timedelta(7) <= today]
    tot = [w["km"] + w["hidden"] for w in full]
    check("Run volume jump", "watch" if tot[-1] > 1.1 * max(tot[-5:-1]) else "ok",
          f"{tot[-1]:.1f} km last full week. The highest of the four weeks before was {max(tot[-5:-1]):.1f} km.")

    # ---- upcoming, notes ------------------------------------------------------------------
    horizon = (today + dt.timedelta(14)).isoformat()
    upcoming = [dict(d=e["start_date_local"][:10], name=e["name"]) for e in sorted(load("events"), key=lambda e: e["start_date_local"])
                if e.get("category") == "WORKOUT" and today.isoformat() <= e["start_date_local"][:10] <= horizon and not e.get("paired_activity_id")]
    notes = []
    log = pathlib.Path(CFG["coaching_dir"]).expanduser() / "log.md"
    if log.exists():
        for line in log.read_text().splitlines():
            p = [s.strip() for s in line.split("|", 2)]
            if len(p) == 3 and p[1] == "body":
                notes.append(dict(d=p[0], text=p[2]))
    notes.sort(key=lambda n: n["d"], reverse=True)

    goal, now = CFG["ftp_goal"], eftp[-1][1]
    wleft = (day(goal["date"]) - today).days / 7
    peak = max(eftp, key=lambda x: x[1])
    thr = next((s["threshold_pace"] for s in load("settings") if "Run" in s["types"]), None)
    mp = CFG["marathon_goal"]["hours"] * 3600 / 42.195
    mmss = lambda s: f"{int(round(s)) // 60}:{int(round(s)) % 60:02d}"
    outs = [(v["p20o"][0], v["p20o"][1]) for v in best.values() if "p20o" in v]
    b20 = max(outs)
    goals = [dict(name=f"{goal['watts']} W FTP by {day(goal['date']):%B %Y}", now=f"{now} W estimated",
                  gap=f"+{goal['watts'] - now} W, or {(goal['watts'] - now) / wleft:.1f} W a week",
                  note=f"Highest estimate so far: {peak[1]} W on {nice(day(peak[0]))}. Best outdoor 20 minutes: {b20[0]} W on {nice(day(b20[1]))}; 300 W FTP usually needs about {goal['watts'] / .95:.0f} W."),
             dict(name=CFG["marathon_goal"]["text"], now=f"Threshold pace {mmss(1000 / thr)}/km" if thr else "No threshold pace set",
                  gap=f"Race pace {mmss(mp)}/km",
                  note="Marathon pace has to be slower than threshold pace, so threshold must first become faster than race pace. Steady weekly distance comes before that.")]
    facts = dict(ctl=round(ctl[-1][1]), ctl_peak=max(ctl, key=lambda x: x[1]), last4=round(sum(tot[-4:]) / 4, 1), eftp=now, eftp_peak=peak)
    data = dict(today=today.isoformat(), built=dt.datetime.now().strftime("%Y-%m-%d %H:%M"), cfg={k: v for k, v in CFG.items() if k != "coaching_dir"},
                runs=[{k: v for k, v in r.items() if k != "mpb"} for r in runs], weeks=weeks, hrv=hrv, rhr=rhr, sleep=sleep, ctl=ctl, eftp=eftp,
                months=months, checks=checks, upcoming=upcoming, notes=notes[:6], goals=goals, facts=facts,
                plan=dict(recent=round(recent), max=int(math.ceil(max(six) / 25) * 25), perHour=round(per_hour)),
                quality=dict(dup=dropped, hidden=len(hidden), doubtful=sum(not r["ok"] and not r["hidden"] for r in runs), runs=len(runs)))
    page = (ROOT / "template.html").read_text().replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out = ROOT / "index.html"
    out.write_text(page)
    out.chmod(0o600)
    return data


if __name__ == "__main__":
    d = build()
    print("Built index.html, data through", d["today"])
