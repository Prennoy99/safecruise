"""AccMon: the independent checker; the only writer of ACC_Cmd (ADR-000 D-10).

C(C)/B(B)/B/C side of the decomposition (ADR-006). Implements TSR_ACC_002, 003, 005, 006,
007, 009, 012 to 019 and the request ramp of SYS_ACC_024. It reads the raw radar object
list, the raw pedals and buttons, the message status from E2E and the RTE, and the
proposal of AccCtrl; it never relies on Hmi, TgtSel or the controller to reach the safe
state. Interpretations of the TSR text that the MIL had to fix are in ADR-011.
"""

from __future__ import annotations

import math
from collections import deque

import numpy as np

from sim.mil_controller.block import BlockHold, block_condition, short_ttc
from sim.mil_controller.params import (
    A_MAX,
    A_MIN,
    ACT_DEAD_TICKS,
    ACT_LAG_ALPHA,
    CONSISTENCY_SPEED_MPS,
    CONSISTENCY_WINDOW_TICKS,
    DECEL_TOL,
    DECEL_TOL_TICKS,
    JERK_CHECK,
    JERK_STEP,
    JUMP_LATERAL_M,
    JUMP_RANGE_M,
    JUMP_RANGE_RATE_MPS,
    JUMP_SPEED_MPS,
    PEDAL_OVERRIDE_PCT,
    PERIOD_TICKS_HMI,
    PERIOD_TICKS_RDR,
    PERIOD_TICKS_VEH,
    RANGE_EGO_ACCEL,
    RANGE_EGO_SPEED,
    RANGE_PEDAL,
    RANGE_RADAR_LATERAL,
    RANGE_RADAR_RANGE,
    RANGE_RADAR_RATE,
    TICK_S,
    TIMEOUT_MESSAGES,
    AccMode,
    f32,
)
from sim.mil_controller.rte import (
    N_RADAR,
    MonitorOutput,
    Proposal,
    RdrObj,
    RteInputs,
    RxStatus,
)

ZERO = f32(0.0)


def _bad(x: np.float32, rng: tuple[np.float32, np.float32]) -> bool:
    return math.isnan(x) or not (rng[0] <= x <= rng[1])


