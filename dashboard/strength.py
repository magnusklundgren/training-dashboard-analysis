"""The strength log: what to lift next, from the sets logged in the app. Exercises and routines are in config.json.

More reps come first, then more weight. Progress needs every set done, good form, and at least one rep left in each set.
Weights for legs and calves stay put while they are frozen in the limits. Calf work also follows the pain check:
  stop      a warning sign of a serious injury. Nothing for legs or calves until a physio or doctor has cleared it.
  skip      pain still there the next morning, or strong pain. Leave calf work out.
  ask       a pain score is missing. Same as last time, never more.
  hold      pain over the limit, or building. Same as last time.
"""
import datetime as dt
import statistics as st
from collections import defaultdict

from . import builder
from .calc import day, nice

BREAK = 21  # days without an exercise before it starts lighter
LOWER = ("legs", "calf")


def sessions(rows, key):
    """The sets of one exercise per session, newest first: [(date, [set])]"""
    out = defaultdict(list)
    for r in rows:
        if r["exercise"] == key:
            out[r["day"], r["routine"]].append(r)
    return [(d, sets) for (d, _), sets in sorted(out.items(), reverse=True)]


def text(sets, ex):
    """80 kg × 5, 5, 4. Sets with another weight are written out on their own."""
    parts = []
    for r in sets:
        w = "" if not r["weight"] else f"{'+' if ex.get('bodyweight') else ''}{r['weight']:g} kg × "
        if parts and parts[-1][0] == w:
            parts[-1][1].append(str(r["reps"]))
        else:
            parts.append((w, [str(r["reps"])]))
    return "; ".join(w + ", ".join(reps) for w, reps in parts) + (" reps" if parts and not parts[-1][0] else "")


def calf_days(rows, exercises):
    return {r["day"] for r in rows if exercises.get(r["exercise"], {}).get("body") == "calf"}


def signs(s, rows, exercises, notes, prefs, date):
    """What the pain check says before a session on `date`. The scores needed are for runs and calf work before it."""
    since = (day(date) - dt.timedelta(builder.RECENT)).isoformat()
    calf = {d for d in calf_days(rows, exercises) if d < date}
    runs = {r["d"] for r in s.runs if r["d"] < date}
    need = {d for d in runs | calf if d >= since} | set(sorted(calf)[-1:])
    return builder.signs({d: n for d, n in notes.items() if d <= date}, builder.DEFAULTS | prefs, day(date), need, runs)


def advise(ex, count, past, frozen, pain, date):
    """What to do for one exercise. past: its earlier sessions, newest first."""
    low, high, step, body = ex["low"], ex["high"], ex["step"], ex["body"]
    out = dict(state="same", sets=count, weight=None, reps=low, why=[])
    # A short session says nothing about progress, so the last full one counts.
    full = [x for x in past if x[1][0]["target"] >= count]
    ref = (full or past)[0][1] if past else []
    weight = sorted((r["weight"] for r in ref), reverse=True)[min(count, len(ref)) - 1] if ref else None
    work = [r for r in ref if r["weight"] >= weight] if ref else []
    least = min((r["reps"] for r in work), default=low)
    out.update(weight=weight, reps=max(low, min(high, least)))

    if body in LOWER and pain["stop"]:
        return out | dict(state="stop", weight=None, reps=None, why=pain["stop"])
    if body == "calf" and pain["reduce"]:
        return out | dict(state="skip", why=["Leave calf work out until the pain is gone."] + pain["reduce"])
    if not ref:
        out.update(state="first", why=["First time here. Pick a weight that leaves 1 to 3 reps, and start light after a break."] if step else ["First time here."])
    elif (day(date) - day(past[0][0])).days > BREAK:
        out.update(state="less", reps=low, why=[f"Last done {nice(day(past[0][0]))}, so start lighter." if weight and step else f"Last done {nice(day(past[0][0]))}, so start easy."])
        if weight and step:
            out["weight"] = max(0, int(weight * .9 / step + 1e-9) * step)
    if body == "calf" and pain["missing"]:
        return out | dict(state="ask", why=pain["missing"] + out["why"])
    if body == "calf" and pain["hold"]:
        return out | dict(state="hold", why=pain["hold"] + out["why"])
    if out["state"] != "same":
        return out

    why = None
    if len(work) < count:
        why = f"{len(work)} of {count} sets last time."
    elif any(not r["good"] for r in work):
        why = "Your form slipped last time."
    elif least < low:
        why = f"Get every set to {low} reps first."
    elif any(r["left"] < 1 for r in work):
        why = "Nothing left in at least one set last time."
    if why:
        return out | dict(state="hold", why=[why])
    if least < high:
        return out | dict(state="up", reps=least + 1, why=["One more rep than last time."])
    if not step:
        return out | dict(state="hold", why=["Top of the range. Stay here, or pick a harder version."])
    if body in LOWER and frozen:
        return out | dict(state="hold", why=["Ready for more, but weights for legs are frozen in your limits."])
    return out | dict(state="up", weight=weight + step, reps=low, why=[f"{step:g} kg more: every set reached {high} reps with good form."])


