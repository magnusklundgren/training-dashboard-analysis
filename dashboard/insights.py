"""New calculations on top of calc.Season. Nothing here needs the network or knows about pages."""
import datetime as dt
import math
import statistics as st
from collections import defaultdict

from .calc import day, is_indoor, mean, mmss, monday, nice

K_CTL, K_ATL = 1 - math.exp(-1 / 42), 1 - math.exp(-1 / 7)
SPORTS = ("Ride", "Run", "Gym", "Other")
HARD_LOAD = 80  # daily load that counts as a hard day


def sport(a):
    t = a.get("type")
    if not t:
        return "Other"
    return "Ride" if "Ride" in t else "Run" if "Run" in t else "Gym" if t == "WeightTraining" else "Other"


def meter(a):
    """What measured the power: the trainer indoors, a power meter on the road.

    Indoors the label in the file is ignored. The bike with the Giant meter doesn't fit on the trainer, but a ride there
    has carried its name. BKOOL and MyWhoosh rides are the same trainer.
    """
    if not a.get("icu_weighted_avg_watts"):
        return None
    if is_indoor(a):
        return "Trainer"
    name = a.get("power_meter") or ""
    return "Giant meter" if name.startswith("GIANT") else name.title() or "Unknown source"


def trusted(a):
    """Real watts, which means measured on the road.

    The trainer does not calibrate properly and reads too low on some days and too high on others, so no factor can
    correct it. Its watts are only a reference for other indoor rides.
    """
    return bool(meter(a)) and not is_indoor(a)


def date(a):
    return a["start_date_local"][:10]


def load(a):
    return a.get("icu_training_load") or 0


def week_starts(first, last):
    w, out = monday(first), []
    while w <= last:
        out.append(w)
        w += dt.timedelta(7)
    return out


# ---- load and fitness ----------------------------------------------------------------------

def daily_load(s):
    """Load per day from the counted activities, so a ride recorded twice counts once."""
    out = defaultdict(float)
    for a in s.acts:
        out[day(date(a))] += load(a)
    return out


def weekly(s, value):
    """{week: {sport: total}} for every week since the first activity."""
    if not s.acts:
        return {}
    out = {w: dict.fromkeys(SPORTS, 0.0) for w in week_starts(day(date(s.acts[0])), s.today)}
    for a in s.acts:
        out[monday(day(date(a)))][sport(a)] += value(a) or 0
    return out


def form(s):
    """[date, form]: yesterday's fitness minus yesterday's fatigue, so it says how you start the day."""
    return [[b[0], round(a[1] - a[2], 1)] for a, b in zip(s.ctl, s.ctl[1:])]


def form_word(v):
    return ("losing fitness" if v > 25 else "fresh" if v > 5 else "neutral" if v > -10 else "building" if v > -30 else "high strain")


def ramp(s):
    """[date, fitness change over 7 days]"""
    return [[b[0], round(b[1] - a[1], 1)] for a, b in zip(s.ctl, s.ctl[7:])]


def monotony(s):
    """Foster's monotony (mean / deviation of daily load) and strain, per full week with at least 3 active days."""
    loads, out = daily_load(s), []
    if not loads:
        return out
    for w in week_starts(min(loads), s.today - dt.timedelta(6)):
        v = [loads.get(w + dt.timedelta(i), 0) for i in range(7)]
        if sum(x > 0 for x in v) >= 3 and st.pstdev(v):
            m = mean(v) / st.pstdev(v)
            out.append([w.isoformat(), round(m, 2), round(sum(v) * m)])
    return out


def project(fit, fat, loads):
    """Fitness and fatigue after each day's load."""
    out = []
    for x in loads:
        fit += (x - fit) * K_CTL
        fat += (x - fat) * K_ATL
        out.append((fit, fat))
    return out


def planned(s, days=28):
    """Fitness and fatigue if exactly the calendar is done. Sessions without a planned load count as nothing."""
    ahead = defaultdict(float)
    for e in s.raw["events"]:
        if e.get("category") == "WORKOUT" and not e.get("paired_activity_id") and day(e["start_date_local"]) > s.today:
            ahead[day(e["start_date_local"])] += e.get("icu_training_load") or 0
    if not ahead or not s.ctl:
        return []
    n = min(days, max(7, (max(ahead) - s.today).days))
    dates = [s.today + dt.timedelta(i) for i in range(1, n + 1)]
    steps = project(s.ctl[-1][1], s.ctl[-1][2], [ahead.get(d, 0) for d in dates])
    return [[s.today.isoformat(), s.ctl[-1][1], s.ctl[-1][2]]] + [[d.isoformat(), round(f, 1), round(g, 1)] for d, (f, g) in zip(dates, steps)]


