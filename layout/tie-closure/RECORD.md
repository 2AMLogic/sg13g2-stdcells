# `nor3_1` closed, and every ordered pair of the 17 tie-column cells (issue #550)

Append-only. This record adds a second `sg13g2_nor3_1` and the pair placements,
and edits no earlier report: `../tie-maze/`, its failing `nor3_1` included, is
as recorded. Produced 2026-12-29 on `e0c6a0c` plus this change. On DRC (both
decks), LVS and abutment, all 17 tie-column cells are closed, with `nor3_1`
taken from here.

## The 17 cells

| Cells | Drawing |
|---|---|
| `nand2_1` | `../pilot/abuttable/config.json` |
| `inv_1`, `inv_2`, `inv_4`, `nor2_1`, `a21oi_1`, `o21ai_1` | `../tie/config.json` |
| `nand2_2`, `nand3_1`, `nand4_1`, `nor2_2`, `a22oi_1`, `and2_1`, `or2_1`, `or2_2`, `buf_1` | `../tie-maze/config.json` |
| `nor3_1` | `config.json` here |

## `nor3_1`

`config.json` is `../tie-maze/config.json`'s `process`, `layout` and `nor3_1`
cell plus one opt-in rule, `nwell_edge_strip_nm` 800. Its PMOS fingers are
1200 nm; the finger split and stage order are unchanged. With the rule:

* the well tie, and the n-well and PMOS implant that run to the cell edges, are
  those of an 800 nm strip (bottom 1850 / 1860 nm), as in the other 16 cells;
* the deeper part stands back: n-well x 440..4840, bottom 1450 nm; implant
  x 450..4830, bottom 1460 nm;
* **the cell is one pin pitch wider, 5040 to 5460 nm** (+820 over the 4640 nm
  census width without a column). Standing back inside 5040 nm would leave
  200 nm on the right, a 400 nm n-well notch against a mirrored copy, under
  `NW.b`'s 620 nm. The generator widens until it has half that.

| Cell | Width | GDS sha256 (first 16) | Curated | Maximal | LVS |
|---|---:|---|---|---|---|
| `sg13g2_nor3_1` | 5460 | `979bc4dcfebb91e7` | clean | clean | `match` |

LVS: `error_count` 0, 8 nets, 6 devices, 6 pins, `body_verification` `verified`,
`power_connectivity` `unchecked` (not applicable to a `subckt-call`
reference), one `reference.parameter_dropped` warning (`ng`). The maximal
report's negative control (`control/`, `sd_enc_activ_nm` 180) passed on `pSD.i`.

## Pair placements

`../pilot/abut_sheets.py` puts all 289 ordered pairs (self pairs included) on
one flat GDS per orientation, one pair per 21000 x 15120 nm tile, so each sheet
is one DRC run. A cell is at most 6300 nm wide, leaving over 8 um between
neighbouring tiles. Every placement holds its own cells' ties.

| Sheet | Placement of (A, B) | Pairs | Curated | Maximal |
|---|---|---:|---|---|
| `side` | A then B, both upright | 289 | clean | clean |
| `side_rm` | B mirrored left to right (includes each `row_my` self case) | 289 | clean | clean |
| `side_ml` | A mirrored left to right (includes each `row_left` self case) | 289 | clean | clean |
| `vss` | A above B, B mirrored, shared VSS rail | 289 | clean | clean |
| `vdd` | A below B, B mirrored, shared VDD rail | 289 | clean | clean |
| `control_old_nor3` | `side` with `../tie-maze/`'s `nor3_1` | 289 | 19 violations | 35 violations |

**Row-to-row x alignment: the two cells' left edges are aligned** (both start at
x = 0, tie columns over each other). Every pin of every placement is on the
420 nm grid of its tile.

Left/right mirroring: both one-sided cases were run (`side_rm`, `side_ml`).
Both mirrored side by side is the mirror image of the upright (B, A) and was not
run separately. In the row-to-row sheets neither cell is mirrored left to right
against the other; those placements were not run.

The control shows that a sheet run reports these violations. Its maximal tiles
are (X, `nor3_1`) on `NW.d` for each of the 16 other cells X, and
(`nor3_1`, X) on `NW.f` / `pSD.b` for the seven X with NMOS strips of 750 nm or
more (`nand3_1`, at 750 nm, on `pSD.b` only). They
include the nine recorded failing placements of
`../tie-maze/`. `python3 layout/pilot/abut_sheets.py --tiles REPORT.json`
names the pair of each violation. Every maximal sheet request takes this sheet
as its negative control, expecting `NW.d`, `NW.f`, `pSD.b`; all five passed.

The sheet GDS (3.3 MB each) are not committed. They are a function of the
configs; CI regenerates them and compares each report's input hash.

## Provenance

* klt `0.10.16.dev370+gf51f301c52d7`.
* Maximal deck `sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`,
  KLayout application `0.30.12` (klt warns: it was tested against `0.30.14`),
  categories `../pilot/drc/sg13g2_maximal.categories.txt`.
* Curated deck `sha256:d90f217c3d428d3fa561e77ed43c34ed5671f5b085ee0f97c0896bdf2b4ccc40`,
  KLayout module `0.30.14`. It is not the `55dca794...` of `../tie-maze/`.

## What is not established

* Rows offset in x, rows of more than two cells, and three or more rows.
* Function beyond LVS against the netlist generated from the same config.
* ERC, parasitic extraction, Liberty and simulation on these cells; latch-up
  spacing of long rows; the PDK's split deck.
* The shipped cells, `views/` and the Liberty areas are unchanged. Spec 0005-R2
  stays proposed.

## Reproduce

From the repository root, `PDK_ROOT` holding `ihp-sg13g2`:

```sh
B=layout/tie-closure
python3 layout/gen_layouts.py --config $B/config.json
python3 layout/gen_layouts.py --config $B/control/config.json
n=sg13g2_nor3_1
klt drc $B/gds/$n.gds --deck sg13g2 --top $n --format json -o $B/drc/$n.json
(cd $B/drc && klt drc $n.maximal.request.json --format json)
python3 layout/run_lvs.py --config $B/config.json --out $B/lvs
python3 layout/pilot/abut_sheets.py
for s in side side_rm side_ml vss vdd control_old_nor3; do
  klt drc $B/abut/$s.gds --deck sg13g2 --top sheet --format json -o $B/abut/drc/$s.json
  (cd $B/abut/drc && klt drc $s.maximal.request.json --format json)
done
```
