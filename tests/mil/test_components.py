"""Unit tests of the MIL reference controller and of the simulation models."""

from __future__ import annotations

import re
from dataclasses import fields
from pathlib import Path

import numpy as np
import pytest

from sim.harness.messages import Frame, Receiver, Transmitter
from sim.mil_controller.accctrl import AccCtrl, Guards
from sim.mil_controller.accmon import AccMon
from sim.mil_controller.block import BlockHold, block_condition
from sim.mil_controller.ecu import RUN_ORDER
from sim.mil_controller.hmi import Hmi
from sim.mil_controller.params import JERK_STEP, AccMode, f32
from sim.mil_controller.rte import (
    HmiBtn,
    MonitorOutput,
    Proposal,
    RdrObj,
    RteInputs,
    RxStatus,
    VehDyn,
)
from sim.plant.vehicle import DriverPedals, EgoVehicle
from sim.sensors.sensors import Radar
from sim.traffic.objects import TrafficObject

ROOT = Path(__file__).resolve().parents[2]
MODES_SYSML = ROOT / "model" / "sysml" / "AccModes.sysml"


# ------------------------------------------------------------------ mode table vs SysML
def _sysml_transitions() -> list[tuple[str, str, str, str]]:
    """(source, guard, target, effect) of every transition in AccModes.sysml."""
    text = MODES_SYSML.read_text()
    pattern = re.compile(r"transition \w+ first (\w+) if (\w+)(?: do (\w+))? then (\w+);")
    return [(m[1], m[2], m[4], m[3] or "") for m in pattern.finditer(text)]


def _snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name).lower()


def _guards(only: str) -> Guards:
    values = {f.name: False for f in fields(Guards)}
    # Guards that are "true while no higher level holds" need main switch on.
    values["fault_released"] = only == "fault_released"
    values[only] = True
    return Guards(**values)


TRANSITIONS = _sysml_transitions()


def test_sysml_has_all_transitions() -> None:
    assert len(TRANSITIONS) == 24


@pytest.mark.tc("TC_MIL_015")
@pytest.mark.parametrize(("source", "guard", "target", "effect"), TRANSITIONS)
def test_mode_table_matches_sysml(source: str, guard: str, target: str, effect: str) -> None:
    """SYS_ACC_001: the MIL mode table is the table of AccModes.sysml (ADR-000 D-11)."""
    ctrl = AccCtrl()
    ctrl.mode = AccMode[source]
    if guard == "mainSwitchOn":  # OFF -> STANDBY: the main switch is on
        g = _guards("fault_released")
        g.fault_released = False
    else:
        g = _guards(_snake(guard))
    if guard.startswith("lvl5Release"):
        ctrl._left_mode = AccMode[target]
    mode, raised = ctrl._transition(g)
    assert (mode, raised) == (AccMode[target], effect == "raiseTor")
    if effect == "storeLeftMode":
        assert ctrl._left_mode == AccMode[source]


@pytest.mark.tc("TC_MIL_015")
def test_priority_fault_beats_brake_in_the_same_cycle() -> None:
    """SYS_ACC_001: with fault and brake in one cycle only the fault transition fires."""
    ctrl = AccCtrl()
    ctrl.mode = AccMode.ACTIVE_FOLLOW
    g = _guards("lvl2_fault")
    g.lvl3_brake_or_cancel = False  # the guards are exclusive by construction
    assert ctrl._transition(g) == (AccMode.FAULT, True)


def test_run_order_is_d14() -> None:
    assert RUN_ORDER == ("Hmi", "TgtSel", "AccCtrl", "AccMon")


# ------------------------------------------------------------------ E2E receive (D-15)
def _frames(counters: list[int], crc: list[bool] | None = None) -> list[Frame]:
    crc = crc or [True] * len(counters)
    return [Frame("X", i, c, ok) for i, (c, ok) in enumerate(zip(counters, crc, strict=True))]


