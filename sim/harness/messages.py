"""Message layer of the MIL: frames, alive counters and the receive side of E2E and RTE.

Until the CAN database exists (M5), a frame carries its signals as values, a 4-bit alive
counter and a ``crc_ok`` flag in place of a CRC-8 over a packed payload; the fault injector
clears the flag to model a corrupted frame (ADR-011). The receive logic is that of
ADR-000 D-15 and TSR_ACC_010 / TSR_ACC_011:

- a frame with a bad CRC, or a counter that repeats (frozen) or advances by more than one
  (skipped), is discarded and the last valid signals are held; a frame with a bad CRC
  counts as the next counter value, a lost frame shows as a skipped counter;
- N_E2E = 3 consecutive bad frames set the E2E fault of that message; a valid frame
  clears the error count;
- the RTE keeps per message a "received at least once" flag, the age in 10 ms cycles
  since the last valid frame, and a new-data flag for the cycle of a valid frame.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from sim.mil_controller.params import N_E2E
from sim.mil_controller.rte import RxStatus

COUNTER_MOD = 16


@dataclass
class Frame:
    name: str
    signals: Any
    counter: int
    crc_ok: bool = True


class Transmitter:
    """Sender side: advances the alive counter by one per frame."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._counter = COUNTER_MOD - 1

    def send(self, signals: Any, advance: bool = True) -> Frame:
        if advance:
            self._counter = (self._counter + 1) % COUNTER_MOD
        return Frame(self.name, copy.copy(signals), self._counter)


class Receiver:
    """Receive side of one message: E2E check, held signals and RxStatus."""

    def __init__(self, name: str, initial: Any) -> None:
        self.name = name
        self.signals = initial
        self.status = RxStatus()
        self._last_counter: int | None = None
        self._errors = 0

    def receive(self, frame: Frame | None) -> None:
        s = self.status
        s.new_data = False
        if s.received_once:
            s.age_cycles += 1
        if frame is None:
            return
        ok = False
        if frame.crc_ok:
            ok = self._last_counter is None or (
                (frame.counter - self._last_counter) % COUNTER_MOD == 1
            )
            self._last_counter = frame.counter
        elif self._last_counter is not None:
            # The counter of a corrupted frame cannot be read; it is taken as the next one,
            # so that one corrupted frame costs one discarded frame, not two.
            self._last_counter = (self._last_counter + 1) % COUNTER_MOD
        if ok:
            self.signals = frame.signals
            s.received_once = True
            s.age_cycles = 0
            s.new_data = True
            self._errors = 0
            s.e2e_fault = False
        else:
            self._errors += 1
            if self._errors >= N_E2E:
                s.e2e_fault = True

    def snapshot(self) -> RxStatus:
        return copy.copy(self.status)
