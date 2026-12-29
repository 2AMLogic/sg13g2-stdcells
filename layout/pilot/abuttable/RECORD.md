# `sg13g2_nand2_1` clean alone and abutted, on both SG13G2 decks (issue #529)

Append-only. This record supersedes the "Abutted placements: FAIL" section of
`layout/pilot/RECORD.md` for a redrawn cell; that record, its files and its
failing reports stand as measured. Produced 2026-12-28 on `7e6c9fe` plus this
change, with klt `0.10.15.dev615+ga14b44f11295` (the host's install) and the
KLayout `0.30.12` application, by the commands under "Reproduce".

## Artifacts (all under `layout/pilot/abuttable/`)

| Artifact | Role |
|---|---|
| `config.json` | `layout/pilot/config.json` plus the three settings below |
| `gds/sg13g2_nand2_1.gds` | the generated cell |
| `drc/sg13g2_nand2_1.json`, `drc/sg13g2_nand2_1.maximal.json` | the cell alone, curated and maximal deck; the maximal request and its negative control beside them |
| `abut/`, `abut/drc/` | five placements against a copy of itself (`../abut.py --set abuttable`), each on both decks |
| `lvs/` | `klt lvs` report and reference netlist |

## The settings

| Setting | #494 pilot | This record |
|---|---:|---:|
| `layout.tap_column_nm` | not set | 310 |
| `layout.cell_width_step_nm` | not set | 420 |
| `layout.rules.tap_implant_enc_nm` | not set | 30 |

Devices, widths, pitch (580 nm), routing grid and rows are the #494 pilot's.
With the three keys absent the generator's output is unchanged:
`layout/gds/` and `layout/pilot/gds/` show no diff and pass `--check`.

## The choice: a tie column inside the cell

Both body ties left the rails. The substrate tie is a p+ strip beside the NMOS
diffusion, the well tie an n+ strip beside the PMOS diffusion, in a column at
the left edge; a Metal1 strap joins each to its rail. Across a rail only Metal1
and, on the VDD side, the PMOS implant and n-well (both drawn to the row edge)
meet the mirrored row. Poly does not: the outermost gate-poly edges are at
y = 220 and 3140 nm in the 3360 nm row, so mirroring about either rail leaves
440 nm between the two rows' poly. The cell is 2940 nm wide (7 x 420), against
2320 nm before and 1680 nm shipped.

**The column width.** Neither implant is clipped. The tie diffusion runs from
x = 110 to 410 nm, its implant ends 30 nm further at 440 nm, and the device
implant keeps its configured 300 nm (`sd_enc_activ_nm`) from a device diffusion
that starts at 740 nm. That needs a column of at least 310 nm; the generator
refuses a narrower one.

**Not taps on the rails.** This assumes the footprint of the calculation: tap
bands centred on the rails, with the NMOS and PMOS strips stacked vertically in
line with them. Other arrangements were not examined. A tie that survives the
mirror about its rail is
centred on it, 150 nm to each side (one contact and its enclosure). Its implant
reach `r` then sets the strips: the NMOS diffusion starts at least
150 + `r` + 300 nm up (`pSD.j`), the PMOS diffusion ends at least
150 + 30 (`pSD.d1`) + 300 (`pSD.i`) nm down, and the channel between them needs
310 (`NW.c`) + 310 (`NW.d`) nm. With `r` = 30 and the 1000 and 800 nm devices
that totals 3380 nm in a 3360 nm row. This is arithmetic from the rule values,
not a measured layout. `r` = 0 to 10 would fit, but the PDK asks 30 nm
(`pSD.c1`, p+ implant enclosure of the substrate tie), a rule that
**neither graded deck checks**.

**Not separate tap cells** (the answer of `asap7-stdcells` record 0008). A
`nand2_1` without ties has floating bodies when taken alone, so "clean alone"
(latch-up rules) and "LVS match" would need a tap cell, its own evidence, and a
composed cell-plus-tap-cell netlist. The column keeps both criteria on the cell
itself. Measured widths: 2320 nm for the #494 pilot, 2940 nm for this redraw.
No shared-tap alternative on the 420 nm grid has been built, so no width saving
is claimed for one. With the two tie keys removed and the 420 nm step kept, the
generator draws this `nand2_1` 2520 nm wide, but with rail taps, which is not a
cell-plus-tap-cell layout. The cost on another cell has not been measured. Row
10 of spec 0001 has not been measured either way, and this record does not
reject tap cells for a later redraw.

## Result

| Layout | curated `sg13g2` | `sg13g2_maximal.drc` |
|---|---|---|
| cell alone | clean, 0 | clean, 0 (negative control: shipped `nand2_1`, 37) |
| `row` (side by side) | clean, 0 | clean, 0 |
| `row_my` (copy mirrored, right edges meet) | clean, 0 | clean, 0 |
| `vss` (mirrored row below) | clean, 0 | clean, 0 |
| `vdd` (mirrored row above) | clean, 0 | clean, 0 |
| `row_left` (copy mirrored, tie columns meet) | clean, 0 | clean, 0 |

- `row_left` is not one of spec 0005-R2's four. It is run because the tie
  column is on one side only, and the four never put it against itself.
- Maximal deck: `sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`,
  asserted, with the 272 rule categories of `../drc/sg13g2_maximal.categories.txt`.
  The deck's latch-up rules are on by its default. The klt build warns that it
  was tested against KLayout 0.30.14.
- Curated-deck coverage is partial (lists below). It does not model the five
  rules of #494.
- Curated `layers_in_stream_without_rules`: `8/25` (the pin labels) for the cell
  alone; empty for each of the five flattened pairs.
- Curated `rules_skipped` (38, the same in all six reports):
  `metal1.enclosing.via1.1`, `metal2.enclosing.via1.1`,
  `metal2.enclosing.via2.1`, `metal2.space.1`, `metal2.width.1`,
  `metal3.enclosing.via2.1`, `metal3.enclosing.via3.1`, `metal3.space.1`,
  `metal3.width.1`, `metal4.enclosing.via3.1`, `metal4.enclosing.via4.1`,
  `metal4.space.1`, `metal4.width.1`, `metal5.enclosing.mim.1`,
  `metal5.enclosing.topvia1.1`, `metal5.enclosing.via4.1`, `metal5.space.1`,
  `metal5.width.1`, `mim.enclosing.topvia1.1`, `topmetal1.enclosing.topvia1.1`,
  `topmetal1.enclosing.topvia2.1`, `topmetal1.space.1`, `topmetal1.width.1`,
  `topmetal2.enclosing.topvia2.1`, `topmetal2.space.1`, `topmetal2.width.1`,
  `topvia1.space.1`, `topvia1.width.1`, `topvia2.space.1`, `topvia2.width.1`,
  `via1.space.1`, `via1.width.1`, `via2.space.1`, `via2.width.1`,
  `via3.space.1`, `via3.width.1`, `via4.space.1`, `via4.width.1`.
- Curated `deck_scope` (25, the same in all six reports): `Act`, `Cnt`, `Cont
  upper-landing containment (curated)`, `Gat`, `M1`, `M2`, `M3`, `M4`, `M5`,
  `MIM`, `NW`, `Offgrid`, `TM1`, `TM2`, `TV1`, `TV2`, `V1`, `V2`, `V3`, `V4`,
  `Via1 upper-landing containment (curated)`, `Via2 upper-landing containment
  (curated)`, `Via3 upper-landing containment (curated)`, `Via4 upper-landing
  containment (curated)`, `pSD`.
- Pins: `abut.off_grid_pins(abut.ABUTTABLE_CONFIGS, abut.ABUTTABLE_CASES)`
  returns an empty violation list for each of the five placements. Labels in the
  cell: `A` (840, 2100), `B` (2100, 2100), `Y` (840, 840), `VSS` (1260, 0),
  `VDD` (1260, 3360). `A` is left of `B`, as in the #494 pilot.
- LVS: `match`, 6 / 6 nets, 4 / 4 devices, 5 / 5 pins: no separate body net.
- The n-well reaches 130 nm past the left edge (`NW.e` around the well tie).

## What is not established

- Neighbours other than this cell, and rows offset from each other in x.
- LVS or extraction of abutted placements.
- Any other cell. Multi-finger, multi-stage and second-metal cells have not
  been drawn with a tie column, and the maze-routed plan refuses the keys.
- ERC, parasitic extraction, Liberty and simulation on this cell.
- Latch-up spacing of a long row beyond what the deck measured on two cells.
- The PDK's split deck (`ihp-sg13g2.drc`), which is where `pSD.c1` lives. No
  report of it is committed, so nothing is claimed about it here.
- Spec 0005-R2 stays proposed. Row 10 of spec 0001 stays unmeasured.

## Reproduce

```sh
B=layout/pilot/abuttable
deck=$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc
python3 layout/gen_layouts.py --config $B/config.json
klt drc $B/gds/sg13g2_nand2_1.gds --deck sg13g2 --top sg13g2_nand2_1 --format json \
  -o $B/drc/sg13g2_nand2_1.json
klt drc $B/drc/sg13g2_nand2_1.maximal.request.json --format json
python3 layout/run_lvs.py --config $B/config.json --out $B/lvs
python3 layout/pilot/abut.py --set abuttable
for c in row row_my vss vdd row_left; do n=abuttable_$c
  klt drc $B/abut/$n.gds --deck sg13g2 --top $n --format json -o $B/abut/drc/$n.json
  klt drc $B/abut/$n.gds --engine klayout --deck-file "$deck" --top $n --deck-var topcell=$n \
    --expect-deck-hash sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db \
    --expect-rule-categories-file layout/pilot/drc/sg13g2_maximal.categories.txt \
    --portable-paths --format json -o $B/abut/drc/$n.maximal.json
done
```
