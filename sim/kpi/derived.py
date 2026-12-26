"""Checks that compare two runs (ADR-013).

A fault that the limit and jerk checks cannot see develops slowly, and so does its
hazard. ADR-013 judges the monitor's detection and reaction for such a fault against the
time to hazard of the same fault with the monitor bypassed, not against the FTTI of the
worst-case fault. Convention of the time budget in 05: 450 ms for the actuator.
"""

from __future__ import annotations

import math

import numpy as np

from sim.harness.runner import Trace
from sim.kpi.criteria import Result, condition

ACTUATOR_MS = 450.0


def _first_after_onset_ms(tr: Trace, when: dict) -> float:
    assert tr.fault_onset_s is not None
    idx = np.flatnonzero(condition(tr, when) & (tr.t >= tr.fault_onset_s - 1e-9))
    return round((tr.t[idx[0]] - tr.fault_onset_s) * 1000.0, 3) if idx.size else math.inf


def own_time_to_hazard(monitored: Trace, bypassed: Trace) -> Result:
    react = _first_after_onset_ms(
        monitored, {"request_active": False, "accel_request": ["<=", 0.0]}
    )
    hazard = _first_after_onset_ms(bypassed, {"thw_s": ["<", 0.5]})
    total = float(react + ACTUATOR_MS)
    ok = total < hazard
    return Result(
        name=(
            f"ECU reaction plus 450 ms actuator below the time to hazard of the same fault "
            f"with the monitor bypassed ({bypassed.scenario.id}, ADR-013)"
        ),
        check="derived",
        verifies=["FSR_ACC_004", "TSR_ACC_005"],
        passed=bool(ok),
        measured=f"{total:.0f} ms {'<' if ok else 'not below'} {hazard:.0f} ms",
    )


# (scenario that gets the result, run it is compared with, check)
DERIVED = [("S14_MONITOR_RAMP", "EXP_A_RAMP_2MPS2", own_time_to_hazard)]
