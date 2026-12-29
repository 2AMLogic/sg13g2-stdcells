# 0005 — The maximal DRC deck: which decks a cell must be clean on

Status: RATIFIED (0005-R1); 0005-R2 proposed. 2026-12-28, [operator ruling](https://github.com/2AMLogic/sg13g2-stdcells/pull/504#issuecomment-8159343353)

Issue: #494. Like 0001 and 0004, this record is ratified by its own PR being
reviewed and merged with both reviewer keys (`ratification/ee-key/` and
`ratification/market-key/`, neither held by an author of the PR or the
design) plus the operator's ratification; the `Status:` line flips in that PR
once both keys post and before the merge (`CLAUDE.md`). Until then every
requirement here is a proposed one.

**Only row 0005-R1 is put up for ratification.** It selects the decks a cell
must be clean on. Row 0005-R2, the placed verdict, stays `proposed` after that
merge, because the pilot fails it: the flip this PR can carry is
`RATIFIED (0005-R1); 0005-R2 proposed`.

The choice this record writes down is not the author's. Operator ruling
(@rjwalters, 2026-12-23, attended `/fleet:decide` round `20261223-r49`,
`r49-q55`; the operator approved the round's recommendation): option
`target-maximal`, "cells must pass the full IHP deck. Curator scopes a
decision record that amends row 7 and one pilot cell clean on both decks,
before any mass regeneration. Reverse: swap the labels back."

## What this record changes

Spec 0001 row 7 reads `clean, klt drc, sg13g2 deck`, and the four shipped
cells meet it as written: their four standalone reports,
`layout/drc/sg13g2_{inv_1,inv_2,inv_4,nand2_1}.json`, are `clean` on klt's
curated `sg13g2` deck. They do not meet the IHP PDK's own
`sg13g2_maximal.drc`. That deck reports five rules on each of them, and the
curated deck models none of the five: the pilot's curated report,
`layout/pilot/drc/sg13g2_nand2_1.json`, names all five in its
`coverage.unmodeled_rules` (the four shipped reports, from an earlier klt
build, list 14 rules there and none of these). The maximal-deck reports are in
`layout/pilot/drc/shipped/` (`inv_1` 15 violations, `inv_2` 28, `inv_4` 50) and,
for `nand2_1`, in the pilot report's negative control (37).

| Rule | What the maximal deck asks | Why the shipped cells fail it |
|---|---|---|
| `Cnt.f` | contact on diffusion to gate poly, 0.11 um | a 420 nm gate pitch leaves 65 nm |
| `M1.c1` | Metal1 endcap enclosure of a contact, 0.05 um | landings are flush with their contacts |
| `pSD.i` | p+ implant enclosure of a PMOS gate, 0.30 um | `sd_enc_activ_nm` is 180 |
| `pSD.j` | p+ implant space to an NMOS gate, 0.30 um | the substrate tap's implant is drawn up to 180 nm below the NMOS diffusion |
| `M1.d` | Metal1 area, 0.09 um2 | the two gate pads' Metal1 polygons are 0.053 um2 each on `sg13g2_nand2_1` |

The table of spec 0001 is not edited. Following 0004, the changes are new
rows. **0005-R1** selects the decks and is the one put up for ratification.
**0005-R2** says what a placed cell must also show; it remains proposed until a
pilot meets it, and ratifying it is a later PR's act:

| Row | Parameter | Target | Stretch |
|---|---|---|---|
| 0005-R1 | DRC decks of the library's transistor-level cells (it supersedes the deck named in spec 0001 row 7) | clean on the curated `klt drc` deck **and** on the IHP PDK's maximal deck of the same process: for SG13G2 cells `--deck sg13g2` and `sg13g2_maximal.drc`; for SG13CMOS5L cells `--deck sg13cmos5l` and `sg13cmos5l_maximal.drc`; each run on the cell standalone | — |
| 0005-R2 (**proposed only**) | Placed verdict of the same cells | clean on both decks of 0005-R1 in the four abutted placements defined below, with every pin of every placed instance on one common routing grid | — |

Definitions:

- **Both decks, per cell.** "Clean" keeps the meaning it has in this repo's
  reports: `klt drc` reads `status: "clean"` and `violation_count: 0` on the
  cell's committed GDS. The maximal deck is run through `klt drc --engine
  klayout`, which wraps the standalone KLayout application.
- **Standalone (0005-R1) and abutted (0005-R2).** 0005-R1 grades the cell
  alone. 0005-R2 grades the cell placed against a copy of itself: side by side
  upright (`row`), side by side with the copy mirrored left to right
  (`row_my`), and as mirrored rows sharing the VSS rail (`vss`) or the VDD rail
  (`vdd`). The sibling `asap7-stdcells`, in its accepted records 0006 and 0007,
  makes abutment cases part of a cell's DRC verdict. This record keeps them as
  a separate row only because no cell has yet met them; until 0005-R2 is
  ratified, every "clean" claim is a standalone one and no cell is claimed to
  be placeable. 0007 also lets `FAIL standalone / PASS abutted` pass for a
  filler; no cell here has that excuse, so 0005-R2 does not replace 0005-R1.
  Neighbours other than the cell itself are added by a later record.
- **One grid origin per placement (0005-R2).** The routing grid's origin is the
  first instance's cell origin, and it does not move for the neighbour. Every
  pin label of the neighbour, after its translation or mirror, lies on a
  multiple of 0.42 um on both axes. Checking the cell alone does not show
  this. For upright copies with the same local pin phase it requires an
  abutment width that is a multiple of 420 nm. This constrains the pitch, not
  only one cell: a width of k pitches of 580 nm is a multiple of 420 nm only
  when k is a multiple of 21, so at the pilot's pitch no practical cell keeps a
  neighbour's pins on grid without padding.
- **The deck is identified by its bytes.** A maximal-deck record names the
  deck's sha256 and the KLayout application version that ran it, and asserts
  the first: the run fails unless the deck is the bytes that were measured.
  The decks this record was written against: `sg13g2_maximal.drc`
  `sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`
  and `sg13cmos5l_maximal.drc`
  `sha256:e793b434ff6a2fc0fd44a3bbad3688ca6019aa89bdb8367632a848d1b6586bf9`,
  both under `libs.tech/klayout/tech/drc/rule_decks/` of the PDK install.
- **A clean verdict must be earned.** Two separate checks. The record asserts
  the deck's set of rule category **names**, so the report covers every
  category the deck declares, none missing and none extra. It also carries a
  negative control, a layout the same deck is known to fail, so a deck that
  checked nothing cannot read as clean. The name assertion does not show that
  each rule can detect a violation: the control demonstrates that for the
  rules it trips only, here five (`Cnt.f`, `M1.c1`, `M1.d`, `pSD.i`,
  `pSD.j`).
- **Rows 1 to 4 and 8 are not relaxed.** A cell is not 0005-R1 clean unless
  it also holds the 3.36 um row (row 1), the 0.42 um routing grid (row 2),
  the intra-cell routing rule (row 3), every pin on a grid point (row 4) and
  an LVS match (row 8) at the same time. Row 3 applies with its ratified
  exception 0004-R1: Metal1 only, except that a cell named there may use
  Metal2 over Via1 under that row's conditions (only when Metal1 alone does not
  place it, no layer above Metal2, both kept inside the cell and clear of each
  edge). If a rule of the maximal deck cannot be met without relaxing one of
  these, that is recorded as a measurement and brought back as a new decision
  record; the row is not relaxed here.
- **Scope of the transition.** The requirement applies to a cell from the
  moment the cell is (re)drawn for it. The cells already committed keep their
  bytes and the evidence bound to them until they are regenerated, and until
  then every claim that one of them is "DRC clean" names the curated deck.
  For the four SG13G2 cells under `layout/gds/` it also names the five rules
  they fail on the maximal one. Any other committed cell is not covered by
  that measurement: its claim names the rules its own maximal-deck record
  reports, and where no such record is committed it says that the maximal
  deck result is not on record.

## Effect on the other rows, measured on the pilot

The pilot is `sg13g2_nand2_1`, drawn by `layout/gen_layouts.py` from
`layout/pilot/config.json`: clean standalone on both decks, LVS match.
**It does not meet 0005-R2**: every abutted placement of it fails on both decks,
and both side-by-side placements put the neighbour's pins off the grid
(Evidence item 6). It shows that the five rules can be met inside a cell at the
3.36 um row, not that a library can be placed from these settings. Its
measurements are in `layout/pilot/RECORD.md`. What it shows about each row:

| Row | Effect | Measured on the pilot |
|---|---|---|
| 1, row height | none | 3360 nm, as shipped |
| 2, routing grid | standalone none; one generator setting becomes two. Placed side by side, the 2320 nm width breaks it (item 6) | `gate_pitch_nm` no longer sets the grid: `routing_grid_nm` is 420 nm and the gate pitch 580 nm |
| 3, Metal1 only | none | no other layer drawn |
| 4, pin access | standalone none; fails in `row` and `row_my` (item 6) | all five labels on 420 nm grid points, in Metal1, in the cell alone |
| 8, LVS | none | `match`, 6 / 6 nets, 4 / 4 devices, 5 / 5 pins |
| 10, area | **harder; the bound is unchanged** | width 1680 -> 2320 nm (+38 %), so the cell's area 5.64 -> 7.80 um2 |

On row 10: the pilot is one cell, not the benchmark. Row 10 is a
post-synthesis area ratio against `sg13g2_stdcell` on benchmark designs, and
it stays unmeasured. For scale only: the PDK's own `sg13g2_nand2_1` draws its
rails over 1.92 um, so the shipped cell is 0.875 of that width and the pilot
1.21. The pilot's pitch is not a minimum: 510 nm satisfies `Cnt.f`, and at
510 nm the cell does not place for a Metal1 reason (`layout/README.md`,
"Pilot on the maximal deck"); pitches between 510 and 580 nm were not
searched. If the benchmark cannot meet <= 1.00x on redrawn cells, that is
recorded and raised as a new record. This record does not move the bound.

The pilot did not change a device width: its reference netlist differs from
the shipped one in the header line that names its config. `pSD.i` and `pSD.j`
were met by moving the tap bands off their rails: the substrate tap's band
from y = -150..150 nm to -270..30 nm and the well tap's from 3210..3510 nm to
3330..3630 nm, which lengthens the implants that reach past the row edges
(p-implant to -570 nm, was -330 nm; n-implant to 3930 nm, was 3690 nm). Across
a shared rail that is a measured failure. Mirrored about VSS, the neighbour's
tap p-implant reaches +570 nm: it overlaps this row's n-implant (from 100 nm)
by 470 nm and covers its NFET channel (from 400 nm) by 170 nm. The maximal deck
reports `pSD.e` there; it is the implant conflict `gen_layouts.py` refuses
inside a cell.

**The redraw this needs.** Regeneration does not start from the pilot's tap
settings or its width. Before it, the generator has to draw rails and taps so that the four
abutted placements are clean: either the tap geometry is made to survive the
mirror about its rail, or the taps leave the logic cells for dedicated tap
cells. The tap implant's reach also has to be set apart from
`sd_enc_activ_nm`, which `pSD.i` holds at 300 nm and which sets both today. Side by side, the p-implants of neighbouring
cells sit 260 nm apart (`pSD.b`), so they must reach the cell edges or stand
further inside them. The cell width also has to keep a neighbour's pins on the
grid; 2320 nm does not. None of these redraws has been drawn or measured; this
record does not choose one.

The sibling `asap7-stdcells` has faced both questions: its accepted record 0008
takes the taps out of the logic cells into a tap cell wide enough that the
implant-width rules hold alone and in a row, and keeps pins on the track grid
by putting them only at odd sites. This record neither adopts nor rejects that
answer. It was reached on another process, no tap cell has been drawn or
measured here, and 0005-R1 does not depend on the choice. The record that
ratifies 0005-R2 has to take it or say why not.

## Scope that is named but not shown to be feasible

The row names two things no pilot has measured:

- **SG13CMOS5L.** No cell has been drawn at pilot settings on that process.
- **Cells with a second routing layer** (0004-R1: Metal2 over Via1). The pilot
  is Metal1 only, and the generator has no check for the maximal deck's Metal2
  or Via1 endcap and area rules.

The deck requirement covers both, but this record is no evidence that either
can meet it. Each needs its own pilot, clean standalone, before any
of its cells are regenerated. A rule that cannot be met is brought back as a
new record.

## What a cell drawn for 0005-R1 must show

1. It is generated by `layout/gen_layouts.py` from a committed config, and
   `--check` on that config is fresh. No hand-edited GDS.
2. A `klt drc` report on the curated deck: `clean`, 0 violations. The claim
   that cites it lists, from the report's `coverage` block,
   `layers_in_stream_without_rules`, `rules_skipped` and `deck_scope` (T1
   item 3), and not only their counts.
3. A `klt drc` report on the maximal deck through the klayout engine, from a
   committed request document that asserts the deck's sha256 and its full
   rule-category set, and that carries a passing negative control. The report
   names the KLayout application version.
4. An LVS `match` against the netlist `design/gen_netlists.py` renders from
   the same config. If a device width changed to get there, the record says
   so and shows the netlist change.
5. The records are new files. Earlier records are not edited; a result is
   superseded by a later record that says why.

0005-R2, while proposed, asks in addition for both decks `clean` on the four
abutted placements and every transformed pin on the common grid. LVS of abutted
cells is asked for by neither row, and the record says it is not established.

## Evidence

All of it is in `layout/pilot/` and quoted in `layout/pilot/RECORD.md`;
nothing was re-measured for this section.

1. **The shipped cell on the maximal deck**, the baseline the issue and its
   curation reproduced: 37 violations on `layout/gds/sg13g2_nand2_1.gds`
   (`Cnt.f` 20, `M1.c1` 9, `pSD.i` 4, `pSD.j` 2, `M1.d` 2), KLayout 0.30.12,
   deck `sha256:9516612355c2...`. The pilot's maximal-deck report records the
   same run as its negative control.
2. **The pilot on the maximal deck**: `status: clean`, 0 violations, 272 rule
   categories with the exact set asserted, deck hash asserted, KLayout
   0.30.12, klt `0.10.11.dev1089+g2f405e20e83a`
   (`layout/pilot/drc/sg13g2_nand2_1.maximal.json`).
3. **The pilot on the curated deck**: `status: clean`, 0 violations
   (`layout/pilot/drc/sg13g2_nand2_1.json`). Its coverage: 30 rules checked;
   239 `unmodeled_rules`; 38 `rules_skipped` (`no_applicable_geometry`, no
   drawn layer for them); 1 `layers_in_stream_without_rules` (`8/25`, the pin
   labels) against 7 `layers_checked`; `deck_scope` 25 chapters. The
   maximal-deck report has `unmodeled_rules`, `rules_skipped` and
   `layers_in_stream_without_rules` empty. The lists, as the report states
   them:

   - `layers_in_stream_without_rules` (1): `8/25`.
   - `rules_skipped` (38): `metal1.enclosing.via1.1`,
   `metal2.enclosing.via1.1`, `metal2.enclosing.via2.1`, `metal2.space.1`,
   `metal2.width.1`, `metal3.enclosing.via2.1`, `metal3.enclosing.via3.1`,
   `metal3.space.1`, `metal3.width.1`, `metal4.enclosing.via3.1`,
   `metal4.enclosing.via4.1`, `metal4.space.1`, `metal4.width.1`,
   `metal5.enclosing.mim.1`, `metal5.enclosing.topvia1.1`,
   `metal5.enclosing.via4.1`, `metal5.space.1`, `metal5.width.1`,
   `mim.enclosing.topvia1.1`, `topmetal1.enclosing.topvia1.1`,
   `topmetal1.enclosing.topvia2.1`, `topmetal1.space.1`, `topmetal1.width.1`,
   `topmetal2.enclosing.topvia2.1`, `topmetal2.space.1`, `topmetal2.width.1`,
   `topvia1.space.1`, `topvia1.width.1`, `topvia2.space.1`, `topvia2.width.1`,
   `via1.space.1`, `via1.width.1`, `via2.space.1`, `via2.width.1`,
   `via3.space.1`, `via3.width.1`, `via4.space.1`, `via4.width.1`.
   - `deck_scope` (25): `Act`, `Cnt`, `Cont upper-landing containment
   (curated)`, `Gat`, `M1`, `M2`, `M3`, `M4`, `M5`, `MIM`, `NW`, `Offgrid`,
   `TM1`, `TM2`, `TV1`, `TV2`, `V1`, `V2`, `V3`, `V4`, `Via1 upper-landing
   containment (curated)`, `Via2 upper-landing containment (curated)`, `Via3
   upper-landing containment (curated)`, `Via4 upper-landing containment
   (curated)`, `pSD`.
4. **The pilot in LVS**: `match`, `error_count: 0`
   (`layout/pilot/lvs/sg13g2_nand2_1.json`).
5. **The shipped cells did not move**: `./check-ci.sh layouts` is unchanged
   and fresh, and the pilot's `--check` is fresh
   (`layout/tests/test_gen_layouts.py::MaximalDeckPilot`), so `layout/gds/`
   and `layout/drc/` are byte-identical.

6. **Abutted placements** (`layout/pilot/abut/`, composed by
   `layout/pilot/abut.py`; violation counts, same decks, klt
   `0.10.11.dev1159+gdfacaa51dee3`):

   | Placement | Pilot, curated | Pilot, maximal | Shipped settings, curated | Shipped settings, maximal |
   |---|---|---|---|---|
   | `row` | 2 | 2 (`pSD.b`) | 2 | 76 |
   | `row_my` | 2 | 2 (`pSD.b`) | 2 | 76 |
   | `vss` | 5 | 2 (`pSD.e`) | 0 | 76 |
   | `vdd` | 6 | 5 (`pSD.b`, `pSD.e`, `pSD.f`) | 0 | 74 |

   Of the shipped-settings maximal counts, 74 are the five standalone rules
   twice over (37 per cell); the other 2 are `pSD.b` in the two rows and
   `pSD.d` in `vss`. The shipped cells also fail the curated deck side by side
   (`psd.space.1`), so their `clean` reports are standalone verdicts only.

   Pin grid of the neighbour, from the generator's labels through the same
   transforms (`abut.off_grid_pins()`, pinned by
   `layout/tests/test_gen_layouts.py::AbuttedPilot`): the pilot's 2320 nm is
   220 nm past a multiple of 420, so in `row` all five pins are 220 nm off in x
   (`A` at x = 2740 nm), and in `row_my` all five are 20 nm off (`A` at
   x = 4220 nm). `vss` and `vdd` keep them on the grid. The shipped settings,
   1680 nm wide, keep them on the grid in all four.

## Alternatives considered

The ruling ranked three options and chose the first. The other two are
recorded here so the reversal it allows has a starting point:

- **Keep row 7 as ratified and disclose the five rules** wherever DRC is
  claimed. The disclosure half is done regardless (this record's transition
  rule, `STATUS.md`, `layout/README.md`), because the shipped cells do fail
  those rules today.
- **Fix four rules and waive `Cnt.f`.** Not taken: it keeps the 420 nm pitch
  but redraws every cell all the same, and the one rule waived is the one
  that costs width, so the area comparison would stay skewed.

## Not ratified here

- The regeneration of the other shipped and folded-stack cells, and the
  re-running of their LVS, extraction, Liberty and simulation evidence. That
  is a later issue, and it starts with the redraw above; only the pilot's
  settings inside the cell carry over.
- Row 0005-R2, and any redraw that meets it; LVS of abutted cells; and
  abutment against any neighbour other than the cell itself.
- The outcome of row 10 on redrawn cells.
- The gate pitch of the regenerated library (the pilot's 580 nm is the first
  pitch at which this cell placed, not a chosen one), and any device width.
- Any rule of either deck: this record says which decks count, not what they
  ask for.

## Later evidence for 0005-R2 (issue #529)

Added after this record's ratification of 0005-R1. It changes no row and no
status: **0005-R2 stays proposed**, and ratifying it is a later PR's act. The
sections above describe the #494 pilot as measured then.

A redraw of `sg13g2_nand2_1`, recorded in `layout/pilot/abuttable/RECORD.md`,
puts both body ties in a column inside the cell, off the rails, and makes the
cell 2940 nm (7 x 420) wide. Measured on it: `clean`, 0 violations, on the
curated deck and on `sg13g2_maximal.drc` (the sha256 named above, its rule
categories asserted) for the cell alone and for `row`, `row_my`, `vss` and
`vdd`; every pin of both instances on the first instance's 0.42 um grid in all
four; LVS `match` for the cell alone. The maximal-deck run of the cell alone
carries the negative control; the abutted runs do not.

The redraw takes neither of the two answers "The redraw this needs" names: not
rail taps that survive the mirror, and not the sibling's tap cell. The record
says why. It is one cell against itself; neighbours other than itself and LVS
of abutted cells are still not established.

## Further evidence for 0005-R2 (issue #539)

Added after the section above. It changes no row and no status: **0005-R2
stays proposed**, and ratifying it is a later PR's act.

`layout/tie/RECORD.md` draws six more cells with the in-cell tie column at the
pilot's settings -- `sg13g2_inv_1`, `inv_2`, `inv_4`, `nor2_1`, `a21oi_1` and
`o21ai_1` -- and measures each alone and in seven placements (42 total): `clean`, 0
violations, on the curated deck and on `sg13g2_maximal.drc` (the sha256 named
above, its rule categories asserted) for the cell alone, for `row`, `row_my`,
`vss`, `vdd` and `row_left` against a copy of itself, and side by side with the
#529 `sg13g2_nand2_1` on either side of it; every pin of both instances on the
first instance's 0.42 um grid; LVS `match` for each cell alone. The maximal-deck
runs of the six cells alone each carry a negative control (the shipped cell for
the inverters; for the folded cells, their own cell with `sd_enc_activ_nm` 180,
under `layout/tie/control/`); the abutted runs do not.

Two things the section above did not know. The maze-routed plan refused the
tie-column keys; it takes them now. And the #529 column is 3600 nm2 short of
`pSD.k` on a 500 nm NMOS strip (`psd.area.1`, 246400 nm2 against 250000 nm2);
the generator measures that area through a new rule key and the six cells use
a 320 nm column with a 40 nm implant enclosure. The shipped cells are not
replaced, neighbours other than a copy of the cell and the #529 `nand2_1` and
LVS of abutted cells are still not established, and the deck hashes are the
ones named above.
