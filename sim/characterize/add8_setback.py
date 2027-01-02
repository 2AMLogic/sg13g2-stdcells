"""The five routed row-setback masters, extracted and characterized (issue #589).

    PDK_ROOT=<root> python3 -m sim.characterize.add8_setback extract
    python3 -m sim.characterize.add8_setback characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2
    python3 -m sim.characterize.add8_setback check

The workflow of `add8_tie` (lumped `klt extract --parasitics`, substrate grounded in
the simulated netlist, the same corner, table axes and settling window, batch fleet
only) on the drawings of ``layout/row-setback``. ``characterize`` keeps klt's Liberty
as ``add8_setback/five_cells.lib``, appends one record and writes the comparison with
the frozen tie-column Liberty. `flow/add8-route/setback_views.py` adds the placement
areas and publishes the view. ``check`` is tool-free.

`klt` on PATH must be the build that made the tie-column tables for each step
(``KLT_BUILDS``): a later extractor gives other parasitics for the same drawing, and
the difference from the tie-column view would then not be the drawing's alone.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from ..harness.klt import klt_version
from ..harness.report import git_provenance
from .add8_ext import ViewError, cell_blocks, extract_cell, sha256
from .add8_tie import bench_netlist, current_evidence, extraction_problems, job_evidence, selected, table_problems
from .request import DEFAULT_CORNER, build_library_request, cells_from_config, library_view_name
from .runner import (RECORDS_DIR, build_cell_data, build_run_data, expected_worker_version, pdk_provenance,
                     record, run_klt, verify_worker_pdk)

ROOT = Path(__file__).resolve().parents[2]
NAME = library_view_name(DEFAULT_CORNER, family="sg13g2_stdcells_add8_setback")
LAYOUT = ROOT / "layout" / "row-setback"
#: (layout config, its GDS directory, the cells taken from it)
SOURCES = (
    (LAYOUT / "config.json", LAYOUT / "gds",
     ("sg13g2_inv_1", "sg13g2_nand2_1", "sg13g2_nor2_1", "sg13g2_a21oi_1")),
    (LAYOUT / "o21ai" / "config.json", LAYOUT / "o21ai" / "gds", ("sg13g2_o21ai_1",)),
)
#: The klt build of each step, as in the tie-column record and extraction reports.
KLT_BUILDS = {"extract": "0.10.16.dev180+g0710e2eb06af", "characterize": "0.10.4.dev57+gc10ca4b5f898"}
NETLISTS = Path(__file__).resolve().parent / "add8_setback"
BENCH = NETLISTS / "bench"
JOBS = NETLISTS / "jobs"
#: klt's own output, before the placement areas.
RAW_LIB = NETLISTS / "five_cells.lib"
#: Which record the raw Liberty comes from, and the hash of both.
RUN = NETLISTS / "run.json"
COMPARISON = NETLISTS / "comparison.md"
TIE_LIB = ROOT / "flow/add8-route/inputs" / (
    f"{library_view_name(DEFAULT_CORNER, family='sg13g2_stdcells_add8_tie')}.lib")
COMMANDS = ("PDK_ROOT=<root> python3 -m sim.characterize.add8_setback extract",
            "python3 -m sim.characterize.add8_setback characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2",
            "python3 flow/add8-route/setback_views.py")

#: The grid point of the comparison: the middle of both axes.
POINT = (2, 2)
TABLES = {"cell_rise": ("delay", "ns", "rise"), "cell_fall": ("delay", "ns", "fall"),
          "rise_transition": ("transition", "ns", "rise"), "fall_transition": ("transition", "ns", "fall"),
          "rise_power": ("internal energy", "pJ", "rise"), "fall_power": ("internal energy", "pJ", "fall")}


def _rel(path: Path) -> str:
    return str(Path(path).relative_to(ROOT))


def layout_cells() -> list[tuple[dict, Path, Path]]:
    """(cell entry, layout config, GDS) for each of the five cells."""
    return [(cell, config, gds_dir / f"{cell['name']}.gds") for config, gds_dir, names in SOURCES
            for cell in selected(json.loads(config.read_text()), config, names)["cells"]]


def view_sources() -> dict[str, dict]:
    """Each cell's chain from drawing to simulated netlist, hashed from the files as they are now."""
    sources = {}
    for cell, config, gds in layout_cells():
        name = cell["name"]
        report = NETLISTS / f"{name}.extract.json"
        sources[name] = {
            "layout_config": _rel(config), "layout_config_sha256": sha256(config),
            "gds": _rel(gds), "gds_sha256": sha256(gds),
            "extraction_report": _rel(report), "extraction_report_sha256": sha256(report),
            "extraction_klt_version": json.loads(report.read_text())["provenance"]["klt_version"],
            "netlist": _rel(NETLISTS / f"{name}.spice"), "netlist_sha256": sha256(NETLISTS / f"{name}.spice"),
            "simulated_netlist": _rel(BENCH / f"{name}.spice"),
            "simulated_netlist_sha256": sha256(BENCH / f"{name}.spice")}
    return sources


