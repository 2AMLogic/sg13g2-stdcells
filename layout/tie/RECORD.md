# `inv_1`, `inv_2`, `inv_4`, `nor2_1`, `a21oi_1` and `o21ai_1` with the in-cell tie column (issue #539)

Append-only. This record adds six cells to the one `layout/pilot/abuttable/RECORD.md`
drew with its body ties in a column (issue #529), and edits no earlier report.
Produced 2026-12-29 on `5333170` plus this change, with klt
`0.10.15.dev766+gf8010b904faa` (the host's install) and the KLayout `0.30.12`
application, by the commands under "Reproduce". The curated deck's reports record
KLayout `0.30.14` (klt's own module); the klt build warns that it was tested
against `0.30.14` and ran on the `0.30.12` binary.

## Artifacts (all under `layout/tie/`)

| Artifact | Role |
|---|---|
| `config.json` | the `process` and `layout` blocks of `layout/pilot/config.json` plus the four settings below; the cells of `layout/example_config.json` (the three inverters) and `layout/folded/config.json` (the three folded cells), unchanged |
| `gds/sg13g2_*.gds` | the six generated cells |
| `drc/sg13g2_*.json` | each cell alone, curated deck |
| `drc/sg13g2_*.maximal{.request,}.json` | each cell alone, pinned maximal deck; the request beside its report |
| `control/` | the folded cells' negative controls: `config.json` is this directory's with `sd_enc_activ_nm` 180, and its three GDS under `gds/`. Not library cells |
| `lvs/` | reference netlists and `klt lvs` reports |
| `abut/`, `abut/drc/` | 42 placements (`../pilot/abut.py --set tie`), each on both decks |

## The settings

| Setting | #494 pilot | This record |
|---|---:|---:|
| `layout.tap_column_nm` | not set | 320 |
| `layout.cell_width_step_nm` | not set | 420 |
| `layout.rules.tap_implant_enc_nm` | not set | 40 |
| `layout.rules.psd_min_area_nm2` | not set | 250000 |

Devices, widths, pitch (580 nm), routing grid and rows are the #494 pilot's;
`stage_order` and `endcap_landing` are `layout/folded/config.json`'s.

**The maze-routed plan takes the keys.** Until this change only the pattern
plans drew a tie column and `_layout_routed` refused `tap_column_nm`. The
plan now shifts its first node column by the column's width, draws the two ties
beside their strips with a Metal1 strap to each rail, extends the PMOS implant
to the top and right edges and the n-well past the left edge and to the top and
both sides, rounds the width to `cell_width_step_nm`, keeps the straps out of
the routing as obstacles like the rails, and measures the finished cell against
a copy of itself, as the pattern plans do. The geometry of the column is one
function for both plans (`_tie_column`). With the four keys absent the
generator's output is unchanged: `layout/gds/`, `layout/pilot/gds/`,
`layout/pilot/abuttable/gds/` and `layout/folded/gds/` show no diff and pass
`--check`, and so do `../pilot/abut.py --check` and `--set abuttable --check`.

## The finding that moved the column: `pSD.k`

At the #529 column (310 nm, implant enclosure 30 nm) the five cells with a
500 nm NMOS strip drew, and the curated deck flagged each: `psd.area.1`, one
violation, the substrate tie's p+ implant `(0, 370, 440, 930)`, 440 x 560 =
246400 nm2, under the 250000 nm2 (0.25 um2) minimum. That is `pSD.k` of the
maximal deck. `o21ai_1`, whose NMOS strip is 1000 nm (device C), was clean at
those settings. The generator sized the tie by its enclosures only.

It now takes `psd_min_area_nm2` and refuses a tie under it, naming the
enclosure and the column that meet it: at 310/30 the message is `tap_implant_enc_nm
of at least 40 meets it, in a column of at least 320 nm`, and each step is
then refused on its own until both are set. No rule is waived and no implant is
clipped. This record uses 320 nm and 40 nm: the implant is 450 x 580 = 261000
nm2. `layout/pilot/abuttable/config.json` keeps 310/30: its strip is 1000 nm,
its implant 440 x 1060 nm, and its config names no area. A strip thinner than
500 nm has not been drawn.

## Result

| Cell | Width without a tie column | Width | Change | GDS sha256 (first 16) |
|---|---:|---:|---:|---|
| `sg13g2_inv_1` | 1740 | 2100 | +360 | `0ceae59f8f160fb9` |
| `sg13g2_inv_2` | 2320 | 2940 | +620 | `1d4c7672514e73b1` |
| `sg13g2_inv_4` | 3480 | 4200 | +720 | `b416266b8fa4833d` |
| `sg13g2_nor2_1` | 3480 | 4200 | +720 | `592120c8c6212209` |
| `sg13g2_a21oi_1` | 4640 | 5040 | +400 | `c2cf826daa0b4e99` |
| `sg13g2_o21ai_1` | 4060 | 4620 | +560 | `8cdef0111794192e` |

The width without a tie column is the same cell under the same `process` and
`layout` blocks with the four keys absent. The three folded cells are then
`layout/folded/gds/` byte for byte. The inverters have no committed config at
the pilot settings: the shipped `layout/gds/` ones are `layout/example_config.json`'s,
at the shipped 420 nm pitch, 1260, 1680 and 2520 nm, and are not the baseline.
Every width here is a multiple of 420 nm. Nothing was searched for a narrower
cell: no other `stage_order`, pairing or column.

| Layout | Curated `sg13g2` | `sg13g2_maximal.drc` |
|---|---|---|
| each cell alone (6) | clean, 0 | clean, 0 |
| `row`, `row_my`, `vss`, `vdd`, `row_left` against a copy of itself (30) | clean, 0 | clean, 0 |
| `with_nand2_1`, `after_nand2_1` (12) | clean, 0 | clean, 0 |

Every violation found is the `psd.area.1` of the previous section, at the
#529 settings, before the column moved; it is recorded there and no report of
it is committed. At the settings of this record the 42 placements and the six
cells alone read 0 violations on each deck: 96 reports.

- **Placements** (`layout/pilot/abut.py`). The five of the #529 record, each
  cell against a copy of itself, and the mixed pair: `with_nand2_1` is the cell
  with the #529 `sg13g2_nand2_1` to its right, `after_nand2_1` the same two the
  other way round, both upright in one row. The mirrored and stacked cases are
  defined for like cells and were run against the copy only.
- **Maximal deck**: `sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`,
  asserted, with the 272 rule categories of `../pilot/drc/sg13g2_maximal.categories.txt`.
  The deck's latch-up rules are on by its default.
- **Negative control**: each of the six standalone requests carries one. The
  three inverters' is the shipped cell of the same name, which reads 15, 28 and
  50 violations, the five rules of #494 (`Cnt.f`, `M1.c1`, `M1.d`, `pSD.i`,
  `pSD.j`). A klayout-engine control shares the run's top cell name, so the
  folded cells' is their own cell from `control/` (`sd_enc_activ_nm` 180 in
  place of 300): `nor2_1`, `a21oi_1` and `o21ai_1` read 4, 6 and 5 violations,
  all `pSD.i`. The 42 placement runs carry no control of their own.
- **Curated deck**: `sha256:789879d45726d1c53e23e10c81beadab09be23121de330965428cb7df882d592`.
  Coverage is partial (lists below): it does not model the five rules of #494.
- Curated `layers_in_stream_without_rules`: `8/25` (the pin labels) for each
  cell alone; empty for each of the 42 flattened placements.
- Curated `rules_skipped` (38, the same in all 48 reports):
  `metal1.enclosing.via1.1`, `metal2.enclosing.via1.1`, `metal2.enclosing.via2.1`,
  `metal2.space.1`, `metal2.width.1`, `metal3.enclosing.via2.1`, `metal3.enclosing.via3.1`,
  `metal3.space.1`, `metal3.width.1`, `metal4.enclosing.via3.1`, `metal4.enclosing.via4.1`,
  `metal4.space.1`, `metal4.width.1`, `metal5.enclosing.mim.1`, `metal5.enclosing.topvia1.1`,
  `metal5.enclosing.via4.1`, `metal5.space.1`, `metal5.width.1`, `mim.enclosing.topvia1.1`,
  `topmetal1.enclosing.topvia1.1`, `topmetal1.enclosing.topvia2.1`, `topmetal1.space.1`,
  `topmetal1.width.1`, `topmetal2.enclosing.topvia2.1`, `topmetal2.space.1`, `topmetal2.width.1`,
  `topvia1.space.1`, `topvia1.width.1`, `topvia2.space.1`, `topvia2.width.1`, `via1.space.1`,
  `via1.width.1`, `via2.space.1`, `via2.width.1`, `via3.space.1`, `via3.width.1`,
  `via4.space.1`, `via4.width.1`.
- Curated `deck_scope` (25, the same in all 48 reports): `Act`, `Cnt`, `Cont
  upper-landing containment (curated)`, `Gat`, `M1`, `M2`, `M3`, `M4`, `M5`, `MIM`,
  `NW`, `Offgrid`, `TM1`, `TM2`, `TV1`, `TV2`, `V1`, `V2`, `V3`, `V4`, `Via1
  upper-landing containment (curated)`, `Via2 upper-landing containment (curated)`,
  `Via3 upper-landing containment (curated)`, `Via4 upper-landing containment (curated)`,
  `pSD`.
- **Pins**: every label of every cell is on the 420 nm grid, and
  `abut.off_grid_pins(abut.TIE_CONFIGS, abut.ABUTTABLE_CASES)` returns an empty
  violation list for each of the 42 placements. Labels in the cells (x, y, nm):

  | Cell | Inputs | Output | Rails |
  |---|---|---|---|
  | `sg13g2_inv_1` | `A` (1680, 2100) | `Y` (840, 1260) | |
  | `sg13g2_inv_2` | `A` (840, 2100) | `Y` (2100, 840) | |
  | `sg13g2_inv_4` | `A` (840, 2100) | `Y` (2520, 840) | |
  | `sg13g2_nor2_1` | `A` (1680, 1260), `B` (1260, 1260) | `Y` (2520, 420) | |
  | `sg13g2_a21oi_1` | `A1` (4200, 1680), `A2` (2940, 2100), `B1` (840, 1680) | `Y` (2100, 420) | |
  | `sg13g2_o21ai_1` | `A` (1260, 1680), `B` (1680, 1680), `C` (3780, 1680) | `Y` (1680, 840) | |

  `VSS` (1260, 0) and `VDD` (1260, 3360) in every cell.
- **Drawn edges**: the ties stand at x = 110..410 nm, their implants from x = 0
  to 450 nm; the n-well reaches 130 nm past the left edge and ends on the top
  and right edges; the outermost gate poly is at y = 220 and 3140 nm, or 200 nm
  at the bottom of `inv_2` and `inv_4`, whose finger bridge reaches lower.
- **LVS**: `match`, `error_count` 0, every cell:

  | Cell | Nets | Devices | Pins | Warnings |
  |---|---:|---:|---:|---|
  | `sg13g2_inv_1` | 4 | 2 | 4 | 0 |
  | `sg13g2_inv_2` | 4 | 2 | 4 | 2 |
  | `sg13g2_inv_4` | 4 | 2 | 4 | 2 |
  | `sg13g2_nor2_1` | 6 | 4 | 5 | 1 |
  | `sg13g2_a21oi_1` | 8 | 6 | 6 | 2 |
  | `sg13g2_o21ai_1` | 8 | 6 | 6 | 2 |

  Layout and reference agree on every count; no separate body net. The warnings
  are `reference.parameter_dropped`: the reference's `ng` is not compared, so
  `match` confirms total widths, not the finger count. `power_connectivity` is
  `unchecked`.

## What is not established

- The shipped cells are not replaced: `layout/gds/`, `views/` and the Liberty
  placement areas still carry the shipped inverters and `nand2_1`. Spec
  0005-R2 stays proposed; ratifying it is a later PR's act.
- Neighbours other than a copy of the cell and the #529 `nand2_1`, rows offset
  from each other in x, and LVS or extraction of the abutted placements.
- The other 17 cells of the catalog have not been drawn with the column; the
  latch-up spacing of a row longer than two cells; a tie on a strip under
  500 nm.
- ERC, parasitic extraction, Liberty and simulation on these cells.
- The PDK's split deck (`ihp-sg13g2.drc`), where `pSD.c1` lives, is not run.
- Row 10 of spec 0001 stays unmeasured.

## Reproduce

From the repository root, `PDK_ROOT` holding `ihp-sg13g2`:

```sh
B=layout/tie
deck=$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc
python3 layout/gen_layouts.py --config $B/config.json
python3 layout/gen_layouts.py --config $B/control/config.json
for c in inv_1 inv_2 inv_4 nor2_1 a21oi_1 o21ai_1; do n=sg13g2_$c
  klt drc $B/gds/$n.gds --deck sg13g2 --top $n --format json -o $B/drc/$n.json
  (cd $B/drc && klt drc $n.maximal.request.json --format json)
done
python3 layout/run_lvs.py --config $B/config.json --out $B/lvs
python3 layout/pilot/abut.py --set tie
for g in $B/abut/*.gds; do n=$(basename $g .gds)
  klt drc $g --deck sg13g2 --top $n --format json -o $B/abut/drc/$n.json
  klt drc $g --engine klayout --deck-file "$deck" --top $n --deck-var topcell=$n \
    --expect-deck-hash sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db \
    --expect-rule-categories-file layout/pilot/drc/sg13g2_maximal.categories.txt \
    --portable-paths --format json -o $B/abut/drc/$n.maximal.json
done
```
