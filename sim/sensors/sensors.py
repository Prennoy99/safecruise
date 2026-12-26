"""Radar, vehicle-dynamics and HMI signals as the ECU receives them.

Errors are a constant bias per run (per object for the radar) plus bounded white noise,
seeded per scenario, so that runs are reproducible (ADR-011). The bounds stay inside the
accuracy assumed of the real sensors:

=====================  =========  ==========  ===============  =========================
Signal                 Bias       Noise       Assumed (AOU)    Assumed change per message
=====================  =========  ==========  ===============  =========================
ego speed              ±0.5 km/h  ±0.05 km/h  ±1 km/h (007)    0.2 km/h; 0.5 km/h in 1 s
ego acceleration       ±0.1       ±0.05 m/s²  ±0.3 m/s² (007)  —
radar range            ±0.2 m     ±0.1 m      ±0.5 m (010)     0.3 m
radar range rate       ±0.03      ±0.03 m/s   ±0.1 m/s (010)   —
radar lateral offset   ±0.2 m     ±0.05 m     ±0.5 m (010)     0.2 m
=====================  =========  ==========  ===============  =========================

A reported range or ego speed is never negative: the signals cannot carry a value below 0.

The radar reports objects ahead within 150 m that have been seen moving (A-08,
``AOU_ACC_008``, ``AOU_ACC_009``), up to 4, nearest first; an object keeps its slot while
it is reported.
"""

from __future__ import annotations

import numpy as np

from sim.mil_controller.params import f32
from sim.mil_controller.rte import N_RADAR, HmiBtn, RdrObj, VehDyn
from sim.traffic.objects import TrafficObject

RADAR_RANGE_M = 150.0


class Radar:
    def __init__(self, rng: np.random.Generator, ideal: bool = False) -> None:
        self._rng = rng
        self._ideal = ideal
        self._bias: dict[int, tuple[float, float, float]] = {}
        self._slots: list[int | None] = [None] * N_RADAR

    def _noise(self, bound: float) -> float:
        return 0.0 if self._ideal else float(self._rng.uniform(-bound, bound))

    def measure(
        self, ego_x: float, ego_v: float, objects: list[TrafficObject], invalid_ids: set[int]
    ) -> list[RdrObj]:
        seen = []
        for o in objects:
            rng_m = o.x - ego_x
            if 0.0 < rng_m <= RADAR_RANGE_M and o.has_moved:
                seen.append((rng_m, o))
        seen.sort(key=lambda s: s[0])
        seen = seen[:N_RADAR]
        ids = [o.object_id for _, o in seen]
        # Keep slots of objects still reported; fill free slots nearest first.
        self._slots = [i if i in ids else None for i in self._slots]
        for i in ids:
            if i not in self._slots:
                self._slots[self._slots.index(None)] = i
        by_id = {o.object_id: (r, o) for r, o in seen}
        out = []
        for slot_id in self._slots:
            if slot_id is None or slot_id in invalid_ids:
                out.append(RdrObj())
                continue
            r, o = by_id[slot_id]
            if slot_id not in self._bias:
                self._bias[slot_id] = (self._noise(0.2), self._noise(0.03), self._noise(0.2))
            b = self._bias[slot_id]
            out.append(
                RdrObj(
                    range_m=f32(max(0.0, r + b[0] + self._noise(0.1))),
                    range_rate_mps=f32(o.v - ego_v + b[1] + self._noise(0.03)),
                    lateral_m=f32(o.lateral + b[2] + self._noise(0.05)),
                    object_id=slot_id,
                    valid=True,
                )
            )
        return out


class VehicleBus:
    """VEH_Dyn content from the plant and the driver's pedals."""

    def __init__(self, rng: np.random.Generator, ideal: bool = False) -> None:
        self._rng = rng
        self._ideal = ideal
        self._v_bias = 0.0 if ideal else float(rng.uniform(-0.5, 0.5)) / 3.6
        self._a_bias = 0.0 if ideal else float(rng.uniform(-0.1, 0.1))

    def measure(self, v: float, a_measured: float, brake: bool, pedal_pct: float) -> VehDyn:
        nv = 0.0 if self._ideal else float(self._rng.uniform(-0.05, 0.05)) / 3.6
        na = 0.0 if self._ideal else float(self._rng.uniform(-0.05, 0.05))
        return VehDyn(
            ego_speed_mps=f32(max(0.0, v + self._v_bias + nv)),
            ego_accel_mps2=f32(a_measured + self._a_bias + na),
            brake_pressed=brake,
            accel_pedal_pct=f32(pedal_pct),
        )


def hmi_buttons(main_on: bool, pressed: set[str]) -> HmiBtn:
    return HmiBtn(
        main_switch_on=main_on,
        set_pressed="set" in pressed,
        resume_pressed="resume" in pressed,
        cancel_pressed="cancel" in pressed,
        gap_plus_pressed="gap_plus" in pressed,
        gap_minus_pressed="gap_minus" in pressed,
    )
