"""What each page shows. A page is plain data: tiles, then groups of cards. The templates and charts.js draw it.

Colours follow the thing, not the chart: s1 ride, s2 run, s3 gym, s4 other. Health and fitness use s1.
"""
import datetime as dt
import statistics as st
from dataclasses import dataclass

from . import insights as ins
from . import strength as sets
from .calc import day, is_indoor, mean, mmss, nice, rnd

NAV = (("today", "Today"), ("fitness", "Fitness"), ("cycling", "Cycling"), ("running", "Running"), ("strength", "Strength"),
       ("body", "Health"), ("history", "History"), ("activities", "Activities"), ("data", "Data"))
SITES = (("Intervals.icu", "https://intervals.icu/"), ("Strava", "https://www.strava.com/athlete/training"), ("Garmin Connect", "https://connect.garmin.com/modern/activities"))
RANGES = (("90", "3 months"), ("182", "6 months"), ("365", "12 months"), ("ytd", "Year to date"))
RANGED = {"fitness", "cycling", "running", "strength", "body", "history"}
SEASON_STARTS = (("01-01", "1 January"), ("02-01", "1 February"), ("03-01", "1 March"), ("04-01", "1 April"))
SEASON = "03-01"  # when config.json doesn't say
SPORT_COLOR = {"Ride": "s1", "Run": "s2", "Gym": "s3", "Other": "s4"}


@dataclass(frozen=True)
class Window:
    """The days a page shows, both ends included. `date in window` works on ISO dates.
    Only a past season has an end, so what was logged after the last sync still shows."""
    start: str
    end: str | None = None

    def __contains__(self, d):
        return self.start <= d and (not self.end or d <= self.end)

    def week(self, monday):
        """Whether any day of the week from this Monday is shown"""
        return (monday + dt.timedelta(6)).isoformat() >= self.start and (not self.end or monday.isoformat() <= self.end)


def ranges(s, season=SEASON):
    """[(key, name)] for the range buttons. A past season has its first year in the key, so it survives a change of start date."""
    past = [(f"season-{b.year}", ins.season_name(b)) for b in reversed(ins.season_begins(s, season)[:-1])]
    # From 1 January this season is the year to date.
    return [*RANGES, *([("season", "This season")] if season != "01-01" else []), *past, ("all", "All time")]


def window(s, span, season=SEASON):
    first, end = min((ins.date(a) for a in s.acts + s.hidden), default=s.today.isoformat()), None
    if span == "all":
        return Window(first)
    if span == "ytd":
        start = dt.date(s.today.year, 1, 1)
    elif span == "season":
        start = ins.season_begin(s.today, season)
    elif span.startswith("season-"):
        start = dt.date(int(span[7:]), int(season[:2]), int(season[3:]))
        end = (start.replace(year=start.year + 1) - dt.timedelta(1)).isoformat()
    else:
        start = s.today - dt.timedelta(int(span))
    return Window(max(first, start.isoformat()), end)


def cut(points, win):
    return [p for p in points if p[0] in win]


def line(name, pts, color="s1", **more):
    return dict(kind="line", name=name, color=color, pts=pts, **more)


def dots(name, pts, color="s1", **more):
    return dict(kind="dot", name=name, color=color, pts=pts, **more)


def bars(name, pts, color="s1", **more):
    return dict(kind="bar", name=name, color=color, pts=pts, **more)


def plot(title, sub, series, how=None, wide=False, **spec):
    has = any(p[1] is not None for q in series for p in q["pts"])
    return dict(kind="plot", title=title, sub=sub, how=how, wide=wide,
                spec={"type": "plot", "x": "time", "title": title, "series": series} | spec if has else None)


def tile(label, value, note="", spark=None, href=None):
    return dict(label=label, value=value, note=note, spark=spark_path(spark), href=href)


