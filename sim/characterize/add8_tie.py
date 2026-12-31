"""The add8 benchmark view of the 17 tie-column cells, all from extracted netlists (issues #546, #564).

    PDK_ROOT=<root> python3 -m sim.characterize.add8_tie extract
    python3 -m sim.characterize.add8_tie characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2
    python3 -m sim.characterize.add8_tie check

``extract`` writes one parasitic-annotated netlist per cell (`klt extract`) from
the layouts named in ``SOURCES`` (``layout/tie``, ``layout/pilot/abuttable``,
``layout/tie-maze`` and ``layout/tie-closure``). ``characterize``
measures those 17 netlists (each with its global substrate grounded, so that
the instances of one deck do not couple) in one `klt characterize` request, at the typical
corner with the table axes and settling window of the benchmark baseline, and
publishes the Liberty (each cell with the area of its own layout), a LEF, a
sidecar and one appended record. No existing view is read or written: nothing
is merged in. It refuses cells drawn at more than one gate pitch, and netlists
that are not the parasitic extraction of the committed GDS. ``check`` is
tool-free and verifies the committed files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from ..harness.report import git_provenance
from .add8_ext import ViewError, cell_blocks, gen_abstracts, lef_macro_blocks, sha256
from .request import DEFAULT_CORNER, build_library_request, cells_from_config, library_view_name
from .runner import (RECORDS_DIR, build_cell_data, build_run_data, expected_worker_version, pdk_provenance,
                     provenance_for, record, run_klt, verify_worker_pdk)

ROOT = Path(__file__).resolve().parents[2]
NAME = library_view_name(DEFAULT_CORNER, family="sg13g2_stdcells_add8_tie")
LIB = ROOT / "views" / f"{NAME}.lib"
LEF = ROOT / "views" / "sg13g2_stdcells_add8_tie.lef"
PROVENANCE = Path(str(LIB) + ".provenance")
BASELINE_PROVENANCE = ROOT / "views" / (
    f"{library_view_name(DEFAULT_CORNER, family='sg13g2_stdcell_add8_baseline')}.lib.provenance")
def _source(directory: str, *names: str) -> tuple[Path, Path, tuple[str, ...]]:
    base = ROOT / "layout" / directory
    return base / "config.json", base / "gds", tuple(f"sg13g2_{n}" for n in names)


#: (layout config, its GDS directory, the cells taken from it). A config may hold more
#: cells than are taken: the tie-maze `nor3_1` fails some neighbour placements, so
#: `nor3_1` comes from layout/tie-closure only.
SOURCES = (
    _source("tie", "inv_1", "inv_2", "inv_4", "nor2_1", "a21oi_1", "o21ai_1"),
    _source("pilot/abuttable", "nand2_1"),
    _source("tie-maze", "nand2_2", "nand3_1", "nand4_1", "nor2_2", "a22oi_1", "and2_1", "or2_1",
            "or2_2", "buf_1"),
    _source("tie-closure", "nor3_1"),
)
NETLISTS = Path(__file__).resolve().parent / "add8_tie"
#: Per cell, the netlist klt simulates: the extraction with its substrate grounded.
BENCH = NETLISTS / "bench"
#: klt puts every grid point, leakage state and pin probe in one deck. The extraction
#: declares `.GLOBAL vsubs` with only 1 TOhm to ground, so without this source all
#: those instances share one floating substrate and each one's edges move the others.
#: On silicon the substrate is held by taps to ground, taken here as ideal.
SUBSTRATE_TIE = ("\n* sim/characterize/add8_tie.py: ground the global substrate so that the test\n"
                 "* instances of one deck cannot couple through it.\n"
                 "Vsubs_ground vsubs 0 DC 0\n")
#: Per cell, what klt and the worker wrote for the simulation the tables come from.
JOBS = NETLISTS / "jobs"
EVIDENCE = {"testbench.spice": "testbench.spice", "sim-report.json": "sim-report.json",
            "batch-receipt.json": "sim/batch-receipt.json"}

LEF_NOTE = ("# add8 benchmark only (issues #546, #564): the tie-column cells of layout/tie, pilot/abuttable,\n"
            "# tie-maze and tie-closure (0.58 um gate pitch). The SITE is their 0.42 um width step.\n"
            "# This file is not evidence that the cells place in one row.\n")


def _rel(path: Path) -> str:
    return str(Path(path).relative_to(ROOT))


def selected(config: dict, path: Path, names: tuple[str, ...]) -> dict:
    """``config`` with only the cells ``names``; refuses a name it does not hold exactly once."""
    cells = [c for c in config["cells"] if c["name"] in names]
    if sorted(c["name"] for c in cells) != sorted(names):
        raise ViewError(f"{path}: does not hold each of {', '.join(names)} exactly once")
    return {**config, "cells": cells}


def layout_cells() -> list[tuple[dict, Path, Path]]:
    """(cell entry, layout config, GDS) for every cell of the view, each cell once."""
    found = [(cell, config, gds_dir / f"{cell['name']}.gds")
             for config, gds_dir, names in SOURCES
             for cell in selected(json.loads(config.read_text()), config, names)["cells"]]
    taken = [cell["name"] for cell, _, _ in found]
    if len(set(taken)) != len(taken):
        raise ViewError("a cell is taken from more than one layout source")
    return found


def gate_pitch() -> int:
    """The one gate pitch of every source config; refuses a mixed set."""
    pitches = {json.loads(config.read_text())["layout"]["gate_pitch_nm"] for config, *_ in SOURCES}
    if len(pitches) != 1:
        raise ViewError(f"the cells are drawn at more than one gate pitch: {sorted(pitches)} nm")
    return pitches.pop()


def bench_netlist(name: str) -> str:
    """The text of the simulated netlist, derived from the extraction and nothing else."""
    text = (NETLISTS / f"{name}.spice").read_text()
    if ".GLOBAL vsubs" not in text:
        raise ViewError(f"{name}: the extraction declares no global vsubs to ground")
    return text + SUBSTRATE_TIE


def view_sources() -> dict[str, dict]:
    """What each cell's tables and area come from, hashed from the files as they are now."""
    pitch = gate_pitch()
    return {cell["name"]: {"netlist": _rel(NETLISTS / f"{cell['name']}.spice"),
                           "netlist_sha256": sha256(NETLISTS / f"{cell['name']}.spice"),
                           "simulated_netlist": _rel(BENCH / f"{cell['name']}.spice"),
                           "simulated_netlist_sha256": sha256(BENCH / f"{cell['name']}.spice"),
                           "layout_config": _rel(config), "layout_config_sha256": sha256(config),
                           "gds": _rel(gds), "gds_sha256": sha256(gds), "gate_pitch_nm": pitch}
            for cell, config, gds in layout_cells()}