def require_klt(step: str) -> None:
    if klt_version().removeprefix("klt ") != KLT_BUILDS[step]:
        raise ViewError(f"{step} needs klt {KLT_BUILDS[step]} on PATH (the tie-column build), not {klt_version()}")


def netlist_problems() -> list[str]:
    """Where a simulated netlist is not the pinned build's extraction of its GDS, grounded."""
    problems = extraction_problems(layout_cells(), NETLISTS)
    return problems + [f"{name}: extracted by klt {s['extraction_klt_version']}, not {KLT_BUILDS['extract']}"
                       for name, s in view_sources().items()
                       if s["extraction_klt_version"] != KLT_BUILDS["extract"]]


def extract(pdk_root: str) -> None:
    """`klt extract` of every cell and the netlist to simulate, with its substrate grounded."""
    require_klt("extract")
    BENCH.mkdir(parents=True, exist_ok=True)
    for cell, _, gds in layout_cells():
        extract_cell(cell, gds, NETLISTS, pdk_root, substrate_tie_ohms=None)
        (BENCH / f"{cell['name']}.spice").write_text(bench_netlist(cell["name"], NETLISTS))


def characterize(pdk_dir: Path, workdir: Path | None = None) -> Path:
    """One `klt characterize` request over the five netlists; keeps its Liberty and one record.

    Nothing is written unless every cell's job evidence is complete. A ``workdir`` is
    kept, and a rerun with it resumes klt's submitted jobs.
    """
    require_klt("characterize")
    problems = netlist_problems()
    if problems:
        raise ViewError("; ".join(problems))
    pdk = pdk_provenance(pdk_dir)
    expected_worker_version(pdk)  # refuse before any paid fleet submission
    git, sources = git_provenance(ROOT), view_sources()
    cells = [spec for config, _, names in SOURCES for spec in cells_from_config(config, BENCH)
             if spec.name in names]
    request = build_library_request(cells, DEFAULT_CORNER, pdk_dir, library_name=NAME, backend="batch")
    with (nullcontext(workdir) if workdir else
          tempfile.TemporaryDirectory(prefix="sg13g2-add8-setback-")) as tmp:
        tmp = Path(tmp)
        response = run_klt(request, backend="batch", workdir=tmp, lib_path=tmp / "staged.lib",
                           resume=bool(workdir))
        verify_worker_pdk(response, pdk, tmp)
        raw = (tmp / "staged.lib").read_bytes()
        kept, evidence = {}, {}
        for cell in cells:
            with tempfile.TemporaryDirectory(prefix="sg13g2-add8-setback-evidence-") as staged:
                evidence[cell.name], found = current_evidence(
                    tmp / "out" / "cells" / cell.name, Path(staged), cell.name, BENCH)
            kept.update({(cell.name, name): content for name, content in found.items()})
    if view_sources() != sources:
        raise ViewError("a netlist or layout changed while it was being characterized; nothing recorded")
    data = {**build_run_data(response, "batch"), "pdk": pdk, "library": NAME, "commands": list(COMMANDS),
            "settle_ns": request["options"]["settle_ns"],
            "netlist_provenance": (f"`klt extract --parasitics` netlists in {_rel(NETLISTS)}, simulated with "
                                   f"the global substrate grounded ({_rel(BENCH)})"),
            "cells": [build_cell_data(response, c) for c in cells], "cell_evidence": evidence,
            "view_sources": sources, "raw_liberty_sha256": hashlib.sha256(raw).hexdigest()}
    path = record(data, git=git)
    for (cell, name), content in kept.items():
        (JOBS / cell).mkdir(parents=True, exist_ok=True)
        (JOBS / cell / name).write_bytes(content)
    RAW_LIB.write_bytes(raw)
    RUN.write_text(json.dumps({"evidence_record": path.stem, "evidence_record_sha256": sha256(path),
                               "raw_liberty_sha256": sha256(RAW_LIB)}, indent=2, sort_keys=True) + "\n")
    COMPARISON.write_text(comparison())
    return path


def record_data() -> dict:
    """The Data block of the record `run.json` names."""
    text = (RECORDS_DIR / f"{json.loads(RUN.read_text())['evidence_record']}.md").read_text()
    return json.loads(text.split("\n## Data\n")[1].split("```json")[1].split("```")[0])


