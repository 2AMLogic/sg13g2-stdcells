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

`--set tie` (issue #539) does it for every cell of layout/tie/config.json,
writing layout/tie/abut/tie_<cell>_<case>.gds: the five placements of the
abuttable set, each cell against a copy of itself, and `.._with_nand2_1` /
`.._after_nand2_1`: the cell side by side with the #529 `sg13g2_nand2_1`, to
its left and to its right. Only the self placements and the two mixed rows
are run; the mirrored and stacked cases are defined for like cells.

`--set tie_maze` (issue #545) does the same for the cells of
layout/tie-maze/config.json, writing layout/tie-maze/abut/, with every cell of
layout/tie/config.json as a further neighbour on both sides.

`TIE_CLOSURE_CELLS` (issue #550) is not a `--set`: it is the 17 cells of
layout/tie-closure/RECORD.md, each with the config set whose drawing of it that
record selects. layout/pilot/abut_sheets.py and layout/tie-erc/make_inputs.py
place those drawings through `placed()`.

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
import types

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

# issue #539's set: the tie-column cells, each also beside the #529 nand2_1
TIE = ROOT / "layout" / "tie"
TIE_CONFIGS = {"tie": TIE / "config.json"}
TIE_OUT = TIE / "abut"
NEIGHBOUR = ("abuttable", CELL)

# issue #545's set: further tie-column cells, each also beside the #529
# nand2_1 and every #539 cell
TIE_MAZE = ROOT / "layout" / "tie-maze"
TIE_MAZE_CONFIGS = {"tie_maze": TIE_MAZE / "config.json"}
TIE_MAZE_OUT = TIE_MAZE / "abut"

# issue #550's config: the corrected nor3_1 alone. Not a `--set`; it is looked
# up by `placed()` for the cells below.
TIE_CLOSURE_CONFIGS = {"tie_closure": ROOT / "layout" / "tie-closure" / "config.json"}
ALL_CONFIGS = {**CONFIGS, **ABUTTABLE_CONFIGS, **TIE_CONFIGS, **TIE_MAZE_CONFIGS, **TIE_CLOSURE_CONFIGS}

# The 17 cells of layout/tie-closure/RECORD.md: cell -> the config set whose
# drawing of it that record selects, in the order of its pair sheets (tile row
# and column). Written out and read-only, not read from the configs: a cell
# added to one of them later joins neither that record nor layout/tie-erc/'s.
TIE_CLOSURE_CELLS = types.MappingProxyType({
    "sg13g2_nand2_1": "abuttable",
    "sg13g2_inv_1": "tie",
    "sg13g2_inv_2": "tie",
    "sg13g2_inv_4": "tie",
    "sg13g2_nor2_1": "tie",
    "sg13g2_a21oi_1": "tie",
    "sg13g2_o21ai_1": "tie",
    "sg13g2_nand2_2": "tie_maze",
    "sg13g2_nand3_1": "tie_maze",
    "sg13g2_nand4_1": "tie_maze",
    "sg13g2_nor2_2": "tie_maze",
    "sg13g2_nor3_1": "tie_closure",
    "sg13g2_a22oi_1": "tie_maze",
    "sg13g2_and2_1": "tie_maze",
    "sg13g2_or2_1": "tie_maze",
    "sg13g2_or2_2": "tie_maze",
    "sg13g2_buf_1": "tie_maze",
})
# the sets that place every cell of their config, and each one's neighbours
# (config set, cell; None for every cell of that set)
NEIGHBOURS = {"tie": [NEIGHBOUR], "tie_maze": [NEIGHBOUR, ("tie", None)]}
SETS = {"pilot": (CONFIGS, CASES, OUT), "abuttable": (ABUTTABLE_CONFIGS, ABUTTABLE_CASES, ABUTTABLE_OUT),
        "tie": (TIE_CONFIGS, ABUTTABLE_CASES, TIE_OUT),
        "tie_maze": (TIE_MAZE_CONFIGS, ABUTTABLE_CASES, TIE_MAZE_OUT)}


def stem(cell):
    return cell.removeprefix("sg13g2_")


def cells_of(name):
    """The cells of config set `name` that are placed: every one in the tie sets,
    the pilot cell alone in the others."""
    cfg = json.loads(ALL_CONFIGS[name].read_text())
    return [c["name"] for c in cfg["cells"]] if name in NEIGHBOURS else [CELL]


def placed(name, cell=CELL):
    """(shapes, width, height, config) of `cell` at the `name` settings."""
    cfg = json.loads(ALL_CONFIGS[name].read_text())
    one = next(c for c in cfg["cells"] if c["name"] == cell)
    shapes, w, h = gl.layout_cell(one, cfg["process"], cfg["layout"], gl.gn.output_stage_units(cfg, one))
    return shapes, w, h, cfg


def placements(configs=CONFIGS, cases=CASES):
    """(top, first, second, move): every placement of `configs`. `first` and
    `second` are `placed` results; `move` maps the second copy's (x, y). The
    first copy stays at the origin, so its routing grid is the placement's."""
    for name in configs:
        many = name in NEIGHBOURS
        beside = [(stem(c), placed(n, c)) for n, one_cell in NEIGHBOURS.get(name, [])
                  for c in ([one_cell] if one_cell else cells_of(n))]
        for cell in cells_of(name):
            one = placed(name, cell)
            tag = f"{name}_{stem(cell)}" if many else name
            for case, move in cases.items():
                yield f"{tag}_{case}", one, one, (lambda x, y, m=move, w=one[1], h=one[2]: m(x, y, w, h))
            # Side by side with each neighbour, each to the right of the other.
            for other, nb in beside:
                for top, first, second in ((f"{tag}_with_{other}", one, nb),
                                           (f"{tag}_after_{other}", nb, one)):
                    yield top, first, second, (lambda x, y, w=first[1]: (x + w, y))


def off_grid_pins(configs=CONFIGS, cases=CASES):
    """{placement: [(pin, x, y)]} -- the second copy's pins that leave the
    routing grid whose origin is the first copy's."""
    found = {}
    for top, first, second, move in placements(configs, cases):
        grid = gl.routing_grid_nm(first[3]["layout"])
        moved = [(text, *move(x, y)) for _, x, y, text in second[0].labels]
        found[top] = sorted(p for p in moved if p[1] % grid or p[2] % grid)
    return found


def generate(configs=CONFIGS, cases=CASES):
    """Return {filename: bytes}."""
    files = {}
    for top, first, second, move in placements(configs, cases):
        pair = gl.Shapes()
        pair.boxes = list(first[0].boxes)
        for layer, x0, y0, x1, y1 in second[0].boxes:
            (ax, ay), (bx, by) = move(x0, y0), move(x1, y1)
            pair.box(layer, ax, ay, bx, by)
        layers = {k: tuple(v) for k, v in first[3]["layout"]["layers"].items()}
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