def load_plan(s, target, weeks):
    """Build evenly from the recent weekly load to `target` over `weeks`, then hold it until the goal date."""
    end, recent = day(s.cfg["ftp_goal"]["date"]), s.plan["recent"]
    n = max(1, (end - s.today).days)
    loads = [(recent + (target - recent) * min(1, i / (weeks * 7))) / 7 for i in range(1, n + 1)]
    fit = [s.ctl[-1][1]] + [f for f, _ in project(s.ctl[-1][1], s.ctl[-1][2], loads)]
    pts = [[(s.today + dt.timedelta(i)).isoformat(), round(v, 1)] for i, v in enumerate(fit)]
    rise = max((b - a for a, b in zip(fit, fit[7:])), default=0)
    return dict(points=pts, end=round(fit[-1]), rise=round(rise, 1), date=end)


def run_plan(s, growth, start):
    """Weekly distance from `start` towards the last step in config.json. Every fourth week holds steady."""
    km, goal = start, s.cfg["run_steps_km_per_week"][-1]
    w, i = monday(s.today), 0
    out = [[w.isoformat(), km]]
    while km < goal["km"] and i < 40:
        i += 1
        if i % 4:
            km = min(goal["km"], km * (1 + growth / 100))
        out.append([(w + dt.timedelta(7 * i)).isoformat(), round(km, 1)])
    return dict(points=out, weeks=i, goal=goal)


# ---- intensity -----------------------------------------------------------------------------

def intensity(a):
    """Seconds easy, moderate and hard, or None.

    Outdoor rides use power zones. Everything else uses heart rate, because trainer watts
    are unreliable and the FTP setting used for indoor rides has changed. Zones were redefined several times, so they are grouped by their upper limit
    against threshold heart rate: up to 91% is easy, up to 100% moderate.
    """
    out = [0, 0, 0]
    zones = a.get("icu_zone_times")
    if sport(a) == "Ride" and not is_indoor(a) and zones:
        for z in zones:
            if z["id"][0] == "Z":
                n = int(z["id"][1:])
                out[0 if n <= 2 else 1 if n <= 4 else 2] += z["secs"]
        return out
    times, tops, lthr = a.get("icu_hr_zone_times"), a.get("icu_hr_zones"), a.get("lthr")
    if not (times and tops and lthr):
        return None
    for secs, top in zip(times, tops):
        out[0 if top <= .91 * lthr else 1 if top <= lthr else 2] += secs
    return out


def weekly_intensity(s):
    out = {}
    for a in s.acts:
        if sport(a) in ("Ride", "Run") and (z := intensity(a)):
            w = out.setdefault(monday(day(date(a))), [0, 0, 0])
            for i in range(3):
                w[i] += z[i] / 3600
    return dict(sorted(out.items()))


# ---- best efforts --------------------------------------------------------------------------

def power_best(s, since=None, until=None, reference=False):
    """{seconds: (watts, date, activity id)} from trusted watts, or from the indoor reference watts."""
    out = {}
    for c in s.raw["power"]:
        a, d = s.by_id.get(str(c["id"])), c["start_date_local"][:10]
        if not a or not meter(a) or trusted(a) == reference or (since and d < since) or (until and d >= until):
            continue
        for k, w in c["best"].items():
            if w > out.get(int(k), (0,))[0]:
                out[int(k)] = (w, d, c["id"])
    return dict(sorted(out.items()))


def run_best(s, metres):
    """[date, seconds, activity id, was a record on the day], oldest first"""
    out, best = [], math.inf
    for c in sorted(s.raw["pace"], key=lambda c: c["start_date_local"]):
        if t := c["best"].get(str(metres)):
            out.append([c["start_date_local"][:10], t, c["id"], t < best])
            best = min(best, t)
    return out


def predictions(s, days=90):
    """Race times by Riegel's formula from the best recent effort of at least 3 km."""
    since, options = (s.today - dt.timedelta(days)).isoformat(), []
    for m in (3000, 5000, 10000, 21097):
        recent = [x for x in run_best(s, m) if x[0] >= since]
        if recent:
            b = min(recent, key=lambda x: x[1])
            options.append((b[1] * (42195 / m) ** 1.06, m, b))
    if not options:
        return None
    _, m, b = min(options)
    return dict(base=m, time=b[1], date=b[0], races=[(name, round(b[1] * (km * 1000 / m) ** 1.06)) for name, km in
                                                  (("5 km", 5), ("10 km", 10), ("Half marathon", 21.0975), ("Marathon", 42.195))])


# ---- efficiency ----------------------------------------------------------------------------

def ride_efficiency(s, minutes=20):
    """{power source: [[date, watts per heartbeat in zone 2, activity]]}, rides with enough steady time only."""
    out = defaultdict(list)
    for a in s.acts:
        if sport(a) == "Ride" and a.get("icu_power_hr_z2") and (a.get("icu_power_hr_z2_mins") or 0) >= minutes:
            out[meter(a)].append([date(a), round(a["icu_power_hr_z2"], 2), a])
    return out


