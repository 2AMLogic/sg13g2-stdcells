#!/usr/bin/env python3
"""Offset row abutment of the five `add8` masters, on DRC sheets (issue #571).

    python3 layout/row-setback/sweep.py                  # write sweep/*.gds, control/*.gds, sweep/coverage.json
    python3 layout/row-setback/sweep.py --run            # the same, then `klt drc` on both decks
    python3 layout/row-setback/sweep.py --tiles REPORT   # the placement each violation of a sheet or control lies in

A sheet is one flat GDS with one placement of an ordered pair (A, B) per tile.

  vdd_fs, vdd_s   A upright (N) below; B above, sharing the VDD rail, as FS or S
  vss_fs, vss_s   A upright (N) above; B below, sharing the VSS rail, as FS or S
  side            A | B, both upright, abutted
  side_rm         A | B mirrored left to right
  side_ml         A mirrored left to right | B

In the four cross-row sheets B's left edge is `offset_sites` x 420 nm from
A's, taking every value from -(wb + K) to wa + K sites (wa, wb the widths):
every overlap, both touching positions, and K sites of clear gap on each side.
K is the fewest sites that leave the drawn shapes REACH_NM apart, the
cells' overhang past their footprints included (`bound`).

A is never mirrored in a cross-row sheet. The placement with A mirrored is the
reflection, about a vertical line, of one here (A upright, B's mirror state
flipped, offset wa - offset - wb), and the decks' width, space, enclosure and
extension rules do not change under reflection. Likewise both mirrored side by
side is the reflection of the upright (B, A).

The `seam_*` sheets in control/ hold the one baseline placement of
flow/records/20261231-7bfb3d2: `_155_` (`a21oi_1`, N) at (5880, 23520) nm
below `_117_` (`inv_1`, FS) at (10500, 26880) nm. `seam_old` draws the masters
that record routed and must fail; `seam_new` draws these and must be clean.

The sheet GDS under sweep/ are not committed: they are a function of the
configs, and each report records the hash of the sheet it read. Pin labels are
dropped.
"""
import argparse
import functools
import hashlib
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "layout"))
import gen_layouts as gl  # noqa: E402

SITE, H = 420, 3360
# the largest distance any rule of the maximal deck's table asks between the
# drawn layers (NW.a1, NW.b1: 1.8 um; NW.b is 0.62 um)
REACH_NM = 1800
TILE_X, TILE_Y = 29400, 18900
ORIGIN_X, ORIGIN_Y = 8400, 5040  # A's origin within its tile
COLUMNS = 30
TOP = "sheet"

NEW = {n: HERE / "config.json" for n in ("inv_1", "nand2_1", "nor2_1", "a21oi_1")}
NEW["o21ai_1"] = HERE / "o21ai" / "config.json"
# the masters flow/records/20261231-7bfb3d2 routed
OLD = {n: ROOT / "layout" / "tie" / "config.json" for n in ("inv_1", "nor2_1", "a21oi_1", "o21ai_1")}
OLD["nand2_1"] = ROOT / "layout" / "pilot" / "abuttable" / "config.json"
CELLS = list(NEW)

CROSS = {f"{rail}_{o.lower()}": (rail, o) for rail in ("vdd", "vss") for o in ("FS", "S")}
SIDE = {"side": ("N", "N"), "side_rm": ("N", "FN"), "side_ml": ("FN", "N")}
SHEETS = [*CROSS, *SIDE]
SEAMS = {"seam_old": OLD, "seam_new": NEW}
SEAM_A, SEAM_B = ("a21oi_1", (5880, 23520)), ("inv_1", (10500, 26880))

CURATED = "sweep/drc/{}.json"
MAXIMAL_DECK = "sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db"
CONTROL_CATEGORIES = "NW.a,pSD.b"


@functools.lru_cache(maxsize=None)
def placed(config, name):
    """(shapes, width, layers) of `name` as `config` draws it."""
    cfg = json.loads(config.read_text())
    cell = next(c for c in cfg["cells"] if c["name"] == f"sg13g2_{name}")
    shapes, w, h = gl.layout_cell(cell, cfg["process"], cfg["layout"], gl.gn.output_stage_units(cfg, cell))
    assert h == H and w % SITE == 0, (name, w, h)
    return shapes, w, {k: tuple(v) for k, v in cfg["layout"]["layers"].items()}


def drawings(configs=NEW):
    return {n: placed(c, n) for n, c in configs.items()}


