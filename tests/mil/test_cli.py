"""The MIL runner writes the artefacts the docs include, and fails when a criterion fails."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim.harness import cli
from sim.kpi import criteria

RUN = "S13_RADAR_NAN"


def test_artefacts_of_one_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_SHA", "0123456789abcdef")
    assert cli.main(["--out", str(tmp_path), "--only", RUN, "--jobs", "1"]) == 0
    assert (tmp_path / "plots" / f"{RUN}.png").stat().st_size > 0
    assert (tmp_path / "traces" / f"{RUN}.npz").stat().st_size > 0
    (result,) = json.loads((tmp_path / "results.json").read_text())
    assert {c["verdict"] for c in result["criteria"]} == {"pass"}
    page = (tmp_path / "results.rst").read_text()
    assert "commit ``0123456``: 1 runs, 0 failed" in page and "FAIL" not in page


def test_a_failed_criterion_fails_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    failing = criteria.Result("made to fail", "always", [], False, "violated at 0.00 s")
    monkeypatch.setattr(cli, "evaluate_all", lambda tr: [failing])
    assert cli.main(["--out", str(tmp_path), "--only", RUN, "--jobs", "1"]) == 1
    assert "**FAIL**" in (tmp_path / "results.rst").read_text()
