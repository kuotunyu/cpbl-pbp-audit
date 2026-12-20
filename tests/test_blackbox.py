"""Black-box tests written by a separate author from SPEC.md only, without seeing the code.
Lines marked "Main-line fix" or "Ruled in SPEC" were changed afterwards; see CHANGELOG.
"""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile

from cpbpaudit import (
    audit,
    check_box,
    check_continuity,
    check_home_runs,
    check_linescore,
    check_pa,
    load_games,
    replay,
)

AUDIT_ROW_KEYS = (
    "season",
    "seq",
    "date",
    "away",
    "home",
    "check",
    "flag",
    "inning",
    "half",
    "pa_in_half",
    "player_id",
    "detail",
    "explained",
    "reason",
)


def _pa(**overrides):
    base = {
        "inning": 1,
        "batterName": "A1",
        "pitcherName": "B1",
        "pitchCodes": [],
        "events": [],
        "result": "",
        "balls": 0,
        "strikes": 0,
        "outs": 0,
        "bases": 0,
        "endOuts": 0,
        "endBases": 0,
        "awayScores": 0,
        "homeScores": 0,
        "endAwayScores": 0,
        "endHomeScores": 0,
        "RBI": 0,
    }
    base.update(overrides)
    return base


def _game(**overrides):
    base = {
        "seasonId": "CPBL-2026-sk",
        "seq": 1,
        "date": "2026-01-01",
        "awayTeam": "隊伍甲",
        "homeTeam": "隊伍乙",
        "awayScores": [],
        "homeScores": [],
        "awayPAList": [],
        "homePAList": [],
        "awayBatterBox": [],
        "homeBatterBox": [],
        "awayPitcherBox": [],
        "homePitcherBox": [],
    }
    base.update(overrides)
    return base


class ReplaySpecTests(unittest.TestCase):
    def test_replay_empty_codes(self):
        rows, final = replay([])
        self.assertEqual(rows, [])
        self.assertEqual(final, (0, 0))

    def test_replay_all_ball_and_strike_codes(self):
        rows, final = replay(["B", "F", "SW", "FT", "F", "FOUL_BUNT", "TRY_BUNT"])
        self.assertEqual(
            rows,
            [
                ("B", 0, 0),
                ("F", 1, 0),
                ("SW", 1, 1),
                ("FT", 1, 2),
                ("F", 1, 3),
                ("FOUL_BUNT", 1, 3),
                ("TRY_BUNT", 1, 4),
            ],
        )
        self.assertEqual(final, (1, 5))

    def test_replay_two_strikes_f_foul_bunt_try_bunt(self):
        rows, final = replay(["S", "S", "F", "FOUL_BUNT", "TRY_BUNT"])
        self.assertEqual(
            rows,
            [
                ("S", 0, 0),
                ("S", 0, 1),
                ("F", 0, 2),
                ("FOUL_BUNT", 0, 2),
                ("TRY_BUNT", 0, 3),
            ],
        )
        self.assertEqual(final, (0, 4))

    def test_replay_h_and_bunt_do_not_change_count(self):
        rows, final = replay(["B", "S", "H", "BUNT"])
        self.assertEqual(
            rows,
            [
                ("B", 0, 0),
                ("S", 1, 0),
                ("H", 1, 1),
                ("BUNT", 1, 1),
            ],
        )
        self.assertEqual(final, (1, 1))

    def test_replay_unknown_code_raises_value_error(self):
        with self.assertRaises(ValueError):
            replay(["S", "X_UNKNOWN"])


