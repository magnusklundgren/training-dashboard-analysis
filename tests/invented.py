"""Invented training data. No number here comes from a real person.

base() is a calm, valid data set: every warning sign that can be judged is "ok".
Each test changes only the part it is about.
"""
import datetime as dt

TODAY = dt.date(2026, 6, 10)  # a Wednesday
FIRST = dt.date(2026, 1, 1)


def ago(days):
    return (TODAY - dt.timedelta(days)).isoformat()


def run(id, date, km=10.0, hr=150, top=170, speed=2.5, time="07:00:00", **more):
    """2.5 m/s at 150 bpm is exactly 1 metre per heartbeat."""
    secs = round(km * 1000 / speed)
    return dict(dict(id=id, type="Run", start_date_local=f"{date}T{time}", elapsed_time=secs, moving_time=secs,
                     distance=km * 1000, average_speed=speed, average_heartrate=hr, max_heartrate=top), **more)


def ride(id, date, time="17:00:00", secs=3600, watts=None, load=60, type="Ride", **more):
    return dict(dict(id=id, type=type, start_date_local=f"{date}T{time}", elapsed_time=secs, moving_time=secs,
                     icu_weighted_avg_watts=watts, icu_training_load=load), **more)


def base():
    days = [FIRST + dt.timedelta(i) for i in range((TODAY - FIRST).days + 1)]
    wellness = [dict(id=d.isoformat(), hrv=60 if i % 2 else 70, restingHR=50, sleepSecs=8 * 3600,
                     weight=70.0 if i % 7 == 0 else None, ctl=50.0, atl=50.0, ctlLoad=50.0,
                     sportInfo=[dict(type="Run", eftp=None), dict(type="Ride", eftp=250.4)])
                for i, d in enumerate(days)]
    # One 10 km run every Wednesday for 13 weeks, the last one a week ago.
    activities = [run(f"run{w}", ago(7 * w)) for w in range(13, 0, -1)]
    activities.append(ride("ride1", "2026-05-02", watts=200))
    return dict(
        activities=activities,
        wellness=wellness,
        pace=[],
        power=[dict(id="ride1", start_date_local="2026-05-02T17:00:00", watts=[300, 260])],
        events=[],
        settings=[dict(types=["Ride"], threshold_pace=None), dict(types=["Run"], threshold_pace=4.0)],
        config=dict(easy_hr_cap=150, run_steps_km_per_week=[dict(km=10, label="2 × 5 km")], run_start_km_per_week=5,
                    ftp_goal=dict(watts=300, date="2026-12-30"), marathon_goal=dict(hours=3, text="Sub-3 marathon"),
                    outdoor_power_from="2026-03-15", real_wellness_from=FIRST.isoformat(),
                    real_resting_hr_from="2026-02-01"),
        log="",
    )


def scenario():
    """A messier season that touches every part of the page. Saved in reference/."""
    s = base()
    for i, x in enumerate(s["wellness"]):
        x["hrv"] = None if i % 11 == 3 else 62 + (i * 7) % 13 - (9 if i > 153 else 0)
        x["restingHR"] = None if i % 13 == 5 else 48 + (i * 5) % 4 + (6 if i > 153 else 0)
        x["sleepSecs"] = None if i % 9 == 4 else 25200 + (i * 977) % 5400 - (6000 if i % 3 == 0 else 0)
        x["weight"] = None if i % 5 else 71.5 - i * 0.02
        x["ctl"], x["atl"] = 40 + (i * 0.13) % 17, 38 + (i * 1.9) % 31
        x["ctlLoad"] = float((i * 37) % 120)
        x["sportInfo"] = [dict(type="Ride", eftp=231 + (i * 0.21) % 23)] if i % 4 else []
    s["activities"] = [run(f"r{i}", ago(3 + 5 * i), km=4 + (i * 1.7) % 7, hr=138 + (i * 11) % 27, top=172 + (i * 3) % 9,
                           speed=2.4 + (i % 6) * 0.11) for i in range(26)]
    s["activities"] += [
        ride("outdoor1", "2026-04-11", secs=7200, watts=190, load=110),
        ride("outdoor2", "2026-05-23", secs=10800, watts=205, load=175),
        ride("indoor1", "2026-01-20", watts=210, load=70, type="VirtualRide"),
        ride("indoor2", "2026-02-10", watts=215, load=75, trainer=True),
        # The same ride from the watch and from the training app
        ride("watch", "2026-02-17", time="18:00:00"),
        ride("app", "2026-02-17", time="18:02:00", watts=220, load=80),
        dict(ride("gym1", "2026-03-03"), type="WeightTraining"),
        dict(ride("gym2", "2026-05-05"), type="WeightTraining"),
        # Hidden Strava activities have no type
        dict(id="hidden1", start_date_local="2026-05-13T08:00:00"),
        dict(id="hidden2", start_date_local="2026-05-20T08:00:00"),
    ]
    s["pace"] = [dict(id="hidden1", start_date_local="2026-05-13T08:00:00", secs=[290, 900]),
                 dict(id="hidden2", start_date_local="2026-05-20T08:00:00", secs=[]),
                 dict(id="r4", start_date_local=ago(23) + "T07:00:00", secs=[280, 870, 1490]),
                 dict(id="r9", start_date_local=ago(48) + "T07:00:00", secs=[285, 880, 1502.5])]
    s["power"] = [dict(id=i, start_date_local=d + "T17:00:00", watts=w) for i, d, w in (
        ("outdoor1", "2026-04-11", [301, 255, 230]), ("outdoor2", "2026-05-23", [312, 262]),
        ("indoor1", "2026-01-20", [290, 248]), ("indoor2", "2026-02-10", [285, 252]),
        ("app", "2026-02-17", [295, 250]), ("watch", "2026-02-17", [999, 999]))]
    s["events"] = [dict(start_date_local=d + "T00:00:00", name=n, category=c, paired_activity_id=p) for d, n, c, p in (
        ("2026-06-12", "Long ride", "WORKOUT", None), ("2026-06-10", "Easy run", "WORKOUT", None),
        ("2026-06-11", "Holiday", "NOTE", None), ("2026-06-10", "Done already", "WORKOUT", "r1"))]
    s["log"] = "2026-06-01 | body | tired legs\n2026-06-08 | body | fine | mostly\n2026-06-02 | plan | not shown\n"
    return s
