"""Gain sweep of the control law (brief §5.3, ADR-012).

Usage::

    python -m sim.harness.tuning [--out build/mil/tuning] [--jobs 4]

Runs the tuning scenarios for every combination of K_V, K_D and K_R in the grid and
writes ``tuning.json`` and ``tuning.md`` (one row per combination) with:

- ``speed overshoot``: S01, largest ego speed above the set speed after the RESUME step
  at 20.5 s [km/h];
- ``speed settle``: S01, time after 20.5 s until the speed stays within 1 km/h, up to the
  next set speed change at 40 s; 19.4 s means that it does not settle in that window [s];
- ``speed peak accel``: S01, largest ego acceleration in the same window [m/s²];
- ``approach undershoot``: S02 (all gaps), largest shortfall of the distance below the
  desired distance after the ego first comes within 10 % of it [%];
- ``approach settle``: S02, latest time after which the distance stays within 10 % [s];
- ``sine gap error``: S03, largest distance error while the lead speed varies [%];
- ``braking min THW``: S04, lowest time headway while the lead brakes [s];
- ``peak decel``: lowest sent request over S02 and S04 [m/s²];
- ``pass``: all pass criteria of the tuning scenarios hold.
"""

from __future__ import annotations

import argparse
import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import sim.mil_controller.accctrl as accctrl
from sim.harness.runner import Trace, run
from sim.harness.scenario import SCENARIO_DIR, load
from sim.kpi.criteria import evaluate_all
from sim.mil_controller.params import f32

GRID = {
    "K_V": (0.2, 0.3, 0.4, 0.6),
    "K_D": (0.1, 0.15, 0.2, 0.3),
    "K_R": (0.4, 0.7, 1.0),
}
SCENARIOS = (
    "S01_SET_SPEED",
    "S02_APPROACH_GAP10",
    "S02_APPROACH_GAP15",
    "S02_APPROACH_GAP20",
    "S03_SINE_LEAD",
    "S04_LEAD_BRAKES",
)


def _window(tr: Trace, start: float, end: float) -> np.ndarray:
    return (tr.t >= start) & (tr.t <= end)


def _settle_time(ok: np.ndarray, t: np.ndarray, start: float, end: float = np.inf) -> float:
    """Time after ``start`` from which ``ok`` holds until ``end`` (default: end of the run)."""
    bad = np.flatnonzero(~ok & (t >= start) & (t <= end))
    return float(t[bad[-1]] + 0.01 - start) if bad.size else 0.0


def _metrics(gains: tuple[float, float, float]) -> dict:
    accctrl.K_V, accctrl.K_D, accctrl.K_R = (f32(g) for g in gains)
    traces = {sid: run(load(SCENARIO_DIR / f"{sid}.yaml")) for sid in SCENARIOS}
    passed = not any(r.failed for tr in traces.values() for r in evaluate_all(tr))

    s01 = traces["S01_SET_SPEED"]
    w = _window(s01, 20.5, 39.9)
    err = s01["ego_speed_kmh"] - s01["set_speed_kmh"]
    overshoot = float(max(0.0, err[w].max()))
    settle_v = _settle_time(np.abs(err) <= 1.0, s01.t, 20.5, 39.9)
    peak_accel = float(np.max(s01["ego_accel"][w]))

    undershoot, settle_d, decel = 0.0, 0.0, 0.0
    for gap in ("10", "15", "20"):
        tr = traces[f"S02_APPROACH_GAP{gap}"]
        d_des = 5.0 + tr["time_gap_s"] * tr["ego_speed_kmh"] / 3.6
        rel = (tr["gap_m"] - d_des) / d_des
        within = np.flatnonzero(np.abs(rel) <= 0.10)
        if within.size:
            undershoot = max(undershoot, float(-rel[within[0] :].min()) * 100.0)
        settle_d = max(settle_d, _settle_time(np.abs(rel) <= 0.10, tr.t, 0.0))
        decel = min(decel, float(np.min(tr["accel_request"] * tr["request_active"])))
    s03 = traces["S03_SINE_LEAD"]
    d_des = 5.0 + s03["time_gap_s"] * s03["ego_speed_kmh"] / 3.6
    sine_err = float(np.max((np.abs(s03["gap_m"] - d_des) / d_des)[_window(s03, 10, 45)]))
    s04 = traces["S04_LEAD_BRAKES"]
    min_thw = float(np.min(s04["thw_s"][_window(s04, 15, 60)]))
    decel = min(decel, float(np.min(s04["accel_request"] * s04["request_active"])))
    return {
        "K_V": gains[0],
        "K_D": gains[1],
        "K_R": gains[2],
        "speed_overshoot_kmh": round(overshoot, 2),
        "speed_settle_s": round(settle_v, 2),
        "speed_peak_accel_mps2": round(peak_accel, 2),
        "approach_undershoot_pct": round(max(0.0, undershoot), 1),
        "approach_settle_s": round(settle_d, 1),
        "sine_gap_error_pct": round(sine_err * 100.0, 1),
        "braking_min_thw_s": round(min_thw, 2),
        "peak_decel_mps2": round(decel, 2),
        "pass": passed,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("build/mil/tuning"))
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args(argv)
    combos = list(itertools.product(*GRID.values()))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(_metrics, combos))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "tuning.json").write_text(json.dumps(rows, indent=1))
    keys = list(rows[0])
    lines = ["| " + " | ".join(keys) + " |", "|" + "---|" * len(keys)]
    lines += ["| " + " | ".join(str(r[k]) for k in keys) + " |" for r in rows]
    (args.out / "tuning.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
