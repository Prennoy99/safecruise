# ADR-012 — Gains of the control law and the gap tolerance of SYS_ACC_028

- **Status:** accepted
- **Date:** 2026-12-26 (proposed and accepted)
- **Decided by:** pb
- **Relates to:** brief §5.3; [ADR-011](ADR-011-mil-harness-and-models.md); docs `03`
  (`SYS_ACC_023`, `SYS_ACC_028`), `08_verification_plan`

## Context

The control law of brief §5.3 has three gains:

- speed control `a_v = K_V · (v_set − v_ego)`;
- gap control `a_d = K_D · (d − d_des) + K_R · (v_lead − v_ego)`, with
  `d_des = 5 m + t_gap · v_ego`.

The brief leaves their values to MIL tuning. `SYS_ACC_028` also marks its ±10 % tolerance on
the distance as a design value to be confirmed here. The gains are not safety values: the
limits and the block of `AccMon` hold for any gains.

## Method

`python -m sim.harness.tuning` runs every combination of `K_V` (0.2, 0.3, 0.4, 0.6), `K_D`
(0.1, 0.15, 0.2, 0.3) and `K_R` (0.4, 0.7, 1.0), 48 in total, over six runs: `S01_SET_SPEED`,
the three `S02_APPROACH` runs, `S03_SINE_LEAD` and `S04_LEAD_BRAKES`. It writes the full
table to `build/mil/tuning/tuning.md`; the tables below are taken from it.

All 48 combinations meet every pass criterion of the six runs. The gains are therefore a
trade-off between response and comfort, not a question of meeting the requirements.

**Speed control.** `K_V` changes only the first two columns; the gap results move by at most
0.1 in the units of the table. Set speed raised by 10 km/h:

| `K_V` [1/s] | Settles within 1 km/h after [s] | Peak acceleration [m/s²] |
|---|---|---|
| 0.2 | 10.86 | 0.47 |
| 0.3 | 6.98 | 0.67 |
| **0.4** | **5.06** | **0.86** |
| 0.6 | 3.18 | 1.20 |

No combination overshoots the set speed.

**Gap control** at `K_V` = 0.4:

| `K_D` [1/s²] | `K_R` [1/s] | Undershoot of the distance [%] | Approach settles after [s] | Largest error, varying lead [%] | Strongest request [m/s²] |
|---|---|---|---|---|---|
| 0.2 | 0.4 | 10.7 | 17.1 | 5.3 | −2.17 |
| 0.1 | 0.7 | 0.4 | 27.0 | 2.1 | −2.03 |
| **0.2** | **0.7** | **0.3** | **17.3** | **1.8** | **−2.02** |
| 0.3 | 0.7 | 0.3 | 14.6 | 1.5 | −2.28 |
| 0.2 | 1.0 | 0.4 | 22.6 | 3.3 | −2.07 |

## Options

1. **`K_V` = 0.4, `K_D` = 0.2, `K_R` = 0.7 (chosen).** The gentlest braking of the
   candidates that settle the approach in less than 20 s without undershoot.
2. `K_D` = 0.3 instead. Settles the approach 2.7 s earlier and brakes 0.26 m/s² harder. By
   hand calculation (no actuator lag), the gap response is then slightly underdamped at the
   1.0 s gap: damping ratio `(K_D · t_gap + K_R) / (2 · √K_D)` = 0.91, against 1.01 with
   `K_D` = 0.2. Longer gaps are better damped in both cases.
3. `K_V` = 0.6 instead. Reaches a new set speed 1.9 s earlier with 0.34 m/s² more
   acceleration.
4. `K_R` = 0.4 or 1.0. The first lets the distance fall about 11 % below the desired value;
   the second settles later and follows a varying lead less closely.

## Decision

- **Gains:** option 1, the values already used by all MIL runs of M4.
- **Tolerance of `SYS_ACC_028`:** keep ±10 %. The largest steady-state error in the MIL
  scenarios is 0.83 % (`S03_SINE_LEAD`). The tolerance is not tightened, because the
  scenarios use smaller sensor errors than the assumptions allow. By hand calculation, the
  full errors of `AOU_ACC_007` (±1 km/h) and `AOU_ACC_010` (±0.5 m) alone give up to 6.5 % at
  25 km/h and the 1.0 s gap.

## Consequences

- `sim/mil_controller/params.py` is unchanged. M5 uses the same gains in C.
- `SYS_ACC_028` keeps its text; its note "to be confirmed by MIL tuning" is settled.
- Limits of the sweep: one speed step, one approach speed and one noise seed per run, a
  level road, and a nominal actuator. It says nothing about a chain of vehicles, which is a
  non-goal of the project.
- A change of the control law, the actuator model or the spacing policy needs a new sweep.