class AccMon:
    def __init__(self) -> None:
        self.record = False  # TSR_ACC_006, cleared at initialisation
        self.fault_latched = False
        self.tor_fault = False  # TSR_ACC_019: fault latched while engaged
        self.fault_reasons: list[str] = []
        self._block = BlockHold()
        self._prev_proposal = ZERO
        self._sent = ZERO
        self._sent_active = False
        self._ramp_out = False
        self._prev_set = False
        self._prev_resume = False
        self._prev_veh_speed: np.float32 | None = None
        self._window: deque[tuple[np.float32, np.float32]] = deque(
            maxlen=CONSISTENCY_WINDOW_TICKS + 1
        )
        self._prev_rdr: list[RdrObj | None] = [None] * N_RADAR
        self._act_buffer: deque[np.float32] = deque([ZERO] * ACT_DEAD_TICKS)
        self._expected = ZERO
        self._decel_ticks = 0
        self.blocked = False

    # ------------------------------------------------------------------ fault conditions
    def _input_faults(self, inp: RteInputs) -> list[str]:
        """TSR_ACC_012: E2E fault, or a message older than 3 of its cycles."""
        out = []
        statuses: list[tuple[str, RxStatus, int]] = [
            *((f"RDR_Obj{i + 1}", s, PERIOD_TICKS_RDR) for i, s in enumerate(inp.rdr_rx)),
            ("VEH_Dyn", inp.veh_rx, PERIOD_TICKS_VEH),
            ("HMI_Btn", inp.hmi_rx, PERIOD_TICKS_HMI),
        ]
        for name, s, period in statuses:
            if s.e2e_fault:
                out.append(f"e2e {name}")
            if s.received_once and s.age_cycles >= TIMEOUT_MESSAGES * period:
                out.append(f"timeout {name}")
        return out

    def _plausibility(self, inp: RteInputs) -> list[str]:
        """TSR_ACC_013 / FSR_ACC_010, in the cycle in which the message arrives."""
        out = []
        veh = inp.veh
        if inp.veh_rx.new_data:
            v, a = veh.ego_speed_mps, veh.ego_accel_mps2
            if (
                _bad(v, RANGE_EGO_SPEED)
                or _bad(a, RANGE_EGO_ACCEL)
                or _bad(veh.accel_pedal_pct, RANGE_PEDAL)
            ):
                out.append("range VEH_Dyn")
                self._window.clear()
                self._prev_veh_speed = None
            else:
                if self._prev_veh_speed is not None and abs(v - self._prev_veh_speed) > (
                    JUMP_SPEED_MPS
                ):
                    out.append("jump ego speed")
                self._prev_veh_speed = v
                # Speed consistency over 1 s of consecutive messages.
                self._window.append((v, a))
                if len(self._window) == self._window.maxlen:
                    integral = f32(sum(x[1] for x in list(self._window)[1:]) * TICK_S)
                    if abs((v - self._window[0][0]) - integral) > CONSISTENCY_SPEED_MPS:
                        out.append("consistency ego speed")
        elif inp.veh_rx.received_once:
            self._window.clear()  # a missed message breaks the 1 s window
        for i in range(N_RADAR):
            if not inp.rdr_rx[i].new_data:
                continue
            o = inp.rdr[i]
            prev = self._prev_rdr[i]
            if o.valid:
                if (
                    _bad(o.range_m, RANGE_RADAR_RANGE)
                    or _bad(o.range_rate_mps, RANGE_RADAR_RATE)
                    or _bad(o.lateral_m, RANGE_RADAR_LATERAL)
                ):
                    out.append(f"range RDR_Obj{i + 1}")
                elif (
                    prev is not None
                    and prev.valid
                    and prev.object_id == o.object_id  # a new ID is a new object
                    and (
                        abs(o.range_m - prev.range_m) > JUMP_RANGE_M
                        or abs(o.range_rate_mps - prev.range_rate_mps) > JUMP_RANGE_RATE_MPS
                        or abs(o.lateral_m - prev.lateral_m) > JUMP_LATERAL_M
                    )
                ):
                    out.append(f"jump RDR_Obj{i + 1}")
            self._prev_rdr[i] = RdrObj(
                o.range_m, o.range_rate_mps, o.lateral_m, o.object_id, o.valid
            )
        return out

    def _decel_check(self, inp: RteInputs) -> list[str]:
        """TSR_ACC_014: measured against expected deceleration (A-10 model of the actuator)."""
        u = self._sent if self._sent_active else inp.veh.ego_accel_mps2
        self._act_buffer.append(u)
        delayed = self._act_buffer.popleft()
        if self._sent_active:
            self._expected = self._expected + ACT_LAG_ALPHA * (delayed - self._expected)
        else:
            self._expected = inp.veh.ego_accel_mps2  # track the vehicle while not requesting
        if self._sent_active and self._sent < ZERO:
            excess = inp.veh.ego_accel_mps2 - self._expected
            self._decel_ticks = self._decel_ticks + 1 if excess > DECEL_TOL else 0
        else:
            self._decel_ticks = 0
        return ["too little deceleration"] if self._decel_ticks > DECEL_TOL_TICKS else []

    # ------------------------------------------------------------------ one cycle
    def run(self, inp: RteInputs, prop: Proposal) -> MonitorOutput:
        veh, hmi = inp.veh, inp.hmi
        brake = veh.brake_pressed
        cancel = hmi.cancel_pressed
        main_off = not hmi.main_switch_on
        pedal = veh.accel_pedal_pct > PEDAL_OVERRIDE_PCT
        driver_ends = brake or cancel or main_off

        # SET / RESUME pressed in a new message after not being pressed (TSR_ACC_006).
        set_edge = False
        if inp.hmi_rx.new_data:
            set_edge = (hmi.set_pressed and not self._prev_set) or (
                hmi.resume_pressed and not self._prev_resume
            )
            self._prev_set, self._prev_resume = hmi.set_pressed, hmi.resume_pressed

        # Block (TSR_ACC_003) on the raw object list.
        self.blocked = self._block.update(block_condition(inp.rdr, inp.rdr_rx, veh.ego_speed_mps))

        # Fault conditions of this cycle.
        reasons = self._input_faults(inp) + self._plausibility(inp)
        p = prop.accel_request
        if math.isnan(p) or not (A_MIN <= p <= A_MAX):
            reasons.append("request limit")  # TSR_ACC_002
        elif p > self._prev_proposal + JERK_CHECK or p < (
            min(self._prev_proposal, ZERO) - JERK_CHECK
        ):
            reasons.append("request jerk")  # TSR_ACC_002; a positive request may fall to 0
        if prop.request_active and p > ZERO and self.blocked:
            reasons.append("acceleration against block")  # TSR_ACC_005
        reasons += self._decel_check(inp)
        self._prev_proposal = p if not math.isnan(p) else self._prev_proposal

        # Latch and release (TSR_ACC_016).
        newly = bool(reasons) and not self.fault_latched
        if reasons:
            if newly:
                self.tor_fault = self.record  # TSR_ACC_019: engaged when the fault latched
                self.fault_reasons = reasons
            self.fault_latched = True
        elif self.fault_latched and cancel:
            self.fault_latched = False
            self.tor_fault = False

        # Activation record (TSR_ACC_006).
        if driver_ends or self.fault_latched:
            self.record = False
        elif set_edge:
            self.record = True

        # Request.
        if self.fault_latched:
            self._ramp_out = False
            if newly and self._sent > ZERO:  # TSR_ACC_017
                sent, active = ZERO, False
            elif self._sent_active and self._sent < ZERO:  # TSR_ACC_018
                sent = min(ZERO, max(A_MIN, self._sent) + (ZERO if newly else JERK_STEP))
                active = sent < ZERO
            else:
                sent, active = ZERO, False
        else:
            active = prop.request_active and self.record and not pedal
            withdrawn = not prop.request_active and self._sent_active and self._sent < ZERO
            if withdrawn and not (driver_ends or pedal):
                self._ramp_out = True  # SYS_ACC_024
            if self._ramp_out and (active or driver_ends or pedal):
                self._ramp_out = False
            if self._ramp_out:
                sent = min(ZERO, self._sent + JERK_STEP)
                active = sent < ZERO
                self._ramp_out = active
            elif active:
                sent = min(A_MAX, max(A_MIN, p))
                if self.blocked:
                    sent = min(sent, ZERO)  # TSR_ACC_003
            else:
                sent = ZERO
        # Driver precedence, also during the ramp after a fault: TSR_ACC_006 (main switch
        # off), TSR_ACC_007 (brake pedal, CANCEL), TSR_ACC_009 (accelerator).
        if driver_ends or pedal:
            sent, active = ZERO, False
            self._ramp_out = False
        if not active:
            sent = ZERO

        tor = (
            prop.takeover_request
            or self.tor_fault
            or (self.record and short_ttc(inp.rdr, inp.rdr_rx))  # TSR_ACC_015
        )
        mode = AccMode.FAULT if self.tor_fault else prop.mode  # TSR_ACC_019

        self._sent, self._sent_active = sent, active
        return MonitorOutput(
            accel_request=sent,
            request_active=active,
            takeover_request=bool(tor),
            mode=mode,
            fault_latched=self.fault_latched,
        )