def monthly_best(s, secs, reference=False):
    """[date, watts] of the best effort of each month"""
    best = {}
    for c in s.raw["power"]:
        a, w, d = s.by_id.get(str(c["id"])), c["best"].get(str(secs)), c["start_date_local"][:10]
        if a and w and meter(a) and trusted(a) != reference and w > best.get(d[:7], (d, 0))[1]:
            best[d[:7]] = (d, w)
    return [list(best[m]) for m in sorted(best)]


def drift(s, minutes=60):
    return [[date(a), round(a["decoupling"], 1), a] for a in s.acts
            if sport(a) == "Ride" and not is_indoor(a) and a.get("decoupling") is not None and a["moving_time"] >= minutes * 60]


# ---- health --------------------------------------------------------------------------------

def rolling(points, days=7, need=3):
    """Mean over the last `days` days for each point."""
    vals = {day(d): v for d, v in points}
    out = []
    for d in sorted(vals):
        w = [vals[k] for i in range(days) if (k := d - dt.timedelta(i)) in vals]
        out.append([d.isoformat(), round(mean(w), 1) if len(w) >= need else None])
    return out


def after_load(s, series):
    """How far a morning reading sits from the usual mean, by how hard the day before was.

    Days with a session that can't be read are left out."""
    unknown = {date(a) for a in s.hidden}
    loads, groups = daily_load(s), {"Rest": [], "Light": [], "Moderate": [], "Hard": []}
    for x in series:
        if x[1] is None or x[6] is None:
            continue
        before = day(x[0]) - dt.timedelta(1)
        if before.isoformat() in unknown:
            continue
        v = loads.get(before, 0)
        groups["Rest" if v == 0 else "Light" if v < 40 else "Moderate" if v < HARD_LOAD else "Hard"].append(x[1] - x[6])
    return {k: (round(mean(v), 1), len(v)) for k, v in groups.items() if len(v) >= 5}


def by_weekday(points):
    groups = defaultdict(list)
    for d, v in points:
        groups[day(d).weekday()].append(v)
    return [(name, round(mean(groups[i]), 1) if groups[i] else None, len(groups[i]))
            for i, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))]


# ---- history -------------------------------------------------------------------------------

def season_begin(d, start):
    """The first day of the season that `d` is in. start: "MM-DD"."""
    return dt.date(d.year if d.isoformat()[5:] >= start else d.year - 1, int(start[:2]), int(start[3:]))


def season_name(begin):
    return str(begin.year) if (begin.month, begin.day) == (1, 1) else f"{begin.year}/{(begin.year + 1) % 100:02d}"


def season_begins(s, start):
    """The first day of every season with data, oldest first. The last one is this season."""
    first = min((day(date(a)) for a in s.acts + s.hidden), default=s.today)
    return [dt.date(y, int(start[:2]), int(start[3:])) for y in range(season_begin(first, start).year, season_begin(s.today, start).year + 1)]


def seasons(s, start, value=lambda a: a["moving_time"] / 3600):
    """Running total per season. Earlier seasons are moved onto this one's dates so they can be compared.
    The oldest one starts at the first session, not at a zero from before there was any data."""
    current, out = season_begin(s.today, start), {}
    per_day = defaultdict(float)
    for a in s.acts:
        per_day[day(date(a))] += value(a) or 0
    if not per_day:
        return {}
    first = min(per_day)
    for b in season_begins(s, start):
        total, pts = 0, []
        for i in range(366):
            d = b + dt.timedelta(i)
            if d > s.today or season_begin(d, start) != b:
                break
            if d < first:
                continue
            total += per_day.get(d, 0)
            pts.append([(current + dt.timedelta(i)).isoformat(), round(total, 1)])
        if pts:
            out[season_name(b)] = pts
    return out


def records(s):
    """[(name, value, date, activity id)]"""
    out = []

    def top(name, acts, value, show):
        acts = [a for a in acts if value(a)]
        if acts:
            a = max(acts, key=value)
            out.append((name, show(value(a)), date(a), a["id"]))
    rides, runs = ([a for a in s.acts if sport(a) == k] for k in ("Ride", "Run"))
    top("Longest ride", rides, lambda a: a.get("distance"), lambda v: f"{v / 1000:.0f} km")
    top("Longest time on the bike", rides, lambda a: a["moving_time"], lambda v: hm(v))
    top("Most climbing", rides, lambda a: a.get("total_elevation_gain"), lambda v: f"{v:,.0f} m")
    top("Biggest single load", s.acts, load, lambda v: f"{v:.0f}")
    top("Longest run", runs, lambda a: a.get("distance"), lambda v: f"{v / 1000:.1f} km")
    top("Most weight lifted", s.acts, lambda a: a.get("kg_lifted"), lambda v: f"{v:,.0f} kg")
    if s.ctl:
        p = max(s.ctl, key=lambda x: x[1])
        out.append(("Highest fitness (CTL)", f"{p[1]:.0f}", p[0], None))
    hours = weekly(s, lambda a: a["moving_time"] / 3600)
    if hours:
        w = max(hours, key=lambda k: sum(hours[k].values()))
        out.append(("Most hours in a week", f"{sum(hours[w].values()):.1f} h", w.isoformat(), None))
    return out


