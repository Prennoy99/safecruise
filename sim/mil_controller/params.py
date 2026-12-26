"""Constants of the MIL reference controller, in float32 (ADR-000 D-12).

Project assumptions (A-xx) and the safety values set by pb come from the requirements;
each constant names its source. Design values (debounce, hysteresis, gains) are chosen
for the MIL and recorded in ADR-011 and ADR-012. The C code (M5) uses the same values.
"""

from enum import IntEnum

import numpy as np

f32 = np.float32

TICK_S = f32(0.01)  # A-07: 10 ms task period
KMH = f32(3.6)  # km/h per m/s


class AccMode(IntEnum):
    """The six modes of AccModes.sysml (brief §5.2)."""

    OFF = 0
    STANDBY = 1
    ACTIVE_SPEED = 2
    ACTIVE_FOLLOW = 3
    OVERRIDE = 4
    FAULT = 5


ACTIVE_MODES = (AccMode.ACTIVE_SPEED, AccMode.ACTIVE_FOLLOW)
ENGAGED_MODES = (AccMode.ACTIVE_SPEED, AccMode.ACTIVE_FOLLOW, AccMode.OVERRIDE)

# --- Speed range and pedals (A-01, A-12; SYS_ACC_004, SYS_ACC_009, SYS_ACC_013) ---------
V_ACTIVATE_MIN = f32(30.0) / KMH
V_ACTIVATE_MAX = f32(150.0) / KMH
V_DEACTIVATE = f32(25.0) / KMH
SET_SPEED_MIN_KMH = f32(30.0)
SET_SPEED_MAX_KMH = f32(150.0)
SET_SPEED_STEP_KMH = f32(5.0)  # SYS_ACC_025, SYS_ACC_026
PEDAL_OVERRIDE_PCT = f32(5.0)  # A-12

# --- Time gap and spacing policy (A-02, A-03; SYS_ACC_020, SYS_ACC_028) -----------------
TIME_GAPS_S = (f32(1.0), f32(1.5), f32(2.0))
TIME_GAP_DEFAULT_INDEX = 1
D0_M = f32(5.0)

# --- Request limits (A-04, A-05, A-06; TSR_ACC_001, TSR_ACC_002) ------------------------
A_MAX = f32(2.0)
A_MIN = f32(-3.5)
JERK_STEP = f32(0.025)  # m/s² per 10 ms cycle = 2.5 m/s³
JERK_CHECK = f32(0.026)  # monitor tolerance: one float32 step above A-06 (TSR_ACC_002)

# --- HMI (SYS_ACC_019) -------------------------------------------------------------------
DEBOUNCE_MESSAGES = 2

# --- Target selection (SYS_ACC_027; hysteresis is a design value, ADR-011) --------------
TGT_LATERAL_M = f32(1.8)
TGT_LATERAL_KEEP_M = f32(2.0)
TGT_HOLD_TICKS = 15  # keep a lost target for up to 3 radar cycles (150 ms)

# --- Control law (brief §5.3; gains tuned in MIL, ADR-012) -------------------------------
K_V = f32(0.4)  # 1/s
K_D = f32(0.2)  # 1/s²
K_R = f32(0.7)  # 1/s

# --- TOR at the deceleration limit (SYS_ACC_032) -----------------------------------------
DECEL_LIMIT_TICKS = 20  # more than 200 ms
TOR_DECEL_HOLD_TICKS = 100  # design value: TOR stays at least 1 s (ADR-011)

# --- Acceleration block (ADR-008; FSR_ACC_002, FSR_ACC_003, set by pb) -------------------
BLOCK_LATERAL_M = f32(2.5)
BLOCK_TTC_S = f32(4.0)
BLOCK_THW_S = f32(2.5)
BLOCK_CLOSING_MPS = f32(0.5)
BLOCK_HOLD_TICKS = 50  # T_hold = 500 ms

# --- Takeover request at short TTC (FSR_ACC_012, set by pb) ------------------------------
TOR_TTC_S = f32(3.0)

# --- Input integrity (A-11, D-15; FSR_ACC_008, FSR_ACC_009) ------------------------------
N_E2E = 3
TIMEOUT_MESSAGES = 3
PERIOD_TICKS_RDR = 5  # A-08: 50 ms
PERIOD_TICKS_VEH = 1  # A-09: 10 ms
PERIOD_TICKS_HMI = 2  # 20 ms (brief §5.6)

# --- Plausibility (FSR_ACC_010, set by pb; signal ranges are MIL values until the DBC, M5)
JUMP_SPEED_MPS = f32(1.0) / KMH
JUMP_RANGE_M = f32(3.0)
JUMP_RANGE_RATE_MPS = f32(2.0)
JUMP_LATERAL_M = f32(0.5)
CONSISTENCY_SPEED_MPS = f32(3.0) / KMH
CONSISTENCY_WINDOW_TICKS = 100  # 1 s of VEH_Dyn messages
RANGE_EGO_SPEED = (f32(0.0), f32(250.0) / KMH)
RANGE_EGO_ACCEL = (f32(-15.0), f32(15.0))
RANGE_PEDAL = (f32(0.0), f32(100.0))
RANGE_RADAR_RANGE = (f32(0.0), f32(250.0))
RANGE_RADAR_RATE = (f32(-100.0), f32(100.0))
RANGE_RADAR_LATERAL = (f32(-20.0), f32(20.0))

# --- Too little deceleration (FSR_ACC_011, TSR_ACC_014, set by pb) -----------------------
ACT_DEAD_TICKS = 5  # A-10: 50 ms
ACT_LAG_S = f32(0.4)  # A-10
ACT_LAG_ALPHA = f32(1.0) - f32(np.exp(-0.01 / 0.4))  # exact discretisation of the lag
DECEL_TOL = f32(1.0)
DECEL_TOL_TICKS = 50  # longer than 500 ms
