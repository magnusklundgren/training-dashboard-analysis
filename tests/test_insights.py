"""Rules added in the rewrite. Invented data, expected values worked out by hand."""
import copy
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from invented import ago, base, ride, run, scenario  # noqa: E402
from test_reference import season  # noqa: E402

from dashboard import insights as ins  # noqa: E402
from dashboard import pages  # noqa: E402


def with_power(power, *rides):
    d = base()
    d["activities"], d["power"] = list(rides), []
    s = season(d)
    s.raw["power"] = [dict(id=i, start_date_local=day + "T17:00:00", best=best) for i, day, best in power]
    return s


class Load(unittest.TestCase):
    def test_a_ride_recorded_twice_counts_once(self):
        d = base()
        d["activities"] = [ride("watch", ago(3), "17:00:00", load=60), ride("app", ago(3), "17:01:00", watts=200, load=70)]
        self.assertEqual(sum(ins.daily_load(season(d)).values()), 70)

    def test_form_uses_the_day_before(self):
        d = base()
        d["wellness"][-2].update(ctl=60.0, atl=45.0)
        self.assertEqual(ins.form(season(d))[-1], [ago(0), 15.0])

    def test_steady_load_keeps_fitness_and_rest_loses_it(self):
        self.assertAlmostEqual(ins.project(50, 50, [50] * 30)[-1][0], 50)
        fit, fat = ins.project(100, 100, [0] * 42)[-1]
        self.assertAlmostEqual(fit, 36.79, 2)  # 100 / e after 42 days
        self.assertLess(fat, 1)

    def test_the_plan_only_counts_what_is_left_to_do(self):
        d = base()
        event = dict(category="WORKOUT", name="x", icu_training_load=100, paired_activity_id=None)
        d["events"] = [dict(event, start_date_local=ago(-1)), dict(event, start_date_local=ago(-2), paired_activity_id="done"),
                       dict(event, start_date_local=ago(-3), category="NOTE")]
        p = ins.planned(season(d))
        self.assertEqual(len(p), 8)  # today and a week
        self.assertGreater(p[1][1], 50)  # load 100 on day one
        self.assertLess(p[2][1], p[1][1])  # nothing after that

    def test_load_plan_that_changes_nothing(self):
        p = ins.load_plan(season(base()), 350, 12)  # base() has fitness 50 and 50 a day
        self.assertEqual((p["end"], p["rise"]), (50, 0))

    def test_run_plan_holds_every_fourth_week_and_stops_at_the_goal(self):
        km = [x[1] for x in ins.run_plan(season(base()), 20, 5)["points"]]
        self.assertEqual(km, [5, 6, 7.2, 8.6, 8.6, 10])


class Intensity(unittest.TestCase):
    ZONES = dict(icu_hr_zones=[125, 153, 174, 193, 211], lthr=185, icu_hr_zone_times=[10, 20, 30, 40, 50])
    POWER = [dict(id=f"Z{i}", secs=i) for i in range(1, 8)] + [dict(id="SS", secs=99)]

    def test_heart_rate_zones_are_grouped_by_threshold(self):
        # 153 is 83% of 185, 174 is 94%, 193 is over 100%
        self.assertEqual(ins.intensity(run("r", ago(1), **self.ZONES)), [30, 30, 90])

    def test_power_zones_outdoors_and_heart_rate_indoors(self):
        self.assertEqual(ins.intensity(ride("o", ago(1), icu_zone_times=self.POWER, **self.ZONES)), [3, 7, 18])
        self.assertEqual(ins.intensity(ride("i", ago(1), trainer=True, icu_zone_times=self.POWER, **self.ZONES)), [30, 30, 90])

    def test_unknown_without_zones(self):
        self.assertIsNone(ins.intensity(run("r", ago(1))))