def spark_path(values):
    v = [x for x in values or [] if x is not None]
    if len(v) < 5:
        return None
    lo, hi = min(v), max(v)
    pts = [(100 * i / (len(v) - 1), 22 - 20 * (x - lo) / ((hi - lo) or 1)) for i, x in enumerate(v)]
    return " ".join(f"{'L' if i else 'M'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))


def group(title, *cards, note=None, folded=False, seasons=None):
    """Cards sit two in a row. One that would sit alone gets the full width instead."""
    cards, alone = [c for c in cards if c], None
    for c in cards:
        if c.get("wide"):
            if alone:
                alone["wide"] = True
            alone = None
        else:
            alone = None if alone else c
    if alone:
        alone["wide"] = True
    return dict(title=title, note=note, cards=cards, folded=folded, seasons=seasons)


def table(title, head, rows, sub=None, wide=True, how=None):
    """A cell is text, or (text, link)."""
    return dict(kind="table", title=title, sub=sub, head=head, rows=rows, wide=wide, how=how)


def health_series(title, unit, series, win, how, invert=False):
    a = cut(series, win)
    return plot(title, unit, [dots("One day", [[p[0], p[1]] for p in a], "mute", small=True),
                              line("7-day average", [[p[0], p[2]] for p in a], end=True)], how,
                band=dict(name="Usual range", pts=[[p[0], p[3], p[4]] for p in a if p[3] is not None]))


def by_sport(totals, win, digits=1):
    keys = [k for k in ins.SPORTS if any(v[k] for v in totals.values())]
    return [bars(k, [[w.isoformat(), round(v[k], digits)] for w, v in totals.items() if win.week(w)],
                 SPORT_COLOR[k]) for k in keys]


def activity_row(a):
    name = a.get("name") or "Unnamed"
    if not a.get("type"):
        return [nice(day(ins.date(a))), ("Unknown session", f"/activities/{a['id']}"), "–", "–", "–", "–", "–"]
    km, hr = a.get("distance"), a.get("average_heartrate")
    return [f"{nice(day(ins.date(a)))} {ins.date(a)[:4]}", (name, f"/activities/{a['id']}"), a["type"].replace("WeightTraining", "Gym"),
            ins.hm(a["moving_time"]), f"{km / 1000:.1f} km" if km else "–", f"{hr:.0f}" if hr else "–", f"{ins.load(a):.0f}" if ins.load(a) else "–"]


ACTIVITY_HEAD = ["Date", "Session", "Type", "Time", "Distance", "Avg HR", "Load"]

FORM_HOW = ("Fitness (CTL) is your average daily load, weighted over about 42 days. Fatigue (ATL) is the same over 7 days. Form is fitness "
            "minus fatigue. They come from Intervals.icu. They barely notice gym work or the impact of running, so judge running by weekly "
            "distance instead. A change in your FTP setting also moves them without any change in you.")


def fitness_chart(s, win, how=True):
    c, ahead = cut(s.ctl, win), [] if win.end else ins.planned(s)
    series = [line("Fatigue (ATL)", [[p[0], p[2]] for p in c], "s2", thin=True), line("Fitness (CTL)", [[p[0], p[1]] for p in c], end=not ahead)]
    if ahead:
        series += [line("Fatigue if you do the plan", [[p[0], p[2]] for p in ahead], "s2", dash=True, thin=True),
                   line("Fitness if you do the plan", [[p[0], p[1]] for p in ahead], dash=True, end=True)]
    return plot("Fitness and fatigue", "Training load per day. " + ("Dashed lines follow what is in your calendar." if ahead else ""), series,
                FORM_HOW if how else None, wide=True, y0=0)


# ---- pages ---------------------------------------------------------------------------------

def today(s, win, plan=None, notes=None):
    week = dt.timedelta(7)
    loads, hours = ins.daily_load(s), ins.weekly(s, lambda a: a["moving_time"] / 3600)
    last7 = [a for a in s.acts if day(ins.date(a)) > s.today - week]
    months = [a for a in s.acts if s.today - 5 * week < day(ins.date(a)) <= s.today - week]
    tiles, f = [], ins.form(s)
    if s.ctl:
        ch = s.ctl[-1][1] - s.ctl[-29][1] if len(s.ctl) > 28 else 0
        tiles.append(tile("Fitness (CTL)", f"{s.ctl[-1][1]:.0f}", f"{ch:+.0f} in 4 weeks", [x[1] for x in s.ctl[-90:]], "/fitness"))
    if f:
        tiles.append(tile("Form", f"{f[-1][1]:+.0f}", ins.form_word(f[-1][1]).capitalize(), [x[1] for x in f[-90:]], "/fitness"))
    tiles.append(tile("Last 7 days", f"{sum(a['moving_time'] for a in last7) / 3600:.1f} h",
                      f"usually {sum(a['moving_time'] for a in months) / 3600 / 4:.1f} h", [sum(v.values()) for v in list(hours.values())[-13:]], "/history"))
    tot = s.week_totals
    if tot:
        tiles.append(tile("Running", f"{sum(tot[-4:]) / 4:.1f} km", "a week, last 4 full weeks", tot[-13:], "/running"))
    if s.eftp:
        peak = max(s.eftp, key=lambda x: x[1])
        tiles.append(tile("Estimated FTP", f"{s.eftp[-1][1]} W", f"peak {peak[1]} W on {nice(day(peak[0]))}", [x[1] for x in s.eftp[-180:]], "/cycling"))
    for name, series, unit in (("HRV", s.hrv, "ms"), ("Resting heart rate", s.rhr, "bpm"), ("Sleep", s.sleep, "h")):
        x = series[-1] if series else None
        if x and x[2] is not None:
            digits = 1 if unit == "h" else 0
            tiles.append(tile(name, f"{x[2]:.{digits}f} {unit}", f"7 days, usually {x[6]:.{digits}f}" if x[6] else "7-day average",
                              [p[2] for p in series[-90:]], "/body"))
    recent = sorted(s.acts + s.hidden, key=ins.date, reverse=True)[:7]
    lately = Window((s.today - dt.timedelta(120)).isoformat())
    daily = [[(s.today - dt.timedelta(i)).isoformat(), round(loads.get(s.today - dt.timedelta(i), 0))] for i in range(41, -1, -1)]
    return dict(title="Today", intro=f"{s.today:%A} {s.today.day} {s.today:%B %Y}", tiles=tiles, groups=[
        group("", dict(kind="findings", title="What stands out", items=ins.findings(s)[:8]), dict(kind="checks", title="Warning signs", items=sorted(
            s.checks, key=lambda c: ("watch", "none", "ok").index(c["state"])))),
        group("", dict(kind="builder", title="Running this week", plan=plan, wide=True, short=True)) if plan else group(""),
        group("Where you are heading", fitness_chart(s, lately, how=False),
              dict(kind="list", title="Coming up", items=[(nice(day(x["d"])), x["name"]) for x in s.upcoming], empty="Nothing planned for the next 14 days."),
              plot("Load per day", "The last six weeks", [bars("Load", daily)], day_bars=True)),
        group("Lately", table("Latest sessions", ACTIVITY_HEAD, [activity_row(a) for a in recent]),
              table("Goals", ["Goal", "Now", "Needed", "Context"], [[g["name"], g["now"], g["gap"], g["note"]] for g in s.goals]),
              dict(kind="list", title="Body notes from the coach log", wide=True, items=[(nice(day(n["d"])), n["text"]) for n in s.notes[:6]],
                   empty="No coach log found."))])


def fitness(s, win):
    f, r = ins.form(s), ins.ramp(s)
    loads = ins.weekly(s, ins.load)
    hours = ins.weekly(s, lambda a: a["moving_time"] / 3600)
    zones = {w: v for w, v in ins.weekly_intensity(s).items() if win.week(w)}
    total = [sum(v[i] for v in zones.values()) for i in range(3)]
    tiles = []
    if s.ctl:
        peak = max(s.ctl, key=lambda x: x[1])
        tiles += [tile("Fitness (CTL)", f"{s.ctl[-1][1]:.0f}", f"peak {peak[1]:.0f} on {nice(day(peak[0]))}"),
                  tile("Fatigue (ATL)", f"{s.ctl[-1][2]:.0f}", "last 7 days weigh most")]
    if f:
        tiles.append(tile("Form", f"{f[-1][1]:+.0f}", ins.form_word(f[-1][1]).capitalize()))
    if sum(total):
        tiles.append(tile("Easy share", f"{100 * total[0] / sum(total):.0f}%", "of ride and run time in this range, aim about 80%"))
    ranges = [bars(n, [[w.isoformat(), round(v[i], 2)] for w, v in zones.items()], c) for i, (n, c) in
              enumerate((("Easy", "o1"), ("Moderate", "o2"), ("Hard", "o3")))]
    mono = cut(ins.monotony(s), win)
    return dict(title="Fitness", intro="Load, fatigue and where they are taking you.", tiles=tiles, groups=[
        group("Balance", fitness_chart(s, win),
              plot("Form", "How fresh you start the day", [line("Form", cut(f, win), end=True)],
                   "Below -30 is high strain, -30 to -10 builds fitness, 5 to 25 is fresh. Above 25 usually means you are losing fitness.",
                   refs=[dict(v=5, label="Fresh"), dict(v=-10, label="Building"), dict(v=-30, label="High strain")]),
              plot("Ramp rate", "Change in fitness over 7 days", [line("Change in 7 days", cut(r, win), end=True)],
                   "Your own rule is no more than about 5 to 7 points a week.", refs=[dict(v=5, label="Your limit, from 5")])),
        group("What it is made of", plot("Load per week", "By sport, weeks starting Monday", by_sport(loads, win, 0), week_bars=True),
              plot("Hours per week", "By sport", by_sport(hours, win), week_bars=True),
              plot("Intensity per week", "Hours easy, moderate and hard, riding and running", ranges,
                   "Outdoor rides use power zones. Indoor rides and runs use heart rate, because trainer watts are unreliable and the FTP setting for indoor rides has changed. "
                   "Easy is up to 91% of threshold heart rate, moderate up to 100%.", week_bars=True),
              plot("Monotony", "Average daily load divided by its variation, weeks with 3 or more sessions",
                   [dots("Monotony", [m[:2] for m in mono])],
                   "High when every day looks the same. Above 2 together with a high load is linked to getting ill or worn out. A rule of thumb.",
                   refs=[dict(v=2, label="High, from 2")], y0=0)),
        group("What if", dict(kind="planner", which="load", title="Training load", wide=True,
                              sub="Where fitness would be if you build to a steady weekly load."))])


def cycling(s, win):
    rides = [a for a in s.acts if ins.sport(a) == "Ride"]
    here = [a for a in rides if ins.date(a) in win]
    goal, tiles = s.cfg["ftp_goal"], []
    if s.eftp:
        tiles.append(tile("Estimated FTP", f"{s.eftp[-1][1]} W", f"goal {goal['watts']} W by {nice(day(goal['date']))} {goal['date'][:4]}"))
    now, all_time = (ins.power_best(s, since=x) for x in ((s.today - dt.timedelta(90)).isoformat(), None))
    if 1200 in all_time:
        tiles.append(tile("Best 20 min", f"{all_time[1200][0]} W", nice(day(all_time[1200][1])) + (
            f", last 90 days {now[1200][0]} W" if 1200 in now else "")))
    tiles += [tile("Riding in this range", f"{sum(a['moving_time'] for a in here) / 3600:.0f} h", f"{len(here)} rides"),
              tile("Distance outdoors", f"{sum((a.get('distance') or 0) for a in here if not is_indoor(a)) / 1000:,.0f} km",
                   f"{sum(a.get('total_elevation_gain') or 0 for a in here if not is_indoor(a)):,.0f} m climbed")]
    road = [m for m in s.months if m["p20o"] and m["p20o"][1] >= s.cfg["outdoor_power_from"]]
    before = ins.power_best(s, until=(s.today - dt.timedelta(90)).isoformat(), since=(s.today - dt.timedelta(180)).isoformat())
    curve = [line(n, [[k, v[0], nice(day(v[1])) + " " + v[1][:4]] for k, v in b.items()], c, **m) for n, b, c, m in
             (("All time", all_time, "mute", {}), ("The 90 days before", before, "s2", {}), ("Last 90 days", now, "s1", {})) if b]
    indoor = ins.power_best(s, reference=True)
    monthly = lambda secs: [line("Giant meter", cut(ins.monthly_best(s, secs), win), "s1", marks=True, gap=75),
                            line("Trainer, indoor reference", cut(ins.monthly_best(s, secs, reference=True), win), "mute", marks=True, gap=75)]
    eff = ins.ride_efficiency(s)
    colors = {"Giant meter": "s1", "Trainer": "mute"}
    dist = ins.weekly(s, lambda a: 0 if ins.sport(a) != "Ride" or is_indoor(a) else (a.get("distance") or 0) / 1000)
    climb = ins.weekly(s, lambda a: 0 if ins.sport(a) != "Ride" or is_indoor(a) else a.get("total_elevation_gain") or 0)
    wk = lambda t: [[w.isoformat(), round(v["Ride"])] for w, v in t.items() if win.week(w)]
    zones = {}
    for a in here:
        if not is_indoor(a):
            for z in a.get("icu_zone_times") or []:
                if z["id"][0] == "Z":
                    zones[z["id"]] = zones.get(z["id"], 0) + z["secs"] / 3600
    zone = dict(Z1="Recovery", Z2="Endurance", Z3="Tempo", Z4="Threshold", Z5="VO2 max", Z6="Anaerobic", Z7="Sprint")
    return dict(title="Cycling", intro="The Giant meter is the truth. Trainer watts are only an indoor reference.", tiles=tiles, groups=[
        group("Power", plot(f"Road to {goal['watts']} W", "Outdoor FTP in watts, whole history",
                            [line("Steady path to the goal", [[s.today.isoformat(), s.eftp[-1][1]], [goal["date"], goal["watts"]]] if s.eftp else [], "mute", dash=True, end=True),
                             line("Estimated FTP", s.eftp), dots("95% of the month's best 20 minutes", [[m["p20o"][1], round(m["p20o"][0] * .95)] for m in road], "s2")],
                            "The estimate jumps after a hard effort and fades without one, so a fall in winter isn't all lost fitness.", wide=True),
              plot("Power curve", "Best average watts for each duration, Giant meter", curve,
                   "Where the blue line sits close to the grey one, you are near your best. A gap can also mean you simply haven't tried that duration lately.",
                   wide=True, x="log", xfmt="secs", unit="W", y0=0)),
        group("Aerobic engine", plot("Watts per heartbeat", "Zone 2 riding, at least 20 steady minutes",
                                     [dots("Trainer, indoor reference" if k == "Trainer" else k, [[p[0], p[1], p[2].get("name")] for p in cut(v, win)], colors.get(k, "s4")) for k, v in eff.items() if cut(v, win)],
                                     "Higher means more power for the same heart rate. Trust the Giant dots. The trainer reads too low on some days and too high on others, so its dots say little about you. Heat, caffeine and poor sleep "
                                     "move it too. A sudden large jump up, with a heart rate that won't rise, can be a sign of underfuelling."),
              plot("Heart rate drift", "Percent, outdoor rides of an hour or more", [dots("Drift", [[p[0], p[1], p[2].get("name")] for p in cut(ins.drift(s), win)])],
                   "How much heart rate rises against power in the second half. Under 5% on a steady ride is good endurance. Stops and hills blur it. "
                   "Values that keep being strongly negative can be a sign of underfuelling.", refs=[dict(v=5, label="Good, under 5%")], nearest=True)),
        group("Volume", plot("Outdoor distance per week", "km", [bars("Distance", wk(dist))], week_bars=True),
              plot("Climbing per week", "metres", [bars("Climbing", wk(climb))], week_bars=True)),
        group("More detail", plot("Best 20 minutes per month", "Watts", monthly(1200), "Don't compare the two lines. Trainer watts are only a rough reference for other indoor rides."),
              plot("Best 5 minutes per month", "Watts", monthly(300)),
              dict(kind="plot", title="Time in power zones", sub="Hours outdoors in this range", how="Zones follow the FTP that was set on the day.",
                   spec=dict(type="hbar", unit="h", title="Time in power zones", rows=[[f"{z} {zone.get(z, '')}", round(h, 1)] for z, h in sorted(zones.items())]) if zones else None),
              table("Power records", ["Duration", "Giant meter", "Date", "Indoor reference", "Date"],
                    [[ins.duration(k), *cell(all_time.get(k)), *cell(indoor.get(k))] for k in sorted(set(all_time) | set(indoor))], wide=False), folded=True)])


def cell(best):
    return [(f"{best[0]} W", f"/activities/{best[2]}"), f"{nice(day(best[1]))} {best[1][:4]}"] if best else ["–", "–"]


def running(s, win, plan=None, notes=None):
    cap, step = s.cfg["easy_hr_cap"], s.cfg["run_steps_km_per_week"][-1]
    runs = [r for r in s.runs if r["d"] in win]
    weeks = [w for w in s.weeks if win.week(day(w["d"]))]
    each = {}
    for r in runs:
        each.setdefault((day(r["d"]) - dt.timedelta(day(r["d"]).weekday())).isoformat(), []).append(r)
    per = lambda f: [[w["d"], f(each.get(w["d"], []))] for w in weeks]
    tot, pred = s.week_totals, ins.predictions(s)
    tiles = [tile("Distance per week", f"{sum(tot[-4:]) / 4:.1f} km", "average of the last 4 full weeks")] if tot else []
    if s.runs:
        last = s.runs[-1]
        tiles.append(tile("Latest run", f"{last['km']} km", f"{nice(day(last['d']))}, {mmss(last['pace'])}/km" if last["pace"] else nice(day(last["d"]))))
    month = [r for r in s.runs if r["d"] > (s.today - dt.timedelta(28)).isoformat()]
    tiles.append(tile("Minutes, last 28 days", str(sum(r["min"] for r in month)), f"{len(month)} runs"))
    if pred:
        tiles.append(tile("5 km form", mmss(pred["races"][0][1]), f"from {pred['base'] / 1000:g} km on {nice(day(pred['date']))}"))
    good = [r for r in runs if r["ok"]]
    acts = {str(a["id"]): a for a in s.acts}
    form = lambda key, digits: [[r["d"], round(acts[str(r["id"])][key], digits)] for r in runs
                                if not r["hidden"] and acts[str(r["id"])].get(key)]
    half = good[len(good) // 2]["d"] if len(good) >= 10 else None
    scatter = [dots(n, [[r["hr"], r["pace"], f"{nice(day(r['d']))}, {r['km']} km"] for r in good if r["pace"] and keep(r)], c) for n, keep, c in
               ((("Earlier half", lambda r: r["d"] < half, "s2"), ("Later half", lambda r: r["d"] >= half, "s1")) if half else (("Runs", lambda r: True, "s1"),))]
    efforts = [plot(f"Best {name}", "minutes per run, records marked", [dots("Fastest in the run", [[x[0], x[1]] for x in b if not x[3]], "mute"),
                                                                 dots("Record at the time", [[x[0], x[1]] for x in b if x[3]], "s2")], fmt="time", invert=True)
               for name, m in (("1 km", 1000), ("3 km", 3000), ("5 km", 5000), ("10 km", 10000)) if len(b := cut(ins.run_best(s, m), win)) > 1]
    return dict(title="Running", intro="Weekly distance and how your body takes it matter more here than fitness points.", tiles=tiles, groups=[
        group("Mileage builder", dict(kind="builder", title="How far to run", plan=plan, wide=True), dict(kind="pain", title="Pain check", plan=plan, notes=notes),
              dict(kind="limits", title="Your limits", plan=plan)) if plan else group(""),
        group("Volume", plot("Distance per week", "km, weeks starting Monday", [bars("Recorded", [[w["d"], w["km"]] for w in weeks], "s2"),
                                                                              bars("Hidden Strava runs, at least", [[w["d"], w["hidden"]] for w in weeks], "s4")],
                             refs=[dict(v=step["km"], label=step["label"])], week_bars=True, wide=True),
              plot("Longest run per week", "km", [bars("Longest run", per(lambda r: max((x["km"] for x in r), default=0)), "s2")], week_bars=True),
              plot("Runs per week", "", [bars("Runs", per(len), "s2")], week_bars=True, whole=True),
              pain_chart(notes or {}, win),
              plot("Minutes per week", "All runs", [bars("Minutes", per(lambda r: sum(x["min"] for x in r)), "s2")], week_bars=True)),
        group("Effort", plot("Average heart rate per run", "bpm", [dots("Doubtful reading", [[r["d"], r["hr"], f"{r['km']} km"] for r in runs if r["hr"] and not r["ok"]], "mute", ring=True),
                                                                   dots("Usable reading", [[r["d"], r["hr"], f"{r['km']} km at {mmss(r['pace'])}/km"] for r in good if r["pace"]], "s2")],
                             "Doubtful means an average under 140 or a maximum at least 35 above the average, which usually is the sensor. Structured runs count too.",
                             refs=[dict(v=cap, label=f"Easy cap {cap}")]),
              plot("Metres per heartbeat", "Runs of 3 km or more with a usable heart rate", [dots("Metres per heartbeat", [[r["d"], round(r["mpb"], 2)] for r in good if r["km"] >= 3 and r["mpb"]], "s2")],
                   "Higher means faster for the same heart rate. It rises slowly with aerobic fitness. A sudden jump of over 10% can be a sign of underfuelling."),
              plot("Pace against heart rate", "min/km, one dot per run", scatter, "When you get fitter, the dots move up (faster) and left (lower heart rate).",
                   x="linear", xname="Average heart rate, bpm", fmt="time", invert=True, nearest=True)),
        group("Speed", *efforts, table("What your best recent run suggests", ["Distance", "Time", "Pace"], [[n, clock(t), f"{mmss(t / km)}/km"] for (n, t), km in zip(pred["races"], (5, 10, 21.0975, 42.195))],
                                       f"From {pred['base'] / 1000:g} km in {clock(pred['time'])} on {nice(day(pred['date']))}. A formula, not a promise: "
                                       "the longer distances assume you have trained for them.", wide=False) if pred else None),
        group("What if", dict(kind="planner", which="run", title=f"The way to {step['label']}", wide=True, sub="Build distance first, then add another run a week. A limit from a physio or doctor always comes first.")),
        group("Running form", plot("Cadence", "steps per minute", [dots("Cadence", [[d, round(v * 2)] for d, v in form("average_cadence", 1)], "s2")]),
              plot("Ground contact", "milliseconds", [dots("Ground contact", form("average_stance_time", 0), "s2")]),
              plot("Step length", "metres", [dots("Step length", form("average_stride", 2), "s2")]),
              plot("Vertical ratio", "Bounce as percent of step length, lower is more economical", [dots("Vertical ratio", form("average_vertical_ratio", 1), "s2")]),
              note="All four change with pace, so compare runs of about the same speed.", folded=True)])


def pain_chart(notes, win):
    here = {d: n for d, n in notes.items() if d in win}
    return plot("Pain", "Out of 10, by run", [dots("During the run", [[d, n["during"], "building" if n["building"] else None] for d, n in here.items()], "s2"),
                                              dots("The morning after", [[d, n["morning"]] for d, n in here.items()], "s1")], y0=0, whole=True, pad=1)


def clock(secs):
    return f"{int(secs) // 3600}:{int(secs) % 3600 // 60:02d}:{int(secs) % 60:02d}" if secs >= 3600 else mmss(secs)


def gym_kind(a):
    n = (a.get("name") or "").upper()
    return "A" if n.endswith(" A") or " A " in n else "B" if n.endswith(" B") or " B " in n else "Not named"


def gym_groups(s, win, rows, gym, prefs, now):
    ex, days, charts = gym["exercises"], {}, []
    for r in rows:
        days.setdefault((r["day"], r["routine"]), {}).setdefault(r["exercise"], []).append(r)
    name = lambda k: gym["routines"].get(k, {}).get("name", k)
    for key in dict.fromkeys(r["exercise"] for r in rows if r["day"] in win and r["exercise"] in ex):
        past = [x for x in reversed(sets.sessions(rows, key)) if x[0] in win]
        if any(r["weight"] for _, x in past for r in x):
            charts.append(plot(ex[key]["name"], "kg", [line("Heaviest set", [[d, max(r["weight"] for r in x), sets.text(x, ex[key])] for d, x in past], "s3"),
                                                       dots("Estimated best single", [[d, round(sets.best(x), 1) if sets.best(x) else None] for d, x in past], "mute")]))
        else:
            charts.append(plot(ex[key]["name"], "reps", [line("Best set", [[d, max(r["reps"] for r in x), sets.text(x, ex[key])] for d, x in past], "s3")], whole=True))
    ahead = [(e["start_date_local"][:10], e.get("name") or "Gym") for e in s.raw["events"] if e.get("category") == "WORKOUT" and e.get("type") == "WeightTraining"
             and now <= e["start_date_local"][:10] and gym_kind(e) in gym["routines"] and sets.heavy(gym, gym_kind(e))]
    warn = [(nice(day(d)), f"{n}: {why}") for d, n in sorted(ahead) for why in sets.clashes(s, d)]
    logged = [[(f"{nice(day(d))} {d[:4]}", f"/gym/{d}/{k}"), name(k), "; ".join(f"{ex.get(e, {}).get('name', e)} {sets.text(x, ex.get(e, {}))}" for e, x in done.items())]
              for (d, k), done in sorted(days.items(), reverse=True) if d in win]
    return [group("", dict(kind="gym", title="Log a session", today=now, routines=[(k, v["name"], (now, k) in days) for k, v in gym["routines"].items()], wide=True),
                  dict(kind="list", title="Heavy legs at a bad time", items=warn, wide=True) if warn else None),
            group("Exercises", *charts, note="The best single is a formula, from sets of up to 12 reps. Never test it because of a number here.") if charts else group(""),
            group("", table("Logged sessions", ["Date", "Session", "Sets"], logged) if logged else None,
                  dict(kind="gymlimits", title="Your limits", frozen=prefs.get("frozen", True)))]


def strength(s, win, rows=(), plan=None, prefs=None, now=None):
    gym = [a for a in s.acts if ins.sport(a) == "Gym"]
    here = [a for a in gym if ins.date(a) in win]
    count = ins.weekly(s, lambda a: 1)
    tiles = [tile("Sessions in this range", str(len(here)), "")]
    if gym:
        tiles.append(tile("Last session", f"{(s.today - day(ins.date(gym[-1]))).days} days ago", nice(day(ins.date(gym[-1])))))
    lifted = [a for a in here if a.get("kg_lifted")]
    if lifted:
        tiles += [tile("Lifted per session", f"{st.median(a['kg_lifted'] for a in lifted):,.0f} kg", "median: sets × reps × weight"),
                  tile("Time per session", f"{st.median(a['moving_time'] for a in here) / 60:.0f} min", "median")]
    return dict(title="Strength", intro="Log sets here during the session. Time and load come from Intervals.icu.", tiles=tiles, groups=[
        *(gym_groups(s, win, rows, plan, prefs, now) if plan else ()),
        group("", plot("Sessions per week", "Your aim is 1 to 2", [bars("Sessions", [[w.isoformat(), v["Gym"]] for w, v in count.items() if win.week(w)], "s3")],
                       week_bars=True, wide=True, whole=True),
              plot("Weight lifted per session", "kg in total", [dots(f"Gym {k}" if len(k) == 1 else k, [[ins.date(a), round(a["kg_lifted"]), a.get("name")] for a in lifted if gym_kind(a) == k], c)
                                                                for k, c in (("A", "s1"), ("B", "s2"), ("Not named", "s3")) if any(gym_kind(a) == k for a in lifted)],
                   "Sets times reps times weight. It rises with more reps as easily as with more weight, so it shows volume, not strength. Compare A with A and B with B."),
              plot("Minutes per session", "", [dots("Minutes", [[ins.date(a), round(a["moving_time"] / 60)] for a in here], "s3")]),
              table("Sessions", ["Date", "Session", "Time", "Lifted", "Load"], [[f"{nice(day(ins.date(a)))} {ins.date(a)[:4]}", (a.get("name") or "Unnamed", f"/activities/{a['id']}"), ins.hm(a["moving_time"]),
                                                                       f"{a['kg_lifted']:,.0f} kg" if a.get("kg_lifted") else "–", f"{ins.load(a):.0f}"] for a in reversed(here)]))])


def health(s, win):
    get = lambda key, first=None: [[w["id"], w[key]] for w in s.well if w.get(key) is not None and w["id"] in win and w["id"] >= (first or "")]
    real = s.cfg["real_wellness_from"]
    steps = [p for p in get("steps") if p[0] < s.today.isoformat()]  # today is not over yet
    tiles = []
    for name, series, unit in (("HRV", s.hrv, "ms"), ("Resting heart rate", s.rhr, "bpm"), ("Sleep", s.sleep, "h")):
        x = series[-1] if series else None
        if x:
            tiles.append(tile(name, f"{x[2]:g} {unit}" if x[2] is not None else "–", f"7 days, usual range {x[3]:g} to {x[4]:g}" if x[3] else "7-day average"))
    if steps:
        tiles.append(tile("Steps", f"{mean([p[1] for p in steps[-7:]]):,.0f}", "a day, last 7 recorded"))
    effect = [(n, ins.after_load(s, x), u) for n, x, u in (("HRV", s.hrv, "ms"), ("Resting heart rate", s.rhr, "bpm"))]
    nights = ins.by_weekday([[x[0], x[1]] for x in s.sleep if x[1] is not None and x[0] in win])
    pairs = [[x[1], y[1], nice(day(x[0]))] for x, y in zip(s.sleep, s.hrv) if x[1] and y[1] and x[0] in win]
    return dict(title="Health", intro="The shaded band is your own usual range, from the 60 days before each week.", tiles=tiles, groups=[
        group("Recovery", {**health_series("HRV", "ms, higher is usually better", s.hrv, win,
                                           "Heart rate variability overnight. The 7-day average matters, single nights jump around. Below the band for a week is worth a lighter day."), "wide": True},
              health_series("Resting heart rate", "bpm, lower is usually better", s.rhr, win,
                            "Up 5 or more over a week can mean strain, illness, heat or alcohol. It can also run high for reasons unrelated to training."),
              health_series("Sleep", "hours a night", s.sleep, win, "From the watch, which is better at length than at sleep stages.")),
        group("Patterns", *[dict(kind="plot", title=f"{n} the morning after", sub=f"{u} above or below your usual, by the load of the day before, whole history",
                                 how="Rest is no load, light under 40, moderate under 80, hard from 80. It shows a pattern, not a cause.",
                                 spec=dict(type="hbar", unit=u, signed=True, title=f"{n} the morning after", rows=[[f"{k} ({c} days)", v] for k, (v, c) in g.items()]) if g else None)
                            for n, g, u in effect],
              dict(kind="plot", title="Sleep by weekday", sub="Average hours for the night before each day", how=None,
                   spec=dict(type="hbar", unit="h", title="Sleep by weekday", rows=[[n, v] for n, v, c in nights if v]) if any(v for _, v, _ in nights) else None),
              plot("Sleep against HRV", "One dot per night", [dots("Nights", pairs, small=True)], "If the cloud leans up to the right, longer nights go with higher HRV.",
                   x="linear", xname="Hours of sleep", unit="ms", nearest=True)),
        group("Everyday", plot("Steps", "a day, 7-day average", [line("7-day average", ins.rolling(steps, 7), gap=10, end=True)], y0=0),
              plot("Sleep score", "Garmin, out of 100", [dots("One night", get("sleepScore", real), "mute", small=True), line("7-day average", ins.rolling(get("sleepScore", real)), end=True)]),
              plot("VO2 max", "Garmin estimate, ml/kg/min", [line("VO2 max", get("vo2max"), marks=True)], "The watch's guess from pace and heart rate. Look at the direction over months."),
              plot("Weight", "kg, to see that it is stable", [dots("Weight", get("weight"))],
                   "Only here to notice unplanned loss, which means eat more. There is no target. Body fat and calories are left out on purpose.", pad=4), folded=True)])


def history(s, win, start=SEASON):
    until = win.end or s.today.isoformat()
    loads = ins.daily_load(s)
    names = {}
    for a in s.acts:
        names.setdefault(ins.date(a), []).append(f"{a.get('name') or a['type']}")
    unknown = {ins.date(a) for a in s.hidden}
    for d in unknown:
        names.setdefault(d, []).append("Unknown session")
    first = min(loads, default=s.today)
    cal = [[d.isoformat(), round(loads.get(d, 0)), ", ".join(names.get(d.isoformat(), [])), d.isoformat() in unknown] for d in
           (first + dt.timedelta(i) for i in range((s.today - first).days + 1)) if d.isoformat() in win]
    here, runs = [a for a in s.acts if ins.date(a) in win], [r for r in s.runs if r["d"] in win]
    hidden = [a for a in s.hidden if ins.date(a) in win]
    colors = ("mute", "s1", "s2", "s3")
    names = list(ins.seasons(s, start))[-4:]  # the colours run out after four
    season = lambda value: [line(k, v, c, end=True) for (k, v), c in zip(list(ins.seasons(s, start, value).items())[-4:], colors[-len(names):] if len(names) > 2 else colors)]
    begin = ins.season_begins(s, start)[0]
    short = f" {names[0]} only starts on {nice(first)}, with your first data, so its total is too low to compare." if names and first > begin + dt.timedelta(14) else ""
    sport_hours = lambda k: lambda a: a["moving_time"] / 3600 if ins.sport(a) == k else 0
    active = {}
    for d in {day(ins.date(a)) for a in s.acts + s.hidden}:
        w = (d - dt.timedelta(d.weekday())).isoformat()
        active[w] = active.get(w, 0) + 1
    weeks = [w.isoformat() for w in ins.week_starts(first, s.today) if win.week(w)]
    months = [[f"{day(m['m'] + '-01'):%b %Y}", m["ride"], m["km"], m["gym"], num(m["ctl"], 0), num(m["p5o"] and m["p5o"][0], 0), num(m["p20o"] and m["p20o"][0], 0), mmss(m["k5"]) if m["k5"] else "–",
               num(m["mpb"], 2), num(m["hrv"]), num(m["rhr"]), num(m["sleep"])] for m in reversed(s.months) if win.start[:7] <= m["m"] <= until[:7]]
    week = {i: 0 for i in range(7)}
    for a in here:
        week[day(ins.date(a)).weekday()] += a["moving_time"] / 3600
    return dict(title="History", intro=f"{nice(day(win.start))} {win.start[:4]} to {nice(day(until))} {until[:4]}.", tiles=[
        tile("Sessions", f"{len(here):,}", f"plus {len(hidden)} that can't be read"), tile("Hours", f"{sum(a['moving_time'] for a in here) / 3600:,.0f}", "all sports"),
        tile("Ridden", f"{sum((a.get('distance') or 0) for a in here if a['type'] == 'Ride' and not is_indoor(a)) / 1000:,.0f} km", "outdoors"),
        tile("Run", f"{sum(r['km'] for r in runs):,.0f} km", f"{len(runs)} runs")], groups=[
        group("", dict(kind="plot", title="Every day", sub="Stronger colour is more load", how=None, wide=True, spec=dict(type="calendar", title="Load per day", days=cal, unit="load") if cal else None)),
        group("This season against last", plot("Hours, all sports", f"Running total from {dict(SEASON_STARTS)[start]}", season(lambda a: a["moving_time"] / 3600), "Earlier seasons are moved onto this one's dates." + short, wide=True, months=True),
              plot("Riding hours", "Running total", season(sport_hours("Ride")), months=True), plot("Running hours", "Running total, without hidden runs", season(sport_hours("Run")), months=True), seasons=start),
        group("Records and rhythm", table("Records, all time", ["What", "Best", "Date"], [[n, (v, f"/activities/{i}") if i else v, f"{nice(day(d))} {d[:4]}"] for n, v, d, i in ins.records(s)], wide=False),
              plot("Active days per week", "Days with at least one session", [bars("Active days", [[w, active.get(w, 0)] for w in weeks])], week_bars=True, whole=True),
              dict(kind="plot", title="Hours by weekday", sub="All sports, in this range", how=None, spec=dict(type="hbar", unit="h", title="Hours by weekday", rows=[[n, round(week[i])] for i, n in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))]))),
        group("Month by month", table("Months", ["Month", "Ride hours", "Run km", "Gym", "Fitness", "Best 5 min, W", "Best 20 min, W", "Fastest 5 km", "Metres per beat", "HRV", "Resting HR", "Sleep, h"], months,
                                      "Power is outdoors. HRV, resting heart rate and sleep start in the winter of 2025/26, when they became real readings."))])


