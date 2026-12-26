"""KPIs (brief §7.3) and scenario pass criteria (brief §7.2, ADR-000 D-18).

A criterion in the scenario YAML names the requirements it verifies and one check:

- ``within``: the condition ``when`` first holds at least ``min_ms`` and at most
  ``max_ms`` after ``after_s`` (a time, or ``fault`` for the onset of the first injected
  fault). The measured delay is reported. A condition that never holds passes a
  ``min_ms``-only check and fails a ``max_ms`` check.
- ``always`` / ``never``: the condition holds in every / no tick of ``window``.
- ``implies``: in ``window``, every tick in which ``when`` has held for at least
  ``after_ms`` (default 0) also satisfies ``then``.
- ``kpi``: a KPI over ``window`` lies within ``min`` / ``max``.

A condition maps trace columns to a value (equality) or to ``[op, value]`` with op one of
``== != < <= > >=``; all entries must hold. Modes are given by name. ``window`` is
``[start_s, end_s]``; ``end`` or a missing window means the end of the run.
``report_only: true`` marks a value that is reported without a pass criterion (ADR-010):
it never fails a run, and its verdict says "reported", or "reported, not met" if it has a
limit that the run does not meet.
``verifies`` lists the requirement IDs; it is empty for a sanity check of the run (for
example "no fault in a fault-free run"), which still has to pass.
"""

from __future__ import annotations

import math
import operator
from dataclasses import dataclass
from typing import Any

import numpy as np

from sim.harness.runner import DT, Trace
from sim.mil_controller.params import AccMode

OPS = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}
CHECKS = {"within", "always", "never", "implies", "kpi"}
KEYS = {
    "check", "name", "verifies", "when", "after_s", "min_ms", "max_ms", "window", "kpi",
    "min", "max", "then", "after_ms", "report_only",
}  # fmt: skip


# ------------------------------------------------------------------ KPIs
def _d_des(tr: Trace) -> np.ndarray:
    return 5.0 + tr["time_gap_s"] * tr["ego_speed_kmh"] / 3.6


def _ego_jerk(tr: Trace) -> np.ndarray:
    return np.abs(np.diff(tr["ego_accel"], prepend=tr["ego_accel"][0])) / DT


def _jerk(r: np.ndarray) -> np.ndarray:
    """Rate of change in m/s³; a fall of a positive value to 0 m/s² does not count
    (SYS_ACC_031, TSR_ACC_001, ADR-013): only the part below min(previous, 0) does."""
    prev = np.concatenate(([r[0]], r[:-1]))
    rise = np.maximum(r - prev, 0.0)
    fall = np.maximum(np.minimum(prev, 0.0) - r, 0.0)
    return np.maximum(rise, fall) / DT


def _request_jerk(tr: Trace) -> np.ndarray:
    r = tr["accel_request"] * tr["request_active"]
    both = tr["request_active"] & np.roll(tr["request_active"], 1)
    return np.where(both, _jerk(r), 0.0)


def _follower_thw(tr: Trace) -> np.ndarray:
    """Time headway of the follower; infinite at standstill, as for the ego."""
    v = tr["follower_speed_kmh"] / 3.6
    return np.where(v > 0.1, tr["follower_gap_m"] / np.maximum(v, 0.1), np.inf)


KPIS = {
    "min_gap_m": lambda tr: tr["gap_m"],
    "min_thw_s": lambda tr: tr["thw_s"],
    "min_ttc_s": lambda tr: np.where(tr["gap_m"] > 0.0, tr["ttc_s"], np.inf),  # before contact
    "min_follower_gap_m": lambda tr: tr["follower_gap_m"],
    "min_follower_thw_s": _follower_thw,
    "speed_error_kmh": lambda tr: np.abs(tr["ego_speed_kmh"] - tr["set_speed_kmh"]),
    "gap_error_pct": lambda tr: 100.0 * np.abs(tr["gap_m"] - _d_des(tr)) / _d_des(tr),
    "ego_accel": lambda tr: tr["ego_accel"],
    "ego_jerk": _ego_jerk,
    "request": lambda tr: np.where(tr["request_active"], tr["accel_request"], 0.0),
    "request_jerk": _request_jerk,
    "proposed": lambda tr: tr["proposed_request"],
    "proposed_jerk": lambda tr: _jerk(tr["proposed_request"]),
    "ego_speed_kmh": lambda tr: tr["ego_speed_kmh"],
}
# How each KPI is summarised over its window.
REDUCE = {
    "min_gap_m": np.min,
    "min_thw_s": np.min,
    "min_ttc_s": np.min,
    "min_follower_gap_m": np.min,
    "min_follower_thw_s": np.min,
    "speed_error_kmh": np.max,
    "gap_error_pct": np.max,
    "ego_jerk": np.max,
    "request_jerk": np.max,
    "proposed_jerk": np.max,
}