class CheckPaSpecTests(unittest.TestCase):
    def test_check_pa_called_pitch_only_no_pitch_counts(self):
        pa = _pa(
            events=[
                {"type": "PITCH", "isBall": True, "isStrike": False},
                {"type": "NO_PITCH", "isBall": True, "isStrike": False},
            ]
        )
        self.assertIn("called_pitch", check_pa(pa))

    def test_check_pa_called_pitch_ignores_non_no_pitch(self):
        pa = _pa(events=[{"type": "PITCH", "isBall": True, "isStrike": False}])
        self.assertNotIn("called_pitch", check_pa(pa))

    def test_check_pa_called_pitch_ignores_no_pitch_without_ball_or_strike(self):
        pa = _pa(events=[{"type": "NO_PITCH", "isBall": False, "isStrike": False}])
        self.assertNotIn("called_pitch", check_pa(pa))

    def test_check_pa_walk_short_flagged(self):
        pa = _pa(result="uBB", pitchCodes=["B", "B", "B"], balls=2, strikes=0)
        self.assertIn("walk_short", check_pa(pa))

    def test_check_pa_walk_full_not_flagged(self):
        pa = _pa(result="uBB", pitchCodes=["B", "B", "B", "B"], balls=3, strikes=0)
        self.assertNotIn("walk_short", check_pa(pa))

    def test_check_pa_strikeout_short_flagged(self):
        pa = _pa(result="SO", pitchCodes=["S", "S"], balls=0, strikes=1)
        self.assertIn("strikeout_short", check_pa(pa))

    def test_check_pa_strikeout_full_not_flagged(self):
        pa = _pa(result="SO", pitchCodes=["S", "S", "S"], balls=0, strikes=2)
        self.assertNotIn("strikeout_short", check_pa(pa))

    def test_check_pa_inplay_not_last_flagged(self):
        pa = _pa(result="1B", pitchCodes=["S", "H", "B"], balls=0, strikes=1)
        self.assertIn("inplay_not_last", check_pa(pa))

    def test_check_pa_inplay_ends_with_h_or_bunt_not_flagged(self):
        pa_h = _pa(result="1B", pitchCodes=["S", "H"], balls=0, strikes=1)
        pa_bunt = _pa(result="GO", pitchCodes=["BUNT"], balls=0, strikes=0)
        self.assertNotIn("inplay_not_last", check_pa(pa_h))
        self.assertNotIn("inplay_not_last", check_pa(pa_bunt))

    def test_check_pa_inplay_not_last_empty_pitch_codes(self):
        # Ruled in SPEC: no flag when pitchCodes is empty.
        pa = _pa(result="1B", pitchCodes=[], balls=0, strikes=0)
        self.assertNotIn("inplay_not_last", check_pa(pa))

    def test_check_pa_after_terminal_flagged(self):
        self.assertIn("after_terminal", check_pa(_pa(pitchCodes=["B", "B", "B", "B", "S"])))
        self.assertIn("after_terminal", check_pa(_pa(pitchCodes=["S", "S", "S", "B"])))
        self.assertIn("after_terminal", check_pa(_pa(pitchCodes=["H", "B"])))
        self.assertIn("after_terminal", check_pa(_pa(pitchCodes=["BUNT", "S"])))

    def test_check_pa_terminal_on_last_pitch_not_flagged(self):
        self.assertNotIn("after_terminal", check_pa(_pa(pitchCodes=["B", "B", "B", "B"])))
        self.assertNotIn("after_terminal", check_pa(_pa(pitchCodes=["S", "S", "S"])))
        self.assertNotIn("after_terminal", check_pa(_pa(pitchCodes=["S", "H"])))
        self.assertNotIn("after_terminal", check_pa(_pa(pitchCodes=["B", "BUNT"])))

    def test_check_pa_ibb_with_empty_pitch_codes_uses_zero_zero(self):
        pa = _pa(result="IBB", pitchCodes=[], balls=0, strikes=0)
        self.assertNotIn("count_field", check_pa(pa))

    def test_check_pa_ibb_with_empty_pitch_codes_mismatch_flagged(self):
        pa = _pa(result="IBB", pitchCodes=[], balls=1, strikes=0)
        self.assertIn("count_field", check_pa(pa))

    def test_check_pa_hbp_accepts_count_before_last_pitch(self):
        pa = _pa(result="HBP", pitchCodes=["B", "S", "B"], balls=1, strikes=1)
        self.assertNotIn("count_field", check_pa(pa))

    def test_check_pa_hbp_accepts_count_after_all_pitches(self):
        pa = _pa(result="HBP", pitchCodes=["B", "S", "B"], balls=2, strikes=1)
        self.assertNotIn("count_field", check_pa(pa))

    def test_check_pa_hbp_wrong_count_flagged(self):
        pa = _pa(result="HBP", pitchCodes=["B", "S", "B"], balls=2, strikes=2)
        self.assertIn("count_field", check_pa(pa))

    def test_check_pa_empty_result_accepts_after_pitch_count(self):
        pa = _pa(result="", pitchCodes=["B"], balls=1, strikes=0)
        self.assertNotIn("count_field", check_pa(pa))

    def test_check_pa_empty_result_wrong_count_flagged(self):
        pa = _pa(result="", pitchCodes=["B"], balls=2, strikes=0)
        self.assertIn("count_field", check_pa(pa))

    def test_check_pa_ih_accepts_after_pitch_count_and_flags_mismatch(self):
        pa_ok = _pa(result="IH", pitchCodes=["B"], balls=1, strikes=0)
        pa_bad = _pa(result="IH", pitchCodes=["B"], balls=2, strikes=0)
        self.assertNotIn("count_field", check_pa(pa_ok))
        self.assertIn("count_field", check_pa(pa_bad))

    def test_check_pa_so_rejects_after_all_pitches_count(self):
        pa_ok = _pa(result="SO", pitchCodes=["S", "S", "S"], balls=0, strikes=2)
        pa_bad = _pa(result="SO", pitchCodes=["S", "S", "S"], balls=0, strikes=3)
        self.assertNotIn("count_field", check_pa(pa_ok))
        self.assertIn("count_field", check_pa(pa_bad))


