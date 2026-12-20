"""Tests written with the implementation. Synthetic data only; no real players or games."""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

from cpbpaudit import (COLUMNS, audit, check_box, check_continuity, check_home_runs,
                       check_linescore, check_pa, load_games, replay)


def pa(**kw):
    base = {"inning": 1, "batterName": "b1", "pitcherName": "p1", "pitchCodes": [], "events": [],
            "result": "", "balls": 0, "strikes": 0, "outs": 0, "bases": 0, "endOuts": 0,
            "endBases": 0, "awayScores": 0, "homeScores": 0, "endAwayScores": 0,
            "endHomeScores": 0, "RBI": 0}
    base.update(kw)
    return base


def game(**kw):
    base = {"seasonId": "CPBL-2099-xx", "seq": 1, "date": "2099-04-01 18:35", "awayTeam": "T1",
            "homeTeam": "T2", "awayScores": [], "homeScores": [], "awayPAList": [],
            "homePAList": [], "awayBatterBox": [], "homeBatterBox": [], "awayPitcherBox": [],
            "homePitcherBox": []}
    base.update(kw)
    return base


def pitch(**kw):
    return {"type": "PITCH", "runners": [], **kw}


class Replay(unittest.TestCase):
    def test_foul_with_two_strikes(self):
        rows, final = replay(["S", "SW", "F", "F", "B"])
        self.assertEqual(final, (1, 2))
        self.assertEqual(rows[-1], ("B", 0, 2))

    def test_unknown_code(self):
        with self.assertRaises(ValueError):
            replay(["B", "Q"])


class CheckPa(unittest.TestCase):
    def test_count_before_last_pitch(self):
        self.assertEqual(check_pa(pa(result="SO", pitchCodes=["S", "S", "SW"], strikes=2)), [])

    def test_hbp_both_conventions(self):
        codes = ["B", "S", "B"]
        self.assertEqual(check_pa(pa(result="HBP", pitchCodes=codes, balls=1, strikes=1)), [])
        self.assertEqual(check_pa(pa(result="HBP", pitchCodes=codes, balls=2, strikes=1)), [])
        self.assertIn("count_field", check_pa(pa(result="HBP", pitchCodes=codes, balls=0)))

    def test_after_all_only_for_listed_results(self):
        codes = ["B", "S", "B"]
        self.assertIn("count_field", check_pa(pa(result="FO", pitchCodes=codes, balls=2, strikes=1)))
        self.assertEqual(check_pa(pa(result="", pitchCodes=["B"], balls=1)), [])

    def test_after_terminal(self):
        self.assertIn("after_terminal", check_pa(pa(result="SO", pitchCodes=["S", "S", "S", "SW"],
                                                    strikes=3)))
        self.assertIn("after_terminal", check_pa(pa(pitchCodes=["H", "B"], balls=0)))
        self.assertNotIn("after_terminal", check_pa(pa(result="SO", pitchCodes=["S", "S", "SW"])))

    def test_short_and_inplay(self):
        self.assertIn("walk_short", check_pa(pa(result="uBB", pitchCodes=["B"] * 3, balls=2)))
        self.assertIn("strikeout_short", check_pa(pa(result="SO", pitchCodes=["S"] * 2, strikes=1)))
        self.assertIn("inplay_not_last", check_pa(pa(result="GO", pitchCodes=["S"])))

    def test_called_pitch(self):
        ev = [{"type": "NO_PITCH", "isStrike": True}]
        self.assertIn("called_pitch", check_pa(pa(events=ev)))
        self.assertNotIn("called_pitch", check_pa(pa(events=[{"type": "NO_PITCH"}])))


class CheckBox(unittest.TestCase):
    def test_batter_fields_and_np(self):
        g = game(awayPAList=[pa(result="HR", RBI=1, events=[pitch()]),
                             pa(result="IBB", events=[]),
                             pa(result="SF_E", events=[pitch()])],
                 awayBatterBox=[{"playerId": "x1", "playerName": "b1", "PA": 3, "H": 1, "HR": 1,
                                 "BB": 1, "IBB": 1, "SF": 1, "RBI": 1}],
                 homePitcherBox=[{"playerId": "y1", "playerName": "p1", "BF": 3, "NP": 2, "H": 1, "IBB": 1,
                                  "BB": 1, "HR": 1}])
        self.assertEqual(check_box(g), [])
        g["homePitcherBox"][0]["NP"] = 3
        self.assertEqual([r["field"] for r in check_box(g)], ["NP"])

    def test_duplicate_row(self):
        row = {"playerId": "x1", "playerName": "b1", "PA": 0}
        out = check_box(game(awayBatterBox=[row, dict(row)]))
        self.assertEqual([(r["field"], r["box"]) for r in out], [("duplicate_row", 2)])


