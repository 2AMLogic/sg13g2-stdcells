#!/usr/bin/env python3
"""Paired post-synthesis `add8` benchmark: this library against the re-characterized
`sg13g2_stdcell` baseline (issue #286; spec rows 10-12).

One flow, two legs. Each leg maps `rtl/add8.v` with the same Yosys front end and
the same ABC script and delay target, proves the mapped netlist equivalent to the
RTL, then times it with OpenROAD through `klt sta` (netlist mode, virtual clock,
identical I/O constraints on both legs) under per-pin switching activity from one
zero-delay gate-level simulation of the same seeded vector set. Stdlib only.

    python3 flow/benchmark/run_benchmark.py [--scratch DIR] [--record DIR]

The record directory receives the mapped netlists, the tool reports, the vectors,
the activity annotation and `benchmark.json`; nothing outside it is written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDK_VARIANT = "ihp-sg13g2"
RTL = ROOT / "rtl/add8.v"
TECHMAP = Path(__file__).with_name("own_nand_techmap.v")
LEGS = {
    "own": {
        "cell_library": "sg13g2_stdcells",
        "corner": "add8_own_tt_1p20v_25c",
        "lib": ROOT / "views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib",
        "lef": [ROOT / "views/sg13g2_stdcells.lef"],
    },
    "baseline": {
        "cell_library": "sg13g2_stdcell",
        "corner": "add8_baseline_tt_1p20v_25c",
        "lib": ROOT / "views/sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib",
        "lef": [],
    },
}
#: Identical on both legs. 10 ns virtual clock and 2 ns I/O delays are the stock
#: baseline run's constraints (flow/request-sta.json); the output load is klt's
#: built-in ABC load for `sg13g2_stdcell`; the input transition is a grid point of
#: both Liberty views.
CONSTRAINTS = {
    "clock_port": "clk",
    "clock_period_ns": 10.0,
    "input_delay_ns": 2.0,
    "output_delay_ns": 2.0,
    "input_transition_ns": 0.1,
    "output_load_pf": 0.006,
    "report_path_stages": True,
}
ABC_DELAY_TARGET_PS = 10000
SEED = 1
VECTOR_COUNT = 1000
TARGETS = {"area": 1.00, "energy": 1.00, "delay": 1.10}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(argv, cwd: Path, log: str | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
    if log:
        (cwd / log).write_text(
            "$ " + " ".join(map(str, argv)) + "\n\n" + proc.stdout + proc.stderr
        )
    if proc.returncode:
        raise SystemExit(f"{argv[0]} exited {proc.returncode}:\n{proc.stdout}{proc.stderr}"[:4000])
    return proc


def tool_version(argv: list[str], pattern: str) -> str:
    out = subprocess.run(argv, capture_output=True, text=True, check=False).stdout
    match = re.search(pattern, out)
    if not match:
        raise SystemExit(f"cannot read a version from {argv}: {out[:200]!r}")
    return match[1]


# --- Liberty -------------------------------------------------------------------------------


def _groups(text: str, kind: str):
    pattern = rf"^([ \t]*){kind}\s*\((\w*)\)\s*\{{(.*?)^\1\}}"
    for match in re.finditer(pattern, text, re.MULTILINE | re.DOTALL):
        yield match[2], match[3]


def _attr(text: str, key: str) -> str | None:
    match = re.search(rf'^\s*{key}\s*:\s*"?([^";]+)"?;', text, re.MULTILINE)
    return match[1].strip() if match else None


def liberty_cells(path: Path) -> dict:
    """area, pin directions/functions and pin capacitance of every cell in a Liberty."""
    cells = {}
    for name, body in _groups(path.read_text(), "cell"):
        pins = {}
        for pin, pin_body in _groups(body, "pin"):
            pins[pin] = {
                "direction": _attr(pin_body, "direction"),
                "function": _attr(pin_body, "function"),
                "capacitance_pf": float(_attr(pin_body, "capacitance") or "nan"),
            }
        cells[name] = {"area_um2": float(_attr(body, "area")), "pins": pins}
    return cells


def verilog_function(function: str) -> str:
    """A Liberty `function` as a Verilog expression: Liberty's `*`/`+` are AND/OR, not arithmetic."""
    return function.translate(str.maketrans({"*": "&", "+": "|", "!": "~"}))


