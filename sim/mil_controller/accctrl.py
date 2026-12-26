"""AccCtrl: mode state machine and longitudinal control law (the doer).

QM(x) side of the decomposition (ADR-006). The mode table is the one of
``model/sysml/AccModes.sysml`` (SYS_ACC_001 to SYS_ACC_018, ADR-000 D-11, ADR-009): one
guard per priority level, mutually exclusive, at most one transition per cycle. The
control law is brief §5.3 with the gains of ADR-012. The controller only proposes a
request; AccMon decides what is sent (ADR-000 D-10).

The proposed value is rate limited in every mode, so that it moves continuously toward
0 m/s² while no request is active; the request active flag says whether it applies.
"""

from __future__ import annotations

from dataclasses import dataclass

from sim.mil_controller.block import BlockHold, block_condition
from sim.mil_controller.params import (
    A_MAX,
    A_MIN,
    ACTIVE_MODES,
    D0_M,
    DECEL_LIMIT_TICKS,
    JERK_STEP,
    K_D,
    K_R,
    K_V,
    KMH,
    PEDAL_OVERRIDE_PCT,
    TOR_DECEL_HOLD_TICKS,
    V_ACTIVATE_MAX,
    V_ACTIVATE_MIN,
    V_DEACTIVATE,
    AccMode,
    f32,
)
from sim.mil_controller.rte import DriverInput, Proposal, RteInputs, Target


@dataclass
class Guards:
    """The named guards of AccModes.sysml for one cycle."""

    lvl1_main_off: bool
    lvl2_fault: bool
    lvl3_brake_or_cancel: bool
    lvl4_low_speed: bool
    lvl5_override: bool
    lvl5_release_low: bool
    lvl5_release_to_speed: bool
    lvl5_release_to_follow: bool
    lvl6_follow: bool
    lvl6_speed: bool
    activation: bool
    fault_released: bool


ZERO = f32(0.0)


