"""Expected values here are worked out by hand from the rules, not copied from the output.

    python3 -m unittest discover -s tests
"""
import datetime as dt, pathlib, sys, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from invented import TODAY, ago, base, ride, run  # noqa: E402
from reference import BUILD, HERE, check, compute  # noqa: E402


def last_nights(data, key, values):
    """Set the last nights, oldest first. The final value is today's."""
    for x, v in zip(data["wellness"][-len(values):], values):
        x[key] = v


def sign(out, name):
    return next((c for c in out["checks"] if c["name"] == name), None)


class Reference(unittest.TestCase):
    def test_saved_results(self):
        """Only the invented season, so the result is the same on every machine."""
        self.assertEqual(check(HERE / "reference")[:10], [])


class Duplicates(unittest.TestCase):
    def ids(self, *acts):
        kept, dropped = BUILD.dedupe(list(acts))
        self.assertEqual(len(kept) + dropped, len(acts))
        return [a["id"] for a in kept]

    def test_the_one_with_power_is_kept(self):
        watch, app = ride("watch", "2026-05-01", "17:00:00"), ride("app", "2026-05-01", "17:02:00", watts=200)
        self.assertEqual(self.ids(watch, app), ["app"])
        early_app = ride("app", "2026-05-01", "16:58:00", watts=200)
        self.assertEqual(self.ids(watch, early_app), ["app"])

    def test_first_is_kept_when_both_or_neither_have_power(self):
        for watts in (None, 200):
            a, b = (ride(i, "2026-05-01", t, watts=watts) for i, t in (("a", "17:00:00"), ("b", "17:02:00")))
            self.assertEqual(self.ids(b, a), ["a"])

    def test_limit_is_80_percent_of_the_first_ones_time(self):
        first = ride("a", "2026-05-01", "17:00:00", secs=3600)  # 80% is 48 minutes
        self.assertEqual(self.ids(first, ride("b", "2026-05-01", "17:47:59")), ["a"])
        self.assertEqual(self.ids(first, ride("b", "2026-05-01", "17:48:00")), ["a", "b"])

    def test_different_types_are_not_duplicates(self):
        self.assertEqual(self.ids(ride("a", "2026-05-01"), ride("b", "2026-05-01", type="VirtualRide")), ["a", "b"])

    def test_counted_once_in_ride_hours_and_reported(self):
        d = base()
        d["activities"] += [ride("watch", "2026-03-01", "17:00:00"), ride("app", "2026-03-01", "17:01:00", watts=200)]
        out = compute(d)
        self.assertEqual(next(m["ride"] for m in out["months"] if m["m"] == "2026-03"), 1.0)
        self.assertEqual(out["quality"]["dup"], 1)


class SevenDayMeans(unittest.TestCase):
    def test_needs_three_nights(self):
        for nights, want in (([None] * 5 + [60, 63], None), ([None] * 4 + [60, 63, 66], 63.0)):
            d = base()
            last_nights(d, "hrv", nights)
            day = compute(d)["hrv"][-1]
            self.assertEqual((day[2], day[5]), (want, 7 - nights.count(None)))

    def test_covers_today_and_the_six_days_before(self):
        d = base()
        last_nights(d, "restingHR", [1000, 50, 51, 52, 53, 54, 55, 56])
        self.assertEqual(compute(d)["rhr"][-1][:3], [TODAY.isoformat(), 56, 53.0])

    def test_sleep_is_in_hours(self):
        d = base()
        last_nights(d, "sleepSecs", [7.5 * 3600] * 7)
        self.assertEqual(compute(d)["sleep"][-1][1:3], [7.5, 7.5])

    def test_values_before_the_trusted_date_are_ignored(self):
        d = base()
        d["config"]["real_resting_hr_from"] = ago(1)
        rhr = compute(d)["rhr"]
        self.assertEqual([x[0] for x in rhr], [ago(1), ago(0)])
        self.assertEqual(rhr[-1][5], 2)


class UsualRange(unittest.TestCase):
    def test_mean_and_sample_deviation_of_the_60_days_before_the_week(self):
        d = base()
        # 30 days of 40 and 30 of 60: mean 50, sample deviation 10 * sqrt(60 / 59) = 10.08
        last_nights(d, "hrv", [500] + [40, 60] * 30 + [90] * 7)
        self.assertEqual(compute(d)["hrv"][-1][2:], [90.0, 39.9, 60.1, 7, 50.0])

    def test_needs_20_nights(self):
        for count, want in ((19, None), (20, 50.0)):
            d = base()
            for x in d["wellness"]:
                x["hrv"] = None
            last_nights(d, "hrv", [50] * count + [50] * 7)
            self.assertEqual(compute(d)["hrv"][-1][6], want)