class CheckBoxSpecTests(unittest.TestCase):
    def test_check_box_batter_exact_match_no_flags(self):
        away_pas = [
            _pa(batterName="A1", pitcherName="B1", result="1B", RBI=1),
            _pa(batterName="A1", pitcherName="B1", result="uBB"),
            _pa(batterName="A1", pitcherName="B1", result="SF_E", RBI=1),
            _pa(batterName="A1", pitcherName="B1", result=""),
        ]
        game = _game(
            awayPAList=away_pas,
            awayBatterBox=[
                {
                    "playerId": "P-A1",
                    "playerName": "A1",
                    "PA": 3,
                    "H": 1,
                    "HR": 0,
                    "SO": 0,
                    "BB": 1,
                    "IBB": 0,
                    "HBP": 0,
                    "SF": 1,
                    "SH": 0,
                    "GIDP": 0,
                    "RBI": 2,
                }
            ],
        )
        # Ruled in SPEC v0.3: missing_row is a separate rule, not under test here.
        self.assertEqual([r for r in check_box(game) if r["field"] != "missing_row"], [])

    def test_check_box_batter_stats_and_composites_mismatch(self):
        away_pas = [
            _pa(batterName="A1", pitcherName="B1", result="H", RBI=1),
            _pa(batterName="A1", pitcherName="B1", result="HR", RBI=2),
            _pa(batterName="A1", pitcherName="B1", result="SO"),
            _pa(batterName="A1", pitcherName="B1", result="uBB"),
            _pa(batterName="A1", pitcherName="B1", result="IBB"),
            _pa(batterName="A1", pitcherName="B1", result="HBP"),
            _pa(batterName="A1", pitcherName="B1", result="SF_E"),
            _pa(batterName="A1", pitcherName="B1", result="SH_FC"),
            _pa(batterName="A1", pitcherName="B1", result="GIDP_E"),
            _pa(batterName="A1", pitcherName="B1", result=""),
        ]
        game = _game(
            awayPAList=away_pas,
            awayBatterBox=[
                {
                    "playerId": "P-A1",
                    "playerName": "A1",
                    "PA": 0,
                    "H": 0,
                    "HR": 0,
                    "SO": 0,
                    "BB": 0,
                    "IBB": 0,
                    "HBP": 0,
                    "SF": 0,
                    "SH": 0,
                    "GIDP": 0,
                    "RBI": 0,
                }
            ],
        )
        rows = check_box(game)
        by_field = {r["field"]: r for r in rows if r.get("playerId") == "P-A1"}
        expected = {
            "PA": 9,
            "H": 2,
            "HR": 1,
            "SO": 1,
            "BB": 2,
            "IBB": 1,
            "HBP": 1,
            "SF": 1,
            "SH": 1,
            "GIDP": 1,
            "RBI": 3,
        }
        for field, derived_val in expected.items():
            self.assertIn(field, by_field)
            self.assertEqual(by_field[field]["box"], 0)
            self.assertEqual(by_field[field]["derived"], derived_val)

    def test_check_box_name_mapping_and_player_id_only(self):
        away_pas = [
            _pa(batterName="A1", pitcherName="B1", result="1B", RBI=1),
            _pa(batterName="A1", pitcherName="B1", result="SO"),
            _pa(batterName="A2", pitcherName="B1", result="uBB"),
        ]
        home_pas = [_pa(batterName="B2", pitcherName="A3", result="HR", RBI=1)]
        game = _game(
            awayPAList=away_pas,
            homePAList=home_pas,
            awayBatterBox=[
                {"playerId": "P-A1", "playerName": "A1"},
                {"playerId": "P-A2", "playerName": "A2"},
            ],
            homeBatterBox=[{"playerId": "P-B2", "playerName": "B2"}],
            awayPitcherBox=[{"playerId": "P-A3", "playerName": "A3", "NP": 0}],
            homePitcherBox=[{"playerId": "P-B1", "playerName": "B1", "NP": 0}],
        )
        rows = check_box(game)
        self.assertTrue(rows)
        for row in rows:
            self.assertNotIn("playerName", row)
        ids = {row.get("playerId") for row in rows if row.get("playerId") is not None}
        self.assertTrue(ids)
        self.assertTrue(all(pid.startswith("P-") for pid in ids))

    def test_check_box_duplicate_row(self):
        game = _game(
            awayBatterBox=[
                {"playerId": "P-A1", "playerName": "A1"},
                {"playerId": "P-A1", "playerName": "A1"},
            ]
        )
        rows = check_box(game)
        dup = [r for r in rows if r.get("field") == "duplicate_row"]
        self.assertEqual(len(dup), 1)
        self.assertEqual(dup[0]["box"], 2)
        self.assertEqual(dup[0]["derived"], 1)

    def test_check_box_same_name_different_player_id_not_duplicate(self):
        game = _game(
            awayPAList=[_pa(batterName="A1", result="1B")],
            awayBatterBox=[
                {"playerId": "P-A1-1", "playerName": "A1", "PA": 0},
                {"playerId": "P-A1-2", "playerName": "A1", "PA": 0},
            ],
        )
        rows = check_box(game)
        self.assertEqual([r for r in rows if r.get("field") == "duplicate_row"], [])
        pa_rows = [r for r in rows if r.get("field") == "PA"]
        self.assertEqual({r["playerId"] for r in pa_rows}, {"P-A1-1", "P-A1-2"})

    def test_check_box_pitcher_exact_match_no_flags(self):
        away_pas = [
            _pa(batterName="A1", pitcherName="B1", result="1B", events=[{"type": "PITCH"}]),
            _pa(batterName="A2", pitcherName="B1", result="HBP", events=[{"type": "PITCH"}]),
        ]
        game = _game(
            awayPAList=away_pas,
            homePitcherBox=[
                {
                    "playerId": "P-B1",
                    "playerName": "B1",
                    "BF": 2,
                    "H": 1,
                    "HR": 0,
                    "SO": 0,
                    "BB": 0,
                    "IBB": 0,
                    "HB": 1,
                    "NP": 2,
                }
            ],
        )
        # Ruled in SPEC v0.3: missing_row is a separate rule, not under test here.
        self.assertEqual([r for r in check_box(game) if r["field"] != "missing_row"], [])

    def test_check_box_pitcher_mismatch_flagged(self):
        away_pas = [
            _pa(batterName="A1", pitcherName="B1", result="HR", events=[{"type": "PITCH"}]),
            _pa(batterName="A2", pitcherName="B1", result="SO", events=[{"type": "PITCH"}]),
            _pa(batterName="A3", pitcherName="B1", result="IBB"),
            _pa(batterName="A4", pitcherName="B1", result="HBP", events=[{"type": "PITCH"}]),
        ]
        game = _game(
            awayPAList=away_pas,
            homePitcherBox=[
                {
                    "playerId": "P-B1",
                    "playerName": "B1",
                    "BF": 0,
                    "H": 0,
                    "HR": 0,
                    "SO": 0,
                    "BB": 0,
                    "IBB": 0,
                    "HB": 0,
                    "NP": 3,
                }
            ],
        )
        rows = check_box(game)
        by_field = {r["field"]: r for r in rows if r.get("playerId") == "P-B1"}
        expected = {"BF": 4, "H": 1, "HR": 1, "SO": 1, "BB": 1, "IBB": 1, "HB": 1}
        for field, derived_val in expected.items():
            self.assertIn(field, by_field)
            self.assertEqual(by_field[field]["derived"], derived_val)

    def test_check_box_team_np_match_no_flag(self):
        home_pas = [
            _pa(events=[{"type": "PITCH"}, {"type": "PITCH"}]),
            _pa(events=[{"type": "PITCH"}]),
        ]
        game = _game(
            homePAList=home_pas,
            awayPitcherBox=[{"playerId": "P-A3", "playerName": "A3", "NP": 3}],
        )
        rows = check_box(game)
        self.assertEqual([r for r in rows if r.get("table") == "team" and r.get("field") == "NP"], [])

    def test_check_box_team_np_mismatch(self):
        home_pas = [
            _pa(events=[{"type": "PITCH"}, {"type": "PITCH"}]),
            _pa(events=[{"type": "PITCH"}]),
        ]
        game = _game(
            homePAList=home_pas,
            awayPitcherBox=[{"playerId": "P-A3", "playerName": "A3", "NP": 1}],
        )
        rows = check_box(game)
        team_np = [r for r in rows if r.get("table") == "team" and r.get("field") == "NP"]
        self.assertEqual(len(team_np), 1)
        self.assertIsNone(team_np[0]["playerId"])
        self.assertEqual(team_np[0]["box"], 1)
        self.assertEqual(team_np[0]["derived"], 3)

    def test_check_box_pitcher_bf_excludes_empty_result(self):
        away_pas = [
            _pa(batterName="A1", pitcherName="B1", result="1B"),
            _pa(batterName="A2", pitcherName="B1", result=""),
        ]
        game = _game(
            awayPAList=away_pas,
            homePitcherBox=[{"playerId": "P-B1", "playerName": "B1", "BF": 1, "H": 1, "NP": 0}],
        )
        # Ruled in SPEC v0.3: missing_row is a separate rule, not under test here.
        self.assertEqual([r for r in check_box(game) if r["field"] != "missing_row"], [])

    def test_check_box_table_names_for_batter_and_pitcher(self):
        game = _game(
            awayPAList=[_pa(batterName="A1", pitcherName="B1", result="1B")],
            awayBatterBox=[{"playerId": "P-A1", "playerName": "A1", "PA": 0}],
            homePitcherBox=[{"playerId": "P-B1", "playerName": "B1", "BF": 0, "NP": 0}],
        )
        rows = check_box(game)
        self.assertTrue(rows)


