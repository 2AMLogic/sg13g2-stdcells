"""The add8 benchmark view with `nor2_1`, `a21oi_1` and `o21ai_1` added (issue #540).

    PDK_ROOT=<root> python3 -m sim.characterize.add8_ext extract
    python3 -m sim.characterize.add8_ext characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2 \
        --supersedes "<record id>: why it is replaced"
    python3 -m sim.characterize.add8_ext check

``extract`` writes one parasitic-annotated netlist per folded cell (`klt extract`),
with its substrate net hard-tied to ground.
``characterize`` measures those netlists with the same runner, table axes and
settling window as the four-cell benchmark view, keeps klt's Liberty as
``add8_ext/three_cells.lib``, and ``merge`` then writes a *new* Liberty and
LEF: the four cells of ``views/sg13g2_stdcells_add8_own_tt_1p20v_25c.lib``, byte
for byte, plus the three, each with the area of its own layout. No existing view
is written. ``check`` is tool-free and verifies the committed files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from ..harness.report import git_provenance
from .request import DEFAULT_CORNER, build_library_request, cells_from_config, library_view_name
from .runner import (RECORDS_DIR, build_cell_data, build_run_data, expected_worker_version, pdk_provenance,
                     provenance_for, record, run_klt, verify_worker_pdk)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "layout"))
import gen_abstracts  # noqa: E402  (layout/ is a script directory, not a package)

NAME = library_view_name(DEFAULT_CORNER, family="sg13g2_stdcells_add8_ext")
LIB = ROOT / "views" / f"{NAME}.lib"
LEF = ROOT / "views" / "sg13g2_stdcells_add8_ext.lef"
PROVENANCE = Path(str(LIB) + ".provenance")
BASE_LIB = ROOT / "views" / f"{library_view_name(DEFAULT_CORNER, family='sg13g2_stdcells_add8_own')}.lib"
BASE_LEF = ROOT / "views" / "sg13g2_stdcells.lef"
BASE_CONFIG = ROOT / "layout" / "example_config.json"
CONFIG = ROOT / "layout" / "folded" / "config.json"
GDS_DIR = ROOT / "layout" / "folded" / "gds"
NETLISTS = Path(__file__).resolve().parent / "add8_ext"
#: klt's own output for the three added cells, before areas and the merge.
RAW_LIB = NETLISTS / "three_cells.lib"

LEF_NOTE = ("# add8 benchmark only (issue #540): the macros of sg13g2_stdcells.lef (0.42 um gate\n"
            "# pitch) plus three of layout/folded (0.58 um). The latter are not multiples of the\n"
            "# SITE width, so this file is not evidence that the cells place in one row.\n")

#: Largest substrate-to-ground resistance a characterized netlist may carry. One
#: deck holds every test instance of a cell and they share the global substrate
#: net, so a high-impedance tie lets them drive each other through it (issue #562).
MAX_SUBSTRATE_TIE_OHMS = 1.0


class ViewError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    return str(Path(path).relative_to(ROOT))


def folded_cells(config: Path = CONFIG) -> list[dict]:
    return json.loads(config.read_text())["cells"]


def cell_blocks(text: str) -> dict[str, str]:
    """Each Liberty cell group, verbatim, by name."""
    pattern = r"^([ \t]*)cell\s*\((\w+)\)\s*\{.*?^\1\}\n"
    return {m[2]: m[0] for m in re.finditer(pattern, text, re.MULTILINE | re.DOTALL)}


def lef_macro_blocks(text: str) -> dict[str, str]:
    return {m[1]: m[0] for m in re.finditer(r"^MACRO (\S+)\n.*?^END \1\n", text, re.MULTILINE | re.DOTALL)}


def netlist_hashes() -> dict[str, str]:
    """sha256 of each netlist the three-cell characterization simulates, by cell."""
    return {c["name"]: sha256(NETLISTS / f"{c['name']}.spice") for c in folded_cells()}


def gds_hashes() -> dict[str, str]:
    """sha256 of each folded GDS the netlists are extracted from, by cell."""
    return {c["name"]: sha256(GDS_DIR / f"{c['name']}.gds") for c in folded_cells()}


def substrate_tie_problems(name: str, netlist: str) -> list[str]:
    """Why ``netlist`` does not hold its extracted substrate at ground; empty when it does."""
    nets = re.findall(r"^\.GLOBAL[ \t]+(\S+)", netlist, re.MULTILINE | re.IGNORECASE)
    if not nets:
        return [f"{name}: the netlist declares no global substrate net"]
    problems = []
    for net in nets:
        ties = re.findall(rf"^R\S*[ \t]+{re.escape(net)}[ \t]+0[ \t]+(\S+)[ \t]*$", netlist, re.MULTILINE)
        try:
            tied = any(0 <= float(ohms) <= MAX_SUBSTRATE_TIE_OHMS for ohms in ties)
        except ValueError:
            tied = False
        if not tied:
            problems.append(f"{name}: substrate net {net} has no tie to ground of at most "
                            f"{MAX_SUBSTRATE_TIE_OHMS:g} ohm (found: {', '.join(ties) or 'none'})")
    return problems


def report_digest_problems(name: str, report: dict, gds_sha256: str, netlist_sha256: str) -> list[str]:
    """Why ``report``, a loaded `klt extract` report, is not of that GDS writing that netlist.

    The two digests are the bare sha256 hex of the files as they are now. The report's
    netlist digest is accepted with or without a ``sha256:`` prefix.
    """
    problems = []
    if report["provenance"]["input"]["content_hash"] != "sha256:" + gds_sha256:
        problems.append(f"{name}: the extraction read another GDS")
    if report["netlist_sha256"].removeprefix("sha256:") != netlist_sha256:
        problems.append(f"{name}: the netlist is not the one the extraction wrote")
    return problems


def extraction_problems() -> list[str]:
    """Why the netlists are not what their extraction reports wrote from the present GDS."""
    problems = []
    gds, netlists = gds_hashes(), netlist_hashes()
    for name in netlists:
        report = json.loads((NETLISTS / f"{name}.extract.json").read_text())
        problems += report_digest_problems(name, report, gds[name], netlists[name])
    return problems


def characterization_problems() -> list[str]:
    """Where the netlists, GDS, layout config, raw Liberty or its sidecar are not those of the cited
    record, or a netlist leaves its substrate floating.

    The hashes are taken by `measure` when it runs klt and kept in the append-only record,
    so a later re-extraction or edit of the raw Liberty cannot be published under it.
    """
    run = json.loads(Path(str(RAW_LIB) + ".provenance").read_text())
    path = RECORDS_DIR / f"{run['evidence_record']}.md"
    if not path.is_file():
        return ["the characterization record is missing"]
    data = json.loads(path.read_text().split("\n## Data\n")[1].split("```json")[1].split("```")[0])
    if "netlist_sha256" not in data or "raw_liberty_sha256" not in data:
        return [f"record {path.stem} does not hold the hashes of its inputs and raw Liberty"]
    problems = extraction_problems()
    for cell in folded_cells():
        name = cell["name"]
        problems += substrate_tie_problems(name, (NETLISTS / f"{name}.spice").read_text())
    if data.get("gds_sha256") != gds_hashes():
        problems.append(f"the folded GDS are not the ones record {path.stem} names")
    simulated, present = data["netlist_sha256"], netlist_hashes()
    problems += [f"{name}: the netlist is not the one record {path.stem} characterized"
                 for name in sorted(set(simulated) | set(present)) if simulated.get(name) != present.get(name)]
    if sha256(RAW_LIB) != data["raw_liberty_sha256"]:
        problems.append(f"{_rel(RAW_LIB)} is not the Liberty record {path.stem} produced")
    if sha256(CONFIG) != run["config_sha256"]:
        problems.append(f"{_rel(CONFIG)} changed since record {path.stem}")
    return problems


#: klt writes these two from the run's cell list, so they differ between any two runs.
# DOTALL is scoped to the block comment: the attribute must stop at the end of its line.
_COMMENTS = re.compile(r"(?s:/\*.*?\*/)\n?|^[ \t]*comment[ \t]*:.*\n", re.MULTILINE)
MERGED_COMMENT = ("Merged by sim/characterize/add8_ext.py from `klt characterize` output of two runs; "
                  "see the .provenance sidecar for each cell's netlist, layout and record.")


def _header(text: str) -> str:
    """Everything before the first cell group, without the library's name and comments."""
    head = _COMMENTS.sub("", text[:re.search(r"^[ \t]*cell\s*\(", text, re.MULTILINE).start()])
    return re.sub(r"^library\s*\(\w+\)", "library ()", head, flags=re.MULTILINE)


