"""Scenario files (brief §7.2): YAML in ``sim/scenarios/`` (and ``sim/experiments/``).

::

    id: S02_APPROACH_GAP15        # must equal the file name
    tc: TC_MIL_002                # test-case specification in 08_verification_plan
    title: Approach a slower lead and settle at the 1.5 s gap
    duration_s: 60
    seed: 2                       # sensor noise
    ideal_sensors: false          # true: no sensor errors (experiments)
    grade_pct: 0.0
    ego: {speed_kmh: 100}
    objects:                      # vehicles ahead (sim.traffic.objects)
      - {name: lead, gap_m: 120, speed_kmh: 80, lateral_m: 0.0, speed: [...], lane: [...]}
    follower: {gap_s: 1.0, reaction_s: 1.5, decel_mps2: 3.5, jerk_mps3: 10}
    driver: [...]                 # sim.harness.driver
    faults: [...]                 # sim.fault_injection.faults
    criteria: [...]               # sim.kpi.criteria; each names the requirements it verifies
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

KEYS = {
    "id", "tc", "title", "description", "duration_s", "seed", "ideal_sensors", "grade_pct",
    "ego", "objects", "follower", "driver", "faults", "criteria",
}  # fmt: skip
ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = ROOT / "scenarios"
EXPERIMENT_DIR = ROOT / "experiments"


@dataclass
class Scenario:
    id: str
    title: str
    duration_s: float
    ego: dict[str, Any]
    tc: str | None = None
    description: str = ""
    seed: int = 0
    ideal_sensors: bool = False
    grade_pct: float = 0.0
    objects: list[dict[str, Any]] = field(default_factory=list)
    follower: dict[str, Any] | None = None
    driver: list[dict[str, Any]] = field(default_factory=list)
    faults: list[dict[str, Any]] = field(default_factory=list)
    criteria: list[dict[str, Any]] = field(default_factory=list)
    path: Path | None = None

    @property
    def verifies(self) -> list[str]:
        ids: set[str] = set()
        for c in self.criteria:
            ids.update(c.get("verifies", []))
        return sorted(ids)


def load(path: Path) -> Scenario:
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc
    unknown = set(data) - KEYS
    if unknown:
        raise ValueError(f"{path.name}: unknown keys {sorted(unknown)}")
    if data.get("id") != path.stem:
        raise ValueError(f"{path.name}: id {data.get('id')!r} does not match the file name")
    return Scenario(**data, path=path)


def load_all(directory: Path = SCENARIO_DIR) -> list[Scenario]:
    return [load(p) for p in sorted(directory.glob("*.yaml"))]
