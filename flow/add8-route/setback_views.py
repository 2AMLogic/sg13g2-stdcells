#!/usr/bin/env python3
"""The frozen route inputs for the five row-setback masters (issues #572, #589).

    python3 flow/add8-route/setback_views.py [--check]

Writes `inputs/row-setback/`: the five GDS masters of `layout/row-setback/`
(issue #571), a LEF generated from them, a five-cell Liberty and its sidecar.
The Liberty is klt's characterization of the parasitic extraction of these same
masters (`sim/characterize/add8_setback.py`), byte for byte, plus one placement
`area` per cell. The sidecar links each master by SHA-256 through its extracted
and simulated netlists and its simulation job to the record and the Liberty.
Both modes first verify that chain. `--check` writes nothing and exits 1 when a
link does not hold or a committed file differs. Stdlib only.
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
from sim.characterize import add8_setback  # noqa: E402
from sim.characterize.add8_ext import lef_macro_blocks  # noqa: E402

OUT = HERE / "inputs" / "row-setback"
LEF_NAME = "sg13g2_stdcells_add8_setback.lef"
LIBERTY_NAME = f"{add8_setback.NAME}.lib"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build() -> dict[str, bytes]:
    """Every file of `inputs/row-setback/`, by name."""
    files, macros, areas, cells, head = {}, [], {}, {}, None
    data, sources = add8_setback.record_data(), add8_setback.view_sources()
    for path, gds_dir, names in add8_setback.SOURCES:
        config = gen_abstracts._load_config(path)
        # As in sim/characterize/add8_tie.py: the SITE is the width step, not
        # the gate pitch.
        config = {**config, "cells": [c for c in config["cells"] if c["name"] in names],
                  "layout": {**config["layout"], "gate_pitch_nm": config["layout"]["cell_width_step_nm"]}}
        lef, found = gen_abstracts.build(config, gds_dir)
        preamble = lef.split("\nMACRO ")[0]
        if head not in (None, preamble):
            raise SystemExit("the layout configs give different SITEs")
        head = preamble
        blocks = lef_macro_blocks(lef)
        macros += [blocks[n] for n in names]
        areas.update(found)
        for name in names:
            files[f"{name}.gds"] = (gds_dir / f"{name}.gds").read_bytes()
            cells[name] = {**sources[name], "area_um2": found[name], "job_evidence": data["cell_evidence"][name]}
    lef = ("# Written by flow/add8-route/setback_views.py; do not edit.\n"
           "# add8 route only (issue #572): the row-setback masters of layout/row-setback (issue #571).\n"
           + head + "".join(f"\n{block}" for block in macros))
    if "\nEND LIBRARY" in lef:
        raise SystemExit("unexpected END LIBRARY inside the macros")
    files[LEF_NAME] = lef.encode()
    raw = add8_setback.RAW_LIB
    files[LIBERTY_NAME] = gen_abstracts.apply_areas(raw.read_text(), areas).encode()
    simulators = sorted({f"{c['simulator']['engine']}-{c['simulator']['version']}" for c in data["cells"]})
    sidecar = {
        "library": add8_setback.NAME,
        "timing_basis": "Every table, leakage value and pin capacitance was measured on the lumped parasitic "
                        "extraction of these masters, each cell alone. `area` is the LEF macro's.",
        "evidence_record": str((add8_setback.RECORDS_DIR / f"{data['record_id']}.md").relative_to(REPO)),
        "evidence_record_sha256": sha256((add8_setback.RECORDS_DIR / f"{data['record_id']}.md").read_bytes()),
        "raw_liberty": str(raw.relative_to(REPO)),
        "raw_liberty_sha256": sha256(raw.read_bytes()),
        "tools": {"extraction_klt": sorted({s["extraction_klt_version"] for s in sources.values()}),
                  "characterization_klt": data["klt"]["provenance_version"], "simulator": simulators},
        "commands": data["commands"], "pdk": data["pdk"], "corner": data["corner"],
        "axes": data["axes"], "settle_ns": data["settle_ns"],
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
    problems = add8_setback.check()
    if problems:
        print("\n".join(problems))
        return 1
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
