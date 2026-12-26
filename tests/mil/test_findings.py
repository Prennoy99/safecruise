"""Reproductions of the MIL findings recorded in ADR-013."""

from __future__ import annotations

import numpy as np
import pytest
from mil_cache import SCENARIOS, trace_of

from sim.harness.runner import run
from sim.kpi.criteria import evaluate_all
from sim.mil_controller.accctrl import AccCtrl


def test_finding_1_without_the_cut_a_healthy_controller_trips_the_monitor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Jerk limit on the fall of a positive request: the block of FSR_ACC_002 starts
    while the controller accelerates, and TSR_ACC_005 latches in a fault-free run."""
    monkeypatch.setattr(AccCtrl, "cut_positive_on_block", False)
    tr = run(SCENARIOS["S09_BRAKE"])
    i = np.flatnonzero(tr["fault_latched"])
    assert i.size, "expected the false fault of ADR-013 finding 1"
    assert tr["mon_fault_reason"][i[0]] == "acceleration against block"
    assert tr["proposed_request"][i[0]] > 0.0


def test_finding_1_with_the_cut_no_false_fault() -> None:
    assert not trace_of("S09_BRAKE")["fault_latched"].any()


def test_finding_2_ramp_fault_misses_the_worst_case_budget() -> None:
    """ADR-010 criterion (a) still fails for the fault at the jerk limit; ADR-013 judges
    it against its own time to hazard instead (test_scenarios)."""
    results = {r.name: r for r in evaluate_all(trace_of("S14_MONITOR_RAMP"))}
    (a,) = [r for n, r in results.items() if n.startswith("ECU reaction (to request")]
    assert a.report_only and not a.passed and not a.failed
    assert a.verdict == "reported, not met"
    assert float(a.measured.split()[0]) > 550.0  # ms; 1000 ms in the M4 run