def bound(cells):
    """(left, right, K): the largest overhang of any drawn box past its cell's
    footprint, and the clear sites swept on each side."""
    left = max(-b[1] for s, _, _ in cells.values() for b in s.boxes)
    right = max(b[3] - w for s, w, _ in cells.values() for b in s.boxes)
    return left, right, -(-(REACH_NM + max(left, 0) + max(right, 0)) // SITE)


def offsets(cells, a, b):
    """B's left edge from A's, in sites."""
    wa, wb, k = cells[a][1] // SITE, cells[b][1] // SITE, bound(cells)[2]
    return range(-(wb + k), wa + k + 1)


def expected_count(cells, sheet):
    """The number of placements `sheet` has to hold, from the widths alone."""
    if sheet in SIDE:
        return len(cells) ** 2
    k = bound(cells)[2]
    return sum((cells[a][1] + cells[b][1]) // SITE + 2 * k + 1 for a in cells for b in cells)


def cases(sheet, cells):
    """Every placement of `sheet`, in tile order. `origin_*` is the lower left
    corner of the placed footprint in the sheet, nm."""
    def one(a, b, orient_a, orient_b, rail, offset, dy):
        tile = one.tile
        one.tile += 1
        x = tile % COLUMNS * TILE_X + ORIGIN_X
        y = tile // COLUMNS * TILE_Y + ORIGIN_Y
        return {"sheet": sheet, "tile": tile, "a": a, "b": b, "orient_a": orient_a, "orient_b": orient_b,
                "rail": rail, "offset_sites": offset, "origin_a": (x, y),
                "origin_b": (x + offset * SITE, y + dy)}

    one.tile = 0
    for a in cells:
        for b in cells:
            if sheet in SIDE:
                orient_a, orient_b = SIDE[sheet]
                yield one(a, b, orient_a, orient_b, None, cells[a][1] // SITE, 0)
            else:
                rail, orient_b = CROSS[sheet]
                for offset in offsets(cells, a, b):
                    yield one(a, b, "N", orient_b, rail, offset, H if rail == "vdd" else -H)


def place(out, cells, name, orient, origin):
    """Add `name` to `out` in DEF orientation `orient`, footprint at `origin`."""
    shapes, w, _ = cells[name]
    ox, oy = origin
    for layer, x0, y0, x1, y1 in shapes.boxes:
        if orient in ("FN", "S"):
            x0, x1 = w - x1, w - x0
        if orient in ("FS", "S"):
            y0, y1 = H - y1, H - y0
        out.box(layer, x0 + ox, y0 + oy, x1 + ox, y1 + oy)


def compose(sheet, cells):
    out = gl.Shapes()
    for c in cases(sheet, cells):
        place(out, cells, c["a"], c["orient_a"], c["origin_a"])
        place(out, cells, c["b"], c["orient_b"], c["origin_b"])
    return out


def gds(sheet):
    cells = drawings()
    return gl.gds_bytes(TOP, compose(sheet, cells), cells[CELLS[0]][2])


def seam_gds(name):
    cells = drawings(SEAMS[name])
    out = gl.Shapes()
    place(out, cells, SEAM_A[0], "N", SEAM_A[1])
    place(out, cells, SEAM_B[0], "FS", SEAM_B[1])
    return gl.gds_bytes(TOP, out, cells[CELLS[0]][2])


def tile_case(sheet, cells, box):
    """The placement whose tile holds a violation's `bbox` (nm)."""
    tile = box["bottom"] // TILE_Y * COLUMNS + box["left"] // TILE_X
    return next(c for c in cases(sheet, cells) if c["tile"] == tile)


def coverage(files):
    """The bounds, and each sheet's expected and measured placements."""
    cells = drawings()
    left, right, k = bound(cells)
    sheets = {}
    for sheet in SHEETS:
        found = list(cases(sheet, cells))
        rail, orient_a, orient_b = (CROSS[sheet][0], "N", CROSS[sheet][1]) if sheet in CROSS else (None, *SIDE[sheet])
        sheets[sheet] = {"rail": rail, "orient_a": orient_a, "orient_b": orient_b,
                         "expected": expected_count(cells, sheet),
                         "measured": len({(c["a"], c["b"], c["offset_sites"]) for c in found}),
                         "sha256": hashlib.sha256(files[sheet]).hexdigest()}
    cross = [sheets[s] for s in CROSS]
    return {"site_nm": SITE, "row_height_nm": H, "reach_nm": REACH_NM,
            "overhang_nm": {"left": left, "right": right}, "clear_sites": k,
            "width_nm": {n: cells[n][1] for n in cells},
            "cross_row_total": {"expected": sum(s["expected"] for s in cross),
                                "measured": sum(s["measured"] for s in cross)},
            "by_rail": {r: sum(s["measured"] for s in cross if s["rail"] == r) for r in ("vdd", "vss")},
            "by_orient_b": {o: sum(s["measured"] for s in cross if s["orient_b"] == o) for o in ("FS", "S")},
            "sheets": sheets}


def request(name, gds_rel):
    """The maximal-deck request of one sheet, written beside its report."""
    return {
        "schema": "klt.drc.request/1",
        "_comment": "issue #571, layout/row-setback/sweep.py (regenerate the GDS before running). The negative "
                    "control is the baseline seam with the pre-fix masters, which must fail NW.a and pSD.b.",
        "file": gds_rel, "engine": "klayout",
        "deck_file": "$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc",
        "top": TOP, "deck_vars": {"topcell": TOP}, "min_klayout_version": "0.30.12", "timeout_s": 3600,
        **({} if name == "seam_old" else {"negative_control": "../../control/seam_old.gds",
                                          "negative_control_categories": CONTROL_CATEGORIES}),
        "expect_rule_categories_file": "../../../pilot/drc/sg13g2_maximal.categories.txt",
        "expect_deck_hash": MAXIMAL_DECK, "output": f"{name}.maximal.json", "portable_paths": True,
    }


def write():
    files = {s: gds(s) for s in SHEETS}
    for folder in ("sweep/drc", "control/drc"):
        (HERE / folder).mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (HERE / "sweep" / f"{name}.gds").write_bytes(data)
    for name in SEAMS:
        (HERE / "control" / f"{name}.gds").write_bytes(seam_gds(name))
    for folder, names in (("sweep", SHEETS), ("control", SEAMS)):
        for name in names:
            (HERE / folder / "drc" / f"{name}.maximal.request.json").write_text(
                json.dumps(request(name, f"../{name}.gds"), indent=1) + "\n")
    cov = coverage(files)
    (HERE / "sweep" / "coverage.json").write_text(json.dumps(cov, indent=1) + "\n")
    return cov


def drc(argv, cwd, report, gds_path, expected_exit):
    """Run one `klt drc` and return the report it wrote, or raise RuntimeError.

    The report of an earlier run is already at `report` in a checkout, so it is
    moved out of the way first: only a file this invocation wrote is read. It is
    put back if the invocation fails."""
    earlier = report.read_bytes() if report.exists() else None
    report.unlink(missing_ok=True)
    accepted = False
    try:
        r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
        said = f"{r.stderr}\n{r.stdout}".strip()[-2000:]
        if r.returncode != expected_exit:
            raise RuntimeError(f"exit {r.returncode}, expected {expected_exit}\n{said}")
        if not report.exists():
            raise RuntimeError(f"wrote no report\n{said}")
        d = json.loads(report.read_text())
        current = "sha256:" + hashlib.sha256(gds_path.read_bytes()).hexdigest()
        if d["provenance"]["input"]["content_hash"] != current:
            raise RuntimeError(f"the report is not of the current {gds_path.name}")
        accepted = True
        return d
    finally:
        if not accepted and earlier is not None:
            report.write_bytes(earlier)


def run():
    """Both decks on every sheet; the controls first. Stops at the first
    invocation that does not end as expected (`klt drc` exits 0 when clean and
    3 on violations)."""
    for folder, names in (("control", list(SEAMS)), ("sweep", SHEETS)):
        for name in names:
            where = HERE / folder
            gds_path = where / f"{name}.gds"
            curated = where / "drc" / f"{name}.json"
            invocations = (
                (["klt", "drc", str(gds_path.relative_to(ROOT)), "--deck", "sg13g2", "--top", TOP,
                  "--format", "json", "-o", str(curated.relative_to(ROOT))], ROOT, curated),
                (["klt", "drc", f"{name}.maximal.request.json", "--format", "json"],
                 where / "drc", where / "drc" / f"{name}.maximal.json"),
            )
            for argv, cwd, report in invocations:
                try:
                    d = drc(argv, cwd, report, gds_path, 3 if name == "seam_old" else 0)
                except RuntimeError as e:
                    print(f"sweep: {report.name}: {e}", file=sys.stderr)
                    return 1
                print(report.name, d["status"], d["violation_count"], flush=True)
    return 0


def seam_case():
    """The one placement of a control sheet, in the terms of `cases`."""
    return {"a": SEAM_A[0], "orient_a": "N", "b": SEAM_B[0], "orient_b": "FS", "rail": "vdd",
            "offset_sites": (SEAM_B[1][0] - SEAM_A[1][0]) // SITE}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--tiles", metavar="REPORT")
    args = ap.parse_args()
    if args.tiles:
        report = pathlib.Path(args.tiles)
        sheet = report.name.split(".")[0]
        for v in json.loads(report.read_text())["violations"]:
            c = seam_case() if sheet in SEAMS else tile_case(sheet, drawings(), v["bbox"])
            print(v["rule"], c["a"], c["orient_a"], c["b"], c["orient_b"], c["rail"], c["offset_sites"])
        return 0
    cov = write()
    print(f"sweep: {cov['cross_row_total']['measured']} cross-row placements "
          f"(expected {cov['cross_row_total']['expected']})")
    return run() if args.run else 0


if __name__ == "__main__":
    sys.exit(main())