class CheckLinescoreSpecTests(unittest.TestCase):
    def test_check_linescore_extra_innings_with_x_no_flags(self):
        away_pas = [
            _pa(inning=10, endAwayScores=1, endHomeScores=0),
            _pa(inning=10, endAwayScores=2, endHomeScores=0),
        ]
        home_pas = [
            _pa(inning=10, endAwayScores=2, endHomeScores=0),
        ]
        game = _game(
            awayPAList=away_pas,
            homePAList=home_pas,
            awayScores=["0", "0", "0", "0", "0", "0", "0", "0", "0", "2"],
            homeScores=["0", "0", "0", "0", "0", "0", "0", "0", "0", "X"],
        )
        self.assertEqual(check_linescore(game), [])

    def test_check_linescore_walkoff_bottom_short_one(self):
        # Main-line fix: the line score must agree with the plate appearances in innings 8
        # and 9 so that only inning 10 disagrees.
        home_pas = [
            _pa(inning=8, endAwayScores=2, endHomeScores=2),
            _pa(inning=9, endAwayScores=2, endHomeScores=3),
            _pa(inning=10, endAwayScores=2, endHomeScores=4),
        ]
        game = _game(
            homePAList=home_pas,
            homeScores=["0", "0", "0", "0", "0", "0", "0", "2", "1", "0"],
        )
        rows = check_linescore(game)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["side"], "home")
        self.assertEqual(rows[0]["inning"], 10)
        self.assertEqual(rows[0]["linescore_cum"], 3)
        self.assertEqual(rows[0]["pa_end_max"], 4)

    def test_check_linescore_away_mismatch_flagged(self):
        away_pas = [
            _pa(inning=1, endAwayScores=0, endHomeScores=0),
            _pa(inning=2, endAwayScores=2, endHomeScores=0),
        ]
        game = _game(awayPAList=away_pas, awayScores=["0", "1"])
        rows = check_linescore(game)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["side"], "away")
        self.assertEqual(rows[0]["inning"], 2)
        self.assertEqual(rows[0]["linescore_cum"], 1)
        self.assertEqual(rows[0]["pa_end_max"], 2)

    def test_check_linescore_skips_non_digit_elements(self):
        home_ok = _game(
            homePAList=[
                _pa(inning=2, endHomeScores=2),
                _pa(inning=3, endHomeScores=2),
            ],
            homeScores=["0", "2", "X"],
        )
        home_bad = _game(
            homePAList=[
                _pa(inning=2, endHomeScores=2),
                _pa(inning=3, endHomeScores=3),
            ],
            homeScores=["0", "2", "X"],
        )
        self.assertEqual(check_linescore(home_ok), [])
        rows = check_linescore(home_bad)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["inning"], 3)
        self.assertEqual(rows[0]["linescore_cum"], 2)
        self.assertEqual(rows[0]["pa_end_max"], 3)