def function_models(cells: dict) -> str:
    """A behavioural Verilog module per cell, its `assign` taken from the Liberty function."""
    lines = ["/* Zero-delay models generated from the Liberty `function` of each cell. */"]
    for name, cell in sorted(cells.items()):
        inputs = [p for p, v in cell["pins"].items() if v["direction"] == "input"]
        outputs = {p: verilog_function(v["function"]) for p, v in cell["pins"].items()
                   if v["direction"] == "output"}
        ports = inputs + list(outputs)
        lines += [
            f"module {name} ({', '.join(ports)});",
            *(f"  input {p};" for p in inputs),
            *(f"  output {p};" for p in outputs),
            *(f"  assign {p} = {f};" for p, f in outputs.items()),
            "endmodule",
        ]
    return "\n".join(lines) + "\n"


def blackbox_declarations(cells: dict) -> str:
    lines = ["/* Blackbox declarations of every cell in the Liberty view. */"]
    for name, cell in sorted(cells.items()):
        ports = list(cell["pins"])
        lines += [
            f"module {name} ({', '.join(ports)});",
            *(f"  {v['direction']} {p};" for p, v in cell["pins"].items()),
            "endmodule",
        ]
    return "\n".join(lines) + "\n"


# --- synthesis -----------------------------------------------------------------------------


def own_synthesis(cells: dict, work: Path) -> Path:
    """Map with ABC's generic NAND basis, bound to this library's two cell classes.

    ABC's `read_lib` refuses a Liberty with fewer than three cell classes, so the
    own leg cannot be liberty-mapped; the ABC script and delay target are the ones
    Yosys runs for `-liberty`, over a unit-delay NAND/NOT genlib instead.
    """
    (work / "cells_blackbox.v").write_text(blackbox_declarations(cells))
    script = "\n".join([
        f"read_verilog {RTL}",
        "hierarchy -check -top add8",
        "synth -top add8 -noabc",
        f"abc -g NAND -D {ABC_DELAY_TARGET_PS}",
        f"techmap -map {TECHMAP}",
        "opt_clean -purge",
        "stat",
        f"write_verilog -noattr {work / 'add8.v'}",
        "",
    ])
    (work / "synthesize.ys").write_text(script)
    run(["yosys", "-q", "-l", "yosys.log", "synthesize.ys"], work)
    return work / "add8.v"


def installed_pdk(work: Path) -> Path:
    """The klt-resolved IHP-Open-PDK install, whose technology LEF both legs read."""
    found = json.loads(run(["klt", "pdk", "find", "--pdk", PDK_VARIANT, "--format", "json"], work).stdout)
    return Path(found["root"]) / PDK_VARIANT


def overlay_root(leg: dict, work: Path, installed: Path) -> Path:
    """A scratch PDK root that resolves only this leg's Liberty and LEF for klt.

    The files are copied rather than linked: the containerised `openroad` mounts
    only the invocation directory and $PDK_ROOT, so a link into the repository
    would be unreadable inside the engine.
    """
    variant = work / "overlay" / PDK_VARIANT
    (variant / "libs.tech").mkdir(parents=True)
    lib_ref = variant / "libs.ref" / leg["cell_library"]
    (lib_ref / "lib").mkdir(parents=True)
    shutil.copyfile(leg["lib"], lib_ref / "lib" / leg["lib"].name)
    lef = lib_ref / "lef"
    lef.mkdir()
    pdk_lef = installed / "libs.ref/sg13g2_stdcell/lef"
    lefs = leg["lef"] or [pdk_lef / "sg13g2_stdcell.lef"]
    for path in [*lefs, pdk_lef / "sg13g2_tech.lef"]:
        shutil.copyfile(path, lef / path.name)
    return work / "overlay"


