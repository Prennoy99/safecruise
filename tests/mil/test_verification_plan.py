"""The verification plan (docs/08) and the scenario files name the same requirements.

The trace gate checks that every requirement a ``TC_`` verifies exists. These tests tie the
``TC_`` to the scenario criteria (ADR-000 D-18), so the plan cannot claim more or less than
the runs check.
"""

from __future__ import annotations

import re
from pathlib import Path

from mil_cache import EXPERIMENTS, SCENARIOS

DOCS = Path(__file__).resolve().parents[2] / "docs"
PLAN = (DOCS / "08_verification_plan.rst").read_text(encoding="utf-8")
# Component tests: they verify a requirement without a scenario.
COMPONENT_TCS = {"TC_MIL_015", "TC_MIL_016"}


def _plan() -> dict[str, tuple[set[str], set[str]]]:
    """TC ID -> (requirements it verifies, scenario runs it names)."""
    out = {}
    for block in re.split(r"^\.\. tc:: ", PLAN, flags=re.MULTILINE)[1:]:
        body = re.split(r"^\S", block.split("\n", 1)[1], maxsplit=1, flags=re.MULTILINE)[0]
        tc = re.search(r":id: (\S+)", body)[1]
        verifies = re.search(r":verifies: ((?:.+\n)+?)\n", body)[1]
        out[tc] = (
            set(re.findall(r"[A-Z]+_ACC_\d+", verifies)),
            set(re.findall(r"S\d\d_\w+", body)),
        )
    return out


def test_every_test_case_verifies_what_its_scenarios_check() -> None:
    plan = _plan()
    expected: dict[str, tuple[set[str], set[str]]] = {}
    for sid, s in SCENARIOS.items():
        verifies, runs = expected.setdefault(s.tc, (set(), set()))
        verifies.update(s.verifies)
        runs.add(sid)
    assert set(plan) == set(expected) | COMPONENT_TCS
    for tc, want in expected.items():
        assert plan[tc] == want, tc


def test_component_test_cases_are_implemented() -> None:
    source = (Path(__file__).parent / "test_components.py").read_text(encoding="utf-8")
    for tc in COMPONENT_TCS:
        assert f'@pytest.mark.tc("{tc}")' in source


def test_experiments_are_in_the_plan_and_name_existing_needs() -> None:
    ids = {i for p in DOCS.glob("*.rst") for i in re.findall(r":id: (\S+)", p.read_text("utf-8"))}
    for eid, e in EXPERIMENTS.items():
        assert f"``{eid}``" in PLAN
        assert set(e.verifies) <= ids, eid
