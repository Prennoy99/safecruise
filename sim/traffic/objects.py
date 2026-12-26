"""Other vehicles: scripted objects ahead of the ego and the follower of ADR-010.

A scripted object follows a list of speed segments and lane moves:

- ``{t: 10, a: -2.0, v_kmh: 60}``: from t = 10 s accelerate at -2 m/s² until 60 km/h;
- ``{t: 10, sine: {amp_kmh: 10, period_s: 20}}``: from t = 10 s the speed varies around
  its value at that time;
- lane: ``{t: 5, to_m: 0.0, duration_s: 2.0}`` moves the lateral offset linearly.

Positions are those of the rear bumper; the ego position is its front bumper, so the
range is the difference. Objects are "seen moving" once their speed exceeded 1 m/s
(``AOU_ACC_009``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

MOVING_MPS = 1.0


@dataclass
class TrafficObject:
    name: str
    object_id: int
    x: float
    v: float
    lateral: float = 0.0
    speed_segments: list[dict[str, Any]] = field(default_factory=list)
    lane_moves: list[dict[str, Any]] = field(default_factory=list)
    a: float = 0.0
    has_moved: bool = False
    _seg: dict[str, Any] | None = None
    _sine_base: float = 0.0

    def __post_init__(self) -> None:
        # Copies: the run keeps state in the lane moves; the scenario stays unchanged.
        self.speed_segments = sorted(map(dict, self.speed_segments), key=lambda s: s["t"])
        self.lane_moves = sorted(map(dict, self.lane_moves), key=lambda s: s["t"])
        self.has_moved = self.v > MOVING_MPS

    def _accel(self, t: float) -> float:
        seg = None
        for s in self.speed_segments:
            if s["t"] <= t + 1e-9:
                seg = s
        if seg is not self._seg:
            self._seg = seg
            self._sine_base = self.v
        if seg is None:
            return 0.0
        if "sine" in seg:
            amp = seg["sine"]["amp_kmh"] / 3.6
            w = 2.0 * math.pi / seg["sine"]["period_s"]
            return amp * w * math.cos(w * (t - seg["t"]))
        a = float(seg.get("a", 0.0))
        if "v_kmh" in seg:
            target = seg["v_kmh"] / 3.6
            if (a < 0.0 and self.v <= target) or (a > 0.0 and self.v >= target):
                return 0.0
        return a

    def _lateral(self, t: float) -> None:
        """Linear lane move; ``t`` is the time at the end of the step."""
        for m in self.lane_moves:
            start, dur = m["t"], max(m.get("duration_s", 0.0), 1e-9)
            if t <= start:
                continue
            m.setdefault("from_m", self.lateral)
            frac = min(1.0, (t - start) / dur)
            self.lateral = m["from_m"] + (m["to_m"] - m["from_m"]) * frac

    def step(self, t: float, dt: float = 0.01) -> None:
        self.a = self._accel(t)
        v_new = max(0.0, self.v + self.a * dt)
        if "v_kmh" in (self._seg or {}):
            target = self._seg["v_kmh"] / 3.6  # type: ignore[index]
            if (self.a < 0.0 and v_new < target) or (self.a > 0.0 and v_new > target):
                v_new = target
        self.x += 0.5 * (self.v + v_new) * dt
        self.v = v_new
        self.has_moved = self.has_moved or self.v > MOVING_MPS
        self._lateral(t + dt)


@dataclass
class Follower:
    """The vehicle behind the ego in ADR-010 Experiment B.

    Until the ego's brake lights come on it follows the ego steadily at ``gap_s`` (same
    speed). From then on it keeps its speed, reacts ``reaction_s`` after the lights came
    on, and its deceleration builds at ``jerk_mps3`` to ``decel_mps2`` and holds to
    standstill.
    """

    x: float  # front bumper
    v: float
    gap_s: float = 1.0
    reaction_s: float = 1.5
    decel_mps2: float = 3.5
    jerk_mps3: float = 10.0
    a: float = 0.0
    lights_on_t: float | None = None

    def step(
        self, t: float, ego_rear_x: float, ego_v: float, ego_brake_lights: bool, dt: float = 0.01
    ) -> None:
        if ego_brake_lights and self.lights_on_t is None:
            self.lights_on_t = t
        if self.lights_on_t is None:
            self.v = ego_v
            self.x = ego_rear_x - self.gap_s * ego_v
            return
        if self.lights_on_t is not None and t >= self.lights_on_t + self.reaction_s - 1e-9:
            self.a = max(-self.decel_mps2, self.a - self.jerk_mps3 * dt)
        if self.v <= 0.0:
            self.a = 0.0
        v_new = max(0.0, self.v + self.a * dt)
        self.x += 0.5 * (self.v + v_new) * dt
        self.v = v_new
