Verification plan
=================

What is verified at which test level, with which test cases, and what the simulation cannot
show. This version covers the model-in-the-loop (MIL) level. M5 adds the unit tests of the
C code, M6 the software-in-the-loop levels.

Test levels
-----------

.. list-table::
   :header-rows: 1
   :widths: 14 46 28 12

   * - Level
     - Object under test
     - Purpose
     - Milestone
   * - ``mil``
     - Python reference controller with simulated vehicle, traffic and sensors
     - Check the concept, tune the gains, measure the time to hazard
     - M4
   * - Unit
     - Each C component on its own
     - Verify the software requirements
     - M5
   * - SIL-lib
     - C components and RTE, stepped from Python
     - Same scenarios on the real code; back-to-back with MIL
     - M6
   * - SIL-vECU
     - Complete C build with COM, E2E and scheduler over CAN
     - Verify the integration
     - M6

Method
------

- Each scenario is a YAML file in ``sim/scenarios/`` with its initial state, driver inputs,
  injected faults and pass criteria. Each criterion names the requirements it verifies.
- A test case passes if every criterion of all its scenario runs holds. Values marked
  "reported" are measured without a pass criterion.
- Runs are deterministic: 10 ms lockstep and a fixed noise seed per scenario. The models and
  their limits are described in ADR-011, the gains in ADR-012.
- The requirements a test case lists here are exactly those its scenario criteria name;
  ``tests/mil/test_verification_plan.py`` checks this.

MIL test cases
--------------

.. tc:: Set speed and time gap
   :id: TC_MIL_001
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: SYS_ACC_002, SYS_ACC_004, SYS_ACC_020, SYS_ACC_023, SYS_ACC_025, SYS_ACC_026,
      SYS_ACC_030, SYS_ACC_031, TSR_ACC_001

   Free driving. The driver activates, raises the set speed twice, lowers it three times and
   steps through the time gaps. Pass: modes, set speed, time gap, steady-state speed and
   request limits as required.

   Runs: ``S01_SET_SPEED``.

.. tc:: Approach to a slower vehicle
   :id: TC_MIL_002
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: SYS_ACC_008, SYS_ACC_020, SYS_ACC_027, SYS_ACC_028, SYS_ACC_030, SYS_ACC_031,
      TSR_ACC_001, TSR_ACC_004

   The ego at 100 km/h approaches a vehicle at 70 km/h, once per time gap. Pass: the ACC
   switches to following and settles at the desired distance within the request limits.

   Runs: ``S02_APPROACH_GAP10``, ``S02_APPROACH_GAP15``, ``S02_APPROACH_GAP20``.

.. tc:: Following a vehicle with varying speed
   :id: TC_MIL_003
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: SYS_ACC_008, SYS_ACC_028, SYS_ACC_030, SYS_ACC_031

   The lead speed varies by ±10 km/h over 20 s, then stays constant. Pass: the ACC keeps
   following and holds the desired distance once the lead is constant.

   Runs: ``S03_SINE_LEAD``.

.. tc:: Moderate braking of the lead
   :id: TC_MIL_004
   :status: draft
   :level: mil
   :method: requirements-based test, fault injection test
   :verifies: FSR_ACC_011, FSR_ACC_015, FSR_ACC_016, SYS_ACC_008, SYS_ACC_015, SYS_ACC_028,
      SYS_ACC_030, SYS_ACC_031, SYS_ACC_032, TSR_ACC_014, TSR_ACC_018, TSR_ACC_019

   The lead brakes at 2 m/s² from 100 to 60 km/h. Pass: the ACC follows without a takeover
   request. Variant: the brakes deliver only 30 %; pass: the monitor detects the missing
   deceleration and enters the safe state. The driver brakes after the takeover request.

   Runs: ``S04_LEAD_BRAKES``, ``S04_WEAK_BRAKES``.

.. tc:: Hard braking of the lead
   :id: TC_MIL_005
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: FSR_ACC_012, SYS_ACC_030, SYS_ACC_032, TSR_ACC_007, TSR_ACC_015

   The lead brakes at 6 m/s², beyond the authority of the ACC. Pass: the request saturates at
   −3.5 m/s² and the takeover request is raised. Collision avoidance is not a criterion.

   Runs: ``S05_LEAD_HARD_BRAKE``.