def baseline_synthesis(leg: dict, work: Path, installed: Path) -> tuple[Path, dict]:
    """Map the baseline view with `klt synthesize`, as `sim.characterize.baseline` does."""
    request = json.loads((ROOT / "flow/request-synth.json").read_text())
    request["sources"] = [str(RTL)]
    request["pdk"] = {"cell_library": leg["cell_library"], "corner": leg["corner"]}
    (work / "synthesize.request.json").write_text(json.dumps(request, indent=2) + "\n")
    proc = run(
        ["klt", "synthesize", "--format", "json", "--verify-equivalence", "--pdk", PDK_VARIANT,
         "--pdk-root", str(overlay_root(leg, work, installed)), "synthesize.request.json"],
        work, "klt-synthesize.log",
    )
    report = json.loads(proc.stdout)
    if report["status"] != "ok" or report["equivalence"]["status"] != "equivalent":
        raise SystemExit(f"baseline synthesis: {report['status']}, {report['equivalence']}")
    digest = "sha256:" + sha256(leg["lib"])
    if report["provenance"]["deck"]["content_hash"] != digest:
        raise SystemExit("klt synthesize did not use the baseline view")
    netlists = [p for p in (work / ".klt/synthesize").glob("*/add8_synth.v") if sha256(p) == report["netlist_sha256"]]
    if len(netlists) != 1:
        raise SystemExit("cannot find the synthesized netlist by its recorded digest")
    shutil.copyfile(netlists[0], work / "add8.v")
    shutil.rmtree(work / ".klt")
    shutil.rmtree(work / "overlay")
    return work / "add8.v", report


def netlist_cells(netlist: Path, cells: dict, work: Path) -> dict[str, int]:
    """Instance count per cell type, read back by Yosys with the cells declared from the Liberty."""
    (work / "cells_blackbox.v").write_text(blackbox_declarations(cells))
    run(["yosys", "-q", "-p", f"read_verilog cells_blackbox.v {netlist}; hierarchy -top add8; tee -o stat.json stat -json"], work)
    by_type = json.loads((work / "stat.json").read_text())["modules"]["\\add8"]["num_cells_by_type"]
    return {cell.lstrip("\\"): n for cell, n in by_type.items() if cell.lstrip("\\") in cells}


def prove_equivalent(netlist: Path, cells: dict, work: Path) -> str:
    """Mitre the mapped netlist (cells expanded to their Liberty functions) against the RTL."""
    (work / "cells_func.v").write_text(function_models(cells))
    script = "\n".join([
        "read_verilog cells_func.v",
        f"read_verilog {netlist.name}",
        "hierarchy -top add8",
        "flatten",
        "proc",
        "opt_clean",
        "rename add8 gate",
        f"read_verilog {RTL}",
        "proc",
        "techmap",
        "opt_clean",
        "rename add8 gold",
        "miter -equiv -flatten -make_assert gold gate miter",
        "sat -verify -prove-asserts -show-ports miter",
        "",
    ])
    (work / "equiv.ys").write_text(script)
    run(["yosys", "-q", "-l", "equiv.log", "equiv.ys"], work)
    log = (work / "equiv.log").read_text()
    if "SAT proof finished - no model found: SUCCESS!" not in log or "FAIL" in log:
        raise SystemExit(f"miter proof of {netlist.name} against the RTL did not succeed")
    return "equivalent"


# --- activity ------------------------------------------------------------------------------


def write_vectors(path: Path) -> list[int]:
    rng = random.Random(SEED)
    vectors = [rng.getrandbits(17) for _ in range(VECTOR_COUNT)]
    path.write_text("".join(f"{v >> 9:02x} {(v >> 1) & 0xff:02x} {v & 1:x}\n" for v in vectors))
    return vectors


TESTBENCH = """`timescale 1ns/1ps
// Applies one vector per {period} ns cycle, {count} cycles from t = 0. Inputs start at 0.
module tb;
  reg clk = 0;
  reg [7:0] a = 0, b = 0;
  reg cin = 0;
  wire [7:0] sum;
  wire cout;
  add8 dut (.clk(clk), .a(a), .b(b), .cin(cin), .sum(sum), .cout(cout));
  always #{half} clk = ~clk;
  integer f, n;
  initial begin
    f = $fopen("vectors.txt", "r");
    $dumpfile("tb.vcd");
    $dumpvars(0, tb);
    repeat ({count}) begin
      n = $fscanf(f, "%h %h %h\\n", a, b, cin);
      if (n != 3) begin $display("vector read failed"); $finish; end
      #{period} ;
    end
    $display("ADD8_VECTORS_APPLIED %0d", {count});
    $finish;
  end
endmodule
"""


