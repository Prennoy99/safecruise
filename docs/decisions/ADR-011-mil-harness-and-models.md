# ADR-011 — MIL harness, models and interpretations of the TSR text

- **Status:** accepted
- **Date:** 2026-12-26 (proposed and accepted)
- **Decided by:** pb
- **Relates to:** brief §7.1, §7.2, §7.4; [ADR-000](ADR-000-project-setup.md) D-03, D-12 to
  D-16, D-18, D-22; [ADR-006](ADR-006-asil-decomposition.md);
  [ADR-010](ADR-010-mil-experiments-before-the-run.md);
  [ADR-013](ADR-013-mil-findings-block-and-slow-faults.md); docs `04`, `05`,
  `08_verification_plan`

## Context

The MIL runs the Python reference controller against simulated vehicle, traffic and
sensors. Several choices in it are not fixed by the requirements, and some requirement
texts had to be interpreted to be executable. The results of M4 and the C code of M5
depend on these choices, so they are recorded here.

## Options

**Modelling of E2E before the CAN database exists (M5)**

1. **Check-result level (chosen).** A frame carries its signals as values, a 4-bit alive
   counter and a "CRC correct" flag. The counter and error logic of D-15 runs for real; the
   CRC-8 itself does not.
2. A provisional DBC with packing and a real CRC-8. Closer to the ECU, but the layout would
   be thrown away in M5, and packing errors would be mixed with errors of the concept.

**Sensor errors**

1. **Bounded: a constant bias per run plus uniform noise (chosen).** Always stays inside
   the accuracy of `AOU_ACC_007` and `AOU_ACC_010`, so a fault in a run without an injected
   fault is a defect of the concept or the controller.
2. Gaussian noise, as in brief §7.1. It has no bound, so a run can leave the assumed
   accuracy by chance and trip a plausibility check that is working correctly.

**Time base:** 10 ms lockstep, given by brief §7.4. No alternative was considered.

## Decision

### Harness

- One tick is 10 ms: sensors, message faults, E2E check, `Hmi` → `TgtSel` → `AccCtrl` →
  `AccMon`, `ACC_Cmd`, plant and traffic. `VEH_Dyn` and `ACC_Cmd` are sent every tick,
  `HMI_Btn` every 2, `RDR_Obj1..4` every 5.
- Runs are deterministic: each scenario fixes the seed of its sensor noise. The tests repeat
  every scenario with five other seeds. The experiments of ADR-010 run without
  sensor errors.
- Each tick records the true state, the full RTE input vector (D-22) and the outputs.
- The simulated world runs in float64, the controller in float32 (D-12).
- A corrupted frame counts as the next counter value, so one corrupted frame costs one
  discarded frame, not two.
- The driver is a script and does not react by itself. In `S04_WEAK_BRAKES` and
  `S10_LOW_SPEED` it brakes after the takeover request. Without that, both runs ended in a
  contact with the lead long after the ACC had handed over, which says nothing about the
  ACC. `S04_WEAK_BRAKES` uses the reaction of ADR-008, 6 m/s² about 1.5 s after the
  takeover request: at 30 % brake effect, 3 m/s² would not avoid the contact. The lowest
  distance is reported in both runs without a pass criterion.

### Models

| Model | Choice | Source |
|---|---|---|
| Actuator | 50 ms dead time, 0.4 s first-order lag; −8 to +3 m/s² capability | A-10, ADR-003 |
| Resistances | Rolling (0.012) and air (c_d·A 0.65 m², 1500 kg); compensated while a request is executed, road grade not compensated | design values |
| `ACC_Cmd` receiver | Discards bad frames, stops executing after 3 in a row | `AOU_ACC_004`, `AOU_ACC_005` |
| Brake lights | On with the driver's brake or an executed negative request, after the dead time | `AOU_ACC_011` |
| Radar | 150 m, 4 objects, moving objects only, no detection delay | A-08, `AOU_ACC_008`, `AOU_ACC_009` |
| Radar errors | Bias ±0.2 m, ±0.03 m/s, ±0.2 m lateral; noise ±0.1 m, ±0.03 m/s, ±0.05 m | inside `AOU_ACC_010` |
| `VEH_Dyn` errors | Bias ±0.5 km/h, ±0.1 m/s²; noise ±0.05 km/h, ±0.05 m/s² | inside `AOU_ACC_007` |

### Design values of the controller

None of these is a safety value.