class CheckContinuitySpecTests(unittest.TestCase):
    def test_check_continuity_clean_pair_no_flags(self):
        pas = [
            _pa(endOuts=1, endBases=2, endAwayScores=1, endHomeScores=0),
            _pa(outs=1, bases=2, awayScores=1, homeScores=0),
        ]
        self.assertEqual(check_continuity(_game(awayPAList=pas)), [])

    def test_check_continuity_unexplained_mismatch_flagged(self):
        pas = [
            _pa(endOuts=1, endBases=2, endAwayScores=1, endHomeScores=0),
            _pa(outs=2, bases=2, awayScores=1, homeScores=0),
        ]
        rows = check_continuity(_game(awayPAList=pas))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["side"], "away")
        self.assertEqual(rows[0]["index"], 0)
        self.assertEqual(rows[0]["field"], "outs")
        self.assertEqual(rows[0]["end"], 1)
        self.assertEqual(rows[0]["next"], 2)
        self.assertIs(rows[0]["explained"], False)

    def test_check_continuity_explained_runner_or_sub_event(self):
        pas_sub = [
            _pa(endOuts=0, endBases=1, endAwayScores=1),
            _pa(outs=2, bases=1, awayScores=1, events=[{"type": "SUB", "runners": []}]),
        ]
        pas_runner = [
            _pa(endOuts=0, endBases=1, endAwayScores=1),
            _pa(
                outs=0,
                bases=2,
                awayScores=1,
                events=[{"type": "PITCH", "runners": [{"type": "SB", "scored": False, "isOut": False}]},
                        {"type": "PITCH", "runners": []}],
            ),
        ]
        rows_sub = check_continuity(_game(awayPAList=pas_sub))
        rows_runner = check_continuity(_game(awayPAList=pas_runner))
        # Ruled in SPEC v0.3 (independent review): a substitution alone does not change outs,
        # bases or score, and only runners in events before the last one explain a change.
        self.assertTrue(rows_sub and all(r["explained"] is False for r in rows_sub))
        self.assertTrue(any(r["explained"] is True and r["reason"] == "runner_event" for r in rows_runner))

    def test_check_continuity_explained_tiebreak_placeholder(self):
        pas_10 = [
            _pa(inning=10, result="", endOuts=1, endBases=0),
            _pa(inning=10, outs=1, bases=2),
        ]
        pas_9 = [
            _pa(inning=9, result="", endOuts=1, endBases=0),
            _pa(inning=9, outs=1, bases=2),
        ]
        rows_10 = check_continuity(_game(awayPAList=pas_10))
        rows_9 = check_continuity(_game(awayPAList=pas_9))
        self.assertTrue(any(r["explained"] is True and r["reason"] == "tiebreak_placeholder" for r in rows_10))
        self.assertTrue(any(r["explained"] is False for r in rows_9))

    def test_check_continuity_explained_hr_end_bases(self):
        pas = [
            _pa(result="HR", endOuts=1, endBases=2),
            _pa(outs=1, bases=0),
        ]
        rows = check_continuity(_game(awayPAList=pas))
        self.assertTrue(any(r["explained"] is True and r["reason"] == "hr_end_bases" for r in rows))

    def test_check_continuity_hr_outs_mismatch_not_hr_end_bases(self):
        pas = [
            _pa(result="HR", endOuts=1, endBases=0),
            _pa(outs=2, bases=0),
        ]
        rows = check_continuity(_game(awayPAList=pas))
        self.assertEqual(len(rows), 1)
        self.assertIs(rows[0]["explained"], False)
        self.assertNotEqual(rows[0]["reason"], "hr_end_bases")

    def test_check_continuity_ignores_pair_when_end_outs_three(self):
        pas = [
            _pa(endOuts=3, endBases=0),
            _pa(outs=1, bases=1),
        ]
        self.assertEqual(check_continuity(_game(awayPAList=pas)), [])

    def test_check_continuity_checks_pair_when_end_outs_less_than_three(self):
        pas = [
            _pa(endOuts=2, endBases=0),
            _pa(outs=1, bases=0),
        ]
        rows = check_continuity(_game(awayPAList=pas))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["field"], "outs")

    def test_check_continuity_ignores_different_inning(self):
        pas = [
            _pa(inning=1, endOuts=0, endBases=1),
            _pa(inning=2, outs=1, bases=2),
        ]
        self.assertEqual(check_continuity(_game(awayPAList=pas)), [])

    def test_check_continuity_score_mismatch_detected(self):
        pas = [
            _pa(endOuts=0, endBases=0, endAwayScores=1, endHomeScores=0),
            _pa(outs=0, bases=0, awayScores=2, homeScores=0),
        ]
        rows = check_continuity(_game(awayPAList=pas))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["end"], 1)
        self.assertEqual(rows[0]["next"], 2)
        self.assertIs(rows[0]["explained"], False)

    def test_check_continuity_score_field_names(self):
        pas = [
            _pa(endAwayScores=1, endHomeScores=0),
            _pa(awayScores=2, homeScores=0),
        ]
        rows = check_continuity(_game(awayPAList=pas))
        self.assertTrue(rows)


