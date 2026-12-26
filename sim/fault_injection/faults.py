"""Fault injector (brief §7.1): message faults and faults forced into the ECU.

Message faults act on the frames between sender and receiver:

- ``{type: crc, message: VEH_Dyn, t: 10, count: 3}``: CRC of ``count`` frames corrupted
- ``{type: frozen_counter, message: ..., t: ..., count: ...}``: counter not advanced
- ``{type: skipped_counter, message: ..., t: ..., count: ...}``: counter advanced by 2
- ``{type: drop, message: ..., t: ..., until: ...}``: frames not sent
- ``{type: stuck, message: VEH_Dyn, signal: ego_speed_mps, t: ..., until: ...}``: value
  frozen at the value of the first affected frame
- ``{type: value, message: ..., signal: ..., t: ..., until: ..., value: .nan}``: value
  replaced
- ``{type: object_dropout, object: lead, t: ..., frames: 2}``: the radar reports the
  object as not valid for ``frames`` radar cycles

ECU faults:

- ``{type: controller_output, t: ..., a_mps2: 2.0, rate_mps3: 2.5}``: from t, AccCtrl's
  proposed request moves at ``rate_mps3`` (a step if omitted) to ``a_mps2`` and stays,
  with the request active flag as the controller sets it, or forced to ``active`` if
  given (scenario 14, ADR-010 B)
- ``{type: ecu_output, t: ..., a_mps2: 3.0, rate_mps3: 2.5}``: from t, ACC_Cmd carries
  ``a_mps2`` (reached from 0 at ``rate_mps3`` if given) with the request active flag set,
  the monitor bypassed (ADR-010 Experiment A, ADR-013)

``message`` names: RDR_Obj1..4, VEH_Dyn, HMI_Btn, ACC_Cmd. Times are in seconds.
"""

from __future__ import annotations

import copy
import math
from dataclasses import replace
from typing import Any

from sim.harness.messages import COUNTER_MOD, Frame
from sim.mil_controller.params import f32
from sim.mil_controller.rte import MonitorOutput, Proposal

MESSAGE_TYPES = {"crc", "frozen_counter", "skipped_counter", "drop", "stuck", "value"}
TYPES = MESSAGE_TYPES | {"object_dropout", "controller_output", "ecu_output", "actuator"}
TICK = 0.01


def _ticks(seconds: float) -> int:
    return round(seconds / TICK)


class FaultInjector:
    def __init__(self, faults: list[dict[str, Any]], object_ids: dict[str, int]) -> None:
        for f in faults:
            if f.get("type") not in TYPES:
                raise ValueError(f"unknown fault type in {f}")
        self._faults = [dict(f) for f in faults]
        self._object_ids = object_ids
        self._frame_count: dict[int, int] = {}
        self._stuck: dict[int, float] = {}
        self._counter_shift: dict[str, int] = {}
        self._dropout_left: dict[int, int] = {}
        self._ctrl_value: float | None = None
        self.onset_tick: int | None = None  # first tick of the first fault (KPIs)

    def _mark(self, tick: int) -> None:
        if self.onset_tick is None or tick < self.onset_tick:
            self.onset_tick = tick

    # ------------------------------------------------------------------ messages
    def apply(self, tick: int, frame: Frame) -> Frame | None:
        frame = copy.copy(frame)
        shift = self._counter_shift.get(frame.name, 0)
        for idx, f in enumerate(self._faults):
            if f["type"] not in MESSAGE_TYPES or f["message"] != frame.name:
                continue
            start = _ticks(f["t"])
            if tick < start:
                continue
            if "until" in f and tick >= _ticks(f["until"]):
                continue
            if "count" in f:
                n = self._frame_count.get(idx, 0)
                if n >= f["count"]:
                    continue
                self._frame_count[idx] = n + 1
            self._mark(tick)
            kind = f["type"]
            if kind == "drop":
                return None
            if kind == "crc":
                frame.crc_ok = False
            elif kind == "frozen_counter":
                shift -= 1
            elif kind == "skipped_counter":
                shift += 1
            elif kind in ("stuck", "value"):
                signals = copy.copy(frame.signals)
                if kind == "stuck":
                    value = self._stuck.setdefault(idx, float(getattr(signals, f["signal"])))
                else:
                    value = float(f["value"])
                setattr(signals, f["signal"], f32(value) if not math.isnan(value) else f32("nan"))
                frame.signals = signals
        self._counter_shift[frame.name] = shift
        frame.counter = (frame.counter + shift) % COUNTER_MOD
        return frame

    def invalid_objects(self, tick: int, radar_cycle: bool) -> set[int]:
        """Object IDs the radar reports as not valid in this radar cycle."""
        out = set()
        for idx, f in enumerate(self._faults):
            if f["type"] != "object_dropout" or tick < _ticks(f["t"]):
                continue
            left = self._dropout_left.setdefault(idx, int(f["frames"]))
            if left > 0:
                out.add(self._object_ids[f["object"]])
                if radar_cycle:
                    self._mark(tick)
                    self._dropout_left[idx] = left - 1
        return out

    # ------------------------------------------------------------------ ECU
    def proposal_fault(self, tick: int):
        """Maps the proposal of AccCtrl to what AccMon reads. Before the fault it passes the
        proposal through and remembers it, so that a forced ramp starts from the value the
        monitor saw in the previous cycle."""
        active_fault = None
        for f in self._faults:
            if f["type"] == "controller_output" and tick >= _ticks(f["t"]):
                self._mark(_ticks(f["t"]))
                active_fault = f
                break

        def fault(p: Proposal) -> Proposal:
            if active_fault is None:
                self._ctrl_value = float(p.accel_request)
                return p
            f = active_fault
            target = float(f["a_mps2"])
            prev = self._ctrl_value if self._ctrl_value is not None else 0.0
            rate = f.get("rate_mps3")
            if rate is None:
                self._ctrl_value = target
            else:
                step = abs(float(rate)) * TICK
                self._ctrl_value = prev + max(-step, min(step, target - prev))
            active = bool(f.get("active", p.request_active))
            return replace(p, accel_request=f32(self._ctrl_value), request_active=active)

        return fault

    def output_fault(self, tick: int):
        for f in self._faults:
            if f["type"] == "ecu_output" and tick >= _ticks(f["t"]):
                start = _ticks(f["t"])
                self._mark(start)
                a = float(f["a_mps2"])
                if f.get("rate_mps3") is not None:  # from 0 m/s² at the given rate
                    a = min(a, abs(float(f["rate_mps3"])) * TICK * (tick - start + 1))
                value = f32(a)
                return lambda m: MonitorOutput(
                    value, True, m.takeover_request, m.mode, m.fault_latched
                )
        return None

    def brake_gain(self, tick: int) -> float:
        gain = 1.0
        for f in self._faults:
            if f["type"] == "actuator" and tick >= _ticks(f["t"]):
                self._mark(_ticks(f["t"]))
                gain = float(f["brake_gain"])
        return gain
