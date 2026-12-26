"""RTE data of the MIL reference controller (ADR-000 D-14, D-22; Interfaces.sysml).

``RteInputs`` is everything the four components read from COM, E2E and the RTE in one
10 ms cycle. MIL records it per tick so that SIL-lib (M6) can replay exactly the same
vector (open-loop back-to-back, D-22). The other dataclasses are the ports between the
components, named as in ``model/sysml/Interfaces.sysml``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields

import numpy as np

from sim.mil_controller.params import AccMode, f32

N_RADAR = 4
# float32 scalars are immutable, so module constants are safe dataclass defaults.
_ZERO = f32(0.0)
_GAP_DEFAULT = f32(1.5)


@dataclass
class RxStatus:
    """Reception status of one message (RxStatus, TSR_ACC_011, D-13, D-15)."""

    received_once: bool = False
    age_cycles: int = 0  # 10 ms cycles since the last valid reception
    e2e_fault: bool = False  # N_E2E consecutive end-to-end errors
    new_data: bool = False  # a valid message arrived in this cycle (D-14)


@dataclass
class RdrObj:
    """Signals of one RDR_Obj message, last valid values."""

    range_m: np.float32 = _ZERO
    range_rate_mps: np.float32 = _ZERO
    lateral_m: np.float32 = _ZERO
    object_id: int = 0
    valid: bool = False


@dataclass
class VehDyn:
    ego_speed_mps: np.float32 = _ZERO
    ego_accel_mps2: np.float32 = _ZERO
    brake_pressed: bool = False
    accel_pedal_pct: np.float32 = _ZERO


@dataclass
class HmiBtn:
    main_switch_on: bool = False
    set_pressed: bool = False
    resume_pressed: bool = False
    cancel_pressed: bool = False
    gap_plus_pressed: bool = False
    gap_minus_pressed: bool = False


@dataclass
class RteInputs:
    """The per-tick input vector of the ECU software (D-22)."""

    rdr: list[RdrObj] = field(default_factory=lambda: [RdrObj() for _ in range(N_RADAR)])
    rdr_rx: list[RxStatus] = field(default_factory=lambda: [RxStatus() for _ in range(N_RADAR)])
    veh: VehDyn = field(default_factory=VehDyn)
    veh_rx: RxStatus = field(default_factory=RxStatus)
    hmi: HmiBtn = field(default_factory=HmiBtn)
    hmi_rx: RxStatus = field(default_factory=RxStatus)

    def flat(self) -> dict[str, float]:
        """One column per signal, for the trace and for replay in SIL-lib."""
        out: dict[str, float] = {}
        for i in range(N_RADAR):
            _put(out, f"rdr{i + 1}_", self.rdr[i])
            _put(out, f"rdr{i + 1}_rx_", self.rdr_rx[i])
        _put(out, "veh_", self.veh)
        _put(out, "veh_rx_", self.veh_rx)
        _put(out, "hmi_", self.hmi)
        _put(out, "hmi_rx_", self.hmi_rx)
        return out


def _put(out: dict[str, float], prefix: str, obj: object) -> None:
    for f in fields(obj):  # type: ignore[arg-type]
        out[prefix + f.name] = getattr(obj, f.name)


# ------------------------------------------------------------------ ports between components
@dataclass
class DriverInput:
    """Hmi output (DriverInputPort)."""

    main_switch_on: bool = False
    set_event: bool = False
    resume_event: bool = False
    cancel_event: bool = False
    set_speed_kmh: np.float32 = _ZERO
    set_speed_stored: bool = False
    time_gap_s: np.float32 = _GAP_DEFAULT


@dataclass
class Target:
    """TgtSel output (TargetPort)."""

    detected: bool = False
    range_m: np.float32 = _ZERO
    range_rate_mps: np.float32 = _ZERO


@dataclass
class Proposal:
    """AccCtrl output (ProposalPort): what the controller proposes; AccMon decides."""

    accel_request: np.float32 = _ZERO
    request_active: bool = False
    takeover_request: bool = False
    mode: AccMode = AccMode.OFF


@dataclass
class MonitorOutput:
    """AccMon output (MonitorOutputPort): the content of ACC_Cmd and the mode sent."""

    accel_request: np.float32 = _ZERO
    request_active: bool = False
    takeover_request: bool = False
    mode: AccMode = AccMode.OFF
    fault_latched: bool = False  # MonitorFaultPort, read by AccCtrl in the next cycle


@dataclass
class EcuOutputs:
    """Signals of ACC_Cmd and ACC_Status, plus internal values recorded in the trace."""

    cmd: MonitorOutput
    set_speed_kmh: np.float32
    time_gap_s: np.float32
    target_detected: bool
    proposal: Proposal
    target: Target
    driver: DriverInput
    monitor: dict[str, object]