def measurements(text: str) -> dict[str, dict[tuple, float]]:
    """Per cell of a Liberty: (metric, unit, arc or pin or state, edge) -> value at ``POINT``."""
    found = {}
    for cell, block in cell_blocks(text).items():
        values = found[cell] = {}
        # A pin group's own attributes precede its first timing or power group.
        for pin, body in re.findall(r"^    pin \((\w+)\) \{\n(.*?)^    \}", block, re.MULTILINE | re.DOTALL):
            for key, edge in (("capacitance", "average"), ("rise_capacitance", "rise"),
                              ("fall_capacitance", "fall")):
                for value in re.findall(rf"^      {key} : ([^;]+);", body, re.MULTILINE):
                    values["input capacitance", "pF", pin, edge] = float(value)
            for group in re.split(r"(?=\b(?:timing|internal_power) \(\))", body)[1:]:
                related = re.search(r'related_pin : "(\w+)"', group)[1]
                for table, rows in re.findall(r"\b(" + "|".join(TABLES) + r")\b.*?values \((.*?)\);", group,
                                              re.DOTALL):
                    metric, unit, edge = TABLES[table]
                    key = metric, unit, f"{related} -> {pin}", edge
                    if key in values:
                        raise ViewError(f"{cell}: more than one {table} table for {related} -> {pin}")
                    row = re.findall(r'"([^"]+)"', rows)[POINT[0]]
                    values[key] = float(row.split(",")[POINT[1]])
        for value, when in re.findall(r'leakage_power \(\) \{\s*value : ([^;]+);\s*when : "([^"]+)"', block):
            values["leakage", "pW", when, "static"] = float(value)
        values["leakage", "pW", "average", "static"] = float(re.search(r"cell_leakage_power : ([^;]+);", block)[1])
    return found


def comparison() -> str:
    """Setback against tie-column values at one grid point, from the two Liberty files."""
    tie, setback = measurements(TIE_LIB.read_text()), measurements(RAW_LIB.read_text())
    data = record_data()
    slew = data["axes"]["input_transition_ns"][POINT[0]]
    load = data["axes"]["output_load_pf"][POINT[1]]
    lines = ["# Row-setback against tie-column masters", "",
             "Written by `python3 -m sim.characterize.add8_setback characterize`; do not edit.", "",
             f"- Tie-column: `{_rel(TIE_LIB)}`", f"- Row-setback: `{_rel(RAW_LIB)}`, record `{data['record_id']}`",
             f"- Every table value is at input slew {slew} ns and output load {load} pF. "
             "TT, 1.20 V, 25 C. Leakage and input capacitance have no slew or load axis.",
             "- Delta is row-setback minus tie-column. These are comparisons, without a pass threshold."]
    for cell, values in setback.items():
        if values.keys() != tie[cell].keys():
            raise ViewError(f"{cell}: the two Liberty files do not hold the same arcs")
        lines += ["", f"## {cell}", "",
                  "| Metric | Unit | Arc, pin or state | Edge | Tie-column | Row-setback | Delta | Delta (%) |",
                  "|---|---|---|---|---:|---:|---:|---:|"]
        for key, new in values.items():
            old = tie[cell][key]
            percent = f"{100 * (new - old) / abs(old):+.2f}" if old else "n/a"
            metric, unit, arc, edge = key
            lines.append(f"| {metric} | {unit} | `{arc}` | {edge} | {old:.6g} | {new:.6g} | {new - old:+.4g} | {percent} |")
    return "\n".join(lines) + "\n"


def check() -> list[str]:
    """Problems between the drawings and the raw Liberty; empty when every link holds."""
    run = json.loads(RUN.read_text())
    path = RECORDS_DIR / f"{run['evidence_record']}.md"
    if not path.is_file():
        return ["the characterization record is missing"]
    problems = [f"{_rel(f)} does not match the sha256 in {_rel(RUN)}"
                for f, key in ((path, "evidence_record_sha256"), (RAW_LIB, "raw_liberty_sha256"))
                if sha256(f) != run[key]]
    data, sources = record_data(), view_sources()
    if data["klt"]["provenance_version"] != KLT_BUILDS["characterize"]:
        problems.append(f"record {path.stem} is not from klt {KLT_BUILDS['characterize']}")
    if data["raw_liberty_sha256"] != sha256(RAW_LIB):
        problems.append(f"{_rel(RAW_LIB)} is not the Liberty record {path.stem} produced")
    for name in sorted(set(sources) | set(data["view_sources"])):
        if data["view_sources"].get(name) != sources.get(name):
            problems.append(f"{name}: the layout or netlists are not those record {path.stem} characterized")
    problems += netlist_problems()
    for name in sources:
        found, more = job_evidence(JOBS / name, name, BENCH)
        problems += more
        if found != data["cell_evidence"].get(name):
            problems.append(f"{name}: the job evidence is not what record {path.stem} holds")
    problems += table_problems(RAW_LIB.read_text(), data["cells"])
    if not COMPARISON.is_file() or COMPARISON.read_text() != comparison():
        problems.append(f"{_rel(COMPARISON)} is not what the two Liberty files give")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sim.characterize.add8_setback")
    ap.add_argument("step", choices=["extract", "characterize", "check"])
    ap.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT", ""), help="for extract")
    ap.add_argument("--pdk-dir", type=Path, help="for characterize: a clean IHP-Open-PDK ihp-sg13g2 checkout")
    ap.add_argument("--workdir", type=Path, help="for characterize: keep klt's work here and resume from it")
    args = ap.parse_args(argv)
    if args.step == "extract":
        extract(args.pdk_root)
    elif args.step == "characterize":
        if not args.pdk_dir:
            ap.error("characterize needs --pdk-dir")
        print(characterize(args.pdk_dir.resolve(), args.workdir.resolve() if args.workdir else None))
    else:
        problems = check()
        print("\n".join(problems) or "pass")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
