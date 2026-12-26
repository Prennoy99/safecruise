"""Every scenario repeated with other sensor noise (ADR-011).

Each scenario file fixes one noise seed. A false fault or a missed criterion can hide
behind that seed, so these runs repeat it with five others. A scenario without an injected
fault must also stay free of faults.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import pytest
from mil_cache import SCENARIOS

from sim.harness.runner import run
from sim.kpi.criteria import evaluate_all

SEEDS = range(1000, 1005)


def _failures(job: tuple[str, int]) -> list[str]:
    sid, seed = job
    tr = run(replace(SCENARIOS[sid], seed=seed))
    out = [f"seed {seed}: {r.name}: {r.measured}" for r in evaluate_all(tr) if r.failed]
    if not SCENARIOS[sid].faults and tr["fault_latched"].any():
        reason = tr["mon_fault_reason"][int(tr["fault_latched"].argmax())]
        out.append(f"seed {seed}: false fault: {reason}")
    return out


@pytest.fixture(scope="module")
def failures() -> dict[tuple[str, int], list[str]]:
    jobs = [(sid, seed) for sid in SCENARIOS for seed in SEEDS]
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        return dict(zip(jobs, pool.map(_failures, jobs), strict=True))


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
def test_holds_with_other_noise(scenario_id: str, failures) -> None:
    found = [f for seed in SEEDS for f in failures[(scenario_id, seed)]]
    assert not found, "\n".join(found)