class AccCtrl:
    # ADR-013: cut a positive request to 0 m/s² when the block starts. Only the test that
    # reproduces the finding of ADR-013 switches it off.
    cut_positive_on_block = True

    def __init__(self) -> None:
        self.mode = AccMode.OFF  # SYS_ACC_018
        self._left_mode = AccMode.ACTIVE_SPEED
        self._request = f32(0.0)
        self._block = BlockHold()
        self._tor_latched = False
        self._decel_ticks = 0
        self._tor_decel_ticks = 0

    # ------------------------------------------------------------------ mode machine
    def guards(
        self,
        inp: RteInputs,
        drv: DriverInput,
        monitor_fault: bool,
        follow_demanded: bool,
    ) -> Guards:
        v = inp.veh.ego_speed_mps
        pedal = inp.veh.accel_pedal_pct
        main = drv.main_switch_on
        below3 = main and not monitor_fault and not inp.veh.brake_pressed and not drv.cancel_event
        released = pedal <= PEDAL_OVERRIDE_PCT
        all_received = (
            inp.veh_rx.received_once
            and inp.hmi_rx.received_once
            and all(s.received_once for s in inp.rdr_rx)
        )
        return Guards(
            lvl1_main_off=not main,
            lvl2_fault=main and monitor_fault,
            lvl3_brake_or_cancel=main
            and not monitor_fault
            and (inp.veh.brake_pressed or drv.cancel_event),
            lvl4_low_speed=below3 and v < V_DEACTIVATE,
            lvl5_override=below3 and v >= V_DEACTIVATE and pedal > PEDAL_OVERRIDE_PCT,
            lvl5_release_low=below3 and released and v < V_DEACTIVATE,
            lvl5_release_to_speed=below3
            and released
            and v >= V_DEACTIVATE
            and self._left_mode == AccMode.ACTIVE_SPEED,
            lvl5_release_to_follow=below3
            and released
            and v >= V_DEACTIVATE
            and self._left_mode == AccMode.ACTIVE_FOLLOW,
            lvl6_follow=below3 and v >= V_DEACTIVATE and released and follow_demanded,
            lvl6_speed=below3 and v >= V_DEACTIVATE and released and not follow_demanded,
            activation=below3
            and all_received
            and V_ACTIVATE_MIN <= v <= V_ACTIVATE_MAX
            and (drv.set_event or (drv.resume_event and drv.set_speed_stored)),
            fault_released=main and not monitor_fault,
        )

    def _transition(self, g: Guards) -> tuple[AccMode, bool]:
        """Next mode and whether the transition raises the TOR."""
        m = self.mode
        if m == AccMode.OFF:
            return (AccMode.STANDBY, False) if not g.lvl1_main_off else (m, False)
        if g.lvl1_main_off:
            return AccMode.OFF, False
        if m == AccMode.STANDBY:
            if g.lvl2_fault:
                return AccMode.FAULT, False  # D-13: no TOR in STANDBY
            if g.activation:
                return AccMode.ACTIVE_SPEED, False
            return m, False
        if m == AccMode.FAULT:
            return (AccMode.STANDBY, False) if g.fault_released else (m, False)
        # ACTIVE_SPEED, ACTIVE_FOLLOW, OVERRIDE
        if g.lvl2_fault:
            return AccMode.FAULT, True
        if g.lvl3_brake_or_cancel:
            return AccMode.STANDBY, False
        if m in ACTIVE_MODES:
            if g.lvl4_low_speed:
                return AccMode.STANDBY, True
            if g.lvl5_override:
                self._left_mode = m
                return AccMode.OVERRIDE, False
            if m == AccMode.ACTIVE_SPEED and g.lvl6_follow:
                return AccMode.ACTIVE_FOLLOW, False
            if m == AccMode.ACTIVE_FOLLOW and g.lvl6_speed:
                return AccMode.ACTIVE_SPEED, False
            return m, False
        # OVERRIDE
        if g.lvl5_release_low:
            return AccMode.STANDBY, True
        if g.lvl5_release_to_speed:
            return AccMode.ACTIVE_SPEED, False
        if g.lvl5_release_to_follow:
            return AccMode.ACTIVE_FOLLOW, False
        return m, False

    # ------------------------------------------------------------------ one cycle
    def run(self, inp: RteInputs, drv: DriverInput, tgt: Target, monitor_fault: bool) -> Proposal:
        v = inp.veh.ego_speed_mps

        # Control law (brief §5.3).
        a_v = K_V * (drv.set_speed_kmh / KMH - v)
        a_d = f32(0.0)
        if tgt.detected:
            d_des = D0_M + drv.time_gap_s * v
            a_d = K_D * (tgt.range_m - d_des) + K_R * tgt.range_rate_mps
        follow_demanded = tgt.detected and a_d < a_v
        a_raw = min(a_v, a_d) if tgt.detected else a_v

        # Mode transition (at most one per cycle).
        g = self.guards(inp, drv, monitor_fault, follow_demanded)
        prev = self.mode
        self.mode, raise_tor = self._transition(g)

        # TOR proposals: SYS_ACC_013, 014, 015 (latched until the driver acts) ...
        driver_acts = (
            inp.veh.brake_pressed
            or inp.veh.accel_pedal_pct > PEDAL_OVERRIDE_PCT
            or drv.cancel_event
            or not drv.main_switch_on
        )
        # A TOR raised on entry to FAULT holds until FAULT is left; the others until the
        # driver acts or the ACC is active again.
        if raise_tor:
            self._tor_latched = True
        elif self.mode == AccMode.FAULT:
            pass
        elif driver_acts or self.mode in ACTIVE_MODES or prev == AccMode.FAULT:
            self._tor_latched = False
        # ... and SYS_ACC_032: gap control below A-05 for more than 200 ms.
        active = self.mode in ACTIVE_MODES
        if active and tgt.detected and a_d < A_MIN:
            self._decel_ticks += 1
        else:
            self._decel_ticks = 0
        if self._decel_ticks > DECEL_LIMIT_TICKS:
            self._tor_decel_ticks = TOR_DECEL_HOLD_TICKS
        elif self._tor_decel_ticks > 0:
            self._tor_decel_ticks -= 1
        tor_decel = active and self._tor_decel_ticks > 0

        # Output shaping: limits (TSR_ACC_001), block (TSR_ACC_004), jerk (TSR_ACC_001).
        blocked = self._block.update(block_condition(inp.rdr, inp.rdr_rx, v))
        target = min(A_MAX, max(A_MIN, a_raw)) if active else ZERO
        if blocked:
            target = min(target, ZERO)
        # A positive request may fall to 0 m/s² at once (TSR_ACC_001, ADR-013); the
        # controller uses that only when the block requires it, for comfort.
        cut = blocked and self.cut_positive_on_block
        floor = min(self._request, ZERO) if cut else self._request
        self._request = min(self._request + JERK_STEP, max(floor - JERK_STEP, target))

        return Proposal(
            accel_request=self._request,
            request_active=active,
            takeover_request=self._tor_latched or tor_decel,
            mode=self.mode,
        )
