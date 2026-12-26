"""Closed-loop MIL run of one scenario in 10 ms lockstep (brief §7.4, ADR-000 D-14, D-22).

Per tick k (time t = k x 10 ms):

1. sensors sample the true state at t; frames that are due are sent (VEH_Dyn every
   10 ms, HMI_Btn every 20 ms, RDR_Obj1..4 every 50 ms) and pass the fault injector;
2. COM receive and the E2E check build the RTE input vector;
3. the ECU runs Hmi → TgtSel → AccCtrl → AccMon;
4. ACC_Cmd is sent to the powertrain and brakes (every 10 ms);
5. plant and traffic advance to t + 10 ms.

The trace records the true state, the RTE input vector and the ECU outputs of each tick.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from sim.fault_injection.faults import FaultInjector
from sim.harness.driver import ScriptedDriver
from sim.harness.messages import Receiver, Transmitter
from sim.harness.scenario import Scenario
from sim.mil_controller.ecu import Ecu
from sim.mil_controller.params import (
    PERIOD_TICKS_HMI,
    PERIOD_TICKS_RDR,
    TGT_LATERAL_M,
)
from sim.mil_controller.rte import N_RADAR, HmiBtn, RdrObj, RteInputs, VehDyn
from sim.plant.vehicle import EgoVehicle
from sim.sensors.sensors import Radar, VehicleBus, hmi_buttons
from sim.traffic.objects import Follower, TrafficObject

DT = 0.01
STATUS_PERIOD_TICKS = 10  # ACC_Status every 100 ms


@dataclass
class Trace:
    scenario: Scenario
    columns: dict[str, np.ndarray] = field(default_factory=dict)
    fault_onset_s: float | None = None

    def __getitem__(self, name: str) -> np.ndarray:
        return self.columns[name]

    @property
    def t(self) -> np.ndarray:
        return self.columns["t"]


def _in_lane_ahead(ego: EgoVehicle, objects: list[TrafficObject]) -> TrafficObject | None:
    """Nearest in-lane vehicle whose rear is ahead of the ego's rear: after contact the
    distance turns negative instead of the vehicle dropping out of the KPIs."""
    ahead = [o for o in objects if o.x > ego.x - ego.p.length_m and abs(o.lateral) <= TGT_LATERAL_M]
    return min(ahead, key=lambda o: o.x) if ahead else None


def run(scn: Scenario) -> Trace:
    rng = np.random.default_rng(scn.seed)
    ego = EgoVehicle(scn.ego["speed_kmh"] / 3.6)
    objects = [
        TrafficObject(
            name=o["name"],
            object_id=i + 1,
            x=float(o["gap_m"]),
            v=o["speed_kmh"] / 3.6,
            lateral=float(o.get("lateral_m", 0.0)),
            speed_segments=o.get("speed", []),
            lane_moves=o.get("lane", []),
        )
        for i, o in enumerate(scn.objects)
    ]
    follower = None
    if scn.follower:
        f = scn.follower
        follower = Follower(
            x=-ego.p.length_m - f["gap_s"] * ego.v,
            v=ego.v,
            gap_s=f["gap_s"],
            reaction_s=f.get("reaction_s", 1.5),
            decel_mps2=f.get("decel_mps2", 3.5),
            jerk_mps3=f.get("jerk_mps3", 10.0),
        )
    driver = ScriptedDriver(scn.driver)
    faults = FaultInjector(scn.faults, {o.name: o.object_id for o in objects})
    radar = Radar(rng, ideal=scn.ideal_sensors)
    bus = VehicleBus(rng, ideal=scn.ideal_sensors)
    ecu = Ecu()

    names_rdr = [f"RDR_Obj{i + 1}" for i in range(N_RADAR)]
    tx = {n: Transmitter(n) for n in [*names_rdr, "VEH_Dyn", "HMI_Btn", "ACC_Cmd"]}
    rx_rdr = [Receiver(n, RdrObj()) for n in names_rdr]
    rx_veh = Receiver("VEH_Dyn", VehDyn())
    rx_hmi = Receiver("HMI_Btn", HmiBtn())

    rows: dict[str, list] = {}

    def rec(name: str, value) -> None:
        rows.setdefault(name, []).append(value)

    n_ticks = round(scn.duration_s / DT)
    for k in range(n_ticks):
        t = k * DT
        drv = driver.at(t)

        # 1. Sensors and frames.
        frames: dict[str, object] = {}
        radar_cycle = k % PERIOD_TICKS_RDR == 0
        invalid = faults.invalid_objects(k, radar_cycle)
        if radar_cycle:
            for n, obj in zip(
                names_rdr, radar.measure(ego.x, ego.v, objects, invalid), strict=True
            ):
                frames[n] = tx[n].send(obj)
        frames["VEH_Dyn"] = tx["VEH_Dyn"].send(
            bus.measure(ego.v, ego.a_measured, drv.pedals.brake_pressed, drv.pedals.accel_pedal_pct)
        )
        if k % PERIOD_TICKS_HMI == 0:
            frames["HMI_Btn"] = tx["HMI_Btn"].send(hmi_buttons(drv.main_switch_on, drv.pressed))
        for n in list(frames):
            frames[n] = faults.apply(k, frames[n])

        # 2. COM receive, E2E check, RTE status.
        for r in [*rx_rdr, rx_veh, rx_hmi]:
            r.receive(frames.get(r.name))
        inp = RteInputs(
            rdr=[r.signals for r in rx_rdr],
            rdr_rx=[r.snapshot() for r in rx_rdr],
            veh=rx_veh.signals,
            veh_rx=rx_veh.snapshot(),
            hmi=rx_hmi.signals,
            hmi_rx=rx_hmi.snapshot(),
        )

        # 3. ECU.
        out = ecu.step(inp, faults.proposal_fault(k), faults.output_fault(k))

        # 4. ACC_Cmd to the powertrain and brakes.
        cmd_frame = faults.apply(k, tx["ACC_Cmd"].send(out.cmd))
        ego.receive(cmd_frame)

        # Record the state at t (before the plant advances).
        lead = _in_lane_ahead(ego, objects)
        gap = lead.x - ego.x if lead else math.inf
        closing = ego.v - lead.v if lead else 0.0
        rec("t", t)
        rec("ego_speed_kmh", ego.v * 3.6)
        rec("ego_accel", ego.a)
        rec("actuator_accel", ego.a_act)
        rec("gap_m", gap)
        rec("lead_speed_kmh", lead.v * 3.6 if lead else math.nan)
        rec("thw_s", gap / ego.v if lead and ego.v > 0.1 else math.inf)
        rec("ttc_s", gap / closing if lead and closing > 1e-6 else math.inf)
        rec("executing", ego.executing)
        rec("brake_lights", ego.brake_lights)
        rec("follower_gap_m", (ego.x - ego.p.length_m - follower.x) if follower else math.nan)
        rec("follower_speed_kmh", follower.v * 3.6 if follower else math.nan)
        rec("accel_pedal_pct", drv.pedals.accel_pedal_pct)
        rec("brake_pressed", drv.pedals.brake_pressed)
        rec("main_switch", drv.main_switch_on)
        rec("buttons", "+".join(sorted(drv.pressed)))
        rec("mode", int(out.cmd.mode))
        rec("ctrl_mode", int(out.proposal.mode))
        rec("accel_request", float(out.cmd.accel_request))
        rec("request_active", out.cmd.request_active)
        rec("tor", out.cmd.takeover_request)
        rec("fault_latched", out.cmd.fault_latched)
        rec("proposed_request", float(out.proposal.accel_request))
        rec("proposed_active", out.proposal.request_active)
        rec("set_speed_kmh", float(out.set_speed_kmh))
        rec("set_speed_stored", out.driver.set_speed_stored)
        rec("time_gap_s", float(out.time_gap_s))
        rec("target_detected", out.target_detected)
        rec("target_range_m", float(out.target.range_m))
        rec("status_sent", k % STATUS_PERIOD_TICKS == 0)
        for key, value in out.monitor.items():
            rec(f"mon_{key}", value)
        for key, value in inp.flat().items():
            rec(f"in_{key}", float(value) if not isinstance(value, bool) else value)

        # 5. Plant and traffic.
        ego.brake_gain = faults.brake_gain(k)
        ego.step(drv.pedals, scn.grade_pct)
        for o in objects:
            o.step(t)
        if follower:
            follower.step(t + DT, ego.x - ego.p.length_m, ego.v, ego.brake_lights)

    columns = {k: np.asarray(v) for k, v in rows.items()}
    onset = faults.onset_tick * DT if faults.onset_tick is not None else None
    return Trace(scenario=scn, columns=columns, fault_onset_s=onset)
