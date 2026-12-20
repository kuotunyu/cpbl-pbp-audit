"""Offline consistency checks for rebas.tw CPBL open data (one game dict at a time)."""
import collections
import json

BALL = {"B"}
STRIKE = {"S", "SW", "FT", "FOUL_BUNT", "TRY_BUNT"}
FOUL = {"F"}
IN_PLAY = {"H", "BUNT"}
KNOWN = BALL | STRIKE | FOUL | IN_PLAY
IN_PLAY_RESULTS = {"1B", "2B", "3B", "HR", "H", "GO", "FO", "E", "FC", "GIDP", "GIDP_E", "SF",
                   "SF_E", "SH", "SH_E", "SH_FC", "TP"}
AFTER_ALL = {"HBP", "IBB", "IH", ""}
HITS = ("1B", "2B", "3B", "HR", "H")
BATTER_FIELDS = {"PA": None, "H": HITS, "HR": ("HR",), "SO": ("SO",), "BB": ("uBB", "IBB"),
                 "IBB": ("IBB",), "HBP": ("HBP",), "SF": ("SF", "SF_E"),
                 "SH": ("SH", "SH_E", "SH_FC"), "GIDP": ("GIDP", "GIDP_E"), "RBI": "RBI"}
PITCHER_FIELDS = {"BF": None, "H": HITS, "HR": ("HR",), "SO": ("SO",), "BB": ("uBB", "IBB"),
                  "IBB": ("IBB",), "HB": ("HBP",)}
SIDES = (("away", "home"), ("home", "away"))


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError, OverflowError):
        try:
            f = float(x)
            return int(f) if f.is_integer() else 0
        except (TypeError, ValueError, OverflowError):
            return 0


def _list(x):
    return x if isinstance(x, list) else []


def _dicts(x):
    return [e for e in _list(x) if isinstance(e, dict)]


def _name(x):
    """A hashable key for a name or id field (None stays None)."""
    return x if x is None or isinstance(x, (str, int)) else json.dumps(x, sort_keys=True)


def _runs(x):
    """A line-score cell: a number of runs, or None for "X", blanks and anything else."""
    x = str(x).strip()
    return int(x) if x.isascii() and x.isdigit() else None


def _str(x):
    return x if isinstance(x, str) else ""


def replay(codes):
    """Rebuild the count. Returns ([(code, balls_before, strikes_before)], (balls, strikes))."""
    balls = strikes = 0
    rows = []
    for code in _list(codes):
        if not isinstance(code, str) or code not in KNOWN:
            raise ValueError(f"unknown pitch code: {code!r}")
        rows.append((code, balls, strikes))
        if code in BALL:
            balls += 1
        elif code in STRIKE or (code in FOUL and strikes < 2):
            strikes += 1
    return rows, (balls, strikes)


def check_pa(pa):
    """Flags for one plate appearance."""
    codes = _list(pa.get("pitchCodes"))
    result = _str(pa.get("result"))
    try:
        rows, final = replay(codes)
    except ValueError:
        return ["unknown_code"]
    flags = []
    field = (_int(pa.get("balls")), _int(pa.get("strikes")))
    before_last = rows[-1][1:] if rows else (0, 0)
    ok = field == before_last or (result in AFTER_ALL and field == final)
    # A walk on three listed balls whose count field already shows those three balls: the fourth
    # ball has no pitch code (most likely a called ball). Reported once, as walk_short.
    if result == "uBB" and final[0] == 3 and field == final:
        ok = True
    if not ok:
        flags.append("count_field")
    for i, (code, b, s) in enumerate(rows):
        if i and (b >= 4 or s >= 3 or rows[i - 1][0] in IN_PLAY):
            flags.append("after_terminal")
            break
    if result == "uBB" and final[0] < 4:
        flags.append("walk_short")
    if result == "SO" and final[1] < 3:
        flags.append("strikeout_short")
    if result in IN_PLAY_RESULTS and codes and codes[-1] not in IN_PLAY:
        flags.append("inplay_not_last")
    if any(e.get("type") == "NO_PITCH" and (e.get("isBall") or e.get("isStrike"))
           for e in _dicts(pa.get("events"))):
        flags.append("called_pitch")
    return flags


def _compare(side, table, box, pas, key, defs, out):
    by_name = collections.defaultdict(list)
    for p in pas:
        by_name[_name(p.get(key))].append(p)
    seen = collections.Counter(_name(row.get("playerId")) for row in box)
    for pid, n in seen.items():
        if n > 1 and pid not in (None, ""):
            out.append({"side": side, "table": table, "playerId": pid, "field": "duplicate_row",
                        "box": n, "derived": 1})
    names = {_name(row.get("playerName")) for row in box}
    for name, mine in by_name.items():
        if name not in names and name not in (None, ""):
            out.append({"side": side, "table": table, "playerId": None, "field": "missing_row",
                        "box": 0, "derived": len(mine)})
    for row in box:
        mine = by_name.get(_name(row.get("playerName")), [])
        results = collections.Counter(_str(p.get("result")) for p in mine)
        for field, rule in defs.items():
            if rule is None:
                derived = sum(1 for p in mine if _str(p.get("result")))
            elif rule == "RBI":
                derived = sum(_int(p.get("RBI")) for p in mine)
            else:
                derived = sum(results[r] for r in rule)
            if _int(row.get(field)) != derived:
                out.append({"side": side, "table": table, "playerId": row.get("playerId"),
                            "field": field, "box": _int(row.get(field)), "derived": derived})


