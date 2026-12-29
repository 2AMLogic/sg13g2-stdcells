# Ten more maze-routed cells with the in-cell tie column (issue #545)

Append-only. This record adds ten cells to the seven of `../tie/RECORD.md` and
`../pilot/abuttable/RECORD.md`, and edits no earlier report. Produced 2026-12-29
on `4ae01e2` plus this change. Nine cells are closed. `nor3_1` is not: it is
clean alone and against itself, and fails beside some earlier cells.

## Artifacts (all under `layout/tie-maze/`)

| Artifact | Role |
|---|---|
| `config.json` | `../tie/config.json`'s `process` and `layout` blocks plus `rules.well_tie_min_height_nm` 800, and the ten cells |
| `gds/sg13g2_*.gds` | the ten generated cells, `nor3_1` included |
| `drc/sg13g2_*.json`, `drc/sg13g2_*.maximal{.request,}.json` | each cell alone, curated and pinned maximal deck |
| `control/` | negative controls: `config.json` with `sd_enc_activ_nm` 180. Not library cells |
| `lvs/` | reference netlists and `klt lvs` reports |
| `abut/`, `abut/drc/` | 190 placements (`../pilot/abut.py --set tie_maze`), each on both decks |

## Result

| Cell | Width without a tie column | Width | Change | GDS sha256 (first 16) | State |
|---|---:|---:|---:|---|---|
| `sg13g2_nand2_2` | 3480 | 4200 | +720 | `79f354a4c68df450` | closed |
| `sg13g2_nand3_1` | 4640 | 5040 | +400 | `e34d57e327118827` | closed |
| `sg13g2_nand4_1` | 5800 | 6300 | +500 | `870f6f215409f5c7` | closed |
| `sg13g2_nor2_2` | 5800 | 6300 | +500 | `559e4cea8889e0f1` | closed |
| `sg13g2_nor3_1` | 4640 | 5040 | +400 | `afbe8da3f1ed6efa` | **open** |
| `sg13g2_a22oi_1` | 5800 | 6300 | +500 | `1742232bab4cb3d5` | closed |
| `sg13g2_and2_1` | 3480 | 4200 | +720 | `dc399ae96a158311` | closed |
| `sg13g2_or2_1` | 4640 | 5040 | +400 | `27d578f86ea1c83e` | closed |
| `sg13g2_or2_2` | 5220 | 5880 | +660 | `177dfac792eba372` | closed |
| `sg13g2_buf_1` | 2900 | 3360 | +460 | `84b2b54887fc2fea` | closed |

The width without a column is ROADMAP.md's maze-plan census width.

| Layout | Curated `sg13g2` | `sg13g2_maximal.drc` |
|---|---|---|
| each of the ten cells alone | clean | clean |
| each of the ten against itself: `row`, `row_my`, `vss`, `vdd`, `row_left` (50) | clean | clean |
| the nine closed cells beside `inv_1`, `inv_2`, `inv_4`, `nor2_1`, `a21oi_1`, `o21ai_1`, `nand2_1`, both orders (126) | clean | clean |
| `nor3_1` beside those seven, both orders (14) | 12 clean, 2 fail | 5 clean, 9 fail |

## `nor3_1` is not closed

Its three series PMOS are 2400 nm each, drawn as two 1200 nm fingers, so its
strip, well tie and n-well (bottom at y = 1450 nm) reach lower than the 1850 nm
of every neighbour here.

| Placements | Deck | Failing rules |
|---|---|---|
| `after_` all seven neighbours (`nor3_1` on the right) | maximal | `NW.d` |
| `with_nand2_1`, `with_o21ai_1` (`nor3_1` on the left) | maximal | `NW.f`, `pSD.b` |
| `with_nand2_1`, `with_o21ai_1` | curated | `nwell.space.pactiv.1`, `psd.space.1` |

Those two neighbours have 1000 nm NMOS strips: their substrate tie ends at
y = 1400 nm, 50 nm under `nor3_1`'s n-well and 110 nm past the shared edge.
Closing it needs an n-well and PMOS implant that stand back from the cell edges
where the strip is deep, or a different finger split. Neither was tried. Its
GDS and failing reports are committed as evidence; it is not an abuttable cell.

## Two changes from the census settings

* **`well_tie_min_height_nm` 800** (new, optional). `nand3_1` and `nand4_1`
  have 400 nm PMOS fingers. Drawn without it, `nand3_1`'s well tie is 300 x
  400 nm, under `Act.d` (0.122 um2), and its n-well ends at y = 2250 nm, which
  the maximal deck flagged `NW.d` beside earlier cells. A first attempt, which
  grew the tie but enclosed it only by `nwell_enc_nactiv_nm` (bottom 1920 nm),
  still read `NW.d`. With the key the tie and the well are those of an 800 nm
  strip. The other eight cells already are that tall; no earlier GDS moves.
