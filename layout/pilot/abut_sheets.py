#!/usr/bin/env python3
"""Every ordered pair of the 17 tie-column cells, abutted, on DRC sheets (issue #550).

    python3 layout/pilot/abut_sheets.py          # write layout/tie-closure/abut/*.gds
    python3 layout/pilot/abut_sheets.py --tiles REPORT.json   # pairs a report's violations lie in

A sheet is one flat GDS holding 17 x 17 = 289 placements of two cells each,
one per tile. Tiles are TILE_X by TILE_Y apart, several micrometres of empty
space between placements, so no DRC rule reaches from one to another; tile
(row i, column j) places pair (CELLS[i], CELLS[j]). With A the first name:

  side      A | B, both upright
  side_rm   A | B mirrored left to right
  side_ml   A mirrored left to right | B
  vss       A above, B mirrored below, sharing the VSS rail; left edges aligned
  vdd       A below, B mirrored above, sharing the VDD rail; left edges aligned

`control_old_nor3` is `side` with the issue #545 `nor3_1` (layout/tie-maze/) in
place of the corrected one: it must fail, which shows that a sheet run reports
an abutment violation, and it is the negative control of the maximal-deck
requests. The GDS are not committed: they are a function of the configs, and
each report records the hash of the sheet it read. Pin labels are dropped.
"""
import argparse
import functools
import json
import sys

import abut
from abut import ROOT, gl

OUT = ROOT / "layout" / "tie-closure" / "abut"
TOP = "sheet"
# whole multiples of the 420 nm pin grid
TILE_X, TILE_Y = 21000, 15120
abut.ALL_CONFIGS["tie_closure"] = ROOT / "layout" / "tie-closure" / "config.json"

# cell -> the config set whose drawing of it is placed
SOURCES = {"sg13g2_nand2_1": "abuttable",
           **{f"sg13g2_{n}": "tie" for n in ("inv_1", "inv_2", "inv_4", "nor2_1", "a21oi_1", "o21ai_1")},
           **{f"sg13g2_{n}": "tie_maze" for n in ("nand2_2", "nand3_1", "nand4_1", "nor2_2", "nor3_1",
                                                  "a22oi_1", "and2_1", "or2_1", "or2_2", "buf_1")}}
SOURCES["sg13g2_nor3_1"] = "tie_closure"
CELLS = list(SOURCES)


# sheet -> (first copy's (x, y) map, second's), given each cell's width,
# the first's width `wa`, and the row height `h`
MODES = {
    "side": lambda wa, wb, h: (lambda x, y: (x, y), lambda x, y: (wa + x, y)),
    "side_rm": lambda wa, wb, h: (lambda x, y: (x, y), lambda x, y: (wa + wb - x, y)),
    "side_ml": lambda wa, wb, h: (lambda x, y: (-x, y), lambda x, y: (x, y)),
    "vss": lambda wa, wb, h: (lambda x, y: (x, y), lambda x, y: (x, -y)),
    "vdd": lambda wa, wb, h: (lambda x, y: (x, y), lambda x, y: (x, 2 * h - y)),
}
CONTROL = "control_old_nor3"
SHEETS = [*MODES, CONTROL]


# the maze plan is slow to route and every sheet places the same cells
_placed = functools.lru_cache(maxsize=None)(abut.placed)


def drawings(sheet):
    """{cell: abut.placed(...)} for `sheet`."""
    sources = {**SOURCES, "sg13g2_nor3_1": "tie_maze"} if sheet == CONTROL else SOURCES
    return {c: _placed(n, c) for c, n in sources.items()}


def placements(sheet, cells):
    """(a, b, (tile x, tile y), map of a, map of b) for every ordered pair."""
    mode = MODES["side" if sheet == CONTROL else sheet]
    for i, a in enumerate(CELLS):
        for j, b in enumerate(CELLS):
            yield (a, b, (j * TILE_X, i * TILE_Y), *mode(cells[a][1], cells[b][1], cells[a][2]))


def compose(sheet, cells=None):
    """The sheet's Shapes."""
    cells = cells or drawings(sheet)
    out = gl.Shapes()
    for a, b, (ox, oy), move_a, move_b in placements(sheet, cells):
        for cell, move in ((a, move_a), (b, move_b)):
            for layer, x0, y0, x1, y1 in cells[cell][0].boxes:
                (ax, ay), (bx, by) = move(x0, y0), move(x1, y1)
                out.box(layer, min(ax, bx) + ox, min(ay, by) + oy, max(ax, bx) + ox, max(ay, by) + oy)
    return out


def gds(sheet):
    cells = drawings(sheet)
    layers = {k: tuple(v) for k, v in cells[CELLS[0]][3]["layout"]["layers"].items()}
    return gl.gds_bytes(TOP, compose(sheet, cells), layers)


def off_grid_pins(sheet):
    """[(a, b, pin, x, y)]: pins off the routing grid of the tile's origin."""
    cells = drawings(sheet)
    grid = gl.routing_grid_nm(cells[CELLS[0]][3]["layout"])
    found = []
    for a, b, _, move_a, move_b in placements(sheet, cells):
        for cell, move in ((a, move_a), (b, move_b)):
            for _, x, y, text in cells[cell][0].labels:
                px, py = move(x, y)
                if px % grid or py % grid:
                    found.append((a, b, text, px, py))
    return found


def tile_pair(box):
    """The (a, b) whose tile holds a violation's `bbox` (nm, as the reports give it)."""
    j = (box["left"] + TILE_X // 3) // TILE_X
    i = (box["bottom"] + TILE_Y // 3) // TILE_Y
    return CELLS[i], CELLS[j]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tiles", metavar="REPORT")
    args = ap.parse_args()
    if args.tiles:
        for v in json.loads(open(args.tiles).read())["violations"]:
            print(v["rule"], *tile_pair(v["bbox"]))
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for sheet in SHEETS:
        (OUT / f"{sheet}.gds").write_bytes(gds(sheet))
    print(f"abut_sheets: wrote {len(SHEETS)} sheets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