def vcd_activity(vcd: Path, period_ns: float) -> dict[str, dict]:
    """Toggles and high-time fraction of every `dut.<instance>.<pin>` signal in a VCD."""
    ids = {}
    changes = {}
    scope: list[str] = []
    time = 0
    text = vcd.read_text()
    scale = {"1ps": 1e-3, "10ps": 1e-2, "100ps": 1e-1, "1ns": 1, "10ns": 10}
    unit = re.search(r"\$timescale\s+(\S+)\s+\$end", text)[1]
    window = round(VECTOR_COUNT * period_ns / scale[unit])
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "$scope":
            scope.append(parts[2])
            continue
        if parts[0] == "$upscope":
            scope.pop()
            continue
        if parts[0] == "$var":
            if len(parts) >= 5 and parts[2] == "1":
                # Icarus gives pins on one net one VCD id, so an id can name several pins.
                if len(scope) == 3 and scope[:2] == ["tb", "dut"]:
                    ids.setdefault(parts[3], []).append(f"{scope[2]}/{parts[4]}")
            continue
        if parts[0][0] == "#":
            time = int(parts[0][1:])
            continue
        if parts[0][0] in "01":
            for name in ids.get(parts[0][1:], []):
                changes.setdefault(name, []).append((time, parts[0][0] == "1"))
    activity = {}
    for name, events in changes.items():
        toggles = sum(1 for (_, v0), (_, v1) in pairwise(events) if v0 != v1)
        high = 0
        level = False
        last = 0
        for t, v in events:
            high += (t - last) * level
            level, last = v, t
        high += (window - last) * level
        activity[name] = {"toggles": toggles, "activity": toggles / VECTOR_COUNT, "duty": high / window}
    return activity


def simulate(netlist: Path, cells: dict, work: Path, vectors: Path) -> dict[str, dict]:
    (work / "cells_func.v").write_text(function_models(cells))
    shutil.copyfile(vectors, work / "vectors.txt")
    (work / "tb.v").write_text(TESTBENCH.format(period=int(CONSTRAINTS["clock_period_ns"]),
                                                half=int(CONSTRAINTS["clock_period_ns"] / 2),
                                                count=VECTOR_COUNT))
    run(["iverilog", "-g2012", "-o", "sim.vvp", "tb.v", netlist.name, "cells_func.v"], work, "iverilog.log")
    run(["vvp", "sim.vvp"], work, "vvp.log")
    if f"ADD8_VECTORS_APPLIED {VECTOR_COUNT}" not in (work / "vvp.log").read_text():
        raise SystemExit("gate-level simulation did not apply every vector")
    return vcd_activity(work / "tb.vcd", CONSTRAINTS["clock_period_ns"])


def sta(leg: dict, netlist: Path, activity: dict, work: Path, installed: Path) -> dict:
    """`klt sta` in netlist mode under the shared constraints and the per-pin activity."""
    request = {
        "verilog": netlist.name,
        "hdl_toplevel": "add8",
        "pdk": {"cell_library": leg["cell_library"], "corner": leg["corner"]},
        "constraints": {
            **CONSTRAINTS,
            "power_activity_pins": [
                {"pins": [pin], "activity": round(a["activity"], 6), "duty": round(a["duty"], 6)}
                for pin, a in sorted(activity.items())
            ],
        },
    }
    (work / "sta.request.json").write_text(json.dumps(request, indent=2) + "\n")
    proc = run(
        ["klt", "sta", "--format", "json", "--pdk", PDK_VARIANT, "--pdk-root",
         str(overlay_root(leg, work, installed)), "--work-dir", "sta", "sta.request.json"],
        work, "klt-sta.log",
    )
    report = json.loads(proc.stdout)
    if report["status"] != "ok":
        raise SystemExit(f"klt sta: {report['status']}")
    shutil.rmtree(work / "overlay")
    shutil.rmtree(work / "sta" / "openroad-logs", ignore_errors=True)
    return report