.. tc:: Close cut-in
   :id: TC_MIL_006
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: FSR_ACC_002, SYS_ACC_008, SYS_ACC_027, SYS_ACC_028, SYS_ACC_030, TSR_ACC_003,
      TSR_ACC_004

   A vehicle at 90 km/h cuts in 25 m ahead. Pass: it becomes the target, positive requests are
   blocked while the block condition holds, and the desired distance is restored.

   Runs: ``S06_CUT_IN``.

.. tc:: Cut-out
   :id: TC_MIL_007
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: SYS_ACC_008, SYS_ACC_023, SYS_ACC_027, SYS_ACC_028, SYS_ACC_029, SYS_ACC_030,
      SYS_ACC_031, TSR_ACC_003

   The lead leaves the lane. Pass: with a clear lane the ACC returns to the set speed; with a
   slower vehicle ahead it follows that vehicle.

   Runs: ``S07_CUT_OUT_CLEAR``, ``S07_CUT_OUT_SLOWER``.

.. tc:: Accelerator override
   :id: TC_MIL_008
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: FSR_ACC_007, SYS_ACC_009, SYS_ACC_010, SYS_ACC_033, TSR_ACC_003, TSR_ACC_009

   The driver presses and releases the accelerator, once in each active mode. Pass: no request
   during the override and return to the mode that was left.

   Runs: ``S08_OVERRIDE_FOLLOW``, ``S08_OVERRIDE_SPEED``.

.. tc:: Ending ACC control
   :id: TC_MIL_009
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: FSR_ACC_005, FSR_ACC_006, SYS_ACC_003, SYS_ACC_005, SYS_ACC_006, SYS_ACC_011,
      SYS_ACC_033, TSR_ACC_006, TSR_ACC_007, TSR_ACC_008

   Brake pedal, CANCEL and main switch off, one run each. Pass: the request ends at once, and
   the stored set speed is kept or cleared as required.

   Runs: ``S09_BRAKE``, ``S09_CANCEL``, ``S09_MAIN_OFF``.

.. tc:: Speed limits of activation and operation
   :id: TC_MIL_010
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: SYS_ACC_004, SYS_ACC_007, SYS_ACC_009, SYS_ACC_012, SYS_ACC_013, SYS_ACC_014,
      SYS_ACC_024, SYS_ACC_026, SYS_ACC_033

   Activation below 30 km/h, deactivation below 25 km/h, release of an override below 25 km/h,
   and the upper limits. Pass: modes, takeover requests and set speed as required.

   Runs: ``S10_BELOW_30``, ``S10_LOW_SPEED``, ``S10_OVERRIDE_LOW``, ``S10_SPEED_RANGE``.

.. tc:: Message timeouts and start-up
   :id: TC_MIL_011
   :status: draft
   :level: mil
   :method: fault injection test
   :verifies: FSR_ACC_005, FSR_ACC_009, FSR_ACC_013, FSR_ACC_014, FSR_ACC_016, SYS_ACC_004,
      SYS_ACC_015, SYS_ACC_016, SYS_ACC_017, SYS_ACC_018, SYS_ACC_037, TSR_ACC_012,
      TSR_ACC_016, TSR_ACC_017, TSR_ACC_019

   Radar messages stop while following; ``VEH_Dyn`` stops in STANDBY; radar not yet received
   at start-up. Pass: fault with or without takeover request as required, and no fault but no
   activation before the first reception.

   Runs: ``S11_RADAR_TIMEOUT``, ``S11_STARTUP``, ``S11_TIMEOUT_STANDBY``.

.. tc:: End-to-end errors
   :id: TC_MIL_012
   :status: draft
   :level: mil
   :method: fault injection test
   :verifies: FSR_ACC_008, FSR_ACC_016, SYS_ACC_036, TSR_ACC_010, TSR_ACC_012, TSR_ACC_019

   Wrong CRC, repeated and skipped alive counter on ``VEH_Dyn``, one run each. Pass: 2 bad
   messages are discarded without a fault, 3 in a row latch one.

   Runs: ``S12_E2E_CRC``, ``S12_E2E_FROZEN``, ``S12_E2E_SKIPPED``.

.. tc:: Implausible input values
   :id: TC_MIL_013
   :status: draft
   :level: mil
   :method: fault injection test
   :verifies: FSR_ACC_010, FSR_ACC_014, FSR_ACC_016, TSR_ACC_013, TSR_ACC_017, TSR_ACC_019

   A radar range that is not a number, a jump of the ego speed, and a stuck ego speed signal.
   Pass: the monitor latches a fault and enters the safe state.

   Runs: ``S13_RADAR_NAN``, ``S13_SPEED_JUMP``, ``S13_STUCK_SPEED``.

