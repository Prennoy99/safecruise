"""MIL scenario tests (brief §7.2, M4): one test per scenario run, linked to its TC_.

Each run passes when every pass criterion in its YAML holds (sim.kpi.criteria); the
criteria name the requirements they verify (ADR-000 D-18).
"""

from __future__ import annotations

import pytest
from mil_cache import SCENARIOS, trace_of

from sim.kpi.criteria import evaluate_all
from sim.kpi.derived import DERIVED


@pytest.mark.parametrize(
    "scenario_id",
    [pytest.param(sid, marks=pytest.mark.tc(s.tc)) for sid, s in sorted(SCENARIOS.items())],
)
def test_scenario(scenario_id: str) -> None:
    tr = trace_of(scenario_id)
    results = evaluate_all(tr)
    for target, other, check in DERIVED:  # ADR-013
        if scenario_id == target:
            results.append(check(tr, trace_of(other)))
    failed = [f"{r.name}: {r.measured}" for r in results if r.failed]
    assert not failed, "\n".join(failed)


def test_every_scenario_names_a_test_case_and_requirements() -> None:
    for sid, s in SCENARIOS.items():
        assert s.tc, f"{sid}: no tc"
        assert s.verifies, f"{sid}: verifies no requirement"
