"""Scripted driver inputs (brief §7.1).

Events, each at time ``t`` in seconds:

- ``{t: 0.5, main_switch: true}``
- ``{t: 1.0, press: set}`` (held for ``hold_s``, default 0.1 s); buttons: set, resume,
  cancel, gap_plus, gap_minus
- ``{t: 20, accel_pedal_pct: 30}``: pedal position from t on
- ``{t: 30, brake: true, decel_mps2: 3.0}`` / ``{t: 32, brake: false}``
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sim.plant.vehicle import DriverPedals

BUTTONS = ("set", "resume", "cancel", "gap_plus", "gap_minus")
DEFAULT_HOLD_S = 0.1


@dataclass
class DriverState:
    main_switch_on: bool = False
    pressed: set[str] = field(default_factory=set)
    pedals: DriverPedals = field(default_factory=DriverPedals)


class ScriptedDriver:
    def __init__(self, events: list[dict[str, Any]]) -> None:
        for e in events:
            unknown = set(e) - {
                "t", "main_switch", "press", "hold_s", "accel_pedal_pct", "brake", "decel_mps2"
            }  # fmt: skip
            if unknown:
                raise ValueError(f"driver event {e}: unknown keys {sorted(unknown)}")
            if "press" in e and e["press"] not in BUTTONS:
                raise ValueError(f"driver event {e}: unknown button")
        self._events = sorted(events, key=lambda e: e["t"])
        self.state = DriverState()

    def at(self, t: float) -> DriverState:
        s = self.state
        s.pressed = set()
        for e in self._events:
            if e["t"] > t + 1e-9:
                break
            if "main_switch" in e:
                s.main_switch_on = bool(e["main_switch"])
            if "accel_pedal_pct" in e:
                s.pedals.accel_pedal_pct = float(e["accel_pedal_pct"])
            if "brake" in e:
                s.pedals.brake_pressed = bool(e["brake"])
                s.pedals.brake_decel_mps2 = float(e.get("decel_mps2", 3.0))
            if "press" in e and t < e["t"] + e.get("hold_s", DEFAULT_HOLD_S) - 1e-9:
                s.pressed.add(e["press"])
        return s
