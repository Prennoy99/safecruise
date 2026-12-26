# SafeCruise

An Adaptive Cruise Control taken through the automotive V-model: from the hazard analysis
through traceable requirements and a SysML v2 architecture to simulation tests.

[![CI](https://github.com/Prennoy99/safecruise/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Prennoy99/safecruise/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/Prennoy99/safecruise?color=blue)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![SysML v2](https://img.shields.io/badge/SysML-v2-5C6BC0)
[![Docs](https://img.shields.io/badge/docs-online-2E7D32)](https://prennoy99.github.io/safecruise/)

> **In progress.** The simulation (MIL) of a Python reference controller is done. The C code
> and its tests are not written yet. All results come from a model, not from a vehicle.

![Left: after a car cuts in at 23 m, the distance grows to the desired 43 m. Right: after a controller fault, the monitor keeps the time headway above 1 s; without the monitor it falls below the hazard criterion of 0.5 s after 4.7 s.](docs/img/mil_overview.png)

*Drawn by [tools/readme_figure.py](tools/readme_figure.py) from simulation runs of this
repository. Right: the controller is forced to accelerate toward the car ahead; an
independent monitor detects it and cuts the request.*

ISO 26262 and Automotive SPICE work products are **applied concepts**, used as learning
practice. This project is not compliant, certified or assessed.

## Contents

- [What is in here](#what-is-in-here)
- [How it works](#how-it-works)
- [From hazard to test](#from-hazard-to-test)
- [Results so far](#results-so-far)
- [Status](#status)
- [Run it](#run-it)
- [Repository layout](#repository-layout)
- [Non-goals](#non-goals)

## What is in here

- **Safety concept:** a hazard analysis with 19 hazardous events, four safety goals, and the
  functional and technical safety concepts derived from them.
- **Requirements as code:** requirements in EARS sentence patterns, kept in sphinx-needs. CI
  fails on a broken trace link, a vague word or a missing unit.
- **Architecture model:** SysML v2 text files, checked in CI against the requirements.
- **Simulation:** vehicle, traffic, sensor and message models with fault injection, and
  scenarios whose pass criteria name the requirements they verify.
- **Decisions:** every non-trivial choice is recorded in [docs/decisions/](docs/decisions/).

Browse it all at **https://prennoy99.github.io/safecruise/**.

## How it works

```mermaid
flowchart LR
    radar["Radar"] --> e2e
    veh["Speed and pedals"] --> e2e
    btn["Driver buttons"] --> e2e
    subgraph ecu ["ACC software, 10 ms cycle"]
        e2e["E2E message check"] --> hmi["Hmi: buttons"]
        hmi --> tgt["TgtSel: car to follow"]
        tgt --> ctrl["AccCtrl: controller"]
        ctrl -->|"proposed request"| mon["AccMon: monitor"]
        e2e -->|"raw inputs"| mon
    end
    mon -->|"request, takeover request"| act["Powertrain, brakes, cluster"]
```

The controller only *proposes* an acceleration. An independent monitor checks each proposal
against the raw inputs. It is the only part that can send a request to the vehicle. On a
fault it brings the ACC to the safe state and asks the driver to take over.

## From hazard to test

One chain through the database, for a controller that suddenly accelerates:

| Step | ID | In short |
|---|---|---|
| Safety goal | `SG_ACC_001` | Avoid unintended or excessive acceleration (ASIL B, 1000 ms) |
| Functional safety requirement | `FSR_ACC_004` | Report a fault if the controller proposes acceleration while it is blocked |
| Technical safety requirement | `TSR_ACC_005` | The monitor latches that fault |
| Test case | `TC_MIL_014` | Force the controller to accelerate toward a close vehicle |

## Results so far

From the MIL runs of commit `369e1a2`. "Limit" is what had to be met.

| Question | Measured | Limit |
|---|---|---|
| Test scenarios and experiments passed | 39 of 39 runs | all |
| Unintended +3 m/s², no monitor: time until the headway falls below 0.5 s | 3520 ms | at least 1000 ms |
| Slow controller fault: monitor reaction plus 450 ms for the actuator | 1450 ms | below 4710 ms, the time to the hazard without the monitor |
| Unintended braking to standstill: closest distance of a following car | 11.4 m | above 0 m |

The slow fault takes longer than the 1000 ms assumed for a sudden one, and is judged
against its own time to the hazard. The reasoning is in
[ADR-013](docs/decisions/ADR-013-mil-findings-block-and-slow-faults.md). What the
simulation cannot show is listed in
[ADR-011](docs/decisions/ADR-011-mil-harness-and-models.md).

## Status

| Milestone | Content | Status |
|---|---|---|
| M0 | Toolchain image, CI, feasibility spikes | done |
| M1 | Item definition, hazard analysis, safety goals | done |
| M2 | Requirements and safety concepts | done |
| M3 | SysML v2 architecture | done |
| M4 | Simulation (MIL), scenarios, experiments | done |
| M5 | Software requirements and C99 code | next |
| M6 | C code against the simulation (SIL), fault injection | planned |
| M7 | Verification report, safety case | planned |
| M8 | Microcontroller in the loop | optional |

Details are in [PLAN.md](PLAN.md).

## Run it

You need Docker and Git. The image holds every tool, is about 3 GB, and is the one CI uses.

1. Get the code and build the image:

   ```sh
   git clone https://github.com/Prennoy99/safecruise.git
   cd safecruise
   docker build --network=host -t safecruise-dev .
   ```

2. Open a shell in it. The following steps run in this shell:

   ```sh
   docker run --rm -it -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/work -w /work safecruise-dev bash
   ```

3. Run one scenario. This one forces the controller to accelerate toward a close vehicle:

   ```sh
   python -m sim.harness.cli --only S14_MONITOR_STEP --out build/demo
   ```

   ```text
   [PASS] S14_MONITOR_STEP (5 criteria)
          [pass] ECU reaction (to request <= 0 and inactive) plus 450 ms actuator within the FTTI of 1000 ms: 0 ms
          [pass] hazard criterion of ADR-010 (time headway < 0.5 s) never reached: holds
          [pass] FAULT and TOR in the cycle of the fault: holds
          [pass] no fault before the injected fault: holds
          [pass] detected by the jerk check in the cycle of the step: 0 ms
   MIL: 1 runs, 0 failed
   ```

   The first value is the reaction of the software alone; the limit leaves room for the 450 ms
   of the actuator. The plot is in `build/demo/plots/`.

4. Run all tests:

   ```sh
   cmake --preset gcc14 && cmake --build --preset gcc14 && ctest --preset gcc14
   pytest
   ```

5. Build the documentation with the results of all runs, then open
   `build/docs/html/index.html`:

   ```sh
   python -m sim.harness.cli --experiments
   sphinx-build -b needs -W docs build/docs/needs
   python tools/sysml_check.py build/docs/needs/needs.json --views build/sysml/views
   sphinx-build -b html -W docs build/docs/html
   ```

## Repository layout

| Path | Contents |
|---|---|
| `docs/` | Requirements database, work products and decision records |
| `model/sysml/` | SysML v2 model |
| `sim/` | Vehicle, traffic and sensor models, reference controller, scenarios |
| `swc/`, `rte/`, `bsw/`, `platform/`, `can/` | C code and CAN database (from M5) |
| `tests/` | Unit, simulation and tooling tests |
| `tools/` | Requirement, trace and model checks |

## Non-goals

Each of these rules out a claim that could otherwise be assumed.

1. **No certification, no assessment.** No confirmation review, audit or assessment has
   taken place.
2. **No real vehicle, no real sensor.** Radar, powertrain and brakes are simulated.
3. **No AUTOSAR toolchain.** No commercial AUTOSAR tools, RTE generator or ARXML authoring
   tool. The architecture is AUTOSAR-Classic-*style*.
4. **No commercial tools.** No Simulink, DOORS, Polarion, Cameo, Enterprise Architect or
   CANoe. Free equivalents are used instead.
5. **Limited feature scope.** No stop & go (activation from 30 km/h), no lateral control,
   straight roads only, no AEB, no camera fusion. Like classic ACC, it does not react to
   stationary objects it has not tracked as moving; this is a known limitation.
6. **No string stability or platooning.** A single ego vehicle.
7. **No RTOS.** A simple cyclic scheduler on host and microcontroller.
8. **No hard real-time claims.** SIL runs in lockstep simulated time. HIL-lite, if built,
   runs in soft real time on a PC and its measured jitter is published.
9. **No reproduced standard text.** Standards are referred to by name and clause only. All
   numeric values are project assumptions (`A-xx`).

## License

[MIT](LICENSE)