# --- legs and record -----------------------------------------------------------------------


def leg_summary(name: str, leg: dict, cells: dict, netlist: Path, counts: dict, equivalence: str,
                sta_report: dict, activity: dict) -> dict:
    corner = sta_report if "corners" not in sta_report else {"corner": sta_report["corners"][0], **sta_report["corners"][0]}
    stages = corner["worst_setup_path"]["stages"]["stages"]
    c = CONSTRAINTS
    derived = c["clock_period_ns"] - c["output_delay_ns"] - corner["worst_setup_path"]["slack_ns"] - c["input_delay_ns"]
    path_delay = stages[-1]["path_ns"] - stages[0]["path_ns"]
    if abs(derived - path_delay) > 2e-4:
        raise SystemExit(f"{name}: path delay {path_delay} disagrees with slack-derived {derived}")
    power_mw = corner["power_breakdown_mw"]["total"]
    return {
        "liberty": str(leg["lib"].relative_to(ROOT)),
        "liberty_sha256": sha256(leg["lib"]),
        "netlist": netlist.name,
        "netlist_sha256": sha256(netlist),
        "instance_count": sum(counts.values()),
        "instance_counts_by_type": dict(sorted(counts.items())),
        "area_um2": round(sum(n * cells[t]["area_um2"] for t, n in counts.items()), 6),
        "area_by_type_um2": {t: round(n * cells[t]["area_um2"], 6) for t, n in sorted(counts.items())},
        "equivalence": equivalence,
        "cells_in_liberty": set(counts) <= set(cells),
        "worst_setup_path": {
            "startpoint": corner["worst_setup_path"]["startpoint"],
            "endpoint": corner["worst_setup_path"]["endpoint"],
            "slack_ns": corner["worst_setup_path"]["slack_ns"],
            "arrival_ns": stages[-1]["path_ns"],
            "data_path_delay_ns": round(path_delay, 6),
            "stages": len(stages),
        },
        "power_mw": power_mw,
        "power_breakdown_mw": corner["power_breakdown_mw"],
        "power_basis": corner["power_basis"],
        "energy_pj": round(power_mw * VECTOR_COUNT * c["clock_period_ns"], 6),
        "activity_pins": len(activity),
        "activity_toggles": sum(a["toggles"] for a in activity.values()),
        "max_capacitance_violations": corner["electrical_checks"]["max_capacitance"]["violation_count"],
        "max_transition_violations": corner["electrical_checks"]["max_transition"]["violation_count"],
    }


