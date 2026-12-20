"""Tests added after an independent pre-release review. Synthetic data only."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

from cpbpaudit import (audit, check_box, check_continuity, check_linescore, check_pa,
                       load_games)

from test_checks import game, pa, pitch


def full_game():
    """One game with every key the open data uses, and one problem for every check."""
    def p(**kw):
        base = pa(**kw)
        base.update({"batterHand": "R", "pitcherHand": "R", "catcherName": "c1", "isPH": False,
                     "paOrder": 1, "paRound": 1, "RE": "0.5", "RE24": "0.1", "WPA": "0.01",
                     "homeWE": "0.5", "scored": False, "hardness": "", "trajectory": "",
                     "locationCode": ""})
        return base
    away = [p(result="SO", pitchCodes=["S", "S"], strikes=0, events=[pitch(), pitch()]),
            p(result="HR", pitchCodes=["H"], outs=1, endOuts=1, endBases=1, endAwayScores=1,
              batterName="b2", RBI=1, events=[pitch()]),
            p(outs=1, bases=0, awayScores=1, endAwayScores=1, result="GO", pitchCodes=["H"],
              endOuts=3, events=[pitch()])]
    home = [p(result="1B", pitchCodes=["H"], batterName="h1", pitcherName="q1", endBases=1,
              events=[pitch()]),
            p(result="", batterName="h1", pitcherName="q1", bases=0)]
    return game(seasonId="CPBL-2099-xx", awayScores=["2", "0"], homeScores=["0", "X"],
                awayPAList=away, homePAList=home,
                awayBatterBox=[{"playerId": "x1", "playerName": "b1", "PA": 1, "SO": 1}],
                homeBatterBox=[{"playerId": "y1", "playerName": "h1", "PA": 1, "H": 1}],
                awayPitcherBox=[{"playerId": "x9", "playerName": "q1", "BF": 1, "H": 1,
                                 "NP": 1}],
                homePitcherBox=[{"playerId": "y9", "playerName": "p1", "BF": 3, "SO": 1,
                                 "H": 1, "HR": 1, "NP": 9}])


class FullGame(unittest.TestCase):
    def test_every_check_fires_once_keys_match_the_open_data(self):
        rows, summary = audit([full_game()])
        checks = {r["check"] for r in rows if not r["explained"]}
        self.assertEqual(checks, {"pa", "box", "linescore", "continuity", "home_run"})
        self.assertEqual(summary["schema"], {"pa_missing_keys": 0})
        flags = {(r["check"], r["flag"]) for r in rows}
        for f in [("pa", "count_field"), ("pa", "strikeout_short"), ("box", "missing_row"),
                  ("box", "NP"), ("linescore", "cumulative"), ("continuity", "bases"),
                  ("home_run", "end_bases")]:
            self.assertIn(f, flags)
        cont = [r for r in rows if r["check"] == "continuity" and r["flag"] == "bases"][0]
        self.assertEqual((cont["explained"], cont["reason"]), (True, "hr_end_bases"))
        self.assertTrue(all(r["player_id"] for r in rows if r["check"] == "box"
                            and r["flag"] not in ("missing_row", "NP")))

    def test_summary_counts_missing_keys(self):
        _, summary = audit([{"seasonId": "x", "awayPAList": [{"inning": 1}]}])
        self.assertEqual(summary["schema"]["pa_missing_keys"], 1)
        self.assertEqual(summary["schema"]["games_missing_homePAList"], 1)


class Review(unittest.TestCase):
    def test_unknown_code_does_not_stop_the_run(self):
        self.assertEqual(check_pa(pa(pitchCodes=["B", "ZZ"])), ["unknown_code"])
        rows, _ = audit([game(awayPAList=[pa(pitchCodes=["ZZ"])])])
        self.assertEqual([r["flag"] for r in rows if r["check"] == "pa"], ["unknown_code"])

    def test_walk_on_three_listed_balls_reported_once(self):
        flags = check_pa(pa(result="uBB", pitchCodes=["B"] * 3, balls=3))
        self.assertEqual(flags, ["walk_short"])
        self.assertIn("count_field", check_pa(pa(result="uBB", pitchCodes=["B"] * 3, balls=1)))

    def test_ibb_and_sf_rules(self):
        self.assertEqual(check_pa(pa(result="IBB", pitchCodes=["B", "B"], balls=2)), [])
        self.assertIn("count_field", check_pa(pa(result="1B", pitchCodes=["B", "H"], balls=2)))
        self.assertIn("inplay_not_last", check_pa(pa(result="SF", pitchCodes=["S"])))
        self.assertIn("inplay_not_last", check_pa(pa(result="SH", pitchCodes=["B"], balls=0)))

    def test_missing_row_and_idless_duplicates(self):
        out = check_box(game(awayPAList=[pa(result="1B", batterName="b9")]))
        self.assertIn(("batter", "missing_row", 1),
                      [(r["table"], r["field"], r["derived"]) for r in out])
        rows = [{"playerName": "b1"}, {"playerName": "b2"}]
        self.assertNotIn("duplicate_row", [r["field"] for r in check_box(game(awayBatterBox=rows))])

    def test_home_score_field_compared(self):
        bad = [pa(endHomeScores=1), pa(homeScores=2)]
        out = check_continuity(game(homePAList=bad))
        self.assertEqual([(r["field"], r["explained"]) for r in out], [("homeScores", False)])
        ok = [pa(endHomeScores=1), pa(homeScores=1)]
        self.assertEqual(check_continuity(game(homePAList=ok)), [])

    def test_continuity_explained_reaches_audit(self):
        pas = [pa(endBases=1), pa(bases=2, events=[pitch(runners=[{"type": "SB"}]), pitch()])]
        rows, _ = audit([game(awayPAList=pas)])
        rows = [r for r in rows if r["check"] == "continuity"]
        self.assertEqual([(r["explained"], r["reason"]) for r in rows], [(True, "runner_event")])

    def test_odd_inputs_do_not_raise(self):
        self.assertEqual(check_pa(pa(pitchCodes=[None, ["B"]])), ["unknown_code"])
        rows, _ = audit([game(awayPAList=[pa(pitchCodes=[None, 3], batterName=["x"])],
                              awayBatterBox=[{"playerId": {"a": 1}, "playerName": ["x"]}])])
        self.assertIn("unknown_code", [r["flag"] for r in rows])
        self.assertEqual(check_pa(pa(balls=float("inf"))), [])  # read as 0, no crash

    def test_odd_inputs(self):
        self.assertEqual(check_pa(pa(events=["x", None], balls="2.0", pitchCodes=["B", "B", "S"])),
                         [])
        g = game(awayScores=["²"], awayPAList=[pa(endAwayScores=1)])
        self.assertEqual(check_linescore(g)[0]["linescore_cum"], 0)


class Loading(unittest.TestCase):
    def test_bom_seq_types_non_games_and_file_names_only(self):
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "s.zip")
            g = {"seasonId": "S", "seq": 1, "awayPAList": []}
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("a.json", "\ufeff" + json.dumps(g))
                f.writestr("b.json", json.dumps({**g, "seq": "1"}))
                f.writestr("meta.json", json.dumps({"version": 1}))
            games, rep = load_games([z])
            self.assertEqual(len(games), 1)
            self.assertEqual(rep["duplicates"], ["s.zip:b.json"])
            self.assertEqual(rep["skipped"], ["s.zip:meta.json"])
            self.assertEqual(rep["files"], ["s.zip"])

    def test_same_seq_different_game_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "s.zip")
            g = {"seasonId": "S", "seq": 1, "date": "d1", "awayPAList": []}
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("a.json", json.dumps(g))
                f.writestr("b.json", json.dumps({**g, "date": "d2"}))
            games, rep = load_games([z])
            self.assertEqual((len(games), rep["duplicates"]), (2, []))

    def test_cli_errors_exit_2_without_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            notzip = os.path.join(d, "n.zip")
            with open(notzip, "w") as f:
                f.write("not a zip")
            good = os.path.join(d, "g.zip")
            with zipfile.ZipFile(good, "w") as f:
                f.writestr("g.json", json.dumps(game(awayPAList=[pa()])))
            empty = os.path.join(d, "e.zip")
            with zipfile.ZipFile(empty, "w") as f:
                f.writestr("g.json", json.dumps({"awayPAList": []}))
            cases = [[notzip, "--out", os.path.join(d, "o.csv")],
                     [good, "--out", os.path.join(d, "missing", "o.csv")],
                     [empty, "--out", os.path.join(d, "o.csv")]]
            for args in cases:
                run = subprocess.run([sys.executable, "-m", "cpbpaudit", *args],
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 2, args)
                self.assertNotIn("Traceback", run.stderr)


if __name__ == "__main__":
    unittest.main()
