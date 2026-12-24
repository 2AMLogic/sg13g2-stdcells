#!/usr/bin/env python3
"""Compose a cell with a copy of itself, for DRC of the abutted placements.

    python3 layout/pilot/abut.py            # write layout/pilot/abut/*.gds
    python3 layout/pilot/abut.py --check    # fail if a committed GDS differs

Each GDS is two copies of `sg13g2_nand2_1`, flattened:

  row      side by side, both upright
  row_my   side by side, the right copy mirrored left to right
  vss      mirrored row below, sharing the VSS rail (y = 0)
  vdd      mirrored row above, sharing the VDD rail (y = row height)

`pilot_*` uses layout/pilot/config.json, `shipped_*` the settings of
layout/example_config.json. Pin labels are dropped: this is DRC input only.
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "layout"))
import gen_layouts as gl  # noqa: E402

CELL = "sg13g2_nand2_1"
CONFIGS = {"pilot": ROOT / "layout" / "pilot" / "config.json",
           "shipped": ROOT / "layout" / "example_config.json"}
OUT = ROOT / "layout" / "pilot" / "abut"
# case -> the second copy's (x, y) map, given the cell's width and height
CASES = {
    "row": lambda x, y, w, h: (x + w, y),
    "row_my": lambda x, y, w, h: (2 * w - x, y),
    "vss": lambda x, y, w, h: (x, -y),
    "vdd": lambda x, y, w, h: (x, 2 * h - y),
}


def generate():
    """Return {filename: bytes}."""
    files = {}
    for name, path in CONFIGS.items():
        cfg = json.loads(path.read_text())
        cell = next(c for c in cfg["cells"] if c["name"] == CELL)
        layers = {k: tuple(v) for k, v in cfg["layout"]["layers"].items()}
        one, w, h = gl.layout_cell(cell, cfg["process"], cfg["layout"],
                                   gl.gn.output_stage_units(cfg, cell))
        for case, move in CASES.items():
            pair = gl.Shapes()
            pair.boxes = list(one.boxes)
            for layer, x0, y0, x1, y1 in one.boxes:
                (ax, ay), (bx, by) = move(x0, y0, w, h), move(x1, y1, w, h)
                pair.box(layer, ax, ay, bx, by)
            top = f"{name}_{case}"
            files[f"{top}.gds"] = gl.gds_bytes(top, pair, layers)
    return files


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    check = ap.parse_args().check
    files = generate()
    if check:
        stale = [n for n, b in files.items() if not (OUT / n).is_file() or (OUT / n).read_bytes() != b]
        stray = [p.name for p in OUT.glob("*.gds") if p.name not in files]
        if stale or stray:
            print(f"abut: stale {stale}, stray {stray}", file=sys.stderr)
            return 1
        print(f"abut: {len(files)} GDS fresh")
        return 0
    OUT.mkdir(exist_ok=True)
    for n, b in files.items():
        (OUT / n).write_bytes(b)
    print(f"abut: wrote {len(files)} GDS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