class Linescore(unittest.TestCase):
    def test_missing_run_and_x(self):
        g = game(awayScores=["0", "1"], homeScores=["0", "X"],
                 awayPAList=[pa(inning=2, endAwayScores=1)])
        self.assertEqual(check_linescore(g), [])
        g["awayPAList"][0]["endAwayScores"] = 0
        self.assertEqual(check_linescore(g)[0]["inning"], 2)


class Continuity(unittest.TestCase):
    def test_reasons(self):
        hr = [pa(result="HR", endOuts=1, endBases=1, endAwayScores=1),
              pa(outs=1, bases=0, awayScores=1)]
        self.assertEqual([r["reason"] for r in check_continuity(game(awayPAList=hr))],
                         ["hr_end_bases"])
        tb = [pa(inning=10, endBases=0), pa(inning=10, bases=2)]
        self.assertEqual(check_continuity(game(awayPAList=tb))[0]["reason"],
                         "tiebreak_placeholder")
        sb = [pa(endBases=1), pa(bases=2, events=[pitch(runners=[{"type": "SB"}]), pitch()])]
        self.assertEqual(check_continuity(game(awayPAList=sb))[0]["reason"], "runner_event")
        last_only = [pa(endBases=1), pa(bases=2, events=[pitch(runners=[{"type": "SB"}])])]
        self.assertFalse(check_continuity(game(awayPAList=last_only))[0]["explained"])
        sub = [pa(endOuts=1), pa(outs=2, events=[{"type": "SUB"}, pitch()])]
        self.assertFalse(check_continuity(game(awayPAList=sub))[0]["explained"])
        hr_sub = [pa(result="HR", endBases=1), pa(bases=0, events=[{"type": "SUB"}, pitch()])]
        self.assertEqual(check_continuity(game(awayPAList=hr_sub))[0]["reason"], "hr_end_bases")
        bad = [pa(endOuts=1), pa(outs=2)]
        self.assertEqual(check_continuity(game(homePAList=bad))[0]["explained"], False)


class HomeRuns(unittest.TestCase):
    def test_runner_scored_earlier_is_not_double_counted(self):
        ev = [pitch(runners=[{"type": "ADVANCE", "scored": True}]),
              pitch(runners=[{"type": "PA", "scored": True}])]
        p = pa(result="HR", bases=4, awayScores=0, endAwayScores=2, events=ev)
        self.assertEqual(check_home_runs(game(awayPAList=[p])), [])

    def test_runner_out_earlier(self):
        # bases is recorded after the caught stealing: nobody left on base
        ev = [pitch(runners=[{"type": "CS", "isOut": True}]), pitch()]
        p = pa(result="HR", bases=0, endAwayScores=1, events=ev)
        self.assertEqual(check_home_runs(game(awayPAList=[p])), [])
        p["endAwayScores"] = 0
        self.assertEqual(check_home_runs(game(awayPAList=[p]))[0]["runs_min"], 1)

    def test_end_bases_and_missing_run(self):
        p = pa(result="HR", bases=3, endBases=1, endHomeScores=2, events=[pitch()])
        r = check_home_runs(game(homePAList=[p]))[0]
        self.assertEqual((r["end_bases"], r["runs_recorded"], r["runs_min"]), (1, 2, 3))


class AuditAndCli(unittest.TestCase):
    def setUp(self):
        self.g = game(awayPAList=[pa(result="SO", pitchCodes=["S", "S"]),
                                  pa(result="uBB", pitchCodes=["B"] * 4, balls=3)],
                      homePAList=[pa(result="HR", endBases=1, endHomeScores=1)],
                      awayBatterBox=[{"playerId": "x1", "playerName": "b1", "PA": 1}])

    def test_rows(self):
        rows, summary = audit([self.g])
        self.assertTrue(all(list(r) == COLUMNS for r in rows))
        self.assertNotIn("b1", json.dumps(rows))
        so = [r for r in rows if r["flag"] == "strikeout_short"][0]
        self.assertEqual((so["season"], so["half"], so["pa_in_half"]), ("2099", "top", 1))
        hr = [r for r in rows if r["check"] == "home_run"][0]
        self.assertEqual((hr["half"], hr["flag"]), ("bottom", "end_bases"))
        self.assertEqual(summary["games"], 1)
        self.assertEqual(summary["unexplained"], len(rows))

    def test_load_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "a.zip")
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("x/", "")
                f.writestr("x/g1.json", json.dumps(self.g))
                f.writestr("x/g1copy.json", json.dumps(self.g))
                f.writestr("x/all.json", json.dumps([self.g]))
            games, rep = load_games([z])
            self.assertEqual((len(games), len(rep["duplicates"]), len(rep["skipped"])), (1, 1, 1))
            out = os.path.join(d, "f.csv")
            run = subprocess.run([sys.executable, "-m", "cpbpaudit", z, "--out", out],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(next(csv.reader(f)), COLUMNS)
            bad = subprocess.run([sys.executable, "-m", "cpbpaudit", z + "no", "--out", out],
                                 capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
