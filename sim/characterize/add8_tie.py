"""The add8 benchmark view of the seven tie-column cells, all from extracted netlists (issue #546).

    PDK_ROOT=<root> python3 -m sim.characterize.add8_tie extract
    python3 -m sim.characterize.add8_tie characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2
    python3 -m sim.characterize.add8_tie check

``extract`` writes one parasitic-annotated netlist per cell (`klt extract`) from
the layouts of ``layout/tie`` and ``layout/pilot/abuttable``. ``characterize``
measures those seven netlists in one `klt characterize` request, at the typical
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
import os
import subprocess
import sys
import tempfile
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
#: (layout config, its GDS directory). The second holds the one `nand2_1`.
SOURCES = ((ROOT / "layout" / "tie" / "config.json", ROOT / "layout" / "tie" / "gds"),
           (ROOT / "layout" / "pilot" / "abuttable" / "config.json",
            ROOT / "layout" / "pilot" / "abuttable" / "gds"))
NETLISTS = Path(__file__).resolve().parent / "add8_tie"

LEF_NOTE = ("# add8 benchmark only (issue #546): the tie-column cells of layout/tie and\n"
            "# layout/pilot/abuttable (0.58 um gate pitch). The SITE is their 0.42 um width step.\n"
            "# This file is not evidence that the cells place in one row.\n")


def _rel(path: Path) -> str:
    return str(Path(path).relative_to(ROOT))


def layout_cells() -> list[tuple[dict, Path, Path]]:
    """(cell entry, layout config, GDS) for every cell of the view."""
    return [(cell, config, gds_dir / f"{cell['name']}.gds")
            for config, gds_dir in SOURCES for cell in json.loads(config.read_text())["cells"]]


def gate_pitch() -> int:
    """The one gate pitch of every source config; refuses a mixed set."""
    pitches = {json.loads(config.read_text())["layout"]["gate_pitch_nm"] for config, _ in SOURCES}
    if len(pitches) != 1:
        raise ViewError(f"the cells are drawn at more than one gate pitch: {sorted(pitches)} nm")
    return pitches.pop()


def view_sources() -> dict[str, dict]:
    """What each cell's tables and area come from, hashed from the files as they are now."""
    pitch = gate_pitch()
    return {cell["name"]: {"netlist": _rel(NETLISTS / f"{cell['name']}.spice"),
                           "netlist_sha256": sha256(NETLISTS / f"{cell['name']}.spice"),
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
    return problems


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


def layout_views() -> tuple[str, dict[str, str]]:
    """The LEF and each cell's area, both read from the committed GDS.

    The SITE is the cells' width step (`cell_width_step_nm`, 420), not their gate
    pitch: every width is a multiple of the former and `gen_abstracts` refuses
    one that is not a multiple of the SITE.
    """
    built = []
    for config_path, gds_dir in SOURCES:
        config = gen_abstracts._load_config(config_path)
        site = config["layout"]["cell_width_step_nm"]
        config = {**config, "layout": {**config["layout"], "gate_pitch_nm": site}}
        built.append(gen_abstracts.build(config, gds_dir))
    (text, areas), *others = built
    for other, more in others:
        if other.split("\nMACRO ")[0].split("\n", 1)[1] != text.split("\nMACRO ")[0].split("\n", 1)[1]:
            raise ViewError("the two layout configs give different SITEs")
        macros = "".join(f"\n{block}" for block in lef_macro_blocks(other).values())
        head, end, tail = text.rpartition("END LIBRARY")
        text = head + macros + end + tail if end else text + macros
        areas = {**areas, **more}
    header = "# Written by sim/characterize/add8_tie.py; do not edit.\n"
    return header + LEF_NOTE + text, areas


def characterize(pdk_dir: Path, backend: str = "batch", lib: Path = LIB, lef: Path = LEF,
                 records_dir: Path = RECORDS_DIR) -> Path:
    """One `klt characterize` request over the seven extracted netlists; publishes the view.

    Composed here, like `add8_ext.measure`, because the item 9 attestation pins
    the runner's bytes.
    """
    gate_pitch()  # refuse a mixed set before anything else
    stale = extraction_problems()
    if stale:
        raise ViewError("; ".join(stale))
    pdk = pdk_provenance(pdk_dir)
    if backend == "batch":
        expected_worker_version(pdk)  # refuse before any paid fleet submission
    git = git_provenance(ROOT)
    sources = view_sources()
    cells = [spec for config, _ in SOURCES for spec in cells_from_config(config, NETLISTS)]
    request = build_library_request(cells, DEFAULT_CORNER, pdk_dir, library_name=NAME, backend=backend)
    lef_text, areas = layout_views()
    with tempfile.TemporaryDirectory(prefix="sg13g2-add8-tie-") as tmp:
        tmp = Path(tmp)
        response = run_klt(request, backend=backend, workdir=tmp / "work", lib_path=tmp / "staged.lib")
        if backend == "batch":
            verify_worker_pdk(response, pdk, tmp / "work")
        data = {**build_run_data(response, backend), "pdk": pdk, "library": NAME,
                "netlist_provenance": (f"`klt extract --parasitics` netlists in {_rel(NETLISTS)}, every "
                                       f"layout at a {gate_pitch()} nm gate pitch"),
                "cells": [build_cell_data(response, c) for c in cells]}
        raw = (tmp / "staged.lib").read_bytes()
    if view_sources() != sources:
        raise ViewError("a netlist or layout changed while it was being characterized; nothing recorded")
    data.update(view_sources=sources, raw_liberty_sha256=hashlib.sha256(raw).hexdigest())
    path = record(data, records_dir=records_dir, git=git)
    data["record_id"] = path.stem
    lib.write_text(gen_abstracts.apply_areas(raw.decode(), areas))
    lef.write_text(lef_text)
    sidecar = provenance_for(SOURCES[0][0], response["corner"], data, git=git)
    del sidecar["config"], sidecar["config_sha256"]  # per cell below: there are two configs
    sidecar.update(liberty_sha256=sha256(lib), lef=_rel(LEF), lef_sha256=sha256(lef),
                   cells={n: {**s, "tables_from": path.stem} for n, s in sources.items()})
    Path(str(lib) + ".provenance").write_text(json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
    return path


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
    if data["view_sources"] != sources:
        problems.append(f"the netlists or layouts are not those record {path.stem} characterized")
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
    ap.add_argument("--backend", choices=["local", "batch"], default="batch",
                    help="for characterize (default: %(default)s)")
    args = ap.parse_args(argv)
    if args.step == "extract":
        extract(args.pdk_root)
    elif args.step == "characterize":
        if not args.pdk_dir:
            ap.error("characterize needs --pdk-dir")
        print(characterize(args.pdk_dir.resolve(), args.backend))
        print("differs from the baseline view:", baseline_differences())
    else:
        problems = check()
        print("\n".join(problems) or "pass")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