def extraction_problems() -> list[str]:
    """Where a netlist is not the parasitic extraction of the cell's committed GDS."""
    problems = []
    for cell, _, gds in layout_cells():
        name = cell["name"]
        report = json.loads((NETLISTS / f"{name}.extract.json").read_text())
        if report["provenance"]["input"]["content_hash"] != "sha256:" + sha256(gds):
            problems.append(f"{name}: the extraction read another GDS")
        if report["netlist_sha256"].removeprefix("sha256:") != sha256(NETLISTS / f"{name}.spice"):
            problems.append(f"{name}: the netlist is not the one the extraction wrote")
        parasitics = report.get("parasitics") or {}
        if not (parasitics.get("r_count") and parasitics.get("c_count")):
            problems.append(f"{name}: the extraction wrote no parasitic R and C")
        bench = BENCH / f"{name}.spice"
        if not bench.is_file() or bench.read_text() != bench_netlist(name):
            problems.append(f"{name}: the simulated netlist is not the extraction with its substrate grounded")
    return problems


def job_evidence(cell_dir: Path, name: str) -> tuple[dict, list[str]]:
    """What one cell's job files show, and where they do not tie it to the committed netlist.

    ``cell_dir`` holds the files named in ``EVIDENCE``. The worker's report gives
    the hashes of the testbench and of every file it included, as staged: those
    must be the kept testbench and the committed bench netlist, and nothing else. Files
    are matched by digest, because the paths klt reports depend on where the work
    directory is (a path outside its checkout is ``null``). The batch receipt
    must name the same job and the same included netlist.
    """
    paths = {k: cell_dir / k for k in EVIDENCE}
    if not all(p.is_file() for p in paths.values()):
        return {}, [f"{name}: a job evidence file is missing"]
    report = json.loads(paths["sim-report.json"].read_text())
    receipt = json.loads(paths["batch-receipt.json"].read_text())
    netlist = BENCH / f"{name}.spice"
    closure = report["environment"].get("netlist_closure") or []
    testbench, problems = sha256(paths["testbench.spice"]), []
    if not testbench == report["environment"].get("netlist_sha256") == receipt.get("netlist_sha256"):
        problems.append(f"{name}: the job did not simulate the kept testbench")
    if sorted(c["sha256"] for c in closure) != sorted([testbench, sha256(netlist)]):
        problems.append(f"{name}: the job did not include the committed netlist")
    job_id = (report["environment"].get("remote") or {}).get("job_id")
    if not job_id or receipt.get("job_id") != job_id:
        problems.append(f"{name}: the batch receipt is not the report's job")
    if [c["sha256"] for c in receipt.get("netlist_closure") or []] != [sha256(netlist)]:
        problems.append(f"{name}: the batch receipt's included netlist is not the committed one")
    if report.get("status") != "pass":
        problems.append(f"{name}: the job did not pass")
    return ({"job_id": receipt.get("job_id"), "netlist_sha256": sha256(netlist),
             **{f"{Path(k).stem.replace('-', '_')}_sha256": sha256(p) for k, p in paths.items()}}, problems)


