# ADR-013 — MIL findings: the block against the jerk limit, and faults that develop slowly

- **Status:** accepted
- **Date:** 2026-10-19 (proposed and accepted)
- **Decided by:** pb
- **Relates to:** [ADR-006](ADR-006-asil-decomposition.md), [ADR-008](ADR-008-acceleration-block-condition.md),
  [ADR-010](ADR-010-mil-experiments-before-the-run.md); docs `03` (`SYS_ACC_031`), `04`
  (`FSR_ACC_001`), `05` (`TSR_ACC_001`, `TSR_ACC_002`, rules of the TSC, time budget)

## Context

The first MIL runs of M4 found two problems in the approved safety concept. Neither is a
defect of the MIL code.

**Finding 1: a healthy controller trips the monitor.** `TSR_ACC_004` requires the
controller to propose no positive request while the block of `FSR_ACC_002` holds.
`TSR_ACC_001` limits the change of the proposal to 0.025 m/s² per cycle. When the block
starts while the controller accelerates, it cannot meet both: it can lower its request
by only 0.025 m/s² per cycle, and `TSR_ACC_005` makes the monitor latch a fault in the
first cycle. The rule in `05` that "a healthy controller never trips `TSR_ACC_005`" does
not hold. In the MIL run of `S09_BRAKE` (RESUME behind a slower lead), the controller was
accelerating at +0.36 m/s² when the slower lead reached the block condition (time
headway 2.5 s while closing at 1.6 m/s), and the monitor latched "acceleration against
block" in a fault-free run. A cut-in while accelerating gives the same result.
`tests/mil/test_findings.py` reproduces it with the change below switched off.

**Finding 2: a fault at the jerk limit is detected later than the FTTI budget.**
Scenario 14 (`S14_MONITOR_RAMP`) forces the controller's proposal up to +2 m/s² at the
jerk limit. The limit and jerk checks cannot see it, so only the block detects it, once
the closing speed exceeds 0.5 m/s: 1000 ms after the fault. With the 450 ms actuator
convention of the time budget that is 1450 ms, above the 1000 ms FTTI, so criterion (a)
of ADR-010 fails. Criterion (b) passes: the lowest time headway in the run is 1.07 s,
far from the 0.5 s hazard criterion. The step fault of the brief (`S14_MONITOR_STEP`) is
caught by the jerk check in the cycle of the step and passes (a). The time budget in `05`
counts the block row "10 ms after the block condition holds", which hides the time until
the condition holds.

## Options

**Finding 1**
1. **A positive request may fall to 0 m/s² at once (chosen).** Exempt such a fall from the
   jerk limit (`TSR_ACC_001`, `SYS_ACC_031`) and from the monitor's jerk check
   (`TSR_ACC_002`, `FSR_ACC_001`). `TSR_ACC_005` stays as strict as before.
2. Relax `TSR_ACC_005`: fault only if a positive proposal does not fall at the jerk limit.
   The vehicle stays safe (the monitor sends at most 0 m/s² under `TSR_ACC_003`), but a
   faulty controller that ramps down slowly is not detected, and the sent request still
   steps to 0 m/s².
3. The controller anticipates the block with a wider condition of its own. Does not work
   for a cut-in, where the block starts at once.

**Finding 2**
1. **Judge such a fault against its own time to hazard (chosen).** Detection and reaction
   (plus the actuator) must be shorter than the time from the same fault to the hazard
   criterion with the monitor bypassed.
2. Lower the closing-speed threshold of ADR-008 (0.5 m/s). It was chosen as five times the
   range-rate error so that the block does not flicker in steady following; lowering it
   costs availability.
3. Keep ADR-010 (a) for all faults and record the ramp as a known limitation.

## Decision

**1. A positive request may fall to 0 m/s² at once.**
- `FSR_ACC_001`: a change faster than 2.5 m/s³ is a fault "other than by a fall of a
  positive request to 0 m/s²".
- `TSR_ACC_001`: the controller limits its change to 0.025 m/s² per cycle, "except that a
  positive request may fall to 0 m/s² in one cycle". The MIL controller uses the exception
  only in the cycles in which the block holds; elsewhere the comfort limit applies.
- `TSR_ACC_002`: the monitor latches a fault if the proposal is more than 0.026 m/s²
  above the previous one, or more than 0.026 m/s² below the lower of the previous one and
  0 m/s².
- `SYS_ACC_031`: the same exception for the comfort limit.

The reasoning is that of the approved safe state of `SG_ACC_001`: cutting a positive
request at once is harmless, like releasing the throttle. A fall below 0 m/s² stays
limited, so the deceleration side (`SG_ACC_002`) is unchanged.

**2. A fault that rises at the jerk limit is judged against its own time to hazard.**
- The worst-case fault of `SG_ACC_001` stays the +3.0 m/s² step of ADR-010 Experiment A.
  Its time to hazard defines the FTTI (1000 ms assumed, 3520 ms measured), and the step
  fault of scenario 14 meets criterion (a) of ADR-010.
- For `S14_MONITOR_RAMP`, the ECU reaction plus 450 ms must be shorter than the time to
  hazard of the same ramp fault with the monitor bypassed (`EXP_A_RAMP_2MPS2`, set-up of
  Experiment A). Measured: 1450 ms against 4710 ms. Criterion (a) is still reported for
  this run, and still fails.
- The time budget in `05` notes that the block row starts when the block condition holds.

## Consequences

- `FSR_ACC_001`, `TSR_ACC_001` and `TSR_ACC_002` go back to `draft` and need pb's
  approval again before M4 closes; `SYS_ACC_031` (QM) stays `draft`.
- The MIL controller and monitor implement the new rule; the KPIs for the request jerk
  do not count a fall of a positive request to 0 m/s². M5 implements the same in C.
- `tests/mil/test_findings.py` keeps both findings reproducible.
- The cross-run check of decision 2 is `sim/kpi/derived.py`; it needs the experiment runs,
  so the MIL job runs the experiments too.
- Limitation: decision 2 relies on the monitor-off run of the same fault. Faults that rise
  even more slowly are detected later but also reach the hazard later; no fault profile
  other than the step and the jerk-limit ramp is run.