def num(v, digits=1):
    return "–" if v is None else f"{v:.{digits}f}"


def data(s, win):
    doubtful = sum(not r["ok"] and not r["hidden"] for r in s.runs)
    facts = [f"{len(s.hidden)} sessions came from Strava, which doesn't let other apps read them. They are listed as unknown sessions and never counted as missed. "
             "If best-effort data shows a run, its distance is a minimum.",
             f"{s.dropped} sessions were recorded twice and count once here. Fitness and fatigue come straight from Intervals.icu, which still counts both, mostly in December 2025.",
             f"{doubtful} of {len(s.runs)} runs have a heart rate that looks wrong, so they are left out of efficiency numbers.",
             "The Giant meter is the truth for power. The trainer (BKOOL, also with MyWhoosh) doesn't calibrate properly, so its watts are only an indoor reference. "
             "They don't count in power records, the power curve or 'What stands out'.",
             "Load from indoor rides is rough, because Intervals.icu works it out from those watts and the FTP setting for indoor rides has changed. Fitness (CTL) follows it.",
             f"HRV and sleep start on {nice(day(s.cfg['real_wellness_from']))} {s.cfg['real_wellness_from'][:4]}. Resting heart rate starts on "
             f"{nice(day(s.cfg['real_resting_hr_from']))} {s.cfg['real_resting_hr_from'][:4]}, because before that it was a constant 52, which looks like a default value.",
             "Gym sessions and running impact barely show in fitness (CTL).",
             "The warning signs are simple rules, not a diagnosis. They can't see pain or how you feel."]
    return dict(title="Data", intro="How far to trust the numbers, and how fresh they are.", tiles=[], groups=[
        group("", dict(kind="list", title="Good to know", wide=True, items=[("", f) for f in facts], empty="")),
        group("", dict(kind="syncs", title="Latest syncs", wide=True)),
        group("", table("Sessions that can't be read", ["Date", "Session"], [[f"{nice(day(ins.date(a)))} {ins.date(a)[:4]}", ("Unknown session", f"/activities/{a['id']}")] for a in sorted(s.hidden, key=ins.date, reverse=True)]))])


