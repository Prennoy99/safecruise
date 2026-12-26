"""Draw the figure of the README from the traces of a MIL run.

Usage (after ``python -m sim.harness.cli --experiments``)::

    python tools/readme_figure.py [--traces build/mil/traces] [--out docs/img/mil_overview.png]

Left: the ACC opens the distance to a vehicle that cuts in (``S06_CUT_IN``). Right: the
same controller fault with the monitor (``S14_MONITOR_RAMP``) and with the monitor bypassed
(``EXP_A_RAMP_2MPS2``), against the hazard criterion of ADR-010.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
HAZARD_THW_S = 0.5  # ADR-010
D0_M = 5.0  # A-03


def _axes(ax: plt.Axes, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=11, color=INK, fontweight="bold", pad=10)
    ax.set_xlabel(xlabel, color=MUTED, fontsize=9)
    ax.set_ylabel(ylabel, color=MUTED, fontsize=9)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ax.spines.values():
        side.set_visible(False)


def _cut_in(ax: plt.Axes, tr: np.lib.npyio.NpzFile) -> None:
    gap = np.where(np.isfinite(tr["gap_m"]), tr["gap_m"], np.nan)
    start = tr["t"][np.isfinite(gap).argmax()]
    m = (tr["t"] >= start) & (tr["t"] <= start + 25.0)
    t = tr["t"][m] - start
    desired = D0_M + tr["time_gap_s"] * tr["ego_speed_kmh"] / 3.6
    _axes(ax, "A car cuts in: the ACC opens the gap", "time since the cut-in [s]", "distance [m]")
    ax.plot(t, desired[m], color=ORANGE, lw=2, label="desired distance (1.5 s time gap)")
    ax.plot(t, gap[m], color=BLUE, lw=2, label="distance to the car ahead")
    ax.set_xlim(0, 25)
    ax.set_ylim(0, 55)
    ax.legend(loc="lower right", fontsize=9, frameon=False, labelcolor=INK)


def _monitor(ax: plt.Axes, on: np.lib.npyio.NpzFile, off: np.lib.npyio.NpzFile) -> None:
    onset = 20.0  # both runs inject the fault at 20 s
    _axes(
        ax,
        "The controller fails: the monitor stops it",
        "time since the fault [s]",
        "time headway to the car ahead [s]",
    )
    for tr, colour, label in (
        (on, BLUE, "monitor active"),
        (off, ORANGE, "monitor bypassed"),
    ):
        m = (tr["t"] >= onset) & (tr["t"] <= onset + 6.0)
        ax.plot(tr["t"][m] - onset, tr["thw_s"][m], color=colour, lw=2, label=label)
    ax.axhline(HAZARD_THW_S, color=MUTED, lw=1.5, ls=(0, (6, 4)))
    ax.text(0.1, HAZARD_THW_S - 0.03, "hazard criterion 0.5 s", va="top", color=MUTED, fontsize=9)
    detected = float(on["t"][on["fault_latched"].argmax()])
    i = int(on["fault_latched"].argmax())
    ax.plot(detected - onset, on["thw_s"][i], "o", ms=8, color=BLUE, mec="white", mew=2, zorder=5)
    ax.annotate(
        "fault detected,\nrequest cut to 0",
        (detected - onset, on["thw_s"][i]),
        xytext=(detected - onset, on["thw_s"][i] + 0.1),
        ha="center",
        color=INK,
        fontsize=9,
    )
    ax.set_xlim(0, 6)
    ax.set_ylim(0, 1.5)
    ax.legend(loc="lower left", fontsize=9, frameon=False, labelcolor=INK)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--traces", type=Path, default=Path("build/mil/traces"))
    ap.add_argument("--out", type=Path, default=Path("docs/img/mil_overview.png"))
    args = ap.parse_args()
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.2))
    _cut_in(left, np.load(args.traces / "S06_CUT_IN.npz"))
    _monitor(
        right,
        np.load(args.traces / "S14_MONITOR_RAMP.npz"),
        np.load(args.traces / "EXP_A_RAMP_2MPS2.npz"),
    )
    fig.tight_layout(w_pad=3)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, dpi=130, metadata={"Software": None})


if __name__ == "__main__":
    main()