def merge_liberty(base: str, added: str, name: str) -> str:
    """``base`` under the library name ``name`` with every cell group of ``added`` appended
    and, where ``base`` carries klt's comments, one that describes the merge.

    Refuses views whose headers (units, voltage, thresholds, table templates) differ.
    """
    if _header(base) != _header(added):
        raise ViewError("the two Liberty views have different headers (units, corner or table axes)")
    blocks = cell_blocks(added)
    clash = sorted(set(blocks) & set(cell_blocks(base)))
    if clash:
        raise ViewError(f"cells defined in both views: {', '.join(clash)}")
    body, closing, tail = base.rpartition("}")
    merged = body + "".join(blocks.values()) + closing + tail
    merged, count = re.subn(r"^library\s*\(\w+\)", f"library ({name})", merged, flags=re.MULTILINE)
    if count != 1:
        raise ViewError("expected exactly one library group")
    merged = re.sub(r"\A/\*.*?\*/", f"/*\n * {MERGED_COMMENT}\n */", merged, flags=re.DOTALL)
    return re.sub(r"^([ \t]*comment[ \t]*:).*$", lambda m: f'{m[1]} "{MERGED_COMMENT}";', merged,
                  flags=re.MULTILINE)


def folded_abstracts() -> tuple[str, dict[str, str]]:
    """``(lef, areas)`` of the folded cells, from one geometry-checked build of the committed GDS."""
    return gen_abstracts.build(gen_abstracts._load_config(CONFIG), GDS_DIR)