def kpi_value(tr: Trace, name: str, window: Any = None) -> tuple[float, float]:
    """(min, max) of a KPI series over the window, or the reduced value twice."""
    series = KPIS[name](tr)[_mask(tr, window)]
    if name in REDUCE:
        v = float(REDUCE[name](series))
        return v, v
    return float(np.min(series)), float(np.max(series))


# ------------------------------------------------------------------ conditions
def _value(v: Any) -> Any:
    if isinstance(v, str) and v in AccMode.__members__:
        return int(AccMode[v])
    return v


def condition(tr: Trace, when: dict[str, Any]) -> np.ndarray:
    ok = np.ones(len(tr.t), dtype=bool)
    for col, spec in when.items():
        if col not in tr.columns:
            raise KeyError(f"unknown trace column {col!r}")
        op, val = (spec[0], spec[1]) if isinstance(spec, list) else ("==", spec)
        ok &= OPS[op](tr[col], _value(val))
    return ok


def _mask(tr: Trace, window: Any) -> np.ndarray:
    start, end = 0.0, math.inf
    if window is not None:
        start = float(window[0])
        end = math.inf if window[1] in (None, "end") else float(window[1])
    return (tr.t >= start - 1e-9) & (tr.t <= end + 1e-9)


# ------------------------------------------------------------------ criteria
@dataclass
class Result:
    name: str
    check: str
    verifies: list[str]
    passed: bool
    measured: str
    report_only: bool = False

    @property
    def failed(self) -> bool:
        """Fails the run: a criterion that is not met and not only reported."""
        return not self.passed and not self.report_only

    @property
    def verdict(self) -> str:
        if self.report_only:
            return "reported" if self.passed else "reported, not met"
        return "pass" if self.passed else "FAIL"


def _describe(c: dict[str, Any]) -> str:
    if "name" in c:
        return c["name"]
    if c["check"] == "kpi":
        return f"{c['kpi']} in {c.get('window', 'run')}"
    return f"{c['check']} {c.get('when')}"


def evaluate(tr: Trace, c: dict[str, Any]) -> Result:
    unknown = set(c) - KEYS
    if unknown or c.get("check") not in CHECKS:
        raise ValueError(f"criterion {c}: unknown keys {sorted(unknown)} or check")
    if "verifies" not in c:
        raise ValueError(f"criterion {c}: no 'verifies' list (empty for a sanity check)")
    kind = c["check"]
    if kind == "within":
        after = c["after_s"]
        if after == "fault":
            if tr.fault_onset_s is None:
                raise ValueError(f"criterion {c}: no fault was injected")
            after = tr.fault_onset_s
        idx = np.flatnonzero(condition(tr, c["when"]) & (tr.t >= float(after) - 1e-9))
        # Whole microseconds, so that a delay of exactly n ticks compares equal to n x 10 ms.
        delay_ms = round((tr.t[idx[0]] - float(after)) * 1000.0, 3) if idx.size else math.inf
        passed = delay_ms >= c.get("min_ms", -math.inf) and delay_ms <= c.get("max_ms", math.inf)
        measured = f"{delay_ms:.0f} ms" if idx.size else "never"
    elif kind in ("always", "never"):
        m = _mask(tr, c.get("window"))
        holds = condition(tr, c["when"])[m]
        bad = ~holds if kind == "always" else holds
        passed = not bad.any()
        first = tr.t[m][bad][0] if bad.any() else None
        measured = "holds" if passed else f"violated at {first:.2f} s"
    elif kind == "implies":
        m = _mask(tr, c.get("window"))
        cond = condition(tr, c["when"])
        need = max(1, round(c.get("after_ms", 0) / (DT * 1000.0)) + 1)
        run_len = np.zeros(len(cond), dtype=int)  # ticks the condition has held
        for i in np.flatnonzero(cond):
            run_len[i] = run_len[i - 1] + 1 if i > 0 else 1
        bad = m & (run_len >= need) & ~condition(tr, c["then"])
        passed = not bad.any()
        measured = "holds" if passed else f"violated at {tr.t[bad][0]:.2f} s"
    else:
        lo, hi = kpi_value(tr, c["kpi"], c.get("window"))
        passed = lo >= c.get("min", -math.inf) and hi <= c.get("max", math.inf)
        measured = f"{lo:.3g}" if lo == hi else f"{lo:.3g} to {hi:.3g}"
    report = bool(c.get("report_only", False))
    return Result(_describe(c), kind, list(c["verifies"]), bool(passed), measured, report)


def evaluate_all(tr: Trace) -> list[Result]:
    return [evaluate(tr, c) for c in tr.scenario.criteria]
