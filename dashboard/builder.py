"""The run mileage builder: how far to run this week, from what was actually run and how the body took it.

The rules, first match wins:
  stop      pain on one bony spot, when hopping or at night. No numbers until a physio or doctor has cleared it.
  ask       a recent run has no pain score. Never an increase.
  restart   no runs in the last two finished weeks.
  reduce    pain still there the next morning, 5 or more out of 10, or both over the limit and building. 20% less.
  hold      pain over the limit, or building during the run. Also: no approved growth rate, or three rising weeks in a row.
  build     the approved growth rate on top of the recent average, up to the limits for runs and distance.
No single run is longer than the longest one in the last two finished weeks, plus the growth rate when building.
It never looks at the calendar, and missed distance is never added to a later week.
"""
import datetime as dt
import math
import statistics as st
from collections import defaultdict

from .calc import day, monday, nice

FLAGS = (("spot", "On one bony spot"), ("hop", "When hopping"), ("night", "At night"))
DEFAULTS = dict(growth=None, pain=2, runs=2, km=5.0)  # growth None: not approved yet
GROWTH = (4, 10)
PROPOSED = 8
RECENT = 7  # days in which every run needs a pain score
SMALLEST = 1.5  # km; a week is not split into shorter runs than this
STOP = "Stop running and see a physio or doctor."


def totals(s, end, weeks=4):
    """Distance in each of the `weeks` weeks before the Monday `end`, newest first. Hidden runs count their minimum."""
    out = defaultdict(float)
    for r in s.runs:
        out[monday(day(r["d"]))] += r["km"]
    return [round(out[end - dt.timedelta(7 * i)], 1) for i in range(1, weeks + 1)]


def baseline(tot):
    """The lower of the two-week and four-week averages, so one good week doesn't raise the start."""
    return min(sum(tot[:2]) / 2, sum(tot) / 4)


def judge(s, notes, prefs, today, tot):
    """(state, reasons). notes: {date: {during, building, morning, flags, at}}"""
    flagged = [d for d, n in notes.items() if n["flags"] and n["at"] > (prefs.get("cleared") or "")]
    if flagged:
        names = dict(FLAGS)
        return "stop", [f"{nice(day(d))}: pain {' and '.join(names[f].lower() for f in notes[d]['flags'])}." for d in sorted(flagged)]

    runs = sorted({r["d"] for r in s.runs if r["d"] <= today.isoformat()})
    since = (today - dt.timedelta(RECENT)).isoformat()
    need = sorted({d for d in runs if d >= since} | set(runs[-1:]))
    missing = []
    for d in need:
        n = notes.get(d) or {}
        if n.get("during") is None:
            missing.append(f"How was the pain during the run on {nice(day(d))}?")
        if n.get("morning") is None:
            missing.append(f"How was it the morning after the run on {nice(day(d))}?" if d < today.isoformat() else "Today's run needs tomorrow morning's answer as well.")

    limit, hold, reduce = prefs["pain"], [], []
    for d in sorted(set(need) | {d for d in notes if since <= d <= today.isoformat()}):
        n = notes.get(d)
        if not n:
            continue
        during, when = n["during"] or 0, nice(day(d))
        if n["morning"]:
            reduce.append(f"{when}: still {n['morning']} out of 10 the next morning. Don't run until it's gone.")
        if during >= 5 or (during > limit and n["building"]):
            reduce.append(f"{when}: {during} out of 10 during the run{', and building' if n['building'] else ''}.")
        elif during > limit:
            hold.append(f"{when}: {during} out of 10 during the run, over your limit of {limit}.")
        elif n["building"]:
            hold.append(f"{when}: the pain was building during the run.")
    # Known pain is acted on even if another answer is missing.
    if reduce:
        return "reduce", reduce + hold + missing
    if missing:
        return "ask", missing + hold
    if not sum(tot[:2]):
        return "restart", ["No runs in the last two finished weeks."]
    if hold:
        return "hold", hold
    if prefs["growth"] is None:
        return "hold", ["You haven't approved a growth rate yet."]
    if tot[0] > tot[1] > tot[2] > tot[3]:
        return "hold", ["Three weeks of increases in a row. This one stays level."]
    return "build", []


def split(total, prefs, longest):
    """[km per run]. As many runs as the limit allows before longer ones, and never over a limit or `longest`."""
    n = max(1, min(prefs["runs"], int(total / SMALLEST + 1e-9)))
    return [round(min(prefs["km"], longest, total / n), 1)] * n


def suggest(s, notes, prefs, today, target):
    """What to run in the week from the Monday `target`, from the finished weeks before it."""
    prefs = DEFAULTS | prefs
    tot = totals(s, target)
    base = baseline(tot)
    state, why = judge(s, notes, prefs, today, tot)
    out = dict(state=state, why=why, week=target, before=tot, base=round(base, 1), runs=[], total=None, minutes=None, left=None, note=None)
    if state == "stop":
        return out | dict(before=[], base=None)
    recent = [r for r in s.runs if target - dt.timedelta(28) <= day(r["d"]) < target]
    if state == "restart":
        if not recent:
            return out | dict(note="Nothing to build from in the last four weeks. Start with one short, easy run and see how it feels.")
        half = st.mean(r["km"] for r in recent) / 2
        runs = split(half, prefs | dict(runs=1), half)
        out["note"] = "One run, half as long as your recent ones. Build from there."
    else:
        top = prefs["runs"] * prefs["km"]
        change = dict(build=1 + (prefs["growth"] or 0) / 100, reduce=.8).get(state, 1)
        wanted, longest = base * change, max(r["km"] for r in recent if day(r["d"]) >= target - dt.timedelta(14)) if sum(tot[:2]) else base
        runs = split(min(top, wanted), prefs, longest * change)
        if state == "build" and wanted >= top:
            out["note"] = f"You are at your limit of {prefs['runs']} × {prefs['km']:g} km. The next step is one more run a week, not longer ones. Raise the limit when your physio agrees."
    paces = [r["pace"] for r in recent if r["pace"]]
    out.update(runs=runs, total=round(sum(runs), 1), minutes=round(sum(runs) * st.median(paces) / 60) if paces else None)
    done = [r["km"] for r in s.runs if target <= day(r["d"]) <= today]
    if done:
        # What is left is whole runs of the planned length, and never more than the distance left.
        room = max(0, sum(runs) - sum(done))
        count = min(max(0, len(runs) - len(done)), int(room / SMALLEST + 1e-9))
        out["left"] = dict(done=round(sum(done), 1), runs=[math.floor(min(runs[0], room / count) * 10 + 1e-6) / 10] * count if count else [])
    return out


def overview(s, notes, prefs, today):
    """This week, and on Sundays next week too, when this week is as good as over."""
    week = monday(today)
    out = dict(now=suggest(s, notes, prefs, today, week), prefs=DEFAULTS | prefs, proposed=PROPOSED,
               next=suggest(s, notes, prefs, today, week + dt.timedelta(7)) if today.weekday() == 6 else None)
    dates = sorted({r["d"] for r in s.runs if r["d"] >= (today - dt.timedelta(14)).isoformat()} | {today.isoformat()}, reverse=True)
    out["latest"] = max((r["d"] for r in s.runs), default=None)
    out["dates"] = [(d, ("Today, " if d == today.isoformat() else "") + f"{day(d):%A} {nice(day(d))}", next((f"{r['km']} km" for r in s.runs if r["d"] == d), None)) for d in dates]
    return out
