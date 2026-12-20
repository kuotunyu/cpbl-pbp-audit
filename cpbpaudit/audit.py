"""Reading the open-data zip files and running every check."""
import collections
import json
import os
import zipfile

from .checks import (SIDES, _dicts, _int, _list, _str, check_box, check_continuity, check_home_runs,
                     check_linescore, check_pa)

REQUIRED_PA_KEYS = ("inning", "pitchCodes", "events", "result", "balls", "strikes", "outs", "bases",
                    "endOuts", "endBases")
COLUMNS = ["season", "seq", "date", "away", "home", "check", "flag", "inning", "half",
           "pa_in_half", "player_id", "detail", "explained", "reason"]


def load_games(paths):
    """Per-game dicts from rebas.tw open-data zip files. Returns (games, report)."""
    games, skipped, duplicates, seen = [], [], [], set()
    for path in paths:
        base = os.path.basename(str(path))       # file names only: reports are meant to be shared
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                try:
                    data = json.loads(z.read(name).decode("utf-8-sig"))
                except (ValueError, UnicodeDecodeError, KeyError):
                    skipped.append(f"{base}:{name}")
                    continue
                if isinstance(data, list):
                    continue          # season summary lists repeat the per-game files
                if not (isinstance(data, dict) and ("awayPAList" in data or "homePAList" in data)):
                    skipped.append(f"{base}:{name}")
                    continue
                # The same game appears in the per-game file and in the season list. Date and
                # teams are part of the key so that games from different files that happen to
                # share a season id and sequence number are never dropped as duplicates.
                key = tuple(str(data.get(k)) for k in ("seasonId", "seq", "date", "awayTeam",
                                                       "homeTeam"))
                if key in seen:
                    duplicates.append(f"{base}:{name}")
                    continue
                seen.add(key)
                games.append(data)
    report = {"files": [os.path.basename(str(p)) for p in paths], "games": len(games),
              "skipped": skipped, "duplicates": duplicates}
    return games, report


def _ordinals(pas):
    """Position of each plate appearance within its half inning, from 1."""
    out, last, n = [], None, 0
    for p in pas:
        inning = _int(p.get("inning"))
        n = n + 1 if inning == last else 1
        last = inning
        out.append(n)
    return out


def audit(games):
    """Run every check on every game. Returns (rows, summary); rows carry no player names."""
    rows, pa_total = [], 0
    schema = collections.Counter()
    for g in games:
        base = {"season": _str(g.get("seasonId"))[5:9], "seq": g.get("seq"),
                "date": _str(g.get("date")), "away": _str(g.get("awayTeam")),
                "home": _str(g.get("homeTeam"))}

        def add(check, flag, inning="", half="", nth="", player="", detail="",
                explained=False, reason=""):
            rows.append({**base, "check": check, "flag": flag, "inning": inning, "half": half,
                         "pa_in_half": nth, "player_id": player if player is not None else "",
                         "detail": detail, "explained": explained, "reason": reason})

        halves, ords = {}, {}
        for side, _ in SIDES:
            if not isinstance(g.get(side + "PAList"), list):
                schema["games_missing_" + side + "PAList"] += 1
            pas = _dicts(g.get(side + "PAList"))
            schema["pa_missing_keys"] += sum(1 for p in pas
                                             if any(k not in p for k in REQUIRED_PA_KEYS))
            halves[side] = "top" if side == "away" else "bottom"
            ords[side] = _ordinals(pas)
            pa_total += len(pas)
            for i, p in enumerate(pas):
                for f in check_pa(p):
                    add("pa", f, _int(p.get("inning")), halves[side], ords[side][i],
                        detail=f"result={_str(p.get('result'))} codes={'-'.join(map(str, _list(p.get('pitchCodes'))))} "
                               f"field={_int(p.get('balls'))}-{_int(p.get('strikes'))}",
                        explained=f == "called_pitch",
                        reason="hint" if f == "called_pitch" else "")
        for r in check_box(g):
            add("box", r["field"], player=r["playerId"],
                detail=f"{r['side']} {r['table']} box={r['box']} derived={r['derived']}")
        for r in check_linescore(g):
            add("linescore", "cumulative", r["inning"], halves[r["side"]],
                detail=f"linescore_cum={r['linescore_cum']} pa_end_max={r['pa_end_max']}")
        for r in check_continuity(g):
            p = _dicts(g.get(r["side"] + "PAList"))[r["index"] + 1]
            add("continuity", r["field"], _int(p.get("inning")), halves[r["side"]],
                ords[r["side"]][r["index"] + 1], detail=f"end={r['end']} next={r['next']}",
                explained=r["explained"], reason=r["reason"])
        for r in check_home_runs(g):
            p = _dicts(g.get(r["side"] + "PAList"))[r["index"]]
            where = (_int(p.get("inning")), halves[r["side"]], ords[r["side"]][r["index"]])
            if r["end_bases"] != 0:
                add("home_run", "end_bases", *where, detail=f"end_bases={r['end_bases']}")
            if r["runs_recorded"] < r["runs_min"]:
                add("home_run", "runs", *where,
                    detail=f"runs_recorded={r['runs_recorded']} runs_min={r['runs_min']}")
    by_flag = collections.Counter(f"{r['check']}/{r['flag']}" for r in rows)
    summary = {"games": len(games), "plate_appearances": pa_total,
               "by_flag": dict(sorted(by_flag.items())),
               "unexplained": sum(1 for r in rows if not r["explained"]),
               "schema": dict(schema)}
    return rows, summary