* **`nand4_1`'s stage order** is `Y:B,A,A,B,C,D,D,C`. The census order is the
  mirrored `Y!:` of the same gates, which the router does not complete once the
  column shifts the devices. No other order was needed, and none was searched
  for width.

`a22oi_1`'s output is `Y`, the name its PDK counterpart and
`layout/tests/fixtures/s5l_a22oi.json` use. The census fixtures say `X`.

## Provenance and coverage

* KLayout application `0.30.12` for the maximal deck
  (`sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`,
  asserted, with `../pilot/drc/sg13g2_maximal.categories.txt`); curated reports
  record klt's module `0.30.14`, and klt warns of the mismatch.
* The host's klt was reprovisioned during the run: reports carry
  `0.10.15.dev965+g3666c94f6c85` or `0.10.16.dev180+g32fc7b474c4f`.
* Curated deck `sha256:55dca7944aba10166036ba324a32d2c7ae919e8b69ab7021c25b4f4e8387d7be`,
  not the `789879d4...` of `../tie/`. Its `rules_skipped` and `deck_scope` lists
  are the ones `../tie/RECORD.md` prints; `layers_in_stream_without_rules` is
  `8/25` for a cell alone and empty for a placement.
* Negative controls: every standalone maximal request carries one, and each
  passed on `pSD.i` (violations: `nand2_2` 4, `nand3_1` 6, `nand4_1` 8, `nor2_2` 8, `nor3_1` 6, `a22oi_1` 8, `and2_1` 3, `or2_1` 5, `or2_2` 6, `buf_1` 2). Placement runs carry none.

## LVS

`match`, `error_count` 0, all ten. Warnings are `reference.parameter_dropped`
(the reference's `ng` is not compared); `power_connectivity` is `unchecked`.

| Cell | Nets | Devices | Pins | Warnings |
|---|---:|---:|---:|---:|
| `sg13g2_nand2_2` | 6 | 4 | 5 | 2 |
| `sg13g2_nand3_1` | 8 | 6 | 6 | 2 |
| `sg13g2_nand4_1` | 10 | 8 | 7 | 2 |
| `sg13g2_nor2_2` | 6 | 4 | 5 | 1 |
| `sg13g2_nor3_1` | 8 | 6 | 6 | 1 |
| `sg13g2_a22oi_1` | 10 | 8 | 7 | 2 |
| `sg13g2_and2_1` | 7 | 6 | 5 | 0 |
| `sg13g2_or2_1` | 7 | 6 | 5 | 1 |
| `sg13g2_or2_2` | 7 | 6 | 5 | 2 |
| `sg13g2_buf_1` | 5 | 4 | 4 | 0 |

## What is not established

* Placements between two of the ten new cells, other than a cell with itself.
* `nand4_1`, `a22oi_1` and the rest against any function check beyond LVS with
  the netlist generated from the same config.
* The shipped cells, `views/` and the Liberty areas are unchanged. Spec 0005-R2
  stays proposed.
* ERC, parasitic extraction, Liberty and simulation on these cells; rows offset
  in x; latch-up spacing of long rows; the PDK's split deck.

## Reproduce

From the repository root, `PDK_ROOT` holding `ihp-sg13g2`:

```sh
B=layout/tie-maze
deck=$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc
python3 layout/gen_layouts.py --config $B/config.json
python3 layout/gen_layouts.py --config $B/control/config.json
for g in $B/gds/*.gds; do n=$(basename $g .gds)
  klt drc $g --deck sg13g2 --top $n --format json -o $B/drc/$n.json
  (cd $B/drc && klt drc $n.maximal.request.json --format json)
done
python3 layout/run_lvs.py --config $B/config.json --out $B/lvs
python3 layout/pilot/abut.py --set tie_maze
for g in $B/abut/*.gds; do n=$(basename $g .gds)
  klt drc $g --deck sg13g2 --top $n --format json -o $B/abut/drc/$n.json
  klt drc $g --engine klayout --deck-file "$deck" --top $n --deck-var topcell=$n \
    --expect-deck-hash sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db \
    --expect-rule-categories-file layout/pilot/drc/sg13g2_maximal.categories.txt \
    --portable-paths --format json -o $B/abut/drc/$n.maximal.json
done
```
