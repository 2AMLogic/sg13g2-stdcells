# The five `add8` masters, safe across offset rows (issue #571)

Append-only. This record adds new drawings of five cells and edits no earlier
report: `../tie/`, `../pilot/abuttable/`, `../tie-closure/` and
`../../flow/records/20261231-7bfb3d2/` are as recorded. Produced 2027-01-01 on
`4555172` plus this change.

## The failure

The routed `add8` of `flow/records/20261231-7bfb3d2/` has two `nwell.width.1`
(`NW.a`) and seven `psd.space.1` (`pSD.b`) markers, all across a VDD row
boundary. The masters draw the n-well and PMOS implant to the top row edge, so
where two rows' cells are offset in x the merged shapes have slivers and slots.
The earlier pair sheets (`../tie-closure/`) align the two cells' left edges and
could not see it.

## Control

`control/seam_old.gds` is one seam of that route, drawn with the masters it
routed; `control/seam_new.gds` is the same placement with these.

| Instance | Master | Origin (nm) | Orientation |
|---|---|---|---|
| `_155_` | `a21oi_1` | (5880, 23520) | N |
| `_117_` | `inv_1` | (10500, 26880) | FS |

Offset 4620 nm (11 sites); the shared rail is VDD at y = 26880.

| `seam_old` deck | Rule | Box (left, bottom)-(right, top), nm |
|---|---|---|
| curated | `nwell.width.1` | (10370, 26594)-(10920, 27166) |
| curated | `psd.space.1` | (10920, 26571)-(10950, 27189) |
| maximal | `NW.a` | (10370, 26594)-(10920, 27166) |
| maximal | `pSD.b` | (10920, 26571)-(10950, 27189) |

`seam_new` is clean on both decks. Every maximal sheet request takes `seam_old`
as its negative control, expecting `NW.a` and `pSD.b`.

## The cells

`config.json` (four cells) and `o21ai/config.json` are the settings of
`../tie/config.json` with `row_edge_setback_nm` 310 (`layout/README.md`),
`well_tie_min_height_nm` and `nwell_edge_strip_nm` 800, and:

* `p_diff_top_margin_nm` 620 (was 400), the setback plus the well enclosure;
* `n_diff_y0_nm` 280 (`config.json`) or 360 (`o21ai`), was 400;
* `inv_1` and `nand2_1` are maze-routed (`stage_order`), as the key needs;
* `o21ai_1` only: 640 nm gate pitch (was 580) and 500 nm NMOS fingers (was
  1000), so input C is drawn in two fingers (NMOS 2 x 500 nm, PMOS 2 x 400 nm; was
  one each), which the LVS netlist records as `ng`. The maze plan did not route it
  at the other four cells' settings.

Logic, device total widths, pin names, the 3360 nm row and the 420 nm grid are
unchanged. Every pin label is on the grid. **Pin positions inside the cells
moved**, so a LEF for these masters has to be regenerated.

| Cell | Old width | New width (nm) | New GDS sha256 (first 16) |
|---|---:|---:|---|
| `sg13g2_inv_1` | 2100 | 2100 | `4ec84ff20cb63f2c` |
| `sg13g2_nand2_1` | 2940 | 2940 | `77fc4491d3f12960` |
| `sg13g2_nor2_1` | 4200 | 4200 | `0d40b209a4714b21` |
| `sg13g2_a21oi_1` | 5040 | 5040 | `fec523967d6f4a5c` |
| `sg13g2_o21ai_1` | 4620 | **5460** (+840) | `f8b7ca242c631d76` |

Each is `clean` with zero violations on both decks alone (`drc/`) and `match`,
zero errors, `body_verification` `verified` in LVS (`lvs/`);
`power_connectivity` is `unchecked` (not applicable to a `subckt-call`
reference). The maximal negative controls are the shipped cell (`inv_1`,
`nand2_1`) or the `../tie/control/` drawing (the other three).

## The sweep

`sweep.py` composes the sheets; its docstring gives the orientations, the offset
range and the reflection argument that leaves A upright in the cross-row sheets.
The bounds: the drawn shapes overhang a footprint by 130 nm on the left and 0 on
the right; the reach is 1800 nm (`NW.a1`/`NW.b1` in the deck's rule table, the
largest value for a drawn layer); so 5 clear sites (2100 nm) are swept past
touching on each side. Tiles are 29400 x 18900 nm apart, leaving over 7 um of
empty space between placements.

Placements per cross-row sheet: the sum over the 25 ordered pairs of
(wa + wb) / 420 + 11 = 745. `sweep/coverage.json` holds expected and measured
counts per sheet and each sheet's GDS hash.

| Sheet | Rail | B | Expected | Measured | Curated | Maximal |
|---|---|---|---:|---:|---|---|
| `vdd_fs` | VDD | FS | 745 | 745 | clean | clean |
| `vdd_s` | VDD | S | 745 | 745 | clean | clean |
| `vss_fs` | VSS | FS | 745 | 745 | clean | clean |
| `vss_s` | VSS | S | 745 | 745 | clean | clean |
| `side` | same row | N \| N | 25 | 25 | clean | clean |
| `side_rm` | same row | N \| FN | 25 | 25 | clean | clean |
| `side_ml` | same row | FN \| N | 25 | 25 | clean | clean |

## Provenance

* klt `0.10.18.dev52+g5e2b80bd2d1f`.
* Maximal deck `sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`,
  KLayout application `0.30.12` (klt warns: it was tested against `0.30.14`),
  categories `../pilot/drc/sg13g2_maximal.categories.txt`.
* Curated deck `sha256:ab07a18805eeeba05be85895e1f7f657cf6e1a67bb6850dd9d7f435c39c7756f`,
  KLayout module `0.30.14`.

## What is not established

* The other twelve column cells (#573), and any pair of one of them with these.
* The routed `add8` on these masters, its LEF and Liberty views (#572). The
  existing `views/` describe the `../tie/` drawings, not these.
* Three or more rows at once, or more than two cells in a placement.
* ERC, parasitic extraction, timing and simulation of these drawings; the PDK's
  split deck.

## Reproduce

From the repository root, `PDK_ROOT` holding `ihp-sg13g2`:

```sh
B=layout/row-setback
for d in $B $B/o21ai; do
  python3 layout/gen_layouts.py --config $d/config.json
  python3 layout/run_lvs.py --config $d/config.json --out $d/lvs
  for g in $d/gds/*.gds; do n=$(basename $g .gds)
    klt drc $g --deck sg13g2 --top $n --format json -o $d/drc/$n.json
    (cd $d/drc && klt drc $n.maximal.request.json --format json)
  done
done
python3 $B/sweep.py --run      # sheets, coverage.json, then both decks on each
```

The sheet GDS under `sweep/` are not committed; CI regenerates them and compares
each report's input hash. `python3 $B/sweep.py --tiles REPORT` names the
placement of each violation of a sheet report.