def extract(pdk_root: str) -> None:
    """`klt extract` of every cell, run from the repo root so paths stay relative."""
    NETLISTS.mkdir(exist_ok=True)
    for cell, _, gds in layout_cells():
        name = cell["name"]
        pins = ",".join([*cell["inputs"], *sorted(cell["outputs"]), "VDD", "VSS"])
        proc = subprocess.run(
            ["klt", "extract", _rel(gds), "--deck", "sg13g2", "--parasitics", "--pins", pins,
             "--top", name, "--pdk", "sg13g2", "--pdk-root", pdk_root,
             "-o", _rel(NETLISTS / f"{name}.spice"), "--format", "json"],
            cwd=ROOT, capture_output=True, text=True, check=False)
        if proc.returncode:
            raise ViewError(f"klt extract failed on {name}: {proc.stdout}{proc.stderr}"[:4000])
        (NETLISTS / f"{name}.extract.json").write_text(proc.stdout)
        BENCH.mkdir(exist_ok=True)
        (BENCH / f"{name}.spice").write_text(bench_netlist(name))


def layout_views() -> tuple[str, dict[str, str]]:
    """The LEF and each cell's area, both read from the committed GDS.

    The SITE is the cells' width step (`cell_width_step_nm`, 420), not their gate
    pitch: every width is a multiple of the former and `gen_abstracts` refuses
    one that is not a multiple of the SITE.
    """
    built = []
    for config_path, gds_dir, names in SOURCES:
        config = selected(gen_abstracts._load_config(config_path), config_path, names)
        site = config["layout"]["cell_width_step_nm"]
        config = {**config, "layout": {**config["layout"], "gate_pitch_nm": site}}
        built.append(gen_abstracts.build(config, gds_dir))
    (text, areas), *others = built
    for other, more in others:
        if other.split("\nMACRO ")[0].split("\n", 1)[1] != text.split("\nMACRO ")[0].split("\n", 1)[1]:
            raise ViewError("the layout configs give different SITEs")
        macros = "".join(f"\n{block}" for block in lef_macro_blocks(other).values())
        head, end, tail = text.rpartition("END LIBRARY")
        text = head + macros + end + tail if end else text + macros
        areas = {**areas, **more}
    header = "# Written by sim/characterize/add8_tie.py; do not edit.\n"
    return header + LEF_NOTE + text, areas


def current_evidence(cell_out: Path, staged: Path, name: str) -> tuple[dict, dict[str, bytes]]:
    """One cell's evidence from this attempt's output only, and the bytes that were checked.

    ``staged`` is an empty directory. Every file of ``EVIDENCE`` must be there:
    nothing left by an earlier attempt stands in for a missing one.
    """
    kept = {k: (cell_out / source).read_bytes() for k, source in EVIDENCE.items()
            if (cell_out / source).is_file()}
    for k, content in kept.items():
        (staged / k).write_bytes(content)
    evidence, problems = job_evidence(staged, name)
    if problems:
        raise ViewError("; ".join(problems))
    return evidence, kept


