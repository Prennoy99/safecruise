"""Shared MIL runs for the tests in this folder: each scenario runs once per session."""

from __future__ import annotations

import functools

from sim.harness.runner import Trace, run
from sim.harness.scenario import EXPERIMENT_DIR, SCENARIO_DIR, Scenario, load_all

SCENARIOS = {s.id: s for s in load_all(SCENARIO_DIR)}
EXPERIMENTS = {s.id: s for s in load_all(EXPERIMENT_DIR)}


@functools.cache
def trace_of(scenario_id: str) -> Trace:
    scn: Scenario = SCENARIOS.get(scenario_id) or EXPERIMENTS[scenario_id]
    return run(scn)
