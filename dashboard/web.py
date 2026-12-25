"""The web app. Every page needs a login, except the login page, /health and static files."""
import datetime as dt
import hmac
import pathlib
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import builder, insights, pages, strength
from .calc import Season
from .store import Store, precise
from .sync import Client, Syncer, SyncError

HERE = pathlib.Path(__file__).resolve().parent
OPEN = {"/login", "/health"}  # exact paths; static files are open too
TRIES, WINDOW = 5, 900  # wrong passwords per address, and for how many seconds they count
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Robots-Tag": "noindex"}


def create(settings, syncer=None):
    if len(settings.password) < 8:
        raise SystemExit("Set DASHBOARD_PASSWORD to at least 8 characters. This is health data, so there is no way to run without it.")
    store = Store(settings.database)
    syncer = syncer or Syncer(store, Client(settings.key, settings.athlete) if settings.key else None, settings.sync_hours)

    @asynccontextmanager
    async def lifespan(app):
        syncer.start()
        yield
        syncer.stopped.set()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.syncer, app.state.store = syncer, store
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals.update(nav=pages.NAV, sites=pages.SITES, season_starts=pages.SEASON_STARTS, version=int(max(f.stat().st_mtime for f in (HERE / "static").iterdir())))
    cache, failures = {}, defaultdict(list)
    gym = settings.config.get("gym") or dict(exercises={}, routines={})

    def season():
        log = settings.coach_log
        key = (store.last(ok=True) or {}).get("at"), syncer.version, log.stat().st_mtime if log.exists() else None
        if cache.get("key") != key:
            raw = store.read()
            cache.update(key=key, season=Season(raw, settings.config, log.read_text() if log.exists() else "") if raw["wellness"] else None)
        return cache["season"]

    def status():
        good, last = store.last(ok=True), store.last()
        age = (dt.datetime.now() - dt.datetime.fromisoformat(good["at"])).total_seconds() / 3600 if good else None
        when = None if age is None else "just now" if age < 1 / 30 else f"{age * 60:.0f} min ago" if age < 1 else f"{age:.0f} h ago" if age < 48 else f"{age / 24:.0f} days ago"
        return dict(when=when, old=age is not None and age > 4 * settings.sync_hours, error=last["note"] if last and not last["ok"] else None, running=syncer.running)

    def show(request, name, **more):
        return templates.TemplateResponse(request, name, dict(status=status(), **more))

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if path not in OPEN and not path.startswith("/static/") and not request.session.get("in"):
            if request.headers.get("hx-request"):
                return Response(status_code=401, headers={"HX-Redirect": "/login"})
            return RedirectResponse("/login", 303) if request.method == "GET" else Response(status_code=401)
        response = await call_next(request)
        for k, v in HEADERS.items():
            response.headers.setdefault(k, v)
        if not path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Added last, so it runs first and the guard can read the session. SameSite=strict stops other sites from posting.
    app.add_middleware(SessionMiddleware, secret_key=settings.cookie_secret(), session_cookie="dashboard", max_age=90 * 86400,
                       same_site="strict", https_only=settings.secure_cookie)

    @app.get("/health")
    def alive():
        good = store.last(ok=True)
        return JSONResponse(dict(ok=True, synced=bool(good)))

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        return templates.TemplateResponse(request, "login.html", dict(error=None))

    @app.post("/login", response_class=HTMLResponse)
    def login(request: Request, password: str = Form("")):
        who, now = request.client.host if request.client else "", time.monotonic()
        failures[who] = [t for t in failures[who] if now - t < WINDOW]
        if len(failures[who]) >= TRIES:
            return templates.TemplateResponse(request, "login.html", dict(error="Too many tries. Wait 15 minutes."), status_code=429)
        if not hmac.compare_digest(password.encode(), settings.password.encode()):
            failures[who].append(now)
            return templates.TemplateResponse(request, "login.html", dict(error="Wrong password."), status_code=401)
        failures.pop(who, None)
        request.session["in"] = True
        return RedirectResponse("/", 303)

    @app.post("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", 303)

    @app.post("/sync", response_class=HTMLResponse)
    def sync_now(request: Request):
        if not syncer.running:
            threading.Thread(target=syncer.run, daemon=True).start()
            time.sleep(.1)  # let it take the lock, so the answer says it is running
        return show(request, "status.html", polling=True)

    @app.get("/sync", response_class=HTMLResponse)
    def sync_status(request: Request):
        response = show(request, "status.html", polling=syncer.running)
        if not syncer.running:
            response.headers["HX-Refresh"] = "true"
        return response

    def number(value, low, high, default):
        try:
            return min(high, max(low, int(value)))
        except ValueError:
            return default

    def running_plan(s):
        return builder.overview(s, store.pain(), store.prefs(), today(s),
                                strength.calf_days(store.sets(), gym["exercises"]))

    def today(s):
        return dt.date.today() if settings.live else s.today

    def back():
        return RedirectResponse("/running#builder", 303)

    @app.post("/pain")
    def pain(day: dt.date = Form(), during: str = Form(""), morning: str = Form(""), building: bool = Form(False), flags: list[str] = Form([])):
        score = lambda v: None if v == "" else int(v) if v in map(str, range(11)) else bad()
        today = dt.date.today()

        def bad():
            raise HTTPException(422, "Scores go from 0 to 10.")
        if not today - dt.timedelta(60) <= day <= today:
            raise HTTPException(422, "Pick a day in the last 60 days.")
        # The morning after a run today is tomorrow, so it can't be answered yet.
        store.save_pain(day.isoformat(), score(during), building, score(morning) if day < today else None, [k for k, _ in builder.FLAGS if k in flags])
        return back()

    @app.post("/limits")
    def limits(growth: int = Form(), pain: int = Form(), runs: int = Form(), km: float = Form()):
        if not (builder.GROWTH[0] <= growth <= builder.GROWTH[1] and 0 <= pain <= 2 and 1 <= runs <= 7 and 1 <= km <= 42.2):
            raise HTTPException(422, "One of the limits is out of range.")
        store.save_prefs(growth=growth, pain=pain, runs=runs, km=round(km, 1))
        return back()

    @app.post("/cleared")
    def cleared(sure: bool = Form(False)):
        if sure:
            store.save_prefs(cleared=precise())
        return back()

    def gym_cards(date, routine, short=False, extra=None):
        return strength.cards(season(), store.sets(), gym, store.pain(), store.prefs(), date.isoformat(), routine, short, extra)

    @app.get("/gym/{date}/{routine}", response_class=HTMLResponse)
    def gym_session(request: Request, date: dt.date, routine: str, short: bool = False, add: str = ""):
        s, day = season(), date.isoformat()
        if not s or routine not in gym["routines"]:
            return show(request, "message.html", current="strength", title="Not found", text="There is no such session, or nothing has been synced yet.")
        cards = gym_cards(date, routine, short, add)
        done = [r["at"] for c in cards for r in c["done"]]
        ago = round((dt.datetime.now() - dt.datetime.fromisoformat(max(done))).total_seconds()) if done else None
        return show(request, "gym.html", current="strength", title=gym["routines"][routine]["name"], when=f"{date:%A} {date.day} {date:%B}", day=day, routine=routine, cards=cards,
                    short=short, started=bool(done), ago=ago, clashes=strength.clashes(s, day) if strength.heavy(gym, routine) else [],
                    others=[x for x in gym["exercises"].items() if x[0] not in {c["key"] for c in cards}])

    def changed(request, date, routine, exercise):
        """The exercise's card for htmx, or the whole page without it"""
        if not request.headers.get("hx-request"):
            return RedirectResponse(f"/gym/{date}/{routine}#ex-{exercise}", 303)
        card = next(c for c in gym_cards(date, routine, extra=exercise) if c["key"] == exercise)
        return templates.TemplateResponse(request, "exercise.html", dict(c=card, day=date.isoformat(), routine=routine))

    def check_gym(date, routine, exercise):
        now = dt.date.today()
        if not season() or routine not in gym["routines"] or exercise not in gym["exercises"] or not now - dt.timedelta(60) <= date <= now:
            raise HTTPException(422, "No such exercise, or not a day in the last 60.")

    @app.post("/gym/{date}/{routine}/set", response_class=HTMLResponse)
    def save_set(request: Request, date: dt.date, routine: str, exercise: str = Form(), n: int = Form(ge=1, le=20), weight: float = Form(ge=0, le=500),
                 reps: int = Form(ge=0, le=100), left: int = Form(ge=0, le=4), target: int = Form(ge=1, le=20), slipped: bool = Form(False)):
        check_gym(date, routine, exercise)
        store.save_set(date.isoformat(), routine, exercise, n, round(weight, 2), reps, left, not slipped, target)
        return changed(request, date, routine, exercise)

    @app.post("/gym/{date}/{routine}/undo", response_class=HTMLResponse)
    def undo_set(request: Request, date: dt.date, routine: str, exercise: str = Form(), n: int = Form()):
        check_gym(date, routine, exercise)
        store.drop_set(date.isoformat(), routine, exercise, n)
        return changed(request, date, routine, exercise)

    @app.post("/gym-limits")
    def gym_limits(frozen: bool = Form(False)):
        store.save_prefs(frozen=frozen)
        return RedirectResponse("/strength", 303)

    @app.get("/plan/{which}", response_class=HTMLResponse)
    def plan(request: Request, which: str, target: str = "", weeks: str = "12", growth: str = ""):
        s = season()
        if not s or which not in ("load", "run") or (which == "load" and not s.ctl):
            return Response(status_code=404)
        if which == "run":
            g = number(growth, *builder.GROWTH, store.prefs().get("growth") or builder.PROPOSED)
            now = running_plan(s)["now"]
            if now["state"] == "stop":
                return HTMLResponse(f"<p>{builder.STOP} There is no plan until then.</p>")
            first = settings.config["run_start"]
            start = max(now["base"] or 0, first["runs"] * first["km"])
            p = insights.run_plan(s, g, start)
            card = pages.plot("Planned distance per week", "", [pages.bars("km, if every step goes well", p["points"], "s2")], week_bars=True,
                              refs=[dict(v=p["goal"]["km"], label=p["goal"]["label"])])
            return templates.TemplateResponse(request, "plan.html", dict(which=which, growth=g, plan=p, card=card, start=start))
        recent, top = s.plan["recent"], max(100, s.plan["max"])
        t, w = number(target, 50, top, min(top, max(75, round(recent * 2 / 25) * 25))), number(weeks, 4, 20, 12)
        p = insights.load_plan(s, t, w)
        past = pages.cut(s.ctl, pages.Window((s.today - dt.timedelta(180)).isoformat()))
        card = pages.plot("Projected fitness", "", [pages.line("Fitness", [x[:2] for x in past]), pages.line("Projected", p["points"], dash=True, end=True)], y0=0)
        return templates.TemplateResponse(request, "plan.html", dict(which=which, target=t, weeks=w, top=top, plan=p, card=card, recent=recent,
                                                                    hours=t / s.plan["perHour"] if s.plan["perHour"] else None, now=s.ctl[-1][1], peak=max(x[1] for x in s.ctl)))

    @app.get("/activities", response_class=HTMLResponse)
    def activity_list(request: Request, kind: str = "", text: str = "", limit: int = 60):
        s = season()
        rows = pages.activities(s, kind, text[:80]) if s else []
        limit = min(max(limit, 1), 5000)
        name = "rows.html" if request.headers.get("hx-target") == "rows" else "activities.html"
        return show(request, name, current="activities", head=pages.ACTIVITY_HEAD, rows=rows[:limit], total=len(rows), kind=kind, text=text, limit=limit)

    @app.get("/activities/{id}", response_class=HTMLResponse)
    def activity(request: Request, id: str):
        s, note = season(), None
        a = s and s.by_id.get(id)
        if not a:
            known = s and any(str(x["id"]) == id for x in s.hidden)
            text = "Intervals.icu can't share this session, because it came from Strava. It still counts as done." if known else "No such session. It may be a duplicate that was merged."
            return templates.TemplateResponse(request, "message.html", dict(status=status(), current="activities", title="Unknown session" if known else "Not found", text=text,
                links=[("Strava", f"https://www.strava.com/activities/{id}")] if known and id.isdigit() else []), status_code=200 if known else 404)
        streams = store.streams(id)
        if streams is None and syncer.client:
            try:
                streams = syncer.client.streams(id)
                store.save_streams(id, streams)
            except SyncError as e:
                note = f"The curves could not be fetched. {e}"
        return show(request, "page.html", current="activities", page=pages.activity(s, id, streams or {}), note=note)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/{name}", response_class=HTMLResponse)
    def page(request: Request, name: str = "today", range: str = "", season_start: str = ""):
        if name not in pages.PAGES:
            return show(request, "message.html", current=None, title="Not found", text="There is no such page.")
        s, starts = season(), dict(pages.SEASON_STARTS)
        if season_start in starts:
            request.session["season_start"] = season_start
        start = request.session.get("season_start") or settings.config.get("season_start")
        start = start if start in starts else pages.SEASON
        if not s:
            return show(request, "message.html", current=name, title="No data yet", text="The first sync can take a minute. If it fails, the reason is shown at the top.")
        # History keeps its own range, because its calendar is best seen whole.
        options, slot, usual = pages.ranges(s, start), *(("history_range", "all") if name == "history" else ("range", "182"))
        if range in dict(options):
            request.session[slot] = range
        span = request.session.get(slot)
        if span not in dict(options):  # "This season" is the same as the year to date from 1 January
            span = "ytd" if span == "season" else usual
        extra = (start,) if name == "history" else (running_plan(s), store.pain()) if name in ("today", "running") else (store.sets(), gym, store.prefs(), today(s).isoformat()) if name == "strength" else ()
        return show(request, "page.html", current=name, page=pages.PAGES[name](s, pages.window(s, span, start), *extra), ranges=options, span=span if name in pages.RANGED else None, syncs=store.history())

    return app
