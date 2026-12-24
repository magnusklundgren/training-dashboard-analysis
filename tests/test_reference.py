"""The rewrite has to give the same numbers as build.py did, on the saved input in tests/reference/.

Your own saved data under data/reference-*/ is compared as well, when it is there.
"""
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from reference import differences, folders  # noqa: E402

from dashboard.calc import Season  # noqa: E402


def season(given):
    """The first version stored best efforts as lists, the new one by duration and distance."""
    raw = {k: given[k] for k in ("activities", "wellness", "events", "settings")}
    for name, key, at in (("power", "watts", (300, 1200, 3600)), ("pace", "secs", (1000, 3000, 5000, 10000))):
        raw[name] = [dict(id=c["id"], start_date_local=c["start_date_local"],
                          best={str(k): v for k, v in zip(at, c.get(key) or []) if v}) for c in given[name]]
    return Season(raw, given["config"], given["log"])


def old_shape(s):
    tot, peak = s.week_totals, max(s.eftp, key=lambda x: x[1])
    return json.loads(json.dumps(dict(
        today=s.today.isoformat(), cfg=s.cfg, runs=[{k: v for k, v in r.items() if k not in ("mpb", "id")} for r in s.runs],
        weeks=s.weeks, hrv=s.hrv, rhr=s.rhr, sleep=s.sleep, ctl=s.ctl, eftp=s.eftp, months=s.months, checks=s.checks,
        upcoming=s.upcoming, notes=s.notes[:6], goals=s.goals,
        facts=dict(ctl=round(s.ctl[-1][1]), ctl_peak=max(s.ctl, key=lambda x: x[1]), last4=round(sum(tot[-4:]) / 4, 1),
                   eftp=s.eftp[-1][1], eftp_peak=peak),
        plan=s.plan, quality=dict(dup=s.dropped, hidden=len(s.hidden), runs=len(s.runs),
                                  doubtful=sum(not r["ok"] and not r["hidden"] for r in s.runs)))))


class Reference(unittest.TestCase):
    def test_same_numbers_as_the_first_version(self):
        for folder in folders():
            with self.subTest(folder.name):
                given, want = (json.loads((folder / f"{n}.json").read_text()) for n in ("input", "expected"))
                self.assertEqual(differences(want, old_shape(season(given)))[:10], [])


if __name__ == "__main__":
    unittest.main()
