# Changelog

## 0.1.0 (2026-12-20)

First release: `replay`, `check_pa`, `check_box`, `check_linescore`, `check_continuity`,
`check_home_runs`, `load_games`, `audit` and the `python -m cpbpaudit` command.

Tests: 17 written with the implementation; 74 black-box tests written by a separate author
from SPEC.md only, without seeing the code; and 13 added after an independent pre-release review.
The black-box tests found two places where the code did not follow the specification (missing
box-score fields, a non-numeric line-score inning), both fixed. The review found that the
specification itself had two rules the real data contradicts: a plate appearance's outs and bases
are recorded after runner events earlier in it, so those events, not a substitution or the plate
appearance's own last event, explain a change from the previous plate appearance; and the minimum
runs on a home run is simply the runners in `bases` plus the batter. Black-box tests changed
afterwards are marked in the file ("Main-line fix", "Ruled in SPEC").