class PowerSources(unittest.TestCase):
    def test_names(self):
        for more, want in ((dict(power_meter="GIANT_MANUFACTURING_CO 1"), "Giant meter"), ({}, "Unknown source"),
                           (dict(trainer=True, power_meter="BKOOL 22"), "Trainer"), (dict(type="VirtualRide", device_name="MYWHOOSH 1"), "Trainer"),
                           (dict(trainer=True, power_meter="GIANT_MANUFACTURING_CO 1"), "Trainer")):
            self.assertEqual(ins.meter(ride("a", ago(1), watts=200, **more)), want)
        self.assertIsNone(ins.meter(ride("a", ago(1))))

    def test_efficiency_never_mixes_them(self):
        d, steady = base(), dict(watts=200, icu_power_hr_z2=1.2, icu_power_hr_z2_mins=30)
        giant = dict(steady, power_meter="GIANT 1")
        d["activities"] = [ride("a", ago(9), **giant), ride("b", ago(8), trainer=True, power_meter="BKOOL 1", **steady),
                           ride("c", ago(7), trainer=True, **giant), ride("d", ago(6), **dict(giant, icu_power_hr_z2_mins=19))]
        got = {k: [p[2]["id"] for p in v] for k, v in ins.ride_efficiency(season(d)).items()}
        self.assertEqual(got, {"Giant meter": ["a"], "Trainer": ["b", "c"]})

    def test_only_watts_from_the_road_count_in_records(self):
        efforts = [("road", ago(9), {"300": 250}), ("wrong label", ago(7), {"300": 260}), ("bkool", ago(5), {"300": 300}), ("hr", ago(4), {"300": 999})]
        s = with_power(efforts, ride("road", ago(9), watts=200, power_meter="GIANT 1"), ride("wrong label", ago(7), watts=200, trainer=True, power_meter="GIANT 1"),
                       ride("bkool", ago(5), watts=200, trainer=True, power_meter="BKOOL 1"), ride("hr", ago(4)))
        self.assertEqual(ins.power_best(s)[300], (250, ago(9), "road"))
        self.assertEqual(ins.power_best(s, reference=True)[300], (300, ago(5), "bkool"))
        self.assertEqual(ins.monthly_best(s, 300, reference=True), [[ago(5), 300]])
        self.assertEqual(max(w for _, w in ins.monthly_best(s, 300)), 250)
        self.assertNotIn("power records", " ".join(f[1] for f in ins.findings(s) if "300" in f[1]))
        self.assertEqual(ins.power_best(s, since=ago(6)), {})


class Running(unittest.TestCase):
    def pace(self, *efforts):
        s = season(base())
        s.raw["pace"] = [dict(id=str(i), start_date_local=ago(n) + "T07:00:00", best={m: t}) for i, (n, m, t) in enumerate(efforts)]
        return s

    def test_records_as_they_stood_on_the_day(self):
        s = self.pace((30, "5000", 1500), (20, "5000", 1550), (10, "5000", 1450))
        self.assertEqual([x[3] for x in ins.run_best(s, 5000)], [True, False, True])

    def test_prediction(self):
        races = dict(ins.predictions(self.pace((10, "5000", 1200)))["races"])
        self.assertEqual((races["5 km"], races["10 km"]), (1200, 2502))  # 1200 * 2 ** 1.06
        self.assertIsNone(ins.predictions(self.pace((91, "5000", 1200))))


class UnknownSessions(unittest.TestCase):
    def test_they_are_shown_and_never_counted_as_rest(self):
        d = base()
        d["activities"].append(dict(id="h", start_date_local=ago(1) + "T08:00:00"))
        s = season(d)
        cal = next(c for g in pages.history(s, pages.window(s, "all"))["groups"] for c in g["cards"] if c["title"] == "Every day")["spec"]["days"]
        self.assertEqual(cal[-2], [ago(1), 0, "Unknown session", True])
        d["activities"].pop()
        self.assertEqual(ins.after_load(season(d), season(d).hrv)["Rest"][1] - 1, ins.after_load(s, s.hrv)["Rest"][1])
        self.assertIn("1 session in the last four weeks can't be read", " ".join(f[1] for f in ins.findings(s)))