def characterize(pdk_dir: Path, lib: Path = LIB, lef: Path = LEF,
                 records_dir: Path = RECORDS_DIR, workdir: Path | None = None,
                 jobs_dir: Path = JOBS) -> Path:
    """One `klt characterize` request over the 17 extracted netlists; publishes the view.

    Batch fleet only: `check` requires each cell's job evidence, which only a
    fleet job writes. Composed here, like `add8_ext.measure`, because the item 9
    attestation pins the runner's bytes. A ``workdir`` is kept, and a rerun with it resumes klt's
    submitted jobs.
    """
    gate_pitch()  # refuse a mixed set before anything else
    stale = extraction_problems()
    if stale:
        raise ViewError("; ".join(stale))
    pdk = pdk_provenance(pdk_dir)
    expected_worker_version(pdk)  # refuse before any paid fleet submission
    git = git_provenance(ROOT)
    sources = view_sources()
    cells = [spec for config, _, names in SOURCES for spec in cells_from_config(config, BENCH)
             if spec.name in names]
    request = build_library_request(cells, DEFAULT_CORNER, pdk_dir, library_name=NAME, backend="batch")
    lef_text, areas = layout_views()
    with (nullcontext(workdir) if workdir else
          tempfile.TemporaryDirectory(prefix="sg13g2-add8-tie-")) as tmp:
        tmp = Path(tmp)
        response = run_klt(request, backend="batch", workdir=tmp, lib_path=tmp / "staged.lib",
                           resume=bool(workdir))
        verify_worker_pdk(response, pdk, tmp)
        data = {**build_run_data(response, "batch"), "pdk": pdk, "library": NAME,
                "netlist_provenance": (f"`klt extract --parasitics` netlists in {_rel(NETLISTS)}, every "
                                       f"layout at a {gate_pitch()} nm gate pitch, simulated with the global substrate "
                                       f"grounded ({_rel(BENCH)})"),
                "cells": [build_cell_data(response, c) for c in cells]}
        raw = (tmp / "staged.lib").read_bytes()
        kept, evidence = {}, {}
        for cell in cells:
            with tempfile.TemporaryDirectory(prefix="sg13g2-add8-tie-evidence-") as staged:
                evidence[cell.name], found = current_evidence(
                    tmp / "out" / "cells" / cell.name, Path(staged), cell.name)
            kept.update({(cell.name, name): content for name, content in found.items()})
    if view_sources() != sources:
        raise ViewError("a netlist or layout changed while it was being characterized; nothing recorded")
    data.update(cell_evidence=evidence, view_sources=sources, raw_liberty_sha256=hashlib.sha256(raw).hexdigest())
    path = record(data, records_dir=records_dir, git=git)
    data["record_id"] = path.stem
    for (cell, name), content in kept.items():
        (jobs_dir / cell).mkdir(parents=True, exist_ok=True)
        (jobs_dir / cell / name).write_bytes(content)
    lib.write_text(gen_abstracts.apply_areas(raw.decode(), areas))
    lef.write_text(lef_text)
    sidecar = provenance_for(SOURCES[0][0], response["corner"], data, git=git)
    del sidecar["config"], sidecar["config_sha256"]  # per cell below: there are several configs
    sidecar.update(liberty_sha256=sha256(lib), lef=_rel(LEF), lef_sha256=sha256(lef),
                   cells={n: {**s, "tables_from": path.stem} for n, s in sources.items()})
    Path(str(lib) + ".provenance").write_text(json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
    return path


def table_problems(text: str, cells: list[dict]) -> list[str]:
    """Where the record's per-cell tables and leakage are not the Liberty's (to its 6 digits)."""
    def numbers(s: str) -> list[float]:
        return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", s)]

    def same(a: list[float], b: list[float]) -> bool:
        return len(a) == len(b) and all(math.isclose(x, y, rel_tol=1e-5, abs_tol=1e-12) for x, y in zip(a, b))

    blocks, problems = cell_blocks(text), []
    if sorted(c["cell"] for c in cells) != sorted(blocks):
        return ["the record's cells are not the Liberty's"]
    for cell in cells:
        block = blocks[cell["cell"]]
        found = {}
        for group in re.split(r"(?=\b(?:timing|internal_power) \(\))", block)[1:]:
            pin = re.search(r'related_pin : "(\w+)"', group)[1]
            for name, values in re.findall(
                    r"\b(cell_rise|cell_fall|rise_transition|fall_transition|rise_power|fall_power)\b"
                    r".*?values \((.*?)\);", group, re.DOTALL):
                found.setdefault((pin, name), []).append(numbers(values.replace("\\", " ")))
        recorded = {}
        for arc in cell["arcs"]:
            for name in ("cell_rise", "cell_fall", "rise_transition", "fall_transition",
                         "rise_power", "fall_power"):
                if name in arc:
                    recorded.setdefault((arc["related_pin"], name), []).append([v for row in arc[name] for v in row])
        if sorted(found) != sorted(recorded) or not all(
                len(found[k]) == len(recorded[k]) and all(map(same, found[k], recorded[k])) for k in found):
            problems.append(f"{cell['cell']}: the record's tables are not the Liberty's")
        leakage = cell["leakage"]
        average = numbers(" ".join(re.findall(r"cell_leakage_power : ([^;]+);", block)))
        states = numbers(" ".join(re.findall(r"leakage_power \(\) \{\s*value : ([^;]+);", block)))
        if not (same(average, [leakage["cell_leakage_power_pw"]])
                and same(states, [s["value_pw"] for s in leakage["states"]])):
            problems.append(f"{cell['cell']}: the record's leakage is not the Liberty's")
    return problems


def check() -> list[str]:
    """Problems with the committed files; empty when they agree with their sources."""
    prov = json.loads(PROVENANCE.read_text())
    path = RECORDS_DIR / f"{prov['evidence_record']}.md"
    if not path.is_file():
        return ["the characterization record is missing"]
    data = json.loads(path.read_text().split("\n## Data\n")[1].split("```json")[1].split("```")[0])
    problems = [f"{_rel(f)} does not match its recorded sha256"
                for f, key in ((LIB, "liberty_sha256"), (LEF, "lef_sha256")) if sha256(f) != prov[key]]
    sources = view_sources()
    problems += table_problems(LIB.read_text(), data["cells"])
    if data["view_sources"] != sources:
        problems.append(f"the netlists or layouts are not those record {path.stem} characterized")
    for name in sources:
        found, more = job_evidence(JOBS / name, name)
        problems += more
        if found != data.get("cell_evidence", {}).get(name):
            problems.append(f"{name}: the job evidence is not what record {path.stem} holds")
    if prov["cells"] != {n: {**s, "tables_from": path.stem} for n, s in data["view_sources"].items()}:
        problems.append("the sidecar's cells are not the record's")
    text = LIB.read_text()
    if hashlib.sha256(gen_abstracts.strip_areas(text).encode()).hexdigest() != data["raw_liberty_sha256"]:
        problems.append(f"{_rel(LIB)} without its areas is not the Liberty record {path.stem} produced")
    lef_text, areas = layout_views()
    if LEF.read_text() != lef_text:
        problems.append(f"{_rel(LEF)} is not what the committed GDS gives")
    if sorted(cell_blocks(text)) != sorted(sources):
        problems.append("the Liberty cell set differs from the layouts")
    if gen_abstracts.liberty_areas(text) != {n: [a] for n, a in areas.items()}:
        problems.append("a Liberty area is not its layout's")
    return problems + extraction_problems()


def baseline_differences() -> list[str]:
    """Characterization settings on which this view and the baseline view differ."""
    mine, base = json.loads(PROVENANCE.read_text()), json.loads(BASELINE_PROVENANCE.read_text())
    return [k for k in ("klt_version", "simulator", "pdk", "corner") if mine[k] != base[k]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sim.characterize.add8_tie")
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
        workdir = args.workdir.resolve() if args.workdir else None
        print(characterize(args.pdk_dir.resolve(), workdir=workdir))
        print("differs from the baseline view:", baseline_differences())
    else:
        problems = check()
        print("\n".join(problems) or "pass")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