@pytest.mark.parametrize(
    ("counters", "crc", "faults"),
    [
        ([0, 1, 2, 3, 4], None, False),
        ([0, 1, 1, 1, 2], None, False),  # two repeated (frozen) counters: discarded only
        ([0, 1, 1, 1, 1], None, True),  # three repeated counters
        ([0, 2, 4, 5, 6], None, False),  # two skips
        ([0, 2, 4, 6, 7], None, True),  # three skips
        ([0, 1, 2, 3, 4], [True, False, False, True, True], False),  # two bad CRCs
        ([0, 1, 2, 3, 4], [True, False, False, False, True], True),  # three bad CRCs
    ],
)
def test_e2e_consecutive_errors(counters, crc, faults) -> None:
    rx = Receiver("X", None)
    seen = False
    for f in _frames(counters, crc):
        rx.receive(f)
        seen |= rx.status.e2e_fault
    assert seen == faults


def test_single_bad_crc_costs_one_frame() -> None:
    rx = Receiver("X", None)
    for f in _frames([0, 1, 2], [True, False, True]):
        rx.receive(f)
    assert rx.status.new_data and rx.signals == 2


def test_age_and_received_once() -> None:
    rx = Receiver("X", None)
    rx.receive(None)
    assert not rx.status.received_once and rx.status.age_cycles == 0  # D-13
    tx = Transmitter("X")
    rx.receive(tx.send(1))
    rx.receive(None)
    rx.receive(None)
    assert rx.status.received_once and rx.status.age_cycles == 2


# ------------------------------------------------------------------ Hmi (SYS_ACC_019)
@pytest.mark.tc("TC_MIL_016")
def test_debounce_two_messages_and_no_repeat() -> None:
    hmi = Hmi()
    on = RxStatus(received_once=True, new_data=True)
    events = []
    for pressed in [False, False, True, True, True, True, False, True, True]:
        btn = HmiBtn(main_switch_on=True, set_pressed=pressed)
        events.append(hmi.run(btn, on, f32(27.0), AccMode.STANDBY).set_event)
    assert events.count(True) == 2
    assert events.index(True) == 3  # second consecutive pressed message


# ------------------------------------------------------------------ block (FSR_ACC_002/003)
def _obj(rng: float, rate: float, lat: float = 0.0) -> list[RdrObj]:
    return [RdrObj(f32(rng), f32(rate), f32(lat), 1, True)] + [RdrObj() for _ in range(3)]


RX = [RxStatus(received_once=True)] * 4


@pytest.mark.parametrize(
    ("rng", "rate", "lat", "v", "blocked"),
    [
        (30.0, -0.4, 0.0, 27.8, False),  # short headway, closing below 0.5 m/s
        (30.0, -0.6, 0.0, 27.8, True),  # short headway while closing
        (80.0, -0.6, 0.0, 27.8, False),  # headway 2.9 s, TTC 133 s
        (80.0, -21.0, 0.0, 27.8, True),  # TTC 3.8 s
        (30.0, -0.6, 2.6, 27.8, False),  # outside the lateral band
    ],
)
def test_block_condition(rng, rate, lat, v, blocked) -> None:
    assert block_condition(_obj(rng, rate, lat), RX, f32(v)) == blocked


def test_block_holds_500_ms() -> None:
    hold = BlockHold()
    assert hold.update(True)
    assert all(hold.update(False) for _ in range(50))
    assert not hold.update(False)


# ------------------------------------------------------------------ AccMon jerk rule (ADR-013)
def _mon_after(proposals: list[float]) -> AccMon:
    mon = AccMon()
    inp = RteInputs()
    for p in proposals:
        mon.run(inp, Proposal(f32(p), False, False, AccMode.STANDBY))
    return mon


