"""The add8 benchmark runner publishes a record only when both legs succeed. No EDA tools."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "flow/benchmark"))

import run_benchmark


def _fake_tools(monkeypatch, fail_sta_of=None):
    """Stand-ins for the external tools; the runner's own file handling stays real."""
    netlist = "module add8; endmodule\n"

    def synthesize(cells, work):
        for name in ("cells.genlib", "synthesize.ys", "yosys.log"):
            (work / name).write_text("")
        (work / "add8.v").write_text(netlist)
        return work / "add8.v"

    def run(argv, cwd, log=None):
        # Only the cell census calls `run` here. Like Yosys, split its command on whitespace.
        command = argv[-1].split(";")[0].split()
        assert command[0] == "read_verilog"
        assert all((cwd / name).is_file() for name in command[1:]), command
        stat = {"modules": {"\\add8": {"num_cells_by_type": {}}}}
        (cwd / "stat.json").write_text(json.dumps(stat))

    def prove_equivalent(netlist, cells, work):
        for name in ("equiv.ys", "equiv.log"):
            (work / name).write_text("")
        return "equivalent"

    def simulate(netlist, cells, work, vectors):
        for name in ("tb.v", "cells_func.v"):
            (work / name).write_text("")
        return {}

    def sta(leg, netlist, activity, work, installed):
        if leg["cell_library"] == fail_sta_of:
            raise SystemExit("klt sta failed")
        (work / "sta.request.json").write_text("{}\n")
        stages = [{"path_ns": 2.0}, {"path_ns": 3.0}]
        return {
            "worst_setup_path": {"startpoint": "a", "endpoint": "y", "slack_ns": 5.0,
                                 "stages": {"stages": stages}},
            "power_breakdown_mw": {"internal": 1.0, "switching": 1.0, "leakage": 0.0, "total": 2.0},
            "power_basis": {},
            "electrical_checks": {"max_capacitance": {"violation_count": 0},
                                  "max_transition": {"violation_count": 0}},
        }

    monkeypatch.setattr(run_benchmark, "liberty_cells", lambda path: {"c": {"area_um2": 1.0, "pins": {}}})
    monkeypatch.setattr(run_benchmark, "tool_version", lambda argv, pattern: "0")
    monkeypatch.setattr(run_benchmark, "installed_pdk", lambda work: work)
    # One instance per leg, so the area ratio is defined.
    real_census = run_benchmark.netlist_cells

    def census(netlist, cells, work):
        real_census(netlist, cells, work)
        return {"c": 1}

    for name, fake in [("synthesize", synthesize), ("run", run), ("netlist_cells", census),
                       ("prove_equivalent", prove_equivalent), ("simulate", simulate), ("sta", sta)]:
        monkeypatch.setattr(run_benchmark, name, fake)


def _main(tmp_path, record):
    return run_benchmark.main(["--scratch", str(tmp_path / "scratch"), "--record", str(record)])


def test_record_destination_may_contain_spaces(tmp_path, monkeypatch):
    _fake_tools(monkeypatch)
    record = tmp_path / "record space" / "run 1"
    assert _main(tmp_path, record) == 0
    assert (record / "benchmark.json").is_file()
    assert (record / "own/add8.v").is_file()
    assert [p.name for p in record.parent.iterdir()] == ["run 1"]


def test_failed_run_leaves_the_destination_free_for_a_retry(tmp_path, monkeypatch):
    record = tmp_path / "records" / "run"
    with monkeypatch.context() as failing:
        _fake_tools(failing, fail_sta_of=run_benchmark.LEGS["baseline"]["cell_library"])
        with pytest.raises(SystemExit, match="klt sta failed"):
            _main(tmp_path, record)
    assert list(record.parent.iterdir()) == []  # no record and no staging left over
    _fake_tools(monkeypatch)
    assert _main(tmp_path, record) == 0
    assert (record / "benchmark.json").is_file()


def test_finished_record_is_not_overwritten(tmp_path, monkeypatch):
    _fake_tools(monkeypatch)
    record = tmp_path / "run"
    record.mkdir()
    with pytest.raises(SystemExit):
        _main(tmp_path, record)
    assert list(record.iterdir()) == []


def test_spaced_scratch_path_is_refused_before_anything_is_written(tmp_path, capsys):
    with pytest.raises(SystemExit):
        run_benchmark.main(["--scratch", str(tmp_path / "scratch space"), "--record", str(tmp_path / "r/run")])
    assert "whitespace" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("inside", ["", "work", "deeper/work"])
def test_scratch_at_or_below_the_record_is_refused_and_the_path_stays_usable(tmp_path, monkeypatch, capsys, inside):
    _fake_tools(monkeypatch)
    record = tmp_path / "run"
    with pytest.raises(SystemExit):
        run_benchmark.main(["--scratch", str(record / inside), "--record", str(record)])
    assert "inside it" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
    assert _main(tmp_path, record) == 0  # the same --record, with a separate scratch
    assert (record / "benchmark.json").is_file()


def test_synthesis_does_not_hand_abc_the_callers_tmpdir(tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp space"))
    calls = []

    def fake_subprocess_run(argv, **kwargs):
        calls.append((argv[0], kwargs["cwd"], kwargs["env"]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(run_benchmark.subprocess, "run", fake_subprocess_run)
    run_benchmark.synthesize({}, tmp_path)
    [(tool, cwd, env)] = calls
    assert (tool, cwd, env["TMPDIR"]) == ("yosys", tmp_path, ".")
    assert env["PATH"] == os.environ["PATH"]  # the rest of the environment is passed on