| Value | Choice | Reason |
|---|---|---|
| Target kept while within | ±2.0 m | Hysteresis on the ±1.8 m of `SYS_ACC_027` |
| Lost target held for | 150 ms (3 radar cycles) | One dropout does not make the controller accelerate |
| TOR at the deceleration limit | at least 1 s | A short peak still gives a readable display |
| Signal ranges for the plausibility check | speed 0–250 km/h, acceleration ±15 m/s², range 0–250 m, range rate ±100 m/s, lateral ±20 m | Placeholders until the DBC (M5) |

### Interpretations of the requirement text

1. **Timeout** (`TSR_ACC_012`, "older than 3 cycles"): the fault latches in the cycle in
   which the third message in a row is missing, i.e. at an age of 3 message cycles. This
   matches "missing for 3 consecutive cycles" in `FSR_ACC_009`.
2. **Deceleration check** (`TSR_ACC_014`): the expected response starts from the measured
   acceleration when a request starts, because the requirement gives no initial value.
3. **Negative request at a fault** (`TSR_ACC_018`): the request of the previous cycle is
   sent once more in the cycle of the fault, then rises by 0.025 m/s² per cycle. The brake
   pedal, CANCEL, main switch off and the accelerator end the ramp at once (`TSR_ACC_006`,
   `TSR_ACC_007`, `TSR_ACC_009`).
4. **Speed consistency** (`FSR_ACC_010`): the 1 s window restarts after a missed message.
5. **Press of SET or RESUME** (`TSR_ACC_006`): the monitor counts a change from released to
   pressed, not the level. A button held through a brake pedal press does not enable a
   request again.
6. **End of the takeover request**: no requirement says when the request of `SYS_ACC_013` and
   `SYS_ACC_014` ends. It stays until the driver acts (brake pedal, accelerator above 5 %,
   CANCEL or main switch off) or the ACC is active again.

### Changed requirements: the ramp after a fault

`TSR_ACC_006` allowed the request active flag "only while" SET or RESUME came later than the
latched fault. `TSR_ACC_018` keeps the flag set after a fault until the negative request has
ramped to 0 m/s². Both could not hold in the cycles of the ramp. `FSR_ACC_005` and
`FSR_ACC_015` had the same conflict one level up.

The ramp stays: the safe state of `SG_ACC_002` requires it, because the driver may still
need the braking. `FSR_ACC_005` and `TSR_ACC_006` now say that a fault does not end the ramp.
The exception names the fault only. A wider wording ("except while the request ramps after a
fault") would also have allowed the ramp to go on after main switch off.

### Defects found while checking this ADR

1. **Main switch off did not end the ramp.** The monitor ended it on the brake pedal, CANCEL
   and the accelerator, but not on main switch off, so braking could go on for up to 1.4 s
   (`TSR_ACC_006`). Corrected in `AccMon`.
2. **False fault close to another vehicle.** Within centimetres of a vehicle, the noise made the simulated radar report a negative
   range, and the plausibility check of `FSR_ACC_010` latched a fault. The check is right: a
   range signal cannot be negative. The radar model now reports at least 0 m, as the
   ego-speed signal already did. With one noise seed per scenario this did not show; with
   five other seeds, 4 of 95 runs without an injected fault had the false fault: one while
   passing a vehicle in the next lane, three at the contact in `S10_LOW_SPEED`.
   `tests/mil/test_robustness.py` now repeats these runs.

## Consequences

- **What MIL does not show:** the CRC-8, signal packing and scaling, the generated RTE, the
  scheduler, and the transmission of `ACC_Status`. The requirements concerned are listed in
  `08_verification_plan` and are verified in M5 and M6.
- **Optimistic radar:** objects are reported without delay, while `AOU_ACC_008` allows 3
  radar cycles. Detection times measured in MIL do not include that delay.
- **Shared code:** controller and monitor call the same Python function for the block
  condition, so MIL cannot show their independence (ADR-006). In C each has its own copy.
- The M5 code takes over the interpretations and design values above. A different choice
  there would show up in the back-to-back test.
- `FSR_ACC_005` and `TSR_ACC_006` went back to `draft`; pb approved the new texts on
  2026-12-26.
- The end of the takeover request (interpretation 6) becomes a software requirement in M5.
- The CAN database (M5) must define the radar range as a signal that cannot be negative.
- The noise differs from the Gaussian noise named in brief §7.1.