def cards(s, rows, gym, notes, prefs, date, routine, short=False, extra=None):
    """One card per exercise in the session, with last time's sets and today's."""
    exercises, today = gym["exercises"], defaultdict(list)
    for r in rows:
        if (r["day"], r["routine"]) == (date, routine):
            today[r["exercise"]].append(r)
    plan = dict(gym["routines"].get(routine, {}).get("exercises", []))
    for key in [*today, *([extra] if extra in exercises else [])]:
        plan.setdefault(key, 3)
    pain, out = signs(s, rows, exercises, notes, prefs, date), []
    for key, count in plan.items():
        ex = exercises.get(key) or dict(name=key, body="upper", low=1, high=99, step=0)
        past, done = [x for x in sessions(rows, key) if x[0] < date], today[key]
        target = done[0]["target"] if done else max(1, count - short)
        advice = advise(ex, count, past, prefs.get("frozen", True), pain, date) | dict(sets=target)
        out.append(dict(key=key, ex=ex, advice=advice, done=done, done_text=text(done, ex), n=len(done) + 1, target=target,
                        last=(nice(day(past[0][0])), text(past[0][1], ex)) if past else None,
                        weight=done[-1]["weight"] if done else advice["weight"], reps=advice["reps"]))
    return out


# ---- the calendar ---------------------------------------------------------------------------

def clashes(s, date):
    """Why `date` is a bad day for heavy legs: a run the same day, or a long run or hard ride the day after."""
    after, out = (day(date) + dt.timedelta(1)).isoformat(), []
    recent = [r["km"] for r in s.runs if r["d"] >= (day(date) - dt.timedelta(28)).isoformat()]
    long = min(10, 1.25 * st.median(recent)) if recent else 10
    if any(r["d"] == date for r in s.runs):
        out.append("You ran the same day. Keep runs off heavy leg days.")
    for e in s.raw["events"]:
        when, kind, name = e["start_date_local"][:10], e.get("type") or "", e.get("name") or "A session"
        if e.get("category") != "WORKOUT":
            continue
        if when == date and "Run" in kind and not out:
            out.append(f"“{name}” is planned the same day. Keep runs off heavy leg days.")
        if when == after and "Run" in kind and (e.get("distance") or 0) / 1000 >= long:
            out.append(f"“{name}” is a long run the day after.")
        if when == after and "Ride" in kind and ((e.get("icu_training_load") or 0) >= 80 or (e.get("icu_intensity") or 0) >= 75):
            out.append(f"“{name}” is a hard ride the day after.")
    return out


def heavy(gym, routine):
    return any(gym["exercises"][k]["body"] == "legs" for k, _ in gym["routines"].get(routine, {}).get("exercises", []) if k in gym["exercises"])


def best(sets):
    """Estimated one-rep max (Epley), from sets of up to 12 reps"""
    return max((r["weight"] * (1 + r["reps"] / 30) if r["reps"] > 1 else r["weight"] for r in sets if r["weight"] and 0 < r["reps"] <= 12), default=None)