def activities(s, kind="", text=""):
    rows = sorted(s.acts + s.hidden, key=lambda a: a["start_date_local"], reverse=True)
    if kind:
        rows = [a for a in rows if (ins.sport(a) if a.get("type") else "Unknown") == kind]
    if text:
        rows = [a for a in rows if text.lower() in (a.get("name") or "").lower()]
    return [activity_row(a) for a in rows]


def links(a):
    """The same session on the other sites, where its id is known. Garmin's id is the external id of sessions that came from there."""
    out, garmin = [("Intervals.icu", f"https://intervals.icu/activities/{a['id']}")], str(a.get("external_id") or "")
    if a.get("strava_id"):
        out.append(("Strava", f"https://www.strava.com/activities/{a['strava_id']}"))
    if a.get("source") == "GARMIN_CONNECT" and garmin.isdigit():
        out.append(("Garmin Connect", f"https://connect.garmin.com/modern/activity/{garmin}"))
    return out


def activity(s, id, streams):
    """One session: its numbers, its curves and how it compares."""
    a = s.by_id.get(id)
    if not a:
        return None
    kind, tiles = ins.sport(a), [tile("Time", ins.hm(a["moving_time"]), "moving")]
    if a.get("distance"):
        tiles.append(tile("Distance", f"{a['distance'] / 1000:.1f} km", f"{a['total_elevation_gain']:.0f} m climbed" if a.get("total_elevation_gain") else ""))
    if kind == "Run" and a.get("average_speed"):
        tiles.append(tile("Pace", mmss(1000 / a["average_speed"]), "per km"))
    if a.get("icu_average_watts"):
        tiles.append(tile("Power", f"{a['icu_average_watts']:.0f} W", f"weighted {a['icu_weighted_avg_watts']} W, {ins.meter(a)}{'' if ins.trusted(a) else ', reference only'}"))
    if a.get("average_heartrate"):
        tiles.append(tile("Heart rate", f"{a['average_heartrate']:.0f}", f"max {a['max_heartrate']:.0f}" if a.get("max_heartrate") else ""))
    if a.get("kg_lifted"):
        tiles.append(tile("Lifted", f"{a['kg_lifted']:,.0f} kg", "sets × reps × weight"))
    if ins.load(a):
        tiles.append(tile("Load", f"{ins.load(a):.0f}", f"effort {a['icu_rpe']} of 10" if a.get("icu_rpe") else ""))
    if a.get("decoupling") is not None:
        tiles.append(tile("Heart rate drift", f"{a['decoupling']:.1f}%", "second half against first"))
    t = streams.get("time") or []
    curves = []
    for key, name, unit, f, more in (("watts", "Power", "W, smoothed", None, dict(y0=0)), ("heartrate", "Heart rate", "bpm", None, {}),
                                     ("velocity_smooth", "Pace" if kind == "Run" else "Speed", "min/km" if kind == "Run" else "km/h",
                                      (lambda v: 1000 / v if v > 1.2 else None) if kind == "Run" else (lambda v: v * 3.6), dict(fmt="time", invert=True) if kind == "Run" else dict(y0=0)),
                                     ("altitude", "Altitude", "metres", None, {}), ("cadence", "Cadence", "steps per minute" if kind == "Run" else "rpm", (lambda v: v * 2) if kind == "Run" else None, {})):
        v = streams.get(key)
        if v and any(v):
            pts = thin(t, v, f)
            curves.append(plot(name, unit, [line(name, pts, SPORT_COLOR[kind])], x="linear", xfmt="clock", wide=key in ("watts", "heartrate"), **more))
    z = ins.intensity(a)
    best = next((c["best"] for c in s.raw["power"] + s.raw["pace"] if str(c["id"]) == id), {})
    top = ins.power_best(s, reference=not ins.trusted(a)) if kind == "Ride" else {}
    if kind == "Ride":
        rows = [[ins.duration(int(k)), f"{w} W", f"{top[int(k)][0]} W" if int(k) in top else "–"] for k, w in sorted(best.items(), key=lambda x: int(x[0]))]
    else:
        rows = [[f"{int(k) / 1000:g} km", clock(w), clock(min(x[1] for x in ins.run_best(s, k)))] for k, w in sorted(best.items(), key=lambda x: int(x[0]))]
    like = [b for b in s.acts if b is not a and ins.sport(b) == kind and is_indoor(b) == is_indoor(a) and ins.date(b) <= ins.date(a)
            and abs(b["moving_time"] / max(1, a["moving_time"]) - 1) < .25][-6:]
    return dict(title=a.get("name") or a["type"], intro=f"{day(ins.date(a)):%A} {day(ins.date(a)).day} {day(ins.date(a)):%B %Y}, {a['start_date_local'][11:16]}", tiles=tiles, links=links(a), groups=[
        group("Through the session", *curves), group("How it compares",
              dict(kind="plot", title="Intensity", sub="Minutes", how=None, spec=dict(type="hbar", unit="min", title="Intensity", rows=[[n, round(v / 60)] for n, v in zip(("Easy", "Moderate", "Hard"), z)])) if z else None,
              table("Best efforts", ["", "This session", "Your best" if kind != "Ride" or ins.trusted(a) else "Best indoor reference"], rows, wide=False) if rows else None,
              table("Similar sessions before it", ACTIVITY_HEAD, [activity_row(b) for b in reversed(like)], "Same sport and about the same length") if like else None)])


def thin(t, values, f=None, points=500):
    """Average the stream in equal steps of at least 30 seconds, so a long ride still draws fast."""
    step = max(30, (t[-1] - t[0]) / points) if t else 30
    out, box, edge = [], [], (t[0] if t else 0) + step
    for x, v in zip(t, values):
        while x >= edge:
            m = mean(box)
            y = f(m) if f and m is not None else m
            out.append([round(edge - step / 2), rnd(y)])
            box, edge = [], edge + step
        if v is not None:
            box.append(v)
    return out


PAGES = dict(today=today, fitness=fitness, cycling=cycling, running=running, strength=strength, body=health, history=history, data=data)
