"""ADR-010 experiments: set up and judged as fixed in ADR-010 before the run."""

from __future__ import annotations

import pytest
from mil_cache import EXPERIMENTS, trace_of

from sim.kpi.criteria import evaluate_all


@pytest.mark.parametrize("experiment_id", sorted(EXPERIMENTS))
def test_experiment(experiment_id: str) -> None:
    results = evaluate_all(trace_of(experiment_id))
    failed = [f"{r.name}: {r.measured}" for r in results if r.failed]
    assert not failed, "\n".join(failed)


def test_experiment_a_starts_settled_at_the_spacing_distance() -> None:
    """ADR-010: equal speeds and 5 m + 1.0 s x v = 32.8 m when the fault starts."""
    tr = trace_of("EXP_A_FTTI_3MPS2")
    i = round(19.99 / 0.01)
    assert abs(tr["gap_m"][i] - 32.78) < 0.3
    assert abs(tr["ego_speed_kmh"][i] - tr["lead_speed_kmh"][i]) < 0.2


def test_experiment_b_follower_starts_one_second_behind() -> None:
    tr = trace_of("EXP_B_FOLLOWER")
    i = round(9.99 / 0.01)
    v = tr["ego_speed_kmh"][i] / 3.6
    assert abs(tr["follower_gap_m"][i] - 1.0 * v) < 0.05
