# 0004 — Second intra-cell routing layer for the folded nand2/nor2 cells

Status: RATIFIED

Issue: #348. Like 0001, this record is ratified by its own PR being reviewed
and merged with both reviewer keys (`ratification/ee-key/` and
`ratification/market-key/`, neither held by an author of the PR or the
design) plus the operator's ratification; the `Status:` line flips to
`RATIFIED` in that PR once both keys post and before the merge (`CLAUDE.md`).
Until then every permission here is a proposed permission.

Drafting this record was selected for issue #348 under `--yolo` on 2026-12-10
(option `second-layer`). That auto-selection is neither an operator ruling nor
a ratification. It authorized this draft; nothing here takes effect until both
keys and the operator ratify it.

Spec 0001 row 3 requires Metal1-only intra-cell routing. On the ratified row
height and grid (rows 1 and 2), the four folded `nand2`/`nor2` shapes of the
committed fixture fail Metal1 placement in the generator's pairing search.
This record proposes a second intra-cell routing layer as a new row beside
row 3. It would relax row 3 for those four shapes after their measured
placement failures.

No cell has been drawn on a second layer. The row permits a layer; it is not
a result, and it does not claim that any cell places because of it.

## The row this record adds

The target table of spec 0001 is not edited. The exception row 3 needs is one
new row for the library's transistor-level cells, identified as **0004-R1**:

| Row | Parameter | Target | Stretch |
|---|---|---|---|
| 0004-R1 | Intra-cell routing of the folded `nand2`/`nor2` cells (the exception to spec 0001 row 3) | Metal1 only, as row 3 requires; Metal2 over Via1 is permitted inside a cell named below, and only when Metal1 alone does not place it | — |

Definitions:

- **Named cells.** `nand2` and `nor2` at drives 1 and 2, drawn with a folded
  series device at the row height and pitch of spec 0001 rows 1 and 2: the
  four shapes measured as `fx_nand2_1`, `fx_nand2_2`, `fx_nor2_1` and
  `fx_nor2_2` in `layout/tests/fixtures/t1_row3360.json`. A cell that places
  on Metal1 alone is never drawn with a second layer, whatever its name.
- **Sizing precondition.** For these two-input gates the width of each
  series device is `unit width × series depth × drive`. The retained sizing
  must put that width strictly above the single-finger cap for the stack's
  polarity. Verify the series devices have `ng > 1` in the reference netlist
  from `design/gen_netlists.py` and that Metal1 placement fails at that sizing.

  | Fixture series stack (depth 2) | Unit width | Single-finger cap | Drive 1 width per device | Drive 2 width per device |
  |---|---:|---:|---:|---:|
  | NAND2 NMOS | 740 nm | 1000 nm (`finger_max_n`) | 1480 nm, `ng=2` | 2960 nm, `ng=4` |
  | NOR2 PMOS | 1120 nm | 1200 nm (`finger_max_p`) | 2240 nm, `ng=2` | 4480 nm, `ng=4` |

  In `layout/example_config.json`, the 500 nm NMOS unit puts both series
  devices of `sg13g2_nand2_1` exactly at the 1000 nm cap. Each has `ng=1`
  and the cell places on Metal1 (DRC `clean`, LVS `match`). Applying the
  same config's 800 nm PMOS unit to a drive-1 NOR2 gives 1600 nm per series
  device and `ng=2` in a generated netlist. The example config ships only
  the NAND2 of those two cells. This record sets no drive or delay requirement
  that would rule out the demonstrated 500 nm sizing for drive-1 NAND2.
- **Second layer.** Metal2 over Via1, the metal above Metal1 in the stack the
  `sg13g2` deck models (`M2` and `V1` in a `klt drc` report's
  `coverage.deck_scope`). No layer above Metal2.
