"""TgtSel: the relevant in-lane target (SYS_ACC_027).

Doer side of the decomposition (ADR-006). Selects the closest valid radar object within
±1.8 m of the ego lane centre. Design details (ADR-011): a selected object is kept while
it stays within ±2.0 m, and kept for up to 3 radar cycles while it is missing, so that a
single dropout does not make the controller accelerate.
"""

from __future__ import annotations

from sim.mil_controller.params import TGT_HOLD_TICKS, TGT_LATERAL_KEEP_M, TGT_LATERAL_M, f32
from sim.mil_controller.rte import RdrObj, RxStatus, Target


class TgtSel:
    def __init__(self) -> None:
        self._target_id = 0
        self._missing_ticks = 0
        self._last = Target()

    def run(self, objects: list[RdrObj], rx: list[RxStatus]) -> Target:
        usable = [o for o, s in zip(objects, rx, strict=True) if o.valid and s.received_once]
        best = None
        for o in usable:
            in_lane = abs(o.lateral_m) <= TGT_LATERAL_M or (
                o.object_id == self._target_id and abs(o.lateral_m) <= TGT_LATERAL_KEEP_M
            )
            if in_lane and (best is None or o.range_m < best.range_m):
                best = o
        if best is not None:
            self._target_id = best.object_id
            self._missing_ticks = 0
            self._last = Target(True, best.range_m, best.range_rate_mps)
            return self._last
        if self._last.detected and self._missing_ticks < TGT_HOLD_TICKS:
            self._missing_ticks += 1
            return self._last
        self._target_id = 0
        self._last = Target(False, f32(0.0), f32(0.0))
        return self._last
