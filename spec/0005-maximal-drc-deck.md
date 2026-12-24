# 0005 — The maximal DRC deck: which decks a cell must be clean on

Status: proposed

Issue: #494. Like 0001 and 0004, this record is ratified by its own PR being
reviewed and merged with both reviewer keys (`ratification/ee-key/` and
`ratification/market-key/`, neither held by an author of the PR or the
design) plus the operator's ratification; the `Status:` line flips to
`RATIFIED` in that PR once both keys post and before the merge
(`CLAUDE.md`). Until then every requirement here is a proposed one.

The choice this record writes down is not the author's. Operator ruling
(@rjwalters, 2026-12-23, attended `/fleet:decide` round `20261223-r49`,
`r49-q55`; the operator approved the round's recommendation): option
`target-maximal`, "cells must pass the full IHP deck. Curator scopes a
decision record that amends row 7 and one pilot cell clean on both decks,
before any mass regeneration. Reverse: swap the labels back."

## What this record changes

Spec 0001 row 7 reads `clean, klt drc, sg13g2 deck`, and the four shipped
cells meet it as written: every report under `layout/drc/` is `clean` on
klt's curated `sg13g2` deck. They do not meet the IHP PDK's own
`sg13g2_maximal.drc`. That deck reports five rules on each of them, and the
curated deck lists the same five in its `coverage.unmodeled_rules`: it never
checked them.

| Rule | What the maximal deck asks | Why the shipped cells fail it |
|---|---|---|
| `Cnt.f` | contact on diffusion to gate poly, 0.11 um | a 420 nm gate pitch leaves 65 nm |
| `M1.c1` | Metal1 endcap enclosure of a contact, 0.05 um | landings are flush with their contacts |
| `pSD.i` | p+ implant enclosure of a PMOS gate, 0.30 um | `sd_enc_activ_nm` is 180 |
| `pSD.j` | p+ implant space to an NMOS gate, 0.30 um | the substrate tap's implant is drawn up to 180 nm below the NMOS diffusion |
| `M1.d` | Metal1 area, 0.09 um2 | the two gate pads' Metal1 polygons are 0.053 um2 each on `sg13g2_nand2_1` |

The table of spec 0001 is not edited. Following 0004, the change is one new
row, identified as **0005-R1**:

| Row | Parameter | Target | Stretch |
|---|---|---|---|
| 0005-R1 | DRC decks of the library's transistor-level cells (it supersedes the deck named in spec 0001 row 7) | clean on the curated `klt drc` deck **and** on the IHP PDK's maximal deck of the same process: for SG13G2 cells `--deck sg13g2` and `sg13g2_maximal.drc`; for SG13CMOS5L cells `--deck sg13cmos5l` and `sg13cmos5l_maximal.drc` | — |

Definitions:

- **Both decks, per cell.** "Clean" keeps the meaning it has in this repo's
  reports: `klt drc` reads `status: "clean"` and `violation_count: 0` on the
  cell's committed GDS. The maximal deck is run through `klt drc --engine
  klayout`, which wraps the standalone KLayout application.
- **The deck is identified by its bytes.** A maximal-deck record names the
  deck's sha256 and the KLayout application version that ran it, and asserts
  the first: the run fails unless the deck is the bytes that were measured.
  The decks this record was written against: `sg13g2_maximal.drc`
  `sha256:9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db`
  and `sg13cmos5l_maximal.drc`
  `sha256:e793b434ff6a2fc0fd44a3bbad3688ca6019aa89bdb8367632a848d1b6586bf9`,
  both under `libs.tech/klayout/tech/drc/rule_decks/` of the PDK install.
- **A clean verdict must be earned.** The record asserts the deck's full set
  of rule categories, so "clean" means every rule the deck declares ran; and
  it carries a negative control, a layout the same deck is known to fail,
  so a deck that silently checked nothing cannot read as clean.
- **Rows 1 to 4 and 8 are not relaxed.** A cell is not 0005-R1 clean unless
  it also holds the 3.36 um row (row 1), the 0.42 um routing grid (row 2),
  Metal1-only routing (row 3), every pin on a grid point (row 4) and an LVS
  match (row 8) at the same time. If a rule of the maximal deck cannot be met
  without relaxing one of them, that is recorded as a measurement and brought
  back as a new decision record; the row is not relaxed here.
- **Scope of the transition.** The requirement applies to a cell from the
  moment the cell is (re)drawn for it. The cells already committed keep their
  bytes and the evidence bound to them until they are regenerated, and until
  then every claim that they are "DRC clean" names the curated deck and the
  five rules they still fail on the maximal one.

## Effect on the other rows, measured on the pilot

The pilot is `sg13g2_nand2_1`, drawn by `layout/gen_layouts.py` from
`layout/pilot/config.json`: clean on both decks, LVS match. Its measurements
are in `layout/pilot/RECORD.md`. What the pilot shows about each row:

| Row | Effect | Measured on the pilot |
|---|---|---|
| 1, row height | none | 3360 nm, as shipped |
| 2, routing grid | none; one generator setting becomes two | `gate_pitch_nm` no longer sets the grid: `routing_grid_nm` is 420 nm and the gate pitch 580 nm |
| 3, Metal1 only | none | no other layer drawn |
| 4, pin access | none | all five labels on 420 nm grid points, in Metal1 |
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
(p-implant to -570 nm, was -330 nm; n-implant to 3930 nm, was 3690 nm). The
consequence for two rows abutting is **not established** and is the first
question the regeneration must settle; see below.

## What a cell drawn for this row must show

1. It is generated by `layout/gen_layouts.py` from a committed config, and
   `--check` on that config is fresh. No hand-edited GDS.
2. A `klt drc` report on the curated deck: `clean`, 0 violations.
3. A `klt drc` report on the maximal deck through the klayout engine, from a
   committed request document that asserts the deck's sha256 and its full
   rule-category set, and that carries a passing negative control. The report
   names the KLayout application version.
4. An LVS `match` against the netlist `design/gen_netlists.py` renders from
   the same config. If a device width changed to get there, the record says
   so and shows the netlist change.
5. The records are new files. Earlier records are not edited; a result is
   superseded by a later record that says why.
6. Until the cell is placed next to another, its record says that DRC and LVS
   abutted with a neighbour are not established.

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
3. **The pilot on the curated deck**: `status: clean`, 0 violations, 30 rules
   checked, 239 unmodelled (`layout/pilot/drc/sg13g2_nand2_1.json`).
4. **The pilot in LVS**: `match`, `error_count: 0`
   (`layout/pilot/lvs/sg13g2_nand2_1.json`).
5. **The shipped cells did not move**: `./check-ci.sh layouts` is unchanged
   and fresh, and the pilot's `--check` is fresh
   (`layout/tests/test_gen_layouts.py::MaximalDeckPilot`), so `layout/gds/`
   and `layout/drc/` are byte-identical.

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
  is a later issue, and it starts with the pilot's settings.
- DRC or LVS of any cell abutted with a neighbour, including the pilot's tap
  implants under a mirrored row's.
- The outcome of row 10 on redrawn cells.
- The gate pitch of the regenerated library (the pilot's 580 nm is the first
  pitch at which this cell placed, not a chosen one), and any device width.
- Any rule of either deck: this record says which decks count, not what they
  ask for.
