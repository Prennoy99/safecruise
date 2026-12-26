"""Ego vehicle: longitudinal dynamics, powertrain and brake actuator, ACC_Cmd receiver.

The physical world runs in float64; only the ECU software is float32 (ADR-000 D-12).
Model decisions are in ADR-011:

- The powertrain and brakes execute an ACC request as vehicle acceleration on a level
  road: they compensate rolling and air resistance (known to the vehicle), not the road
  grade. The executed request is limited to the actuator capability of ADR-003
  (+3 / -8 m/s²); no limit at A-04 / A-05 is credited.
- Actuator response A-10 (``AOU_ACC_003``): 50 ms dead time, then a first-order lag of
  0.4 s, discretised exactly at 10 ms.
- Receiver check of ``ACC_Cmd`` (``AOU_ACC_004``): a frame with a bad CRC or a counter
  that does not advance by one is discarded; 3 consecutive bad or missing frames stop the
  execution of ACC requests. The request active flag is respected (``AOU_ACC_005``).
- Brake lights (``AOU_ACC_011``): on while the driver brakes or while an executed ACC
  request, after the dead time, is negative.
- Driver pedals: the brake pedal commands the driver's deceleration and overrides the
  ACC; the accelerator commands up to +3 m/s² of actuator force and wins over a lower ACC
  request.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from sim.harness.messages import Frame

G = 9.81


@dataclass(frozen=True)
class VehicleParams:
    mass_kg: float = 1500.0
    cda_m2: float = 0.65
    air_density: float = 1.2
    rolling_coeff: float = 0.012
    a_capability: tuple[float, float] = (-8.0, 3.0)  # ADR-003
    dead_ticks: int = 5  # A-10
    lag_s: float = 0.4  # A-10
    pedal_full_mps2: float = 3.0
    length_m: float = 4.5
    rx_errors_to_stop: int = 3  # AOU_ACC_004


@dataclass
class DriverPedals:
    accel_pedal_pct: float = 0.0
    brake_pressed: bool = False
    brake_decel_mps2: float = 3.0


class EgoVehicle:
    def __init__(self, speed_mps: float, params: VehicleParams | None = None) -> None:
        self.p = params or VehicleParams()
        self.x = 0.0  # front bumper
        self.v = speed_mps
        self.a = 0.0  # total longitudinal acceleration
        self.a_measured = 0.0  # without the grade component (AOU_ACC_007)
        self.a_act = 0.0  # actuator output (lagged command)
        self._alpha = 1.0 - math.exp(-0.01 / self.p.lag_s)
        self._cmd_buffer: deque[float] = deque([0.0] * self.p.dead_ticks)
        self._acc_buffer: deque[float] = deque([0.0] * self.p.dead_ticks)
        # Receiver state for ACC_Cmd.
        self._last_counter: int | None = None
        self._rx_errors = 0
        self._held = (0.0, False)  # last valid request and request active flag
        self.executing = False
        self.brake_lights = False
        self.acc_request_executed = 0.0
        self.brake_gain = 1.0  # < 1: the brakes deliver too little (fault injection)

    def drag(self, v: float) -> float:
        """Rolling plus air resistance as an acceleration (negative while moving)."""
        if v <= 0.0:
            return 0.0
        p = self.p
        aero = 0.5 * p.air_density * p.cda_m2 * v * v / p.mass_kg
        return -(p.rolling_coeff * G + aero)

    def receive(self, frame: Frame | None) -> None:
        """Receiver check of ACC_Cmd (AOU_ACC_004)."""
        ok = False
        if frame is not None and frame.crc_ok:
            ok = self._last_counter is None or (frame.counter - self._last_counter) % 16 == 1
            self._last_counter = frame.counter
        elif frame is not None and self._last_counter is not None:
            self._last_counter = (self._last_counter + 1) % 16  # as sim.harness.messages
        if ok:
            s = frame.signals  # type: ignore[union-attr]
            self._held = (float(s.accel_request), bool(s.request_active))
            self._rx_errors = 0
        else:
            self._rx_errors += 1
        stopped = self._rx_errors >= self.p.rx_errors_to_stop
        self.executing = self._held[1] and not stopped

    def step(self, pedals: DriverPedals, grade_pct: float = 0.0, dt: float = 0.01) -> None:
        lo, hi = self.p.a_capability
        acc_req = min(hi, max(lo, self._held[0])) if self.executing else 0.0
        pedal_a = self.p.pedal_full_mps2 * min(100.0, max(0.0, pedals.accel_pedal_pct)) / 100.0
        drag = self.drag(self.v)
        # The capability limits the vehicle acceleration (ADR-003), so the resistance
        # compensation of an executed request comes on top of the limited request.
        if pedals.brake_pressed:
            cmd = -abs(pedals.brake_decel_mps2) - drag  # the driver brakes to a deceleration
        elif self.executing:
            cmd = acc_req - drag
            if pedals.accel_pedal_pct > 0.0:
                cmd = max(cmd, pedal_a)  # a pressed accelerator wins over a lower request
        else:
            cmd = pedal_a  # coasting when 0
        if cmd < 0.0:
            cmd *= self.brake_gain
        self._cmd_buffer.append(cmd)
        self.a_act += self._alpha * (self._cmd_buffer.popleft() - self.a_act)

        self._acc_buffer.append(acc_req if self.executing else 0.0)
        self.acc_request_executed = self._acc_buffer.popleft()
        self.brake_lights = pedals.brake_pressed or self.acc_request_executed < 0.0

        a_grade = -G * math.sin(math.atan(grade_pct / 100.0))
        a = self.a_act + drag + a_grade
        if self.v <= 0.0 and a < 0.0:
            a = 0.0
        v_new = max(0.0, self.v + a * dt)
        self.x += 0.5 * (self.v + v_new) * dt
        self.a = (v_new - self.v) / dt
        self.a_measured = self.a - a_grade if v_new > 0.0 or self.v > 0.0 else 0.0
        self.v = v_new