class Seasons(unittest.TestCase):
    def test_earlier_season_is_moved_onto_this_one(self):
        d = base()  # today is 10 June 2026
        d["activities"] = [ride("a", "2025-06-03", secs=7200), ride("b", "2026-06-02", secs=3600)]
        got = ins.seasons(season(d), "06-01")
        self.assertEqual(list(got), ["2025/26", "2026/27"])
        self.assertEqual((got["2025/26"][0], got["2026/27"][-1]), (["2026-06-03", 2.0], ["2026-06-10", 1.0]))


    def test_ranges_and_their_first_and_last_day(self):
        d = base()  # today is 10 June 2026
        d["activities"] = [ride("a", "2024-06-03"), ride("b", "2026-06-02")]
        s = season(d)
        self.assertEqual([k for k, _ in pages.ranges(s, "03-01")], ["90", "182", "365", "ytd", "season", "season-2025", "season-2024", "all"])
        self.assertNotIn("season", dict(pages.ranges(s, "01-01")))
        got = lambda span, start="03-01": (w := pages.window(s, span, start)) and (w.start, w.end)
        self.assertEqual(got("ytd"), ("2026-01-01", None))
        self.assertEqual(got("season"), ("2026-03-01", None))
        self.assertEqual(got("season", "07-01"), ("2025-07-01", None))
        self.assertEqual(got("season-2025"), ("2025-03-01", "2026-02-28"))
        self.assertEqual(got("season-2024"), ("2024-06-03", "2025-02-28"))  # no days before the first session
        self.assertEqual(got("all"), ("2024-06-03", None))

    def test_a_past_season_leaves_out_what_came_after(self):
        d = base()
        d["activities"] = [ride("a", "2025-06-03"), ride("b", "2026-02-28"), ride("c", "2026-03-01")]
        s = season(d)
        page = pages.history(s, pages.window(s, "season-2025", "03-01"), "03-01")
        days = page["groups"][0]["cards"][0]["spec"]["days"]
        self.assertEqual((days[0][0], days[-1][0], page["tiles"][0]["value"]), ("2025-06-03", "2026-02-28", "2"))


class Pages(unittest.TestCase):
    def check(self, d):
        s = season(d)
        for name, page in pages.PAGES.items():
            for start, _ in pages.SEASON_STARTS:
                for span, _ in pages.ranges(s, start):
                    with self.subTest(name, span=span, start=start):
                        page(s, pages.window(s, span, start), *([start] if name == "history" else []))

    def test_every_page_with_full_and_with_little_data(self):
        self.check(scenario())
        self.check(base())
        empty = base()
        empty.update(activities=[], power=[])
        self.check(empty)
        bare = copy.deepcopy(empty)
        bare["wellness"] = [dict(id=ago(0))]
        self.check(bare)

    def test_a_card_on_its_own_gets_the_full_width(self):
        half, wide = (lambda: dict(wide=False)), dict(wide=True)
        self.assertEqual([c["wide"] for c in pages.group("", half(), wide, half(), half(), half())["cards"]], [True, True, False, False, True])

    def test_streams_are_averaged_and_gaps_stay_gaps(self):
        t = list(range(60)) + list(range(120, 150))
        got = pages.thin(t, [100] * 30 + [200] * 30 + [300] * 30)
        self.assertEqual(got, [[15, 100], [45, 200], [75, None], [105, None]])


class Links(unittest.TestCase):
    def test_each_session_links_only_where_its_id_is_known(self):
        go = lambda **more: [u.rsplit("/", 2)[1:] for _, u in pages.links(dict(id="i1", **more))]
        self.assertEqual(go(), [["activities", "i1"]])
        self.assertEqual(go(source="GARMIN_CONNECT", external_id="22", strava_id="33"), [["activities", "i1"], ["activities", "33"], ["activity", "22"]])
        self.assertEqual(go(source="OAUTH_CLIENT", external_id="ride.fit"), [["activities", "i1"]])


if __name__ == "__main__":
    unittest.main()
