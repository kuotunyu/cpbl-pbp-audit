"""python -m cpbpaudit FILE.zip [...] --out flags.csv [--summary summary.json]"""
import argparse
import csv
import json
import sys
import zipfile
from pathlib import Path

from .audit import COLUMNS, audit, load_games


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cpbpaudit", description=__doc__)
    ap.add_argument("zips", nargs="+", help="rebas.tw open-data zip files")
    ap.add_argument("--out", required=True, help="CSV of flags (no player names)")
    ap.add_argument("--summary", help="JSON summary")
    a = ap.parse_args(argv)
    missing = [z for z in a.zips if not Path(z).is_file()]
    if missing:
        print(f"cpbpaudit: file not found: {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        games, report = load_games(a.zips)
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as e:
        print(f"cpbpaudit: cannot read zip file: {type(e).__name__}", file=sys.stderr)
        return 2
    if not games:
        print("cpbpaudit: no games found", file=sys.stderr)
        return 2
    rows, summary = audit(games)
    summary["load"] = report
    if summary["plate_appearances"] == 0:
        print("cpbpaudit: no plate appearances found; is this rebas.tw open data?",
              file=sys.stderr)
        return 2
    try:
        with open(a.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
        if a.summary:
            Path(a.summary).write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    except OSError as e:
        print(f"cpbpaudit: cannot write output: {type(e).__name__}", file=sys.stderr)
        return 2
    print(f"{summary['games']} games, {summary['plate_appearances']} plate appearances, "
          f"{len(rows)} flags ({summary['unexplained']} unexplained)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
