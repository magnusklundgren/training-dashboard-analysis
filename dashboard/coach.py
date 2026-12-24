"""What was entered in the app, as a page of Markdown for the training coach: `python -m dashboard coach`.

It only reads. The advice comes from builder.py and strength.py, so the coach and the app always say the same.
"""
import datetime as dt

from . import builder, strength
from .calc import Season, day

TITLE = "# From the training dashboard"
PAIN_DAYS, GYM_DAYS = 28, 42


def score(v):
    return "not answered" if v is None else f"{v}/10"


def km(runs):
    return " + ".join(f"{r:g}" for r in runs) + " km" if runs else "none"


def week(p):
    """One suggestion from the mileage builder"""
    out = [f"### Week from {p['week']}: {p['state']}", ""] + [f"- Why: {w}" for w in p["why"]]
    if p["state"] == "stop":
        return out + [f"- **{builder.STOP}** No distances until then."]
    out += [f"- Suggested runs: {km(p['runs'])}" + (f", about {p['minutes']} min in total" if p["minutes"] else ""),
            f"- Run in the four weeks before, newest first: {', '.join(f'{x:g}' for x in p['before'])} km"]
    if p["left"]:
        out.append(f"- Done this week: {p['left']['done']:g} km. Left: {km(p['left']['runs'])}")
    return out + ([f"- {p['note']}"] if p["note"] else [])


def running(s, notes, prefs, today, calf):
    p, limits = builder.overview(s, notes, prefs, today, calf), builder.DEFAULTS | prefs
    growth = f"{limits['growth']}% a week, approved" if limits["growth"] is not None else f"not approved yet ({builder.PROPOSED}% is only a proposal), so nothing increases"
    out = ["## Running", "", "Limits set in the app:", "", f"- Growth: {growth}", f"- Pain: up to {limits['pain']}/10",
           f"- Up to {limits['runs']} runs a week of {limits['km']:g} km" + ("" if "runs" in prefs else " (the app's defaults, not confirmed)")]
    if limits.get("cleared"):
        out.append(f"- Marked as cleared by a physio or doctor: {limits['cleared'][:10]}")
    for x in (p["now"], p["next"]):
        out += ["", *week(x)] if x else []
    return out


def pain(s, notes, today, calf):
    names, km_on = dict(builder.FLAGS), {}
    since = (today - dt.timedelta(PAIN_DAYS)).isoformat()
    for r in s.runs:
        km_on[r["d"]] = km_on.get(r["d"], 0) + r["km"]
    rows = []
    for d, n in sorted(notes.items(), reverse=True):
        if d >= since:
            what = " and ".join(([f"run {km_on[d]:g} km"] if d in km_on else []) + (["calf work"] if d in calf else [])) or "–"
            rows.append(f"| {d} | {what} | {score(n['during'])} | {'yes' if n['building'] else 'no'} | {score(n['morning'])} | {', '.join(names[f].lower() for f in n['flags']) or 'none'} |")
    head = ["| Date | After | During | Building | Next morning | Warning signs |", "|---|---|---|---|---|---|"]
    return ["## Pain checks", "", *(head + rows if rows else [f"None in the last {PAIN_DAYS} days."])]


def advice(card):
    a, ex = card["advice"], card["ex"]
    what = ""
    if a["state"] not in ("stop", "skip"):
        weight = f" at {'+' if ex.get('bodyweight') else ''}{a['weight']:g} kg" if a["weight"] else ""
        what = f" {a['sets']} × {a['reps']}{weight}."
    return f"- {ex['name']}: **{a['state']}**.{what} {' '.join(a['why'])}".rstrip()


def gym(s, rows, plan, notes, prefs, today):
    ex, since, days = plan["exercises"], (today - dt.timedelta(GYM_DAYS)).isoformat(), {}
    frozen = prefs.get("frozen", True)
    out = ["## Gym", "", f"Weights for legs and calves are {'frozen' if frozen else 'not frozen'}" + ("." if "frozen" in prefs else " (the app's default, not confirmed).")]
    for r in rows:
        if r["day"] >= since:
            days.setdefault((r["day"], r["routine"]), {}).setdefault(r["exercise"], []).append(r)
    if not days:
        return out + ["", f"No sets logged in the app in the last {GYM_DAYS} days."]
    name = lambda k: plan["routines"].get(k, {}).get("name", k)
    for (d, k), done in sorted(days.items(), reverse=True):
        out += ["", f"### {d}, {name(k)}", ""]
        for e, sets in done.items():
            slipped = sum(not r["good"] for r in sets)
            out.append(f"- {ex.get(e, {}).get('name', e)}: {strength.text(sets, ex.get(e, {}))}. {len(sets)} of {sets[0]['target']} sets, reps left {', '.join(str(r['left']) for r in sets)}"
                       + (f", form slipped in {slipped}" if slipped else ""))
    for k in plan["routines"]:
        cards = [c for c in strength.cards(s, rows, plan, notes, prefs, (today + dt.timedelta(1)).isoformat(), k) if c["last"]]
        if cards:
            out += ["", f"### Next time, {name(k)}", "", *map(advice, cards)]
    return out


def report(store, config, today, now=None):
    now, good, last = now or dt.datetime.now(), store.last(ok=True), store.last()
    out = [TITLE, "", "*Written by the dashboard and replaced at every sync. Don't edit it: change things in the app.*", "",
           f"- Written: {now:%Y-%m-%d %H:%M}", f"- Last sync with Intervals.icu: {good['at'][:16].replace('T', ' ') if good else 'never'}"]
    if last and not last["ok"]:
        out.append("- **The newest sync with Intervals.icu failed**, so runs may be missing below.")
    raw, notes, prefs, rows = store.read(), store.pain(), store.prefs(), store.sets()
    if not raw["wellness"]:
        return "\n".join(out + ["", "Nothing has been synced from Intervals.icu yet."]) + "\n"
    s, plan = Season(raw, config), config.get("gym") or dict(exercises={}, routines={})
    calf = strength.calf_days(rows, plan["exercises"])
    for part in (running(s, notes, prefs, today, calf), pain(s, notes, today, calf), gym(s, rows, plan, notes, prefs, today)):
        out += ["", *part]
    return "\n".join(out) + "\n"


def write(settings):
    from .store import Store
    store = Store(settings.database)
    raw = store.read()["wellness"]
    return report(store, settings.config, dt.date.today() if settings.live or not raw else day(raw[-1]["id"]))