def hm(secs):
    m = round(secs / 60)
    return f"{m // 60}:{m % 60:02d} h" if m >= 60 else f"{m} min"


def duration(secs):
    return f"{secs} s" if secs < 60 else f"{secs // 60} min" if secs < 3600 or secs % 3600 else f"{secs // 3600} h"


# ---- what stands out -----------------------------------------------------------------------

def findings(s):
    """Short sentences for the front page: [(kind, text, page)], most useful first. Kinds: up, down, info."""
    out, today = [], s.today
    ago = lambda n: (today - dt.timedelta(n)).isoformat()
    if len(s.ctl) > 42:
        now, then = s.ctl[-1][1], s.ctl[-29][1]
        ch, hold = now - then, round(now * 7 / 5) * 5
        out.append(("up" if ch > 1 else "down" if ch < -1 else "info",
                    f"Fitness is {now:.0f}, {'up' if ch > 0 else 'down'} {abs(ch):.0f} in four weeks. Holding it takes a load of about {hold} "
                    f"a week; the last four averaged {s.plan['recent']}.", "fitness"))
        last_year = (today - dt.timedelta(365)).isoformat()
        same = next((x for x in s.ctl if x[0] == last_year), None)
        if same:
            out.append(("info", f"On this date last year fitness was {same[1]:.0f}.", "fitness"))
    tot = s.week_totals
    if len(tot) >= 8:
        a, b = sum(tot[-4:]) / 4, sum(tot[-8:-4]) / 4
        if b and abs(a / b - 1) >= .15:
            out.append(("up" if a > b else "down", f"Running averaged {a:.1f} km a week over four weeks, against {b:.1f} km in the four before.", "running"))
    for name, m in (("1 km", 1000), ("3 km", 3000), ("5 km", 5000), ("10 km", 10000)):
        new = [x for x in run_best(s, m) if x[3] and x[0] >= ago(42)]
        if new:
            out.append(("up", f"Fastest {name} so far: {mmss(new[-1][1])} on {nice(day(new[-1][0]))}.", "running"))
    recent, before = power_best(s, since=ago(42)), power_best(s, until=ago(42))
    new = [f"{duration(k)} at {v[0]} W" for k, v in recent.items() if before.get(k) and v[0] > before[k][0]]
    if new:
        out.append(("up", f"New power records in the last six weeks: {', '.join(new[:4])}.", "cycling"))
    eff = ride_efficiency(s)
    for name, pts in eff.items():
        if trusted(pts[-1][2]) and len(pts) >= 13 and pts[-1][0] >= ago(60):
            ch = (st.median(p[1] for p in pts[-5:]) / st.median(p[1] for p in pts[-13:-5]) - 1) * 100
            if abs(ch) >= 3:
                out.append(("up" if ch > 0 else "down", f"Watts per heartbeat on the {name} are {'up' if ch > 0 else 'down'} {abs(ch):.0f}% "
                            "over the last five steady rides, against the eight before.", "cycling"))
    for name, series, unit, good in (("HRV", s.hrv, "ms", 1), ("Resting heart rate", s.rhr, "bpm", -1), ("Sleep", s.sleep, "h", 1)):
        a, b = ([x[1] for x in part if x[1] is not None] for part in (series[-28:], series[-84:-28]))
        if len(a) >= 14 and len(b) >= 28:
            ch = mean(a) - mean(b)
            if abs(ch) >= .4 * st.stdev(b):
                out.append(("up" if ch * good > 0 else "down",
                            f"{name} averaged {mean(a):.1f} {unit} over four weeks, against {mean(b):.1f} {unit} in the eight before.", "body"))
    for name, kind, page, limit in (("gym session", "Gym", "strength", 14), ("ride", "Ride", "cycling", 10), ("run", "Run", "running", 10)):
        last = [date(a) for a in s.acts if sport(a) == kind]
        if last and (gap := (today - day(last[-1])).days) >= limit:
            out.append(("info", f"{gap} days since the last recorded {name}.", page))
    unknown = sum(a["start_date_local"][:10] >= ago(28) for a in s.hidden)
    if unknown:
        out.append(("info", f"{unknown} session{'s' * (unknown > 1)} in the last four weeks can't be read, so totals are minimums.", "data"))
    return out
