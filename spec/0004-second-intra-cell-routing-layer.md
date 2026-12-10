# 0004 — Second intra-cell routing layer for the folded nand2/nor2 cells

Status: proposed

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
committed fixture do not place under that rule, and each Metal1-only way out
that has been tried is measured and fails (Evidence). This record proposes the
remaining option, a second intra-cell routing layer, as one new and separately
identified row beside row 3. Row 3 is not edited and keeps governing every
other cell.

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
- **Sizing precondition.** The fold is a consequence of sizing, not of the
  name. The fixture's NMOS unit width is 740 nm against a 1000 nm
  `finger_max_n`, so a two-deep series stack asks for 2 x 740 = 1480 nm and
  folds; the library example config (`layout/example_config.json`) uses 500
  nm, so its `sg13g2_nand2_1` asks for 1000 nm per series device, does not
  fold, and places on Metal1 alone (`ng=1`, DRC `clean`, LVS `match`). The
  exception applies to a cell only while the sizing that forces the fold is
  retained, that is, only while the series-stack width stays above
  `finger_max_n`. This record does not decide that the intended drive-1 cell
  needs the fixture's 740 nm unit; it names no drive or delay requirement
  that rules the 500 nm sizing out. Where a unit width that does not fold is
  acceptable for a cell, that cell stays Metal1-only and never uses the row;
  the choice between the two sizings is a sizing decision, not a routing one,
  and is not made here.
- **Second layer.** Metal2 over Via1, the metal above Metal1 in the stack the
  `sg13g2` deck models (`M2` and `V1` in a `klt drc` report's
  `coverage.deck_scope`). No layer above Metal2.
- **Use.** Inside a named cell, for intra-cell routing only: joining the nodes
  of one net across the Metal1 of another. Rows 1, 2 and 4 of spec 0001 are
  unchanged for these cells (same row height, same routing grid, every pin on
  a grid point). Pins and rails stay in Metal1. The second layer stays inside
  the cell, clear of every cell edge by at least half of its space rule, so
  that an abutting cell, Metal1-only or not, sees nothing new at the boundary.
- **No extension by the generator.** A cell that is not named here and does
  not place on Metal1 alone stays unplaced until a later decision record
  names it.

### What this does to the benchmark basis

Spec 0001 copies rows 1–4 from the EZ130 8T geometry (ETH Zurich's reference)
deliberately, so that the benchmark rows (10–12) show the effect of the open
tools and not of different geometry choices. A cell drawn under 0004-R1
departs from that geometry in one respect, its second intra-cell layer. No
bound and no item of the benchmark basis changes here, and no result is
claimed. A later benchmark result that includes such a cell is recorded as
including it.

## Evidence

Every figure in this section is copied from `layout/README.md` on
`origin/main` at `8e415f4` (2026-12-10) and names where it was measured;
nothing was re-measured for it. All of it is Metal1-only: it shows what does
not place, never what a second layer places.

1. **The limit as the generator reports it** (issue #171 section of
   `layout/README.md`; pinned by `layout/tests/test_gen_layouts.py::T1Fixture`;
   fixture at 3360 nm row, 420 nm pitch). All four cells exit 3 and write no
   partial GDS. At `channel_tracks` 1 each reports `nets ['Y', 'n1'] need 2
   channel tracks, config allows 1`. At 2 and 3 tracks both nand2 report
   `Metal1 of Y overlaps n1` and both nor2 report `no Metal1-clean spot for the
   gate contact of A on a grid point`.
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

**Not measured** (unmeasured, and not claimed):

- Any cell on a second layer. Metal2 is not in the layout model, so no GDS,
  DRC or LVS result exists for one.
- `klt lvs` and `klt drc` on any interleaved drawing: nothing placed to check
  (PR #391).
- `fx_nand2_2` and `fx_nor2_2` under interleaving. PR #391 drew the drive-1
  shapes only; no conclusion is drawn for the drive-2 shapes, whose limit
  rests on measurements 1 and 2.
- Interleaved fingers together with gate contacts outside the channel. Each
  alone is measured insufficient (Alternatives); the two together were not
  measured in one run.
- Whether a second layer clears the nor2 gate-contact refusal. At the fixture
  pitch the gate contact, not the crossing, stops most nor2 candidates
  (measurements 1–3).
- Cells outside the fixture: the exhaustive searches ran on its four shapes
  only.

## Which cells the row covers

**Need it: the generator's own search space holds no Metal1-only placement.**
`fx_nand2_1`, `fx_nand2_2`, `fx_nor2_1`, `fx_nor2_2`. These are the named
cells.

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
1), plus the five 4-finger cells of issue #385 (`and4_1`, `nand4_1`, `mux4_1`,
`nor4_1`, `or4_1`). Four synthetic stand-ins (`nand4`, `nor4`, `and4`, `or4`)
were drawn and none placed (`layout/README.md`, issue #385 measurement);
`mux4` was not drawn, so no experiment exists for it and nothing is observed
for it. For these a second layer has not been shown
necessary and has not been tried; `layout/README.md` names it, beside a
different stack/strip ordering, as an open way for the #385 cells. They stay
Metal1-only and unplaced until a later record names them.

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
   already unmodeled. The result recorded for a two-layer cell carries that
   list beside its verdict.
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
5. **Router-visible Metal2.** Edge clearance protects abutting cells only;
   it does not stop an unrelated block net from running across the interior
   of a placed cell on Metal2 and shorting to an internal wire, which a
   per-cell DRC and LVS pass cannot see. Before a two-layer cell is used in
   place-and-route (`flow/request-par.json` routes on Metal2), the Metal2 it
   occupies is published as obstruction geometry in the cell's LEF abstract
   (the `views/` abstracts are future work, `ROADMAP.md`, `views/README.md`),
   so the router cannot route over it. On a merged routed layout, including
   one with an abutting instance, the implementing change checks pin access
   (every pin still reachable on Metal1 or via a legal Via1 landing) and
   connectivity and spacing of the merged shapes with `klt drc` and
   `klt lvs`. No two-layer cell is released to place-and-route without
   both.
6. **Evidence.** DRC and LVS results are minted locally with klt and committed
   as new records with a manifest re-point, never as an edit of an existing
   report (`layout/README.md`, issue #393). CI is tool-free and cannot produce
   them.

## Alternatives rejected

| Alternative | Outcome |
|---|---|
| Interleaved fingers of the two series devices, within Metal1 | Measured (PR #391), fails: none of 24576 pairings per cell places as the generator stands, none of 6144 under the free gate join. |
| Gate contacts outside the channel, alone | Measured (#257, PR #265), the crossing still fires: at the 1260 nm pitch, where the gate pads fit beside the stripes, all 32 pairings in each order die on the `Y`/`n1` Metal1 crossing for all four cells. |
| Diffusion break (#169) | Cannot land inside a device: a break lands between devices, where neither `n1` nor `Y` is; it drops `n1` to two islands, and the two still cross (#257). |
| More channel tracks or a taller row | Measured (#257), fails: 2 and 3 tracks and 4200 and 4620 nm rows leave all four cells unplaced. |
| Series-stack sizing that does not fold (unit width at or below `finger_max_n` / series depth) | Not rejected here. It places on Metal1 alone for `sg13g2_nand2_1` at the example config's 500 nm unit. This record names no drive or delay requirement that rules it out, so the exception is conditional on the fold-forcing sizing being retained (Sizing precondition). Whether a cell keeps that sizing is a sizing decision outside this record. |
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