def render_record(b: dict) -> str:
    own, base = b["legs"], "own" in b["legs"] and b["legs"]["baseline"]
    r = b["ratios_own_over_baseline"]
    lines = [
        f"# {b['design']} paired post-synthesis benchmark (issue #286)",
        "",
        f"Record written by `flow/benchmark/run_benchmark.py`; `benchmark.json` is the machine-readable",
        f"copy of everything below. Tools: " + ", ".join(f"{k} {v}" for k, v in b["tools"].items()) + ".",
        "", "## Legs", "",
    ]
    for name, leg in b["legs"].items():
        w = leg["worst_setup_path"]
        lines += [
            f"### {name}",
            "",
            f"- Liberty: `{leg['liberty']}` (sha256 `{leg['liberty_sha256']}`)",
            f"- Netlist: `{name}/add8.v` (sha256 `{leg['netlist_sha256']}`), {leg['instance_count']} instances:",
            "  " + ", ".join(f"{k} x{n}" for k, n in leg["instance_counts_by_type"].items()),
            f"- ABC: {leg['abc']['library']}, delay target {leg['abc']['delay_target_ps']} ps"
            + (f", driving cell {leg['abc']['driving_cell']}, load {leg['abc']['load_ff']} fF" if leg['abc']['driving_cell'] else ", no driving cell or load"),
            f"- Equivalence to `rtl/add8.v` (Yosys miter + SAT, cells expanded to their Liberty functions): {leg['equivalence']}",
            f"- Every instantiated cell is defined in the Liberty: {leg['cells_in_liberty']}",
            f"- Mapped cell area: {leg['area_um2']} um2 (sum of counts x Liberty `area`)",
            f"- Worst input-to-output path: {w['startpoint']} -> {w['endpoint']}, data-path delay {w['data_path_delay_ns']} ns",
            f"  ({w['stages']} stages, arrival {w['arrival_ns']} ns, slack {w['slack_ns']} ns under {b['constraints']['clock_period_ns']} ns /"
            f" {b['constraints']['input_delay_ns']} ns / {b['constraints']['output_delay_ns']} ns)",
            f"- Power under {leg['activity_pins']} annotated pins: {leg['power_mw']} mW"
            f" (internal {leg['power_breakdown_mw']['internal']}, switching {leg['power_breakdown_mw']['switching']},"
            f" leakage {leg['power_breakdown_mw']['leakage']}); energy {leg['energy_pj']} pJ",
            f"- max_capacitance / max_transition violations: {leg['max_capacitance_violations']} / {leg['max_transition_violations']}",
            "",
        ]
    lines += [
        "## Spec rows 10-12 (own / re-characterized baseline)", "",
        "| Row | Quantity | Own | Baseline | Ratio | Target | Verdict |",
        "|---|---|---|---|---|---|---|",
    ]
    o, a = b["legs"]["own"], b["legs"]["baseline"]
    rows = [
        ("10", "Mapped cell area (um2)", f"{o['area_um2']}", f"{a['area_um2']}"),
        ("11", f"Energy over {b['stimulus']['vector_count']} seeded vectors (pJ)", f"{o['energy_pj']}", f"{a['energy_pj']}"),
        ("12", "Worst input-to-output data-path delay (ns)", f"{o['worst_setup_path']['data_path_delay_ns']}", f"{a['worst_setup_path']['data_path_delay_ns']}"),
    ]
    for (row, label, ov, av), key in zip(rows, ("area", "energy", "delay")):
        lines.append(f"| {row} | {label} | {ov} | {av} | {r[key]}x | <= {b['targets'][key]:.2f}x | {'met' if b['meets_target'][key] else 'miss'} |")
    lines += [
        "", "## Stimulus and derivation", "",
        f"- Seed {b['stimulus']['seed']}, {b['stimulus']['vector_count']} ordered vectors on a[7:0], b[7:0], cin (`vectors.txt`, one per"
        f" {b['constraints']['clock_period_ns']} ns cycle; inputs start at 0), window {b['stimulus']['window_ns']} ns.",
        f"- Activity source: {b['stimulus']['activity_source']}; per-pin toggle counts and duty in `<leg>/activity.json`,",
        "  annotated to OpenSTA through `klt sta` `constraints.power_activity_pins` (`power_basis.activity_source: pins`).",
        f"- {b['stimulus']['energy_derivation']}.",
        "", "## Reproduction", "",
        "```",
        "PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/benchmark/run_benchmark.py --record <new record dir>",
        "```",
        "",
        '`flow/README.md` ("add8 benchmark") describes the flow and its limits.',
    ]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scratch", type=Path, default=Path(os.environ.get("TMPDIR", "/tmp")) / "add8-benchmark")
    ap.add_argument("--record", type=Path, required=True, help="record directory to write")
    args = ap.parse_args(argv)
    record = args.record.resolve()
    record.mkdir(parents=True, exist_ok=False)
    scratch = args.scratch.resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    vectors = write_vectors(record / "vectors.txt")
    tools = {
        "yosys": tool_version(["yosys", "-V"], r"Yosys (\S+)"),
        "openroad": subprocess.run(["openroad", "-version"], capture_output=True, text=True, check=False).stdout.strip().splitlines()[0],
        "klt": tool_version(["klt", "--version"], r"klt (\S+)"),
        "iverilog": tool_version(["iverilog", "-V"], r"Icarus Verilog version (\S+)"),
    }
    installed = installed_pdk(record)
    legs = {}
    for name, leg in LEGS.items():
        work = scratch / name
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        cells = liberty_cells(leg["lib"])
        out = record / name
        out.mkdir()
        if name == "own":
            netlist, synth_report = own_synthesis(cells, work), None
            shutil.copyfile(work / "synthesize.ys", out / "synthesize.ys")
            shutil.copyfile(work / "yosys.log", out / "yosys.log")
        else:
            netlist, synth_report = baseline_synthesis(leg, work, installed)
            (out / "synthesize.json").write_text(json.dumps(synth_report, indent=2, sort_keys=True) + "\n")
            shutil.copyfile(work / "synthesize.request.json", out / "synthesize.request.json")
        shutil.copyfile(netlist, out / "add8.v")
        counts = netlist_cells(out / "add8.v", cells, work)
        equivalence = prove_equivalent(out / "add8.v", cells, work)
        shutil.copyfile(work / "equiv.ys", out / "equiv.ys")
        shutil.copyfile(work / "equiv.log", out / "equiv.log")
        activity = simulate(out / "add8.v", cells, work, record / "vectors.txt")
        (out / "activity.json").write_text(json.dumps(activity, indent=1, sort_keys=True) + "\n")
        shutil.copyfile(work / "tb.v", out / "tb.v")
        shutil.copyfile(work / "cells_func.v", out / "cells_func.v")
        report = sta(leg, out / "add8.v", activity, work, installed)
        (out / "sta.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        shutil.copyfile(work / "sta.request.json", out / "sta.request.json")
        for generated in sorted((work / "sta").glob("*.tcl")):
            shutil.copyfile(generated, out / generated.name)
        legs[name] = leg_summary(name, leg, cells, out / "add8.v", counts, equivalence, report, activity)
        legs[name]["abc"] = (
            {"library": "generic NAND/NOT genlib (ABC read_lib refuses a Liberty with fewer than "
                        "three cell classes)", "driving_cell": None, "load_ff": None,
             "delay_target_ps": ABC_DELAY_TARGET_PS}
            if synth_report is None else
            {"library": "liberty", **{k: synth_report["abc_constr"][k] for k in ("driving_cell", "load_ff")},
             "delay_target_ps": synth_report["clock_targets"]["delay_target_ps"]}
        )
        if synth_report is not None and abs(synth_report["area_um2"] - legs[name]["area_um2"]) > 1e-6:
            raise SystemExit("klt synthesize area disagrees with counts x Liberty areas")
    own, base = legs["own"], legs["baseline"]
    ratios = {
        "area": round(own["area_um2"] / base["area_um2"], 4),
        "energy": round(own["energy_pj"] / base["energy_pj"], 4),
        "delay": round(own["worst_setup_path"]["data_path_delay_ns"]
                       / base["worst_setup_path"]["data_path_delay_ns"], 4),
    }
    summary = {
        "schema_version": 1,
        "kind": "generic",
        "status": "pass" if all(l["equivalence"] == "equivalent" and l["cells_in_liberty"] for l in legs.values()) else "fail",
        "design": "add8",
        "rtl": {"path": str(RTL.relative_to(ROOT)), "sha256": sha256(RTL)},
        "corner": "tt / 1.20 V / 25 C",
        "tools": tools,
        "constraints": CONSTRAINTS,
        "stimulus": {"seed": SEED, "vector_count": VECTOR_COUNT, "first_vector": vectors[0],
                     "last_vector": vectors[-1], "inputs": ["a[7:0]", "b[7:0]", "cin"],
                     "activity_source": "zero-delay gate-level simulation (Icarus), functional toggles, no glitching",
                     "window_ns": VECTOR_COUNT * CONSTRAINTS["clock_period_ns"],
                     "energy_derivation": "energy_pj = power_breakdown_mw.total * vector_count * clock_period_ns (mW*ns = pJ)"},
        "legs": legs,
        "ratios_own_over_baseline": ratios,
        "targets": TARGETS,
        "meets_target": {k: ratios[k] <= TARGETS[k] for k in ratios},
    }
    (record / "benchmark.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    (record / "RECORD.md").write_text(render_record(summary))
    print(json.dumps({"ratios": ratios, "meets": summary["meets_target"]}, indent=1))
    return 0 if summary["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