class CheckHomeRunsSpecTests(unittest.TestCase):
    def test_check_home_runs_early_scored_runner_not_double_counted_no_flag(self):
        pa = _pa(
            result="HR",
            bases=1,
            endBases=0,
            awayScores=0,
            endAwayScores=2,
            events=[
                {
                    "type": "ADVANCE",
                    "runners": [{"type": "SB", "scored": True, "isOut": False}],
                },
                {
                    "type": "PITCH",
                    "runners": [{"type": "PA", "scored": True, "isOut": False}],
                },
            ],
        )
        self.assertEqual(check_home_runs(_game(awayPAList=[pa])), [])

    def test_check_home_runs_early_scored_runner_short_flagged(self):
        pa = _pa(
            result="HR",
            bases=1,
            endBases=0,
            awayScores=0,
            endAwayScores=1,
            events=[
                {
                    "type": "ADVANCE",
                    "runners": [{"type": "SB", "scored": True, "isOut": False}],
                },
                {
                    "type": "PITCH",
                    "runners": [{"type": "PA", "scored": True, "isOut": False}],
                },
            ],
        )
        rows = check_home_runs(_game(awayPAList=[pa]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["runs_recorded"], 1)
        self.assertEqual(rows[0]["runs_min"], 2)

    def test_check_home_runs_early_out_runner_reduces_runs_min_no_flag(self):
        pa = _pa(
            result="HR",
            # Ruled in SPEC v0.3: bases is recorded after the caught stealing, so one runner left.
            bases=1,
            endBases=0,
            awayScores=0,
            endAwayScores=2,
            events=[
                {
                    "type": "BASE",
                    "runners": [{"type": "CS", "scored": False, "isOut": True}],
                },
                {
                    "type": "PITCH",
                    "runners": [{"type": "PA", "scored": True, "isOut": False}],
                },
            ],
        )
        self.assertEqual(check_home_runs(_game(awayPAList=[pa])), [])

    def test_check_home_runs_early_out_runner_short_flagged(self):
        pa = _pa(
            result="HR",
            # Ruled in SPEC v0.3: bases is recorded after the caught stealing, so one runner left.
            bases=1,
            endBases=0,
            awayScores=0,
            endAwayScores=1,
            events=[
                {
                    "type": "BASE",
                    "runners": [{"type": "CS", "scored": False, "isOut": True}],
                },
                {
                    "type": "PITCH",
                    "runners": [{"type": "PA", "scored": True, "isOut": False}],
                },
            ],
        )
        rows = check_home_runs(_game(awayPAList=[pa]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["runs_recorded"], 1)
        self.assertEqual(rows[0]["runs_min"], 2)

    def test_check_home_runs_out_in_last_event_does_not_reduce_runs_min(self):
        pa = _pa(
            result="HR",
            bases=1,
            endBases=0,
            awayScores=0,
            endAwayScores=1,
            events=[
                {
                    "type": "PITCH",
                    "runners": [{"type": "CS", "scored": False, "isOut": True}],
                },
            ],
        )
        rows = check_home_runs(_game(awayPAList=[pa]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["runs_recorded"], 1)
        self.assertEqual(rows[0]["runs_min"], 2)

    def test_check_home_runs_nonzero_end_bases_flagged(self):
        pa = _pa(result="HR", bases=0, endBases=2, awayScores=0, endAwayScores=1)
        rows = check_home_runs(_game(awayPAList=[pa]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["side"], "away")
        self.assertEqual(rows[0]["index"], 0)
        self.assertEqual(rows[0]["end_bases"], 2)
        self.assertEqual(rows[0]["runs_recorded"], 1)
        self.assertEqual(rows[0]["runs_min"], 1)

    def test_check_home_runs_clean_hr_not_output(self):
        pa = _pa(result="HR", bases=0, endBases=0, awayScores=0, endAwayScores=1)
        self.assertEqual(check_home_runs(_game(awayPAList=[pa])), [])

    def test_check_home_runs_short_solo_hr_flagged(self):
        pa = _pa(result="HR", bases=0, endBases=0, awayScores=0, endAwayScores=0)
        rows = check_home_runs(_game(awayPAList=[pa]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["runs_recorded"], 0)
        self.assertEqual(rows[0]["runs_min"], 1)

    def test_check_home_runs_home_side_uses_home_scores_no_flag(self):
        pa = _pa(
            result="HR",
            bases=1,
            endBases=0,
            awayScores=5,
            endAwayScores=5,
            homeScores=1,
            endHomeScores=3,
        )
        self.assertEqual(check_home_runs(_game(homePAList=[pa])), [])

    def test_check_home_runs_home_side_short_flagged(self):
        pa = _pa(
            result="HR",
            bases=1,
            endBases=0,
            awayScores=5,
            endAwayScores=5,
            homeScores=1,
            endHomeScores=2,
        )
        rows = check_home_runs(_game(homePAList=[pa]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["side"], "home")
        self.assertEqual(rows[0]["runs_recorded"], 1)
        self.assertEqual(rows[0]["runs_min"], 2)


class LoadGamesSpecTests(unittest.TestCase):
    def _write_zip(self, path, members):
        with zipfile.ZipFile(path, "w") as zf:
            for name, payload in members.items():
                zf.writestr(name, payload)

    def test_load_games_skips_summary_invalid_and_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            z1 = td + "/a.zip"
            z2 = td + "/b.zip"
            # Ruled in SPEC v0.3: only dicts with a PA list count as games.
            g1 = {"seasonId": "CPBL-2026-sk", "seq": 1, "awayPAList": []}
            g1_dup = {"seasonId": "CPBL-2026-sk", "seq": 1, "awayPAList": []}
            g2 = {"seasonId": "CPBL-2026-sk", "seq": 2, "awayPAList": []}
            self._write_zip(
                z1,
                {
                    "game1.json": json.dumps(g1, ensure_ascii=False),
                    "summary.json": json.dumps([{"k": "v"}], ensure_ascii=False),
                    "folder/": "",
                    "bad.json": "{",
                },
            )
            self._write_zip(
                z2,
                {
                    "game1_dup.json": json.dumps(g1_dup, ensure_ascii=False),
                    "game2.json": json.dumps(g2, ensure_ascii=False),
                },
            )
            games, report = load_games([z1, z2])
            self.assertEqual(
                [(g["seasonId"], g["seq"]) for g in games],
                [("CPBL-2026-sk", 1), ("CPBL-2026-sk", 2)],
            )
            self.assertIn("files", report)
            self.assertIn("games", report)
            self.assertIn("skipped", report)
            self.assertIn("duplicates", report)
            self.assertGreaterEqual(len(report["skipped"]), 2)
            self.assertGreaterEqual(len(report["duplicates"]), 1)


class AuditSpecTests(unittest.TestCase):
    def test_audit_rows_fixed_keys_season_and_no_names(self):
        pa_bad = _pa(batterName="A1", pitcherName="B1", result="uBB", pitchCodes=["B", "B", "B"])
        game = _game(
            seasonId="CPBL-2023-sk",
            seq=7,
            date="2023-05-01",
            awayPAList=[pa_bad],
            awayBatterBox=[{"playerId": "P-A1", "playerName": "A1"}],
            homePitcherBox=[{"playerId": "P-B1", "playerName": "B1", "NP": 0}],
        )
        rows, summary = audit([game])
        self.assertTrue(rows)
        # Main-line fix: the ids "P-A1"/"P-B1" contain the names, so check every field but player_id.
        dump = json.dumps([{k: v for k, v in r.items() if k != "player_id"} for r in rows],
                          ensure_ascii=False)
        self.assertNotIn("A1", dump)
        self.assertNotIn("B1", dump)
        for row in rows:
            self.assertEqual(tuple(row.keys()), AUDIT_ROW_KEYS)
            self.assertEqual(row["season"], "2023")
            self.assertEqual(row["seq"], 7)
            self.assertEqual(row["date"], "2023-05-01")
            self.assertEqual(row["away"], "隊伍甲")
            self.assertEqual(row["home"], "隊伍乙")
            self.assertIsInstance(row["detail"], str)
            self.assertIsInstance(row["explained"], bool)
            self.assertIsInstance(row["reason"], str)
            if row["check"] == "box":
                self.assertEqual(row["half"], "")
                self.assertEqual(row["pa_in_half"], "")
                self.assertTrue(row["player_id"])
            else:
                self.assertEqual(row["player_id"], "")
        self.assertIsInstance(summary, dict)

    def test_audit_half_and_pa_in_half(self):
        pa1 = _pa(inning=1, result="")
        pa2 = _pa(inning=1, result="SO", pitchCodes=["S", "S"], balls=0, strikes=1)
        pa3 = _pa(inning=1, result="uBB", pitchCodes=["B", "B", "B"], balls=2, strikes=0)
        game = _game(awayPAList=[pa1, pa2], homePAList=[pa3])
        rows, _ = audit([game])
        so_rows = [r for r in rows if r["check"] == "pa" and r["flag"] == "strikeout_short"]
        ubb_rows = [r for r in rows if r["check"] == "pa" and r["flag"] == "walk_short"]
        self.assertEqual(len(so_rows), 1)
        self.assertEqual(so_rows[0]["inning"], 1)
        self.assertEqual(so_rows[0]["half"], "top")
        self.assertEqual(so_rows[0]["pa_in_half"], 2)
        self.assertEqual(len(ubb_rows), 1)
        self.assertEqual(ubb_rows[0]["inning"], 1)
        self.assertEqual(ubb_rows[0]["half"], "bottom")
        self.assertEqual(ubb_rows[0]["pa_in_half"], 1)

    def test_audit_continuity_pa_in_half_refers_to_b(self):
        pas = [
            _pa(inning=1, endOuts=0, endBases=1),
            _pa(inning=1, outs=2, bases=1),
        ]
        rows, _ = audit([_game(awayPAList=pas)])
        cont_rows = [r for r in rows if r["check"] == "continuity"]
        self.assertEqual(len(cont_rows), 1)
        self.assertEqual(cont_rows[0]["half"], "top")
        self.assertEqual(cont_rows[0]["pa_in_half"], 2)

    def test_audit_home_run_both_conditions_emit_two_rows(self):
        pa = _pa(result="HR", bases=0, endBases=2, awayScores=0, endAwayScores=0)
        rows, _ = audit([_game(awayPAList=[pa])])
        hr_rows = [r for r in rows if r["check"] == "home_run"]
        self.assertEqual({r["flag"] for r in hr_rows}, {"end_bases", "runs"})
        self.assertEqual(len(hr_rows), 2)

    def test_audit_box_and_linescore_empty_pa_in_half(self):
        game = _game(
            awayPAList=[_pa(inning=1, batterName="A1", result="1B", endAwayScores=1)],
            awayScores=["0"],
            awayBatterBox=[{"playerId": "P-A1", "playerName": "A1", "PA": 0}],
        )
        rows, _ = audit([game])
        box_rows = [r for r in rows if r["check"] == "box"]
        ls_rows = [r for r in rows if r["check"] == "linescore"]
        self.assertTrue(box_rows)
        self.assertEqual(len(ls_rows), 1)
        self.assertEqual(ls_rows[0]["flag"], "cumulative")
        self.assertEqual(ls_rows[0]["pa_in_half"], "")
        self.assertTrue(all(r["half"] == "" and r["pa_in_half"] == "" for r in box_rows))

    def test_audit_summary_contains_required_keys_and_counts(self):
        pa_bad = _pa(inning=1, result="uBB", pitchCodes=["B", "B", "B"], balls=2, strikes=0)
        game = _game(awayPAList=[pa_bad])
        rows, summary = audit([game])
        for key in ("games", "plate_appearances", "by_flag", "unexplained"):
            self.assertIn(key, summary)
        self.assertEqual(summary["games"], 1)
        self.assertEqual(summary["plate_appearances"], 1)
        self.assertEqual(summary["by_flag"].get("pa/walk_short"), 1)
        self.assertEqual(summary["unexplained"], sum(1 for r in rows if r["explained"] is False))

    def test_audit_called_pitch_explained_flag(self):
        pa = _pa(events=[{"type": "NO_PITCH", "isBall": True, "isStrike": False}])
        rows, _ = audit([_game(awayPAList=[pa])])
        cp_rows = [r for r in rows if r["check"] == "pa" and r["flag"] == "called_pitch"]
        self.assertEqual(len(cp_rows), 1)
        self.assertIs(cp_rows[0]["explained"], True)


class CliSpecTests(unittest.TestCase):
    def _write_zip(self, path, members):
        with zipfile.ZipFile(path, "w") as zf:
            for name, payload in members.items():
                zf.writestr(name, payload)

    def test_cli_success_exit_0_writes_csv_summary_and_one_line_stdout(self):
        with tempfile.TemporaryDirectory() as td:
            zpath = td + "/sample.zip"
            out_csv = td + "/flags.csv"
            out_summary = td + "/summary.json"
            game = _game(
                seasonId="CPBL-2023-sk",
                seq=3,
                awayPAList=[
                    _pa(
                        batterName="A1",
                        pitcherName="B1",
                        result="uBB",
                        pitchCodes=["B", "B", "B"],
                        balls=2,
                        strikes=0,
                    )
                ],
            )
            self._write_zip(zpath, {"game1.json": json.dumps(game, ensure_ascii=False)})
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cpbpaudit",
                    zpath,
                    "--out",
                    out_csv,
                    "--summary",
                    out_summary,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            stdout_lines = proc.stdout.strip().splitlines()
            self.assertEqual(len(stdout_lines), 1)
            with open(out_csv, encoding="utf-8", newline="") as f:
                csv_text = f.read()
            reader = list(csv.reader(csv_text.splitlines()))
            self.assertGreaterEqual(len(reader), 2)
            self.assertEqual(tuple(reader[0]), AUDIT_ROW_KEYS)
            self.assertNotIn("A1", csv_text)
            self.assertNotIn("B1", csv_text)
            with open(out_summary, encoding="utf-8") as f:
                summary = json.load(f)
            for key in ("games", "plate_appearances", "by_flag", "unexplained"):
                self.assertIn(key, summary)

    def test_cli_missing_file_exit_2_writes_stderr(self):
        with tempfile.TemporaryDirectory() as td:
            missing = td + "/does_not_exist.zip"
            out_csv = td + "/flags.csv"
            proc = subprocess.run(
                [sys.executable, "-m", "cpbpaudit", missing, "--out", out_csv],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 2)
            self.assertTrue(proc.stderr.strip())

    def test_cli_no_games_exit_2_writes_stderr(self):
        with tempfile.TemporaryDirectory() as td:
            zpath = td + "/empty_games.zip"
            out_csv = td + "/flags.csv"
            self._write_zip(zpath, {"summary.json": json.dumps([{"k": "v"}], ensure_ascii=False)})
            proc = subprocess.run(
                [sys.executable, "-m", "cpbpaudit", zpath, "--out", out_csv],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 2)
            self.assertTrue(proc.stderr.strip())

    def test_cli_summary_report_shape(self):
        with tempfile.TemporaryDirectory() as td:
            zpath = td + "/sample.zip"
            out_csv = td + "/flags.csv"
            out_summary = td + "/summary.json"
            # Ruled in SPEC v0.3: a run with no plate appearances exits with 2, so give it one.
            self._write_zip(zpath, {"g.json": json.dumps(_game(awayPAList=[_pa()]), ensure_ascii=False)})
            subprocess.run(
                [sys.executable, "-m", "cpbpaudit", zpath, "--out", out_csv, "--summary", out_summary],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            with open(out_summary, encoding="utf-8") as f:
                summary = json.load(f)
            # Ruled in SPEC: the load_games report is under "load".
            self.assertEqual(set(summary["load"]), {"files", "games", "skipped", "duplicates"})
            self.assertEqual(summary["load"]["games"], 1)


if __name__ == "__main__":
    unittest.main()