class WeeklyDistance(unittest.TestCase):
    def test_weeks_run_monday_to_sunday_and_empty_ones_are_kept(self):
        d = base()
        d["activities"] = [a for a in d["activities"] if a["type"] != "Run"] + [
            run("sun", "2026-05-17", 3), run("mon", "2026-05-18", 4), run("sun2", "2026-05-24", 5), run("now", "2026-06-09", 6)]
        self.assertEqual([(w["d"], w["km"]) for w in compute(d)["weeks"]],
                         [("2026-05-11", 3), ("2026-05-18", 9), ("2026-05-25", 0), ("2026-06-01", 0), ("2026-06-08", 6)])

    def test_hidden_runs_count_their_longest_best_effort_separately(self):
        d = base()
        for i, (secs, km) in enumerate((([300], 1), ([300, 960], 3), ([300, 960, 1650], 5), ([300, 960, 1650, 3400], 10))):
            d["activities"] = base()["activities"] + [dict(id="h", start_date_local="2026-06-02T07:00:00")]
            d["pace"] = [dict(id="h", start_date_local="2026-06-02T07:00:00", secs=secs)]
            out = compute(d)
            week = next(w for w in out["weeks"] if w["d"] == "2026-06-01")
            self.assertEqual((week["km"], week["hidden"]), (10, km))
            hidden = next(r for r in out["runs"] if r["hidden"])
            self.assertEqual((hidden["min"], hidden["pace"]), (round(secs[-1] / 60), round(secs[-1] / km)))

    def test_visible_runs_are_not_added_again_from_best_efforts(self):
        d = base()
        d["pace"] = [dict(id="run1", start_date_local=ago(7) + "T07:00:00", secs=[300, 960, 1650])]
        self.assertEqual(compute(d)["weeks"], compute(base())["weeks"])