- **Use.** Inside a named cell, for intra-cell routing only: joining the nodes
  of one net across the Metal1 of another. Rows 1, 2 and 4 of spec 0001 are
  unchanged for these cells (same row height, same routing grid, every pin on
  a grid point). Pins and rails stay in Metal1. Metal2 and Via1 stay inside
  the cell. Set their clearance at each edge to satisfy the applicable SG13G2
  spacing rules for the geometry on both sides of every legal abutment.
- **No extension by the generator.** A cell that is not named here and does
  not place on Metal1 alone stays unplaced until a later decision record
  names it.

### What this does to the benchmark basis

Spec 0001 matches rows 1–4 to ETH Zurich's EZ130 8T geometry to control for
geometry differences when comparing tools. For rows 10–12, a run qualifies on
the original basis only if every instance mapped to this library uses
Metal1-only intra-cell routing and the run meets the other 0001 conditions.
If any mapped instance uses 0004-R1, report area, energy and delay separately
as a mixed-layer result, naming the cells and their instance counts. Mixing
the geometries prevents attributing a difference to the tools alone. Only
the original-basis run counts toward the ratified bounds. In a post-layout
run, the block router must also avoid the cell's occupied Metal2.

## Evidence

Every figure in this section is copied from `layout/README.md` on
`origin/main` at `8e415f4` (2026-12-10) and names where it was measured;
nothing was re-measured for it. All of it is Metal1-only: it shows what does
not place, never what a second layer places. Later results for the
four-input cells of issue #385 (PRs #405 and #406, merged 2026-12-11) are
dated where they are used, in [the four-input
comparison](#the-four-input-strap-construction-compared) and [Which cells the
row covers](#which-cells-the-row-covers).

1. **The limit as the generator reports it** (issue #171 section of
   `layout/README.md`; pinned by `layout/tests/test_gen_layouts.py::T1Fixture`;
   fixture at 3360 nm row, 420 nm pitch). All four cells exit 3 and write no
   partial GDS. At `channel_tracks` 1 each reports `nets ['Y', 'n1'] need 2
   channel tracks, config allows 1`. At 2 and 3 tracks both nand2 report
   `Metal1 of Y overlaps n1` and both nor2 report `no Metal1-clean spot for the
   gate contact of A on a grid point`. `T1Fixture` pins the same outcomes at
   this record's head, which includes PR #405's four-input fallback. That
   fallback's precondition rejects all four cells, so the generator does not
   attempt that drawing for them ([below](#the-four-input-strap-construction-compared)).
2. **Exhaustive pairing search** (#257, PR #265; re-measured 2026-11-24 after
   the diffusion break merged; `test_gen_layouts.py::FoldedSeriesInterleave`).
   The generator's whole pairing space, 32 pairings per track order, crossed
   with both track orders: all 64 candidates per cell fail at 2 and at 3
   tracks. For each nand2, 8 candidates in the original track order die on
   `Metal1 of Y overlaps n1`, 8 in the reversed order on `Metal1 of An overlaps
   Y` (`n1` renamed to swap the order), and the other 24 in each order at the
   gate contact; for each nor2 all 32 per order die at the gate contact.
   Taller rows (4200 and 4620 nm) leave all four cells unplaced. At a
   synthetic 1260 nm pitch, where the 300 nm gate pads fit beside the stripes,
   all 32 pairings in each order reach the Metal1 crossing for all four cells.
3. **Interleaved fingers, as the generator stands** (PR #391; measured
   2026-12-10 on `fx_nand2_1` and `fx_nor2_1` at `channel_tracks` 2, after
   #386's poly bridge; `test_gen_layouts.py::FoldedSeriesFingerInterleave`).
   Of 24576 pairings per cell, 16384 are refused: `gate net A drives the
   columns of devices that are not adjacent in the gate order`. The other 8192
   are bridged and none places. nand2: 1632 at the gate contact, 6560 on
   `Metal1 of Y overlaps n1`. nor2: 6080 at the gate contact, 2112 on the
   crossing.
4. **Interleaved fingers under a free gate join** (PR #391; same cells and
   fixture). As an optimistic bound each finger gets its own gate net, and the
   generator's whole break space (up to 3 diffusion breaks) is searched: 6144
   pairings per cell, none places. nand2: 1488 at the gate contact, 4656 on
   `Metal1 of Y overlaps n1`. nor2: 6072 at the gate contact, 72 on the
   crossing.

What this establishes: a folded series device alternates its two terminals on
successive boundaries, so `n1` and `Y` interleave inside the series device's
own columns; whichever net takes the upper track, the other's far-side stubs
cross its band. Across measurements 2–4 no candidate places, and in every
recorded count of them a candidate that cleared its gate contact died on the
crossing. That is why the proposal is a second layer: it removes the crossing
instead of competing with the geometry. It is a proposal, not a measurement.
These searches cover the generator's channel-track routing. None of them
draws the alternating-edge Metal1 straps of the four-input path, which is
compared below.

### The four-input strap construction compared

PR #405 (merged 2026-12-11, after the `8e415f4` snapshot above) added a
Metal1-only fallback for four-input folded series stacks. The fallback is
`_folded_stack` in `layout/gen_layouts.py`, and
`test_gen_layouts.py::FoldedFourInputStack` pins it. The fallback lays the
devices out in electrical order with a diffusion break between blocks.
Successive series junctions take contacts on alternating edges of the
diffusion, and each internal net gets one local Metal1 strap across its two
devices (`layout/README.md`, "Folded series stacks on the SG13CMOS5L row").
That construction separates the nets that a folded series device otherwise
interleaves within its own columns. Measurements 2–4 do not test it.

The fallback runs only after every ordinary pairing fails. It accepts a
strip only under all of these conditions:

- the strip holds a series chain of exactly four devices, from the stage
  output to the rail;
- each of those devices is drawn with 4 fingers;
- the other strip holds four single-finger parallel devices on the same
  gates, between the output and the other rail;
- an output inverter, if present, is single-finger on both strips.

Every named cell fails the first and third conditions. The drive-1 cells
also fail the second, because their series devices have 2 fingers. The
table gives device counts and fingers as `design/gen_netlists.py` `build()`
produces them from the committed fixture, with the layout contact floor
applied as `layout_cell` applies it.

| Cell | Series strip: devices × fingers (width each) | Parallel strip: devices × fingers (width each) |
|---|---|---|
| `s5l_nand4_1` (places, for comparison) | NMOS 4 × 4 (2960 nm) | PMOS 4 × 1 (1120 nm) |
| `s5l_nor4_1` (places, for comparison) | PMOS 4 × 4 (4480 nm) | NMOS 4 × 1 (740 nm) |
| `fx_nand2_1` | NMOS 2 × 2 (1480 nm) | PMOS 2 × 2 (1120 nm) |
| `fx_nand2_2` | NMOS 2 × 4 (2960 nm) | PMOS 2 × 4 (2240 nm) |
| `fx_nor2_1` | PMOS 2 × 2 (2240 nm) | NMOS 2 × 2 (740 nm) |
| `fx_nor2_2` | PMOS 2 × 4 (4480 nm) | NMOS 2 × 4 (1480 nm) |

The named cells have a two-device chain, and both of their strips are
folded. The four-input cells fold only the series strip. Both sets were
generated on the same fixture: `layout/tests/fixtures/t1_row3360.json`,
3360 nm row, 420 nm pitch. The difference between them is therefore
topology, not row geometry.

For each drive and polarity, the limit that remains is the refusal from the
generator's channel-track routing, shown below. No strap drawing is
attempted for these cells.

| Cell | Series polarity | `channel_tracks` 1 | `channel_tracks` 2 and 3 | Interleaved fingers (PR #391) |
|---|---|---|---|---|
| `fx_nand2_1` | NMOS | `nets ['Y', 'n1'] need 2 channel tracks, config allows 1` | `Metal1 of Y overlaps n1`; across all 64 pairings, 16 on the crossing and 48 at the gate contact | Measured; no pairing places (measurements 3 and 4) |
| `fx_nand2_2` | NMOS | as `fx_nand2_1` | as `fx_nand2_1` (measurement 2) | Not measured |
| `fx_nor2_1` | PMOS | `nets ['Y', 'n1'] need 2 channel tracks, config allows 1` | `no Metal1-clean spot for the gate contact of A on a grid point`; all 64 pairings at the gate contact | Measured; no pairing places (measurements 3 and 4) |
| `fx_nor2_2` | PMOS | as `fx_nor2_1` | as `fx_nor2_1` (measurement 2) | Not measured |

Whether a strap construction generalised to a two-device chain with folded
parallel devices would place any named cell has not been measured. This
record does not claim that it fails. If such a Metal1 construction places a
named cell, the definition of named cells and requirement 1 below already
keep that cell off Metal2.

**Not measured** (unmeasured, and not claimed):

- Any cell on a second layer. Metal2 is not in the layout model, so no GDS,
  DRC or LVS result exists for one.
- `klt lvs` and `klt drc` on any interleaved drawing: nothing placed to check
  (PR #391).
- `fx_nand2_2` and `fx_nor2_2` under interleaving. PR #391 drew the drive-1
  shapes only; no conclusion is drawn for the drive-2 shapes, whose limit
  rests on measurements 1 and 2.
- Gate contacts outside the channel at the 420 nm pitch, either alone or
  with interleaved fingers. Measurement 2 changed the pitch to give the
  pads clearance beside the stripes.
- Whether a second layer clears the nor2 gate-contact refusal. At the fixture
  pitch the gate contact, not the crossing, stops most nor2 candidates
  (measurements 1–3).
- Cells outside the fixture: the exhaustive searches ran on its four shapes
  only.
- The alternating-edge Metal1 straps of the four-input path (PR #405) on any
  named cell. The generator's precondition excludes all four cells. No
  generalised form has been drawn.

## Which cells the row covers

**Eligible for a Metal2 trial.** The generator's pairing search found no
Metal1-only placement for `fx_nand2_1`, `fx_nand2_2`, `fx_nor2_1` or
`fx_nor2_2`. A Metal2 crossing would still leave the implementer to
demonstrate legal gate access for the NOR2 cells at 420 nm pitch.

**Do not need it: place on Metal1 alone, DRC `clean`, LVS `match`.** In the
fixture, `fx_buf_1` and `fx_buf_4` (each `clean`, 0 violations across 30
checked rules, and `match`) and `fx_buf_2` (`match`, `clean`). In the demo
config, `demo_buf_2` and `demo_and2_1` (`match`, `clean`). Committed in
`layout/example_config.json`, `sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4`
and `sg13g2_nand2_1` (0 violations on each; `match`,
`body_verification.status: verified`). `sg13g2_nand2_1` shows that the name
alone does not decide: at that config's unit widths its series devices are
not folded (read from `design/gen_netlists.py` on the committed config, not
from `layout/README.md`).

**Not determined: not covered by the row.** Cells that stop at a different
limit before any routing search can be read, as recorded in
`layout/README.md`: the contact floor (for example `or2_1`, `xor2_1`), the
poly bridge (`mux2_1`, `demo_xor2_1`, `demo_xnor2_1`, `demo_mux2i_1`) and the
channel-track count (`nand4_1` and `a22oi_1` need 4 tracks, `o21ai_1` 3,
`demo_nor2_1` 2, `demo_a21o_2` and `demo_a21oi_1` 3, where the config allows
1).

**Outside the row: the five 4-finger cells of issue #385** (`and4_1`,
`nand4_1`, `mux4_1`, `nor4_1`, `or4_1`). Their record changed after this
record's evidence snapshot.

- **At `8e415f4` (PR #398, 2026-12-10), superseded.** Four synthetic
  stand-ins (`nand4`, `nor4`, `and4`, `or4`) were drawn and none placed.
  `mux4` was not drawn.
- **Four place on Metal1 alone (PR #405, merged 2026-12-11).**
  `s5l_nand4_1` and `s5l_nor4_1` are 11,340 nm wide. `s5l_and4_1` and
  `s5l_or4_1` are 13,020 nm wide and include the output inverter.
  - *PDK and geometry.* The run used the SG13CMOS5L 3360 nm, one-track row:
    the T1 fixture with the five catalog expressions, process values and
    layout rules of `2AMLogic/sg13cmos5l-stdcells@fe3d784`.
  - *Verification.* `layout/README.md` records zero DRC violations and
    matching LVS for each cell. DRC used the curated `sg13cmos5l` deck, not
    `sg13g2`. LVS reports device body verification as `unverified` for both
    transistor types.
  - *Committed evidence.* Only NAND4's DRC report is committed:
    `layout/drc/folded-stack/s5l_nand4_1.json`, deck `sg13cmos5l`, status
    `clean`. `FoldedFourInputStack` regenerates that cell's GDS byte for byte
    and checks Metal1 connectivity and spacing for all four cells.
- **MUX4 was tried and stays blocked (PR #406, merged 2026-12-11).** On the
  same row, `s5l_mux4_1` clears the `S0` poly-bridge refusal. It then stops
  at `nets ['X', 'n1', ..., 'X_i'] need 15 channel tracks, config allows 1`.
  The README records that interval packing reduces that ordering to 9
  tracks, which still exceeds the one available. With 15 tracks on the
  3360 nm row it reports `channel too short for track 2 of net n1`. On a 20,000 nm row it reports `no Metal1-clean riser
  from the track of internal net S0_b up to its gate pad`.
  `Mux4Metal1Limit` pins these refusals and the modeled lower bounds. These
  bound the generator's one-global-track policy, not every Metal1 routing
  strategy (`layout/README.md`, "Why `s5l_mux4_1` stays blocked").

Source: `layout/README.md` at `49d8f7e`, the base this record's branch
merges. A second layer is neither needed nor tried for these five cells.
Four place on Metal1 alone. The README offers three ways to unblock MUX4: a
different routing policy, a Metal2 layer by a separate `spec/` record, or a
different netlist decomposition. All five stay outside 0004-R1 and stay
Metal1-only, and MUX4 stays unplaced until a later record names it.

## What the implementing change must show

None of this exists today. These are requirements for the separate issue that
draws the second layer, filed after this record is ratified.

1. **Placement, or the limit named again.** Each named cell places at the
   row height and pitch of spec 0001 rows 1 and 2, with Metal2 only where
   Metal1 alone is measured insufficient. A named cell that still does not
   place stays unplaced and `layout/README.md` records the arrangement tried
   and the measured limit, as it does today. `T1Fixture.EXPECT` and both
   interleave tests are re-measured in the same change, and
   `layout/README.md` names each cell drawn under this row.
2. **DRC.** `klt drc --deck sg13g2` reports `clean`, 0 violations, for each
   cell drawn with a second layer, and the report's `coverage.rules_checked`
   names the rules the new shapes exercise. On every committed `klt drc`
   report those rules are `inapplicable` with reason
   `no_applicable_geometry`: `metal1.enclosing.via1.1`, `via1.width.1`,
   `via1.space.1`, `metal2.width.1`, `metal2.space.1` and
   `metal2.enclosing.via1.1` (under `layout/drc/` at `8e415f4`). A report on
   which they are still inapplicable says nothing about the second layer.
   The rule list is read from the deck the run uses (`klt deck rules --deck
   sg13g2`), not from this record; no rule is deselected and no waiver is
   applied. `clean` remains a result against the rules the curated deck
   models, not a sign-off, and for a two-layer cell it leaves more unchecked
   than it does today: the deck declares Metal2 and Via1 rules it does not
   model, `M2.c`, `M2.c1`, `M2.d`, `M2.e`, `M2.f`, `V1.b1` and `V1.c1` on the
   pinned build's report (`layout/drc/sg13g2_inv_1.20261210-8def458.json`,
   `coverage.unmodeled_rules`), beside the `M1.*`, `LU.*` and `Pad.*` rules
   already unmodeled. Record that list beside the verdict. For each omitted
   condition the new shapes exercise, record a measurement or rule-check
   result on the merged geometry that shows it passes. For a conditional
   rule, a geometric bound that excludes its trigger also suffices.

   - Measure the area of each merged Metal2 polygon, including its connected
     landing pads. Each polygon must meet the `M2.d` minimum of 0.144 µm².
   - At both ends of each bridge, check every Via1 cut against the merged
     metal on both layers. Metal2 must enclose the cut by at least 5 nm
     (`M2.c`) and Metal1 by at least 10 nm (`V1.c`). Both layers require
     at least 50 nm at line ends (`M2.c1` and `V1.c1`, respectively). At a
     corner on either layer, at least one side must meet that layer's endcap rule
     and the other sides must meet its enclosure rule.
   - Check the Via1 array dimensions. For more than three rows **and** more
     than three columns, require at least 290 nm cut spacing in one direction
     (`V1.b1`) and at least 220 nm in the other (`V1.b`).

   The area, enclosure, corner and array rules are in the
   [IHP SG13G2 layout rules, §§5.17 and 5.19][ihp-layout-rules].
3. **LVS.** `layout/run_lvs.py` reports `status: match`, `error_count: 0` and
   `body_verification.status: verified` for each such cell, against the
   reference netlist `design/gen_netlists.py` generates from the same config.
   The row changes no transistor graph: a folded device stays F adjacent
   fingers on one gate net, so the reference form (`subckt-call`) and
   `options.combine_devices` stay as they are. A net that crosses between the
   layers extracts as one net, with no split net and no labelled island. If
   the `sg13g2` deck cannot extract the second layer, that is a gap to file
   against klayout-tools (`CLAUDE.md`, friction protocol), not a mismatch to
   accept.
4. **Nothing else moves.** The engine stays PDK-independent: the new layers
   and rules are config keys (`layout.layers`, `layout.rules`) like every
   existing one, and a config without them produces exactly today's bytes.
   Every Metal1-only cell's committed GDS stays byte-identical, two
   generations of a two-layer cell are byte-identical, and the tool-free
   freshness stages (`./check-ci.sh netlists`, `./check-ci.sh layouts`) pass.
5. **Abutment spacing.** Derive the edge setbacks from bounds on the
   Metal2 polygon widths and facing parallel runs for both neighbors,
   including Metal2 landing pads at Via1. For example, `M2.b` gives a
   210 nm Metal2 minimum gap. `M2.e` requires 240 nm when either line is
   wider than 390 nm and the parallel run exceeds 1 µm.
   [IHP Metal2 rule deck][ihp-metal-rules] and
   [rule values][ihp-rule-values].

   Verify the bounds and resulting gaps on merged geometry at the limiting
   legal pairs and orientations, including an abutment of two cells that
   use 0004-R1. Require a clean curated-deck DRC result on those abutments.
   Apply requirement 2 to any omitted condition the abutment exercises,
   including `M2.e` and `M2.f` for facing metal and `V1.b1` if Via1 cuts
   form an array across the boundary. Record the limiting gaps or the
   bounds that exclude the trigger. Any condition left open by that
   evidence requires a passing check that evaluates it.
6. **Router-visible Metal2.** A block net can cross a cell's interior and
   short to its internal Metal2 even when per-cell DRC and LVS pass.
   The recorded place-and-route run applied the signal-routing range
   `Metal2-TopMetal2` ([`applied.signal_layers`][par-record]).
   Before a two-layer cell is used in place-and-route, publish the
   occupied Metal2 as obstruction geometry in the cell's LEF abstract
   (the `views/` abstracts are future work, `ROADMAP.md`, `views/README.md`),
   so the router cannot route over it. On a merged routed layout, including
   one with an abutting instance, the implementing change checks pin access
   (every pin still reachable on Metal1 or via a legal Via1 landing) and
   connectivity and spacing of the merged shapes with `klt drc` and
   `klt lvs`. Apply requirements 2 and 5 wherever the block routes interact
   with the cell's Metal2 or Via1 geometry. Release to place-and-route
   requires the published abstract and passing merged-layout checks. For
   the routing-access comparison, report each cell's Metal2 obstruction
   footprint, usable through tracks and legal access points per pin. Use
   EZ130 8T as the equal-height routing-layer reference and the corresponding
   IHP `sg13g2_stdcell` LEF abstracts for router-visible access. Compare access
   on each library's own grid and report the row-height difference to each
   reference. The footprint and access cost await a drawn cell.
7. **Evidence.** DRC and LVS results are minted locally with klt and committed
   as new records with a manifest re-point, never as an edit of an existing
   report (`layout/README.md`, issue #393). CI is tool-free and cannot produce
   them.

## Alternatives rejected

| Alternative | Outcome |
|---|---|
| Interleaved fingers of the two series devices, within Metal1 | Measured (PR #391), fails: none of 24576 pairings per cell places as the generator stands, none of 6144 under the free gate join. |
| Alternating-edge Metal1 straps (the four-input fallback, PR #405) | Not tried on the named cells, so not rejected by measurement. The generator applies the straps only to a four-device chain whose parallel devices are single-finger. See [the comparison](#the-four-input-strap-construction-compared). |
| Gate contacts outside the channel, alone | Untested at 420 nm pitch. The pad-clearance experiment (#257, PR #265) widened the pitch to 1260 nm. With the pads clear of the stripes, all 32 pairings per order for each cell reached the `Y`/`n1` Metal1 crossing. |
| Diffusion break (#169) | Cannot land inside a device: a break lands between devices, where neither `n1` nor `Y` is; it drops `n1` to two islands, and the two still cross (#257). |
| More channel tracks or a taller row | Measured (#257), fails: 2 and 3 tracks and 4200 and 4620 nm rows leave all four cells unplaced. |
| Choose a sizing with single-finger series devices | The example config demonstrates this alternative for drive-1 NAND2. It places on Metal1 and stays under row 3. Drive-1 NOR2 still folds at the example PMOS sizing. See the sizing precondition for the per-polarity caps and both drives. |
| Keep row 3 as written and leave the four cells unplaced | The status quo this record would end: nothing changes and the limit stays as recorded. |

## Out of scope (unchanged by this record)

- No edit to any row, target or stretch of
  `spec/0001-target-specification.md`. Row 3 stands as written for every cell
  this row does not name.
- No change to `layout/gen_layouts.py`, `layout/run_lvs.py`,
  `design/gen_netlists.py` or any test. Drawing the second layer is a separate
  issue, filed after ratification; until then the generator is Metal1-only and
  the four cells stay unplaced.
- No result for the four cells: a cell that does not place has no area, delay
  or energy measurement, and none is claimed.
- No figure of ETH Zurich's is restated, and nothing here is compared with it.

## Not ratified here

- The rule values, layer numbers and route geometry of the implementing
  change. The row permits a layer; how it is drawn is checked against the
  requirements above.
- Whether a second layer places every named cell. That measurement has not
  been made.
- Any cell not named here (Not determined above).

[ihp-metal-rules]: https://github.com/IHP-GmbH/IHP-Open-PDK/blob/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/beol/5_17_metaln.drc
[ihp-rule-values]: https://github.com/IHP-GmbH/IHP-Open-PDK/blob/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_tech_default.json
[ihp-layout-rules]: https://github.com/IHP-GmbH/IHP-Open-PDK/blob/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13g2/libs.doc/doc/SG13G2_os_layout_rules.pdf
[par-record]: ../flow/records/20261210-a2ba5ec/place-and-route.json