.. tc:: Monitor intervention
   :id: TC_MIL_014
   :status: draft
   :level: mil
   :method: fault injection test
   :verifies: FSR_ACC_001, FSR_ACC_002, FSR_ACC_003, FSR_ACC_004, FSR_ACC_005, FSR_ACC_014,
      FSR_ACC_015, FSR_ACC_016, TSR_ACC_002, TSR_ACC_003, TSR_ACC_005, TSR_ACC_006,
      TSR_ACC_017, TSR_ACC_018, TSR_ACC_019

   The output of ``AccCtrl`` is forced to wrong requests: a step and a ramp to +2 m/s² toward a
   close vehicle, a ramp with a radar dropout, a ramp toward −5 m/s², and a request without
   activation. Pass: the monitor latches a fault and enters the safe state; without activation
   it sends no request. With a close vehicle, the hazard criterion of ADR-010 is not reached.
   The step is judged against the FTTI, the ramp against its own time to hazard (ADR-013).

   Runs: ``S14_MONITOR_ACTIVATION``, ``S14_MONITOR_BRAKE_LIMIT``, ``S14_MONITOR_DROPOUT``,
   ``S14_MONITOR_RAMP``, ``S14_MONITOR_STEP``.

.. tc:: Mode transitions and their priority
   :id: TC_MIL_015
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: SYS_ACC_001

   Component test of ``AccCtrl``. Every transition of the SysML state machine is executed and
   compared, including two conditions in the same cycle (``tests/mil/test_components.py``).

.. tc:: Button debouncing
   :id: TC_MIL_016
   :status: draft
   :level: mil
   :method: requirements-based test
   :verifies: SYS_ACC_019

   Component test of ``Hmi``. A press counts after 2 consecutive messages, and holding the
   button does not repeat it (``tests/mil/test_components.py``).

Experiments
-----------

The experiments of ADR-010 and ADR-013 (``sim/experiments/``) measure times and distances
that support the safety concept. They are not test cases of a requirement, so they have no
``TC_``.

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Run
     - Question
   * - ``EXP_A_FTTI_3MPS2``
     - Time from an unintended +3 m/s² to the hazard criterion, against the FTTI of
       :need:`SG_ACC_001`
   * - ``EXP_A_FTTI_2MPS2``
     - The same with +2 m/s² (reported)
   * - ``EXP_A_RAMP_2MPS2``
     - Time to hazard of the ramp fault of :need:`TC_MIL_014`, monitor bypassed (ADR-013)
   * - ``EXP_B_FOLLOWER``
     - Whether a following vehicle can stay clear of unintended braking within the limits
       (:need:`SG_ACC_002`, relies on :need:`AOU_ACC_011`)
   * - ``EXP_B_STANDSTILL``
     - The same with the faulty braking held to standstill, also below 25 km/h

Not verified in MIL
-------------------

These requirements concern parts that do not exist in the MIL. The trace gate lists the
``SYS_`` and ``TSR_`` among them as warnings until their test cases are added.

.. list-table::
   :header-rows: 1
   :widths: 40 34 26

   * - Requirement
     - Why not in MIL
     - Planned
   * - :need:`SYS_ACC_021`, :need:`SYS_ACC_022`
     - Sending of ``ACC_Status`` and ``ACC_Cmd`` by COM
     - SIL-vECU (M6)
   * - :need:`SYS_ACC_034`, :need:`TSR_ACC_021`
     - The scheduler is part of the C code
     - Unit (M5), SIL-vECU (M6)
   * - :need:`SYS_ACC_035`, :need:`FSR_ACC_017`, :need:`TSR_ACC_020`, :need:`TSR_ACC_023`,
       :need:`TSR_ACC_024`
     - CRC-8, packing and read-back need the CAN database
     - Unit (M5), SIL-vECU (M6)
   * - :need:`TSR_ACC_011`, :need:`TSR_ACC_022`
     - The RTE is generated in M5; the MIL harness only imitates it
     - Unit (M5), SIL-vECU (M6)

The assumptions of use (``AOU_``) are not verified by this project. The simulated vehicle and
sensors behave as the assumptions state, so the MIL results hold only where they hold.
