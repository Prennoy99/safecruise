"""One 10 ms cycle of the ECU software in the order of ADR-000 D-14.

COM receive and the E2E check happen in the harness (``sim.harness.messages``), which
hands over the RTE input vector. Then: Hmi → TgtSel → AccCtrl → AccMon. RTE ports are
static buffers with same-cycle propagation, so values written later in the cycle (the
mode of AccCtrl for Hmi, the latched fault of AccMon for AccCtrl) are read in the next
cycle.
"""

from __future__ import annotations

from collections.abc import Callable

from sim.mil_controller.accctrl import AccCtrl
from sim.mil_controller.accmon import AccMon
from sim.mil_controller.hmi import Hmi
from sim.mil_controller.params import AccMode
from sim.mil_controller.rte import EcuOutputs, MonitorOutput, Proposal, RteInputs
from sim.mil_controller.tgtsel import TgtSel

RUN_ORDER = ("Hmi", "TgtSel", "AccCtrl", "AccMon")

# A fault injected into the doer (scenario 14, ADR-010 Experiment B): maps the proposal of
# AccCtrl to the faulty proposal that AccMon reads.
ProposalFault = Callable[[Proposal], Proposal]
# A fault at the ECU output with the monitor bypassed (ADR-010 Experiment A).
OutputFault = Callable[[MonitorOutput], MonitorOutput]


class Ecu:
    def __init__(self) -> None:
        self.hmi = Hmi()
        self.tgtsel = TgtSel()
        self.accctrl = AccCtrl()
        self.accmon = AccMon()
        self._mode_buffer = AccMode.OFF  # ModePort, written by AccCtrl
        self._fault_buffer = False  # MonitorFaultPort, written by AccMon

    def step(
        self,
        inp: RteInputs,
        proposal_fault: ProposalFault | None = None,
        output_fault: OutputFault | None = None,
    ) -> EcuOutputs:
        drv = self.hmi.run(inp.hmi, inp.hmi_rx, inp.veh.ego_speed_mps, self._mode_buffer)
        tgt = self.tgtsel.run(inp.rdr, inp.rdr_rx)
        prop = self.accctrl.run(inp, drv, tgt, self._fault_buffer)
        self._mode_buffer = prop.mode
        if proposal_fault is not None:
            prop = proposal_fault(prop)
        cmd = self.accmon.run(inp, prop)
        self._fault_buffer = cmd.fault_latched
        if output_fault is not None:
            cmd = output_fault(cmd)
        mon = self.accmon
        return EcuOutputs(
            cmd=cmd,
            set_speed_kmh=drv.set_speed_kmh,
            time_gap_s=drv.time_gap_s,
            target_detected=tgt.detected,
            proposal=prop,
            target=tgt,
            driver=drv,
            monitor={
                "record": mon.record,
                "blocked": mon.blocked,
                "tor_fault": mon.tor_fault,
                "fault_reason": ";".join(mon.fault_reasons) if mon.fault_latched else "",
            },
        )
