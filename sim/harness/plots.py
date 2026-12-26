"""One figure per scenario run: speeds, distance, acceleration, modes and flags."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from sim.harness.runner import Trace
from sim.mil_controller.params import AccMode


def plot(tr: Trace, path: Path) -> None:
    t = tr.t
    fig, ax = plt.subplots(4, 1, figsize=(9, 9.5), sharex=True, height_ratios=[3, 3, 3, 2])
    title = f"{tr.scenario.id}: {tr.scenario.title}"
    if tr.scenario.tc:
        title = f"{tr.scenario.tc} · {title}"
    fig.suptitle(title, fontsize=10)

    a = ax[0]
    a.plot(t, tr["ego_speed_kmh"], label="ego")
    a.plot(t, np.where(tr["set_speed_stored"], tr["set_speed_kmh"], np.nan), "--", label="set")
    if np.isfinite(tr["lead_speed_kmh"]).any():
        a.plot(t, tr["lead_speed_kmh"], label="in-lane vehicle ahead")
    if np.isfinite(tr["follower_speed_kmh"]).any():
        a.plot(t, tr["follower_speed_kmh"], label="follower")
    a.set_ylabel("speed [km/h]")
    a.legend(loc="best", fontsize=8)

    a = ax[1]
    gap = np.where(np.isfinite(tr["gap_m"]), tr["gap_m"], np.nan)
    if np.isfinite(gap).any():
        a.plot(t, gap, label="distance ahead (true)")
        a.plot(t, 5.0 + tr["time_gap_s"] * tr["ego_speed_kmh"] / 3.6, "--", label="desired")
    if np.isfinite(tr["follower_gap_m"]).any():
        a.plot(t, tr["follower_gap_m"], label="follower distance")
    a.set_ylabel("distance [m]")
    a.set_ylim(bottom=0)
    if a.lines:
        a.legend(loc="best", fontsize=8)

    a = ax[2]
    a.plot(t, tr["ego_accel"], label="ego (true)")
    a.plot(t, np.where(tr["request_active"], tr["accel_request"], np.nan), label="ACC_Cmd request")
    a.plot(t, tr["proposed_request"], ":", label="AccCtrl proposal")
    a.axhline(2.0, color="grey", lw=0.5)
    a.axhline(-3.5, color="grey", lw=0.5)
    a.set_ylabel("acceleration [m/s²]")
    a.legend(loc="best", fontsize=8)

    a = ax[3]
    a.step(t, tr["mode"], where="post", label="mode")
    a.set_yticks([m.value for m in AccMode], [m.name for m in AccMode], fontsize=7)
    b = a.twinx()
    for i, (col, label) in enumerate(
        [("request_active", "request active"), ("tor", "TOR"), ("fault_latched", "fault")]
    ):
        b.step(t, tr[col] * 0.8 + i, where="post", label=label, lw=1)
    b.set_yticks([0.4, 1.4, 2.4], ["active", "TOR", "fault"], fontsize=7)
    b.set_ylim(-0.2, 3)
    a.set_xlabel("time [s]")
    if tr.fault_onset_s is not None:
        for x in ax:
            x.axvline(tr.fault_onset_s, color="red", lw=0.8, ls="--")
    for x in ax:
        x.grid(True, lw=0.3)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=90)
    plt.close(fig)
