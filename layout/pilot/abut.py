#!/usr/bin/env python3
"""Compose a cell with a copy of itself, for DRC of the abutted placements.

    python3 layout/pilot/abut.py            # write layout/pilot/abut/*.gds
    python3 layout/pilot/abut.py --check    # fail if a committed GDS differs

`--set abuttable` does the same for the issue #529 redraw
(layout/pilot/abuttable/config.json), writing
layout/pilot/abuttable/abut/abuttable_*.gds. It adds `row_left`: the right
copy's left edge against the left copy's left edge (copy mirrored), so the
tap column meets itself. The default set is the issue #494 pair, whose
placements fail DRC and stay as recorded evidence.

Each GDS is two copies of `sg13g2_nand2_1`, flattened:

  row      side by side, both upright
  row_my   side by side, the right copy mirrored left to right
  vss      mirrored row below, sharing the VSS rail (y = 0)
  vdd      mirrored row above, sharing the VDD rail (y = row height)

`pilot_*` uses layout/pilot/config.json, `shipped_*` the settings of
layout/example_config.json. Pin labels are dropped from the GDS: it is DRC
input only. `off_grid_pins()` checks them: the routing grid keeps the first
copy's origin, and the second copy's pins must still lie on it.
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


# issue #529's set, apart so the issue #494 files and verdicts do not move
ABUTTABLE_CONFIGS = {"abuttable": ROOT / "layout" / "pilot" / "abuttable" / "config.json"}
ABUTTABLE_OUT = ROOT / "layout" / "pilot" / "abuttable" / "abut"
ABUTTABLE_CASES = {**CASES, "row_left": lambda x, y, w, h: (-x, y)}
SETS = {"pilot": (CONFIGS, CASES, OUT), "abuttable": (ABUTTABLE_CONFIGS, ABUTTABLE_CASES, ABUTTABLE_OUT)}


def placed(name):
    """(shapes, width, height, config) of the cell at the `name` settings."""
    cfg = json.loads({**CONFIGS, **ABUTTABLE_CONFIGS}[name].read_text())
    cell = next(c for c in cfg["cells"] if c["name"] == CELL)
    one, w, h = gl.layout_cell(cell, cfg["process"], cfg["layout"],
                               gl.gn.output_stage_units(cfg, cell))
    return one, w, h, cfg


def off_grid_pins(configs=CONFIGS, cases=CASES):
    """{placement: [(pin, x, y)]} -- the second copy's pins that leave the
    routing grid whose origin is the first copy's."""
    found = {}
    for name in configs:
        one, w, h, cfg = placed(name)
        grid = gl.routing_grid_nm(cfg["layout"])
        for case, move in cases.items():
            moved = [(text, *move(x, y, w, h)) for _, x, y, text in one.labels]
            found[f"{name}_{case}"] = sorted(p for p in moved if p[1] % grid or p[2] % grid)
    return found


def generate(configs=CONFIGS, cases=CASES):
    """Return {filename: bytes}."""
    files = {}
    for name in configs:
        one, w, h, cfg = placed(name)
        layers = {k: tuple(v) for k, v in cfg["layout"]["layers"].items()}
        for case, move in cases.items():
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
    ap.add_argument("--set", choices=sorted(SETS), default="pilot")
    args = ap.parse_args()
    configs, cases, out = SETS[args.set]
    files = generate(configs, cases)
    if args.check:
        stale = [n for n, b in files.items() if not (out / n).is_file() or (out / n).read_bytes() != b]
        stray = [p.name for p in out.glob("*.gds") if p.name not in files]
        if stale or stray:
            print(f"abut: stale {stale}, stray {stray}", file=sys.stderr)
            return 1
        print(f"abut: {len(files)} GDS fresh")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for n, b in files.items():
        (out / n).write_bytes(b)
    print(f"abut: wrote {len(files)} GDS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