class WarningSigns(unittest.TestCase):
    def state(self, data, name):
        return sign(compute(data), name)["state"]

    def nights(self, key, values):
        d = base()
        last_nights(d, key, values)
        return d

    def test_everything_is_ok_in_the_calm_data(self):
        self.assertEqual({c["name"]: c["state"] for c in compute(base())["checks"]}, dict.fromkeys(
            ("HRV", "Resting heart rate", "Sleep", "Unplanned weight loss", "Suppressed heart rate",
             "Easy-run heart rate", "Run volume jump"), "ok"))

    def test_hrv_below_the_usual_range(self):
        # Usual: 60 and 70 alternating, so 65 with a deviation of 5.04, and the range starts at 60.0
        self.assertEqual(self.state(self.nights("hrv", [60] * 7), "HRV"), "ok")
        self.assertEqual(self.state(self.nights("hrv", [59.9] * 7), "HRV"), "watch")

    def test_resting_heart_rate_five_above_usual(self):
        self.assertEqual(self.state(self.nights("restingHR", [54.9] * 7), "Resting heart rate"), "ok")
        self.assertEqual(self.state(self.nights("restingHR", [55] * 7), "Resting heart rate"), "watch")

    def test_too_few_nights_give_no_verdict(self):
        for key, name in (("hrv", "HRV"), ("restingHR", "Resting heart rate"), ("sleepSecs", "Sleep")):
            c = sign(compute(self.nights(key, [None] * 5 + [1, 1])), name)
            self.assertEqual(c["state"], "none")
            self.assertIn("Only 2 nights", c["text"])

    def test_three_nights_under_six_and_a_half_hours(self):
        h = 3600
        self.assertEqual(self.state(self.nights("sleepSecs", [6 * h] * 2 + [6.5 * h] * 5), "Sleep"), "ok")
        self.assertEqual(self.state(self.nights("sleepSecs", [6 * h] * 3 + [9 * h] * 4), "Sleep"), "watch")

    def weights(self, *pairs):
        d = base()
        for x in d["wellness"]:
            x["weight"] = dict(pairs).get((TODAY - dt.date.fromisoformat(x["id"])).days)
        return d

    def test_weight_down_more_than_two_percent(self):
        name = "Unplanned weight loss"
        self.assertEqual(self.state(self.weights((0, 98.1), (90, 100.0)), name), "ok")
        self.assertEqual(self.state(self.weights((0, 97.9), (90, 100.0)), name), "watch")

    def test_weight_is_compared_with_45_to_135_days_before(self):
        name = "Unplanned weight loss"
        for days, want in ((44, "none"), (45, "watch"), (135, "watch"), (136, "none")):
            self.assertEqual(self.state(self.weights((0, 90.0), (days, 100.0)), name), want, days)
        # The latest weight can be at most 45 days old
        for age, want in ((45, "watch"), (46, "none")):
            self.assertEqual(self.state(self.weights((age, 90.0), (age + 60, 100.0)), name), want, age)

    def runs(self, **changes):
        """The three latest runs get other values than the ten before."""
        d = base()
        for a in [a for a in d["activities"] if a["type"] == "Run"][-3:]:
            a.update(changes)
        return d

    def test_speed_per_heartbeat_up_more_than_ten_percent(self):
        name = "Suppressed heart rate"
        self.assertEqual(self.state(self.runs(average_speed=2.74), name), "ok")
        self.assertEqual(self.state(self.runs(average_speed=2.76), name), "watch")
        self.assertIn("10% above", sign(compute(self.runs(average_speed=2.76)), name)["text"])

    def test_speed_per_heartbeat_needs_nine_runs_of_three_km(self):
        for count, there in ((8, False), (9, True)):
            d = base()
            d["activities"] = [run(f"r{i}", ago(7 * i + 7), 3.0) for i in range(count)] + [
                run("short", ago(1), 2.9), ride("ride1", "2026-05-02", watts=200)]
            self.assertEqual(sign(compute(d), "Suppressed heart rate") is not None, there)

    def test_speed_per_heartbeat_is_compared_with_the_median_of_the_ten_runs_before(self):
        d = base()
        runs = [a for a in d["activities"] if a["type"] == "Run"]
        # Ten before: five at 2.0 and five at 3.0 m/s, so the median is 2.5. Nine of them would give 2.0 or 3.0.
        for a, speed in zip(runs[-13:-3], [3.0, 2.0] * 5):
            a["average_speed"] = speed
        self.assertIn("is 0% ", sign(compute(d), "Suppressed heart rate")["text"])

    def test_only_the_last_four_runs_count_for_the_cap(self):
        d = base()
        runs = [a for a in d["activities"] if a["type"] == "Run"]
        runs[-5]["average_heartrate"] = runs[-1]["average_heartrate"] = 151
        self.assertEqual(self.state(d, "Easy-run heart rate"), "ok")
        runs[-4]["average_heartrate"] = 151
        self.assertEqual(self.state(d, "Easy-run heart rate"), "watch")

    def test_easy_runs_over_the_cap(self):
        name = "Easy-run heart rate"
        self.assertEqual(self.state(self.runs(average_heartrate=150), name), "ok")
        self.assertEqual(self.state(self.runs(average_heartrate=151), name), "watch")
        d = base()
        [a for a in d["activities"] if a["type"] == "Run"][-1]["average_heartrate"] = 151
        self.assertEqual(self.state(d, name), "ok")  # one run is not enough

    def test_doubtful_heart_rate_is_left_out(self):
        for hr, top, ok in ((140, 174, True), (139, 160, False), (150, 185, False), (150, 184, True), (None, None, False)):
            out = compute(self.runs(average_heartrate=hr, max_heartrate=top))
            self.assertEqual([r["ok"] for r in out["runs"]][-3:], [ok] * 3, (hr, top))
            self.assertEqual(out["quality"]["doubtful"], 0 if ok else 3)

    def test_volume_jump_is_over_ten_percent_of_the_best_of_four_weeks(self):
        name = "Run volume jump"
        for km, want in ((11.0, "ok"), (11.1, "watch")):
            d = base()
            [a for a in d["activities"] if a["type"] == "Run"][-1]["distance"] = km * 1000
            self.assertEqual(self.state(d, name), want)
        # A big fifth week back doesn't count, and neither does the week that isn't over
        d = base()
        [a for a in d["activities"] if a["type"] == "Run"][-6]["distance"] = 50000
        d["activities"].append(run("today", ago(0), 40))
        self.assertIn("was 10.0 km", sign(compute(d), name)["text"])
        [a for a in d["activities"] if a["type"] == "Run"][-2]["distance"] = 12000
        self.assertEqual(self.state(d, name), "watch")