def check_box(game):
    """Box score rows against the plate appearance lists."""
    out = []
    for side, opp in SIDES:
        pas = _dicts(game.get(side + "PAList"))
        opp_pas = _dicts(game.get(opp + "PAList"))
        _compare(side, "batter", _dicts(game.get(side + "BatterBox")), pas, "batterName",
                 BATTER_FIELDS, out)
        pitchers = _dicts(game.get(side + "PitcherBox"))
        _compare(side, "pitcher", pitchers, opp_pas, "pitcherName", PITCHER_FIELDS, out)
        if pitchers:
            box_np = sum(_int(r.get("NP")) for r in pitchers)
            events = sum(1 for p in opp_pas for e in _dicts(p.get("events"))
                         if e.get("type") == "PITCH")
            if box_np != events:
                out.append({"side": side, "table": "team", "playerId": None, "field": "NP",
                            "box": box_np, "derived": events})
    return out


def check_linescore(game):
    """Cumulative line score against the end scores in the plate appearance lists."""
    out = []
    for side, _ in SIDES:
        end = "end" + side.capitalize() + "Scores"
        pas = _dicts(game.get(side + "PAList"))
        cum = 0
        for inning, runs in enumerate(_list(game.get(side + "Scores")), 1):
            # "X" (a half inning not played) and other non-numbers add nothing but are still
            # compared, so a run recorded in the plate appearances there is caught.
            cum += _runs(runs) or 0
            got = max([_int(p.get(end)) for p in pas if _int(p.get("inning")) <= inning] + [0])
            if got != cum:
                out.append({"side": side, "inning": inning, "linescore_cum": cum,
                            "pa_end_max": got})
    return out


def _early_runners(pa):
    """Runners other than the batter in events before the last one. The plate appearance's own
    outs, bases and score are recorded after these events, so they account for a change from
    the previous plate appearance's end state."""
    events = _dicts(pa.get("events"))
    return [r for e in events[:-1] for r in _dicts(e.get("runners")) if r.get("type") != "PA"]


def check_continuity(game):
    """Outs, bases and score carried from one plate appearance to the next in a half inning."""
    out = []
    for side, _ in SIDES:
        pas = _dicts(game.get(side + "PAList"))
        for i in range(len(pas) - 1):
            a, b = pas[i], pas[i + 1]
            if _int(a.get("inning")) != _int(b.get("inning")) or _int(a.get("endOuts")) >= 3:
                continue
            early = _early_runners(b)
            pairs = [("outs", "endOuts", "outs"), ("bases", "endBases", "bases"),
                     ("awayScores", "endAwayScores", "awayScores"),
                     ("homeScores", "endHomeScores", "homeScores")]
            for field, end_key, next_key in pairs:
                end, nxt = _int(a.get(end_key)), _int(b.get(next_key))
                if end == nxt:
                    continue
                reason = ""
                if _str(a.get("result")) == "HR" and field == "bases":
                    reason = "hr_end_bases"
                elif (field == "bases" and _str(a.get("result")) == ""
                      and _int(a.get("endBases")) == 0 and nxt == 2
                      and _int(a.get("inning")) >= 10):
                    reason = "tiebreak_placeholder"
                elif ((field == "bases" and early)
                      or (field == "outs" and any(r.get("isOut") for r in early))
                      or (field.endswith("Scores") and any(r.get("scored") for r in early))):
                    reason = "runner_event"
                out.append({"side": side, "index": i, "field": field, "end": end, "next": nxt,
                            "explained": bool(reason), "reason": reason})
    return out


def check_home_runs(game):
    """Home runs whose end bases are not empty or whose recorded runs are too few."""
    out = []
    for side, _ in SIDES:
        start, end = side + "Scores", "end" + side.capitalize() + "Scores"
        for i, p in enumerate(_dicts(game.get(side + "PAList"))):
            if _str(p.get("result")) != "HR":
                continue
            # bases is recorded after any runner events earlier in the plate appearance, so the
            # runners it shows and the batter all score on the home run.
            runs_min = bin(_int(p.get("bases")) & 7).count("1") + 1
            recorded = _int(p.get(end)) - _int(p.get(start))
            end_bases = _int(p.get("endBases"))
            if end_bases != 0 or recorded < runs_min:
                out.append({"side": side, "index": i, "end_bases": end_bases,
                            "runs_recorded": recorded, "runs_min": runs_min})
    return out