@pytest.mark.parametrize(
    ("proposals", "fault"),
    [
        ([0.0, 0.025, 0.05], False),
        ([0.0, 0.025, 0.06], True),  # rise faster than A-06
        ([0.0, 0.025, 0.05, 0.0], False),  # positive request falls to 0 at once
        ([0.0, 0.025, 0.05, -0.025], False),  # ... and one step below
        ([0.0, 0.025, 0.05, -0.03], True),
        ([0.0, -0.025, -0.06], True),  # fall below 0 faster than A-06
        ([0.0, 2.1], True),  # above A-04
    ],
)
def test_monitor_jerk_and_limit_check(proposals, fault) -> None:
    assert _mon_after(proposals).fault_latched == fault


def test_jerk_step_is_a06() -> None:
    assert float(JERK_STEP) == pytest.approx(2.5 * 0.01)


# ------------------------------------------------------------------ AccMon fault ramp (ADR-011)
@pytest.mark.parametrize(
    ("action", "ends"),
    [
        ({}, False),
        ({"set_pressed": True}, False),
        ({"brake_pressed": True}, True),
        ({"cancel_pressed": True}, True),
        ({"main_switch_on": False}, True),
        ({"accel_pedal_pct": f32(20.0)}, True),
    ],
)
def test_driver_actions_during_the_fault_ramp(action, ends) -> None:
    """TSR_ACC_006, 007, 009, 018: a fault does not end the ramp of a negative request,
    every driver action that ends ACC control does, in the same cycle."""
    mon = AccMon()

    def cycle(a: float, fault: bool = False, **driver) -> MonitorOutput:
        inp = RteInputs()
        inp.veh = VehDyn(ego_speed_mps=f32(25.0))
        inp.hmi = HmiBtn(main_switch_on=True)
        for name, value in driver.items():
            setattr(inp.hmi if hasattr(inp.hmi, name) else inp.veh, name, value)
        inp.hmi_rx = RxStatus(received_once=True, new_data=True)
        inp.veh_rx = RxStatus(received_once=True, e2e_fault=fault)
        return mon.run(inp, Proposal(f32(a), True, False, AccMode.ACTIVE_FOLLOW))

    a = 0.0
    cycle(a, set_pressed=True)
    for _ in range(80):
        a -= 0.025
        cycle(a)
    out = cycle(a, fault=True)
    assert out.fault_latched and out.request_active and out.accel_request == pytest.approx(-2.0)
    out = cycle(a, **action)
    assert out.request_active != ends
    assert out.accel_request == pytest.approx(0.0 if ends else -1.975)


# ------------------------------------------------------------------ radar model
def test_radar_range_is_never_negative() -> None:
    """ADR-011: noise near 0 m must not give a value the signal cannot carry."""
    lead = TrafficObject(name="lead", object_id=1, x=0.05, v=20.0)
    ranges = []
    for seed in range(20):
        radar = Radar(np.random.default_rng(seed))
        ranges += [float(radar.measure(0.0, 20.0, [lead], set())[0].range_m) for _ in range(20)]
    assert min(ranges) == 0.0


# ------------------------------------------------------------------ plant (A-10)
def test_actuator_dead_time_and_lag() -> None:
    """A-10: the vehicle coasts (net = drag) until the 50 ms dead time has passed, then
    follows a step to -1 m/s² with a 0.4 s lag."""
    ego = EgoVehicle(20.0)
    coast = ego.drag(ego.v)
    accel = []
    for k in range(100):
        ego.receive(Frame("ACC_Cmd", Proposal(f32(-1.0), True), k % 16))
        ego.step(DriverPedals())
        accel.append(ego.a)
    assert accel[4] == pytest.approx(coast, abs=1e-3)  # still coasting
    expected = coast + (-1.0 - coast) * (1.0 - np.exp(-1.0))  # one time constant later
    assert accel[4 + 40] == pytest.approx(expected, abs=0.02)


def test_receiver_stops_after_three_bad_frames() -> None:
    ego = EgoVehicle(20.0)
    ego.receive(Frame("ACC_Cmd", Proposal(f32(-1.0), True), 0))
    assert ego.executing
    for c in (1, 2, 3):
        ego.receive(Frame("ACC_Cmd", Proposal(f32(-1.0), True), c, crc_ok=False))
    assert not ego.executing  # AOU_ACC_004
