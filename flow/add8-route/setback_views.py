#!/usr/bin/env python3
"""The frozen route inputs for the five row-setback masters (issue #572).

    python3 flow/add8-route/setback_views.py [--check]

Writes `inputs/row-setback/`: the five GDS masters of `layout/row-setback/`
(issue #571), a LEF generated from them, a five-cell Liberty and its sidecar.
The Liberty timing and power tables are NOT characterized from these masters:
they are the cell groups of the frozen tie-column Liberty in `inputs/`, byte for
byte, with only `area` replaced by the new placement area. `--check` writes
nothing and exits 1 when a committed file differs. Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(REPO), str(REPO / "layout")]

import gen_abstracts  # noqa: E402
from sim.characterize.add8_ext import cell_blocks, lef_macro_blocks  # noqa: E402

BASE = HERE / "inputs"
BASE_LIBERTY = BASE / "sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib"
BASE_PROVENANCE = Path(str(BASE_LIBERTY) + ".provenance")
OUT = BASE / "row-setback"
LEF_NAME = "sg13g2_stdcells_add8_setback.lef"
LIBERTY_NAME = "sg13g2_stdcells_add8_setback_tt_1p20v_25c.lib"
SOURCES = (
    (REPO / "layout/row-setback", ("inv_1", "nand2_1", "nor2_1", "a21oi_1")),
    (REPO / "layout/row-setback/o21ai", ("o21ai_1",)),
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build() -> dict[str, bytes]:
    """Every file of `inputs/row-setback/`, by name."""
    files, macros, areas, cells, head = {}, [], {}, {}, None
    base = json.loads(BASE_PROVENANCE.read_text())
    for directory, short in SOURCES:
        path = directory / "config.json"
        names = [f"sg13g2_{n}" for n in short]
        config = gen_abstracts._load_config(path)
        # As in sim/characterize/add8_tie.py: the SITE is the width step, not
        # the gate pitch.
        config = {**config, "cells": [c for c in config["cells"] if c["name"] in names],
                  "layout": {**config["layout"], "gate_pitch_nm": config["layout"]["cell_width_step_nm"]}}
        lef, found = gen_abstracts.build(config, directory / "gds")
        preamble = lef.split("\nMACRO ")[0]
        if head not in (None, preamble):
            raise SystemExit("the layout configs give different SITEs")
        head = preamble
        blocks = lef_macro_blocks(lef)
        macros += [blocks[n] for n in names]
        areas.update(found)
        for name in names:
            gds = directory / "gds" / f"{name}.gds"
            files[gds.name] = gds.read_bytes()
            cells[name] = {"gds": str(gds.relative_to(REPO)), "gds_sha256": sha256(files[gds.name]),
                           "layout_config": str(path.relative_to(REPO)),
                           "layout_config_sha256": sha256(path.read_bytes()), "area_um2": found[name],
                           "tables_from": base["cells"][name]["tables_from"],
                           "tables_measured_on_gds": base["cells"][name]["gds"],
                           "tables_measured_on_gds_sha256": base["cells"][name]["gds_sha256"]}
    lef = ("# Written by flow/add8-route/setback_views.py; do not edit.\n"
           "# add8 route only (issue #572): the row-setback masters of layout/row-setback (issue #571).\n"
           + head + "".join(f"\n{block}" for block in macros))
    if "\nEND LIBRARY" in lef:
        raise SystemExit("unexpected END LIBRARY inside the macros")
    files[LEF_NAME] = lef.encode()
    liberty = BASE_LIBERTY.read_text()
    for name, block in cell_blocks(liberty).items():
        if name not in cells:
            liberty = liberty.replace(block, "")
    files[LIBERTY_NAME] = gen_abstracts.apply_areas(liberty, areas).encode()
    sidecar = {
        "library": base["library"],
        "timing_basis": "Timing, power, leakage and pin capacitance are retained from the tie-column view "
                        "(characterized on the earlier drawings named per cell). They were NOT measured on "
                        "these masters. Only `area` is from these masters. Not evidence of their timing.",
        "tables_source": {"liberty": str(BASE_LIBERTY.relative_to(REPO)),
                          "liberty_sha256": sha256(BASE_LIBERTY.read_bytes()),
                          "evidence_record": base["evidence_record"], "klt_version": base["klt_version"],
                          "pdk": base["pdk"], "corner": base["corner"]},
        "lef_sha256": sha256(files[LEF_NAME]),
        "liberty_sha256": sha256(files[LIBERTY_NAME]),
        "cells": cells,
    }
    files[LIBERTY_NAME + ".provenance"] = (json.dumps(sidecar, indent=2, sort_keys=True) + "\n").encode()
    return files


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args(argv)
    files = build()
    if args.check:
        stale = [n for n, data in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != data]
        print("\n".join(f"stale: {n}" for n in sorted(stale)) or "pass")
        return 1 if stale else 0
    OUT.mkdir(exist_ok=True)
    for name, data in files.items():
        (OUT / name).write_bytes(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
