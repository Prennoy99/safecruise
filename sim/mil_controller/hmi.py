"""Hmi: debounced driver inputs, set speed and time gap (SYS_ACC_019, 020, 025, 026).

QM component (brief §5.1). Reads ``HMI_Btn`` and the mode that AccCtrl wrote in the
previous cycle (ModePort, D-14).
"""

from __future__ import annotations

import numpy as np

from sim.mil_controller.params import (
    DEBOUNCE_MESSAGES,
    ENGAGED_MODES,
    KMH,
    SET_SPEED_MAX_KMH,
    SET_SPEED_MIN_KMH,
    SET_SPEED_STEP_KMH,
    TIME_GAP_DEFAULT_INDEX,
    TIME_GAPS_S,
    AccMode,
    f32,
)
from sim.mil_controller.rte import DriverInput, HmiBtn, RxStatus

_BUTTONS = ("set", "resume", "cancel", "gap_plus", "gap_minus")


class Hmi:
    def __init__(self) -> None:
        self._count = dict.fromkeys(_BUTTONS, 0)
        self._main_count = 0
        self._main_on = False
        self._set_speed_kmh = f32(0.0)
        self._set_speed_stored = False
        self._gap_index = TIME_GAP_DEFAULT_INDEX

    def run(
        self, btn: HmiBtn, rx: RxStatus, ego_speed_mps: np.float32, prev_mode: AccMode
    ) -> DriverInput:
        events = dict.fromkeys(_BUTTONS, False)
        if rx.new_data:
            # SYS_ACC_019: a press counts after 2 consecutive messages with the button
            # pressed that follow a released state; holding does not repeat it.
            for name in _BUTTONS:
                pressed = getattr(btn, f"{name}_pressed")
                if not pressed:
                    self._count[name] = 0
                elif self._count[name] < DEBOUNCE_MESSAGES:
                    self._count[name] += 1
                    events[name] = self._count[name] == DEBOUNCE_MESSAGES
            # The main switch is a level, debounced the same way.
            if btn.main_switch_on != self._main_on:
                self._main_count += 1
                if self._main_count >= DEBOUNCE_MESSAGES:
                    self._main_on = btn.main_switch_on
                    self._main_count = 0
                    if self._main_on:
                        self._gap_index = TIME_GAP_DEFAULT_INDEX  # SYS_ACC_020
                    else:
                        self._set_speed_stored = False  # SYS_ACC_006 note
            else:
                self._main_count = 0

        if self._main_on:
            engaged = prev_mode in ENGAGED_MODES
            if events["set"]:
                if engaged:  # SYS_ACC_025
                    self._set_speed_kmh = max(
                        SET_SPEED_MIN_KMH, self._set_speed_kmh - SET_SPEED_STEP_KMH
                    )
                elif prev_mode == AccMode.STANDBY:  # SYS_ACC_004, D-11: clamp to 30-150 km/h
                    v_kmh = f32(ego_speed_mps * KMH)
                    self._set_speed_kmh = min(SET_SPEED_MAX_KMH, max(SET_SPEED_MIN_KMH, v_kmh))
                    self._set_speed_stored = True
            if events["resume"] and engaged and self._set_speed_stored:  # SYS_ACC_026
                self._set_speed_kmh = min(
                    SET_SPEED_MAX_KMH, self._set_speed_kmh + SET_SPEED_STEP_KMH
                )
            if events["gap_plus"]:
                self._gap_index = min(len(TIME_GAPS_S) - 1, self._gap_index + 1)
            if events["gap_minus"]:
                self._gap_index = max(0, self._gap_index - 1)

        return DriverInput(
            main_switch_on=self._main_on,
            set_event=self._main_on and events["set"],
            resume_event=self._main_on and events["resume"],
            cancel_event=events["cancel"],
            set_speed_kmh=self._set_speed_kmh,
            set_speed_stored=self._set_speed_stored,
            time_gap_s=TIME_GAPS_S[self._gap_index],
        )