def merged_liberty(areas: dict[str, str]) -> str:
    """The base view plus the raw three-cell output with each cell's own layout area."""
    return merge_liberty(BASE_LIB.read_text(), gen_abstracts.apply_areas(RAW_LIB.read_text(), areas), NAME)


def merged_lef(folded_lef: str) -> str:
    """The shipped LEF plus every macro of the folded cells' LEF."""
    folded = lef_macro_blocks(folded_lef)
    header = ("# Written by sim/characterize/add8_ext.py; do not edit. The first block below is\n"
              "# sg13g2_stdcells.lef unchanged.\n")
    return header + LEF_NOTE + BASE_LEF.read_text() + "".join(f"\n{block}" for block in folded.values())


def extract_cell(cell: dict, gds: Path, out_dir: Path, pdk_root: str, *,
                 substrate_tie_ohms: str | None) -> None:
    """`klt extract --parasitics` of one cell, run from the repo root so paths stay relative.

    Writes ``<name>.spice`` and klt's report, verbatim, as ``<name>.extract.json`` in
    ``out_dir``. ``substrate_tie_ohms`` is klt's ``--substrate-tie-ohms``; ``None`` omits
    the flag and leaves the substrate as klt extracts it.
    """
    name = cell["name"]
    pins = ",".join([*cell["inputs"], *sorted(cell["outputs"]), "VDD", "VSS"])
    tie = [] if substrate_tie_ohms is None else ["--substrate-tie-ohms", substrate_tie_ohms]
    proc = subprocess.run(
        ["klt", "extract", _rel(gds), "--deck", "sg13g2", "--parasitics", *tie,
         "--pins", pins, "--top", name, "--pdk", "sg13g2", "--pdk-root", pdk_root,
         "-o", _rel(out_dir / f"{name}.spice"), "--format", "json"],
        cwd=ROOT, capture_output=True, text=True, check=False)
    if proc.returncode:
        raise ViewError(f"klt extract failed on {name}: {proc.stdout}{proc.stderr}"[:4000])
    (out_dir / f"{name}.extract.json").write_text(proc.stdout)


def extract(pdk_root: str) -> None:
    """`klt extract` of every folded cell, its substrate net hard-tied to ground."""
    NETLISTS.mkdir(exist_ok=True)
    for cell in folded_cells():
        extract_cell(cell, GDS_DIR / f"{cell['name']}.gds", NETLISTS, pdk_root, substrate_tie_ohms="0")