class RestOfThePage(unittest.TestCase):
    def test_best_power_is_split_by_indoor_and_outdoor(self):
        d = base()
        d["activities"] += [ride("in", "2026-05-03", watts=1, trainer=True), ride("virtual", "2026-05-04", type="VirtualRide")]
        d["power"] += [dict(id=i, start_date_local=day + "T17:00:00", watts=w) for i, day, w in (
            ("in", "2026-05-03", [310, 270]), ("virtual", "2026-05-04", [320, 265]), ("unknown", "2026-05-05", [900, 900]))]
        may = next(m for m in compute(d)["months"] if m["m"] == "2026-05")
        self.assertEqual([may[k] for k in ("p5o", "p20o", "p5i", "p20i")],
                         [[300, "2026-05-02"], [260, "2026-05-02"], [320, "2026-05-04"], [270, "2026-05-03"]])

    def test_month_row(self):
        d = base()
        d["activities"].append(dict(ride("gym", "2026-05-06"), type="WeightTraining"))
        d["pace"] = [dict(id="run2", start_date_local="2026-05-27T07:00:00", secs=[300, 900, 1600]),
                     dict(id="run3", start_date_local="2026-05-20T07:00:00", secs=[300, 900, 1550])]
        may = next(m for m in compute(d)["months"] if m["m"] == "2026-05")
        # Wednesdays in May 2026: 6, 13, 20, 27
        self.assertEqual({k: may[k] for k in ("ride", "gym", "km", "ctl", "mpb", "k5", "rhr", "sleep")},
                         dict(ride=1.0, gym=1, km=40.0, ctl=50, mpb=1.0, k5=1550, rhr=50.0, sleep=8.0))

    def test_metres_per_heartbeat_is_the_median_of_runs_of_three_km(self):
        d = base()
        d["activities"] += [run("long", "2026-05-28", 12, speed=5.0), run("short", "2026-05-29", 2.9, speed=5.0),
                            run("short2", "2026-05-30", 2.9, speed=5.0), run("short3", "2026-05-31", 2.9, speed=5.0),
                            run("short4", "2026-05-31", 2.9, speed=5.0, time="18:00:00")]
        # Four runs at 1.0 and one at 2.0; with the short ones the median would be 2.0
        self.assertEqual(next(m["mpb"] for m in compute(d)["months"] if m["m"] == "2026-05"), 1.0)

    def test_planner_numbers(self):
        d = base()
        last_nights(d, "ctlLoad", [100.0] * 28)
        # Last 28 days: 2800 / 4. Best six weeks: (28 * 100 + 14 * 50) / 6 = 583.3, rounded up to 600.
        self.assertEqual(compute(d)["plan"], dict(recent=700, max=600, perHour=60))

    def test_goals(self):
        ftp, marathon = compute(base())["goals"]
        # 203 days are 29 weeks
        self.assertEqual((ftp["now"], ftp["gap"]), ("250 W estimated", "+50 W, or 1.7 W a week"))
        # 3 h / 42.195 km is 255.95 s, and 4 m/s is 250 s per km
        self.assertEqual((marathon["now"], marathon["gap"]), ("Threshold pace 4:10/km", "Race pace 4:16/km"))

    def test_tiles(self):
        d = base()
        d["wellness"][-10]["ctl"] = 77.77
        d["wellness"][-10]["sportInfo"][1]["eftp"] = 280.6
        self.assertEqual(compute(d)["facts"], dict(ctl=50, ctl_peak=[ago(9), 77.8, 50.0], last4=10.0, eftp=250, eftp_peak=[ago(9), 281]))

    def test_upcoming_is_unfinished_workouts_in_the_next_14_days(self):
        d = base()
        day = lambda n: ago(-n) + "T00:00:00"
        d["events"] = [dict(start_date_local=day(n), name=name, category=c, paired_activity_id=p) for n, name, c, p in (
            (14, "last", "WORKOUT", None), (0, "today", "WORKOUT", None), (15, "later", "WORKOUT", None),
            (-1, "missed", "WORKOUT", None), (3, "note", "NOTE", None), (0, "done", "WORKOUT", "run1"))]
        self.assertEqual([e["name"] for e in compute(d)["upcoming"]], ["today", "last"])

    def test_six_latest_body_notes(self):
        d = base()
        d["log"] = "# Log\n" + "".join(f"2026-05-{i:02d} | body | note {i}\n" for i in range(1, 9)) + "2026-05-30 | plan | no\n"
        self.assertEqual([n["text"] for n in compute(d)["notes"]], [f"note {i}" for i in range(8, 2, -1)])


if __name__ == "__main__":
    unittest.main()
