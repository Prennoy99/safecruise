"""Acceleration block condition (FSR_ACC_002, ADR-008) and short-TTC condition (FSR_ACC_012).

The rules of ``05_technical_safety_concept`` require AccCtrl and AccMon to compute the
block condition with the same formula on the same inputs, so that a healthy controller
never trips TSR_ACC_005. In C (M5) each component has its own copy; the MIL shares one.
Both read the raw radar object list, not the TgtSel target (ADR-000 D-06).
"""

from __future__ import annotations

import numpy as np

from sim.mil_controller.params import (
    BLOCK_CLOSING_MPS,
    BLOCK_HOLD_TICKS,
    BLOCK_LATERAL_M,
    BLOCK_THW_S,
    BLOCK_TTC_S,
    TOR_TTC_S,
    f32,
)
from sim.mil_controller.rte import RdrObj, RxStatus


def _relevant(objects: list[RdrObj], rx: list[RxStatus]) -> list[RdrObj]:
    return [
        o
        for o, s in zip(objects, rx, strict=True)
        if o.valid and s.received_once and abs(o.lateral_m) <= BLOCK_LATERAL_M
    ]


def block_condition(objects: list[RdrObj], rx: list[RxStatus], ego_speed: np.float32) -> bool:
    """FSR_ACC_002: TTC < 4.0 s, or time headway < 2.5 s while closing faster than 0.5 m/s."""
    for o in _relevant(objects, rx):
        closing = -o.range_rate_mps
        if closing > f32(0.0) and o.range_m < BLOCK_TTC_S * closing:  # TTC = range / closing
            return True
        if closing > BLOCK_CLOSING_MPS and o.range_m < BLOCK_THW_S * ego_speed:
            return True
    return False


def short_ttc(objects: list[RdrObj], rx: list[RxStatus]) -> bool:
    """FSR_ACC_012: TTC below 3.0 s for a valid object within ±2.5 m."""
    for o in _relevant(objects, rx):
        closing = -o.range_rate_mps
        if closing > f32(0.0) and o.range_m < TOR_TTC_S * closing:
            return True
    return False


class BlockHold:
    """FSR_ACC_003: the block holds for 500 ms after the condition was last true."""

    def __init__(self) -> None:
        self._ticks_since = BLOCK_HOLD_TICKS + 1

    def update(self, condition: bool) -> bool:
        if condition:
            self._ticks_since = 0
        elif self._ticks_since <= BLOCK_HOLD_TICKS:
            self._ticks_since += 1
        return self._ticks_since <= BLOCK_HOLD_TICKS