def measure(pdk_dir: Path, backend: str = "batch", lib: Path = RAW_LIB,
            records_dir: Path = RECORDS_DIR, supersedes: str | None = None) -> Path:
    """`runner.characterize_library` over the extracted netlists instead of generated ones.

    Composed here because the item 9 attestation pins the runner's bytes. Writes
    ``lib``, its sidecar and one appended record, which states ``supersedes`` when given.
    """
    pdk = pdk_provenance(pdk_dir)
    if backend == "batch":
        expected_worker_version(pdk)  # refuse before any paid fleet submission
    git = git_provenance(ROOT)
    cells = cells_from_config(CONFIG, NETLISTS)
    simulated, layouts = netlist_hashes(), gds_hashes()
    unfit = extraction_problems()
    unfit += [p for name in simulated
              for p in substrate_tie_problems(name, (NETLISTS / f"{name}.spice").read_text())]
    if unfit:
        raise ViewError("; ".join(unfit))  # before any paid fleet submission
    extraction = {name: json.loads((NETLISTS / f"{name}.extract.json").read_text())["provenance"]["klt_version"]
                  for name in simulated}
    request = build_library_request(cells, DEFAULT_CORNER, pdk_dir,
                                    library_name=library_view_name(DEFAULT_CORNER), backend=backend)
    with tempfile.TemporaryDirectory(prefix="sg13g2-add8-ext-") as tmp:
        tmp = Path(tmp)
        response = run_klt(request, backend=backend, workdir=tmp / "work", lib_path=tmp / "staged.lib")
        if backend == "batch":
            verify_worker_pdk(response, pdk, tmp / "work")
        data = {**build_run_data(response, backend), "pdk": pdk,
                "netlist_provenance": f"supplied netlists in {_rel(NETLISTS)}",
                "cells": [build_cell_data(response, c) for c in cells]}
        # The verified inputs must still be the ones on disk before anything is written.
        if netlist_hashes() != simulated:
            raise ViewError("a netlist changed while it was being characterized; nothing recorded")
        if gds_hashes() != layouts or extraction_problems():
            raise ViewError("a GDS or extraction report changed while the netlists were being "
                            "characterized; nothing recorded")
        lib.write_bytes((tmp / "staged.lib").read_bytes())
    data.update(netlist_sha256=simulated, raw_liberty_sha256=sha256(lib),
                gds_sha256=layouts, extraction_klt_version=extraction)
    if supersedes:
        data["supersedes"] = supersedes
    path = record(data, records_dir=records_dir, git=git)
    data["record_id"] = path.stem
    sidecar = provenance_for(CONFIG, response["corner"], data, git=git)
    Path(str(lib) + ".provenance").write_text(json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
    return path


def characterize(pdk_dir: Path, backend: str = "batch", supersedes: str | None = None) -> None:
    print(measure(pdk_dir, backend, supersedes=supersedes))
    merge()


def cell_sources(base: dict, run: dict) -> dict[str, dict]:
    """What the sidecar states about each cell: the files named after it, their hashes on
    disk and the record its tables come from. ``base`` and ``run`` are the sidecars of the
    four-cell view and of the raw Liberty.
    """
    cells = {}
    for name in base["cells"]:
        cells[name] = {"netlist": "schematic (design/gen_netlists.py)",
                       "tables_from": base["evidence_record"],
                       "layout_config": _rel(BASE_CONFIG),
                       "gds": f"layout/gds/{name}.gds",
                       "gds_sha256": sha256(ROOT / f"layout/gds/{name}.gds")}
    for cell in folded_cells():
        name = cell["name"]
        cells[name] = {"netlist": _rel(NETLISTS / f"{name}.spice"),
                       "netlist_sha256": sha256(NETLISTS / f"{name}.spice"),
                       "tables_from": run["evidence_record"],
                       "layout_config": _rel(CONFIG),
                       "gds": _rel(GDS_DIR / f"{name}.gds"),
                       "gds_sha256": sha256(GDS_DIR / f"{name}.gds")}
    return cells


def merge() -> None:
    """Write the view, the LEF and the sidecar from the committed raw Liberty.

    Refuses, before writing, inputs that are not the ones the cited record measured.
    """
    stale = characterization_problems()
    if stale:
        raise ViewError("; ".join(stale))
    run = json.loads(Path(str(RAW_LIB) + ".provenance").read_text())
    base = json.loads(Path(str(BASE_LIB) + ".provenance").read_text())
    differences = [k for k in ("klt_version", "simulator", "pdk", "corner") if run[k] != base[k]]
    folded_lef, areas = folded_abstracts()
    LIB.write_text(merged_liberty(areas))
    LEF.write_text(merged_lef(folded_lef))
    cells = cell_sources(base, run)
    provenance = {"library": NAME, "pdk": run["pdk"], "klt_version": run["klt_version"], "liberty_sha256": sha256(LIB), "lef": _rel(LEF), "lef_sha256": sha256(LEF),
                  "base_liberty": _rel(BASE_LIB), "base_liberty_sha256": sha256(BASE_LIB),
                  "characterization": run, "differs_from_base": differences, "cells": cells}
    PROVENANCE.write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n")


def check() -> list[str]:
    """Problems with the committed files; empty when they agree with their sources."""
    problems = []
    prov = json.loads(PROVENANCE.read_text())
    for path, digest in ((LIB, prov["liberty_sha256"]), (LEF, prov["lef_sha256"]),
                         (BASE_LIB, prov["base_liberty_sha256"])):
        if sha256(path) != digest:
            problems.append(f"{_rel(path)} does not match its recorded sha256")
    folded_lef, folded_areas = folded_abstracts()
    if LIB.read_text() != merged_liberty(folded_areas):
        problems.append(f"{_rel(LIB)} is not what the four-cell view, the raw Liberty and the areas give")
    if LEF.read_text() != merged_lef(folded_lef):
        problems.append(f"{_rel(LEF)} is not what the shipped LEF and the folded GDS give")
    blocks, base = cell_blocks(LIB.read_text()), cell_blocks(BASE_LIB.read_text())
    if sorted(blocks) != sorted(prov["cells"]):
        problems.append("the Liberty cell set differs from the provenance")
    problems += [f"{name}: cell group differs from the four-cell view"
                 for name, block in base.items() if blocks.get(name) != block]
    sizes = gen_abstracts.parse_lef(LEF.read_text())["macros"]
    areas = gen_abstracts.liberty_areas(LIB.read_text())
    for name, cell in prov["cells"].items():
        width, height = sizes[name]["size"]
        if areas.get(name) != [gen_abstracts.area_string(width, height)]:
            problems.append(f"{name}: Liberty area {areas.get(name)} is not its LEF macro's")
    run = json.loads(Path(str(RAW_LIB) + ".provenance").read_text())
    sources = cell_sources(json.loads(Path(str(BASE_LIB) + ".provenance").read_text()), run)
    problems += [f"{name}: the sidecar's sources are not this cell's files, hashes and record"
                 for name in sorted(set(sources) | set(prov["cells"]))
                 if sources.get(name) != prov["cells"].get(name)]
    if prov["characterization"] != run:
        problems.append("the view cites another characterization than the raw Liberty's sidecar")
    return problems + characterization_problems()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sim.characterize.add8_ext")
    ap.add_argument("step", choices=["extract", "characterize", "merge", "check"])
    ap.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT", ""), help="for extract")
    ap.add_argument("--pdk-dir", type=Path, help="for characterize: a clean IHP-Open-PDK ihp-sg13g2 checkout")
    ap.add_argument("--backend", choices=["local", "batch"], default="batch",
                    help="for characterize (default: %(default)s)")
    ap.add_argument("--supersedes", help="for characterize: the earlier record this one replaces, and why")
    args = ap.parse_args(argv)
    if args.step == "extract":
        extract(args.pdk_root)
    elif args.step == "characterize":
        if not args.pdk_dir:
            ap.error("characterize needs --pdk-dir")
        characterize(args.pdk_dir.resolve(), args.backend, args.supersedes)
    elif args.step == "merge":
        merge()
    else:
        problems = check()
        print("\n".join(problems) or "pass")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
