# Supply and body-tie ERC on the 17 tie-column cells and a row of them (issue #557)

Append-only. This record adds ERC to the cells of
[`../tie-closure/RECORD.md`](../tie-closure/RECORD.md) "The 17 cells" and edits
no earlier report, rule, spec or shipped cell. Produced 2026-12-31 on `7070e5d`
plus this change.

**Under `../erc-spec.json` unchanged, all 17 cells and the row fail. Under the
same spec plus an asserted enclosing substrate, all 18 are `clean`.** Both
results are committed. The second rests on the assertion described below.

## The default-spec failure

Each of the 18 streams reads `erc_status: violations`, one island per supply,
and exactly one finding:

```
erc.missing_tie  net VSS  layer substrate_tap
"well/tub region has no 'substrate_tap' tap contact drawn inside it"
```

Its bbox is the strip y = 3360..3440 (nm): the half of the VDD rail that
overhangs the top of the n-well. `well_complement_of` subtracts the n-well from
the top cell's own bounding box, so that strip is cut off from the tapped
substrate below. It holds no device. This is the case `klt`'s `erc.md` describes
under "A row boundary that clips the substrate complement (issue #9176)".

## The asserted substrate

`specs/<name>.json` is `../erc-spec.json` with one `well_boxes` entry added to
`substrate_tap` (`make_inputs.py` writes it; nothing else differs):

* bottom and top: the drawn bounding box of the stream;
* left and right: that bounding box widened by the config's `nwell_space_nm`
  (620 nm), the closest a parent may put another well. The substrate of an
  enclosing layout continues there around the ends of the n-well.

`well_complement_of: ["31/0"]` stays, so the graded region is the box minus the
wells `klt` reads from the stream; no rectangle is hand-subtracted.

**What this assumes, and does not show:** that the parent leaves substrate at
one end of the row or the other. No parent layout was checked. The boxes reach
620 nm past the cells, where nothing is drawn.

## Results

Box is `[left, bottom, right, top]` in micrometres. Hashes are sha256, first 16.

| Stream | GDS | Default spec | `well_boxes` | Asserted spec | Asserted result |
|---|---|---|---|---|---|
| `nand2_1` | `12f5c03f36eda824` | `violations`: `missing_tie` VSS, x -130..2940, y 3360..3440 | `[-0.75, -0.08, 3.56, 3.44]` | `a1d09177447ccffc` | `clean`, 0 findings |
| `inv_1` | `0ceae59f8f160fb9` | `violations`: `missing_tie` VSS, x -130..2100, y 3360..3440 | `[-0.75, -0.08, 2.72, 3.44]` | `b0ddce8d20f6ebac` | `clean`, 0 findings |
| `inv_2` | `1d4c7672514e73b1` | `violations`: `missing_tie` VSS, x -130..2940, y 3360..3440 | `[-0.75, -0.08, 3.56, 3.44]` | `a1d09177447ccffc` | `clean`, 0 findings |
| `inv_4` | `b416266b8fa4833d` | `violations`: `missing_tie` VSS, x -130..4200, y 3360..3440 | `[-0.75, -0.08, 4.82, 3.44]` | `985b1bcabcc31de1` | `clean`, 0 findings |
| `nor2_1` | `592120c8c6212209` | `violations`: `missing_tie` VSS, x -130..4200, y 3360..3440 | `[-0.75, -0.08, 4.82, 3.44]` | `985b1bcabcc31de1` | `clean`, 0 findings |
| `a21oi_1` | `c2cf826daa0b4e99` | `violations`: `missing_tie` VSS, x -130..5040, y 3360..3440 | `[-0.75, -0.08, 5.66, 3.44]` | `b584b9dd3caa8f38` | `clean`, 0 findings |
| `o21ai_1` | `8cdef0111794192e` | `violations`: `missing_tie` VSS, x -130..4620, y 3360..3440 | `[-0.75, -0.08, 5.24, 3.44]` | `6b524e9cbd350908` | `clean`, 0 findings |
| `nand2_2` | `79f354a4c68df450` | `violations`: `missing_tie` VSS, x -130..4200, y 3360..3440 | `[-0.75, -0.08, 4.82, 3.44]` | `985b1bcabcc31de1` | `clean`, 0 findings |
| `nand3_1` | `e34d57e327118827` | `violations`: `missing_tie` VSS, x -130..5040, y 3360..3440 | `[-0.75, -0.08, 5.66, 3.44]` | `b584b9dd3caa8f38` | `clean`, 0 findings |
| `nand4_1` | `870f6f215409f5c7` | `violations`: `missing_tie` VSS, x -130..6300, y 3360..3440 | `[-0.75, -0.08, 6.92, 3.44]` | `09544f15de2016ee` | `clean`, 0 findings |
| `nor2_2` | `559e4cea8889e0f1` | `violations`: `missing_tie` VSS, x -130..6300, y 3360..3440 | `[-0.75, -0.08, 6.92, 3.44]` | `09544f15de2016ee` | `clean`, 0 findings |
| `a22oi_1` | `1742232bab4cb3d5` | `violations`: `missing_tie` VSS, x -130..6300, y 3360..3440 | `[-0.75, -0.08, 6.92, 3.44]` | `09544f15de2016ee` | `clean`, 0 findings |
| `and2_1` | `dc399ae96a158311` | `violations`: `missing_tie` VSS, x -130..4200, y 3360..3440 | `[-0.75, -0.08, 4.82, 3.44]` | `985b1bcabcc31de1` | `clean`, 0 findings |
| `or2_1` | `27d578f86ea1c83e` | `violations`: `missing_tie` VSS, x -130..5040, y 3360..3440 | `[-0.75, -0.08, 5.66, 3.44]` | `b584b9dd3caa8f38` | `clean`, 0 findings |
| `or2_2` | `177dfac792eba372` | `violations`: `missing_tie` VSS, x -130..5880, y 3360..3440 | `[-0.75, -0.08, 6.5, 3.44]` | `e545f15ccc2d7af2` | `clean`, 0 findings |
| `buf_1` | `84b2b54887fc2fea` | `violations`: `missing_tie` VSS, x -130..3360, y 3360..3440 | `[-0.75, -0.08, 3.98, 3.44]` | `87189bd13bf5b38e` | `clean`, 0 findings |
| `nor3_1` | `979bc4dcfebb91e7` | `violations`: `missing_tie` VSS, x -130..5460, y 3360..3440 | `[-0.75, -0.08, 6.08, 3.44]` | `70f42f0a2ac7e89e` | `clean`, 0 findings |
| `row17` | `5ca0a2456750bd9a` | `violations`: `missing_tie` VSS, x -130..78120, y 3360..3440 | `[-0.75, -0.08, 78.74, 3.44]` | `5892ba550e664749` | `clean`, 0 findings |

The default spec is `sha256:f7a23a9f8de30b047b087c3d914a012b8bcb393248ba6ea5d0ca59355211fd6b`.

Every asserted report has `matched_islands: 1` for VDD and for VSS, an empty
`erc_coverage.skipped`, both ties in `erc_coverage.checked`, and
`uncovered_tap_fraction` 0.0. The substrate tie is also listed in
`checked_by_well_assertion`. `status` is `not_checked` (exit 4) because no
`--pdk` was given: **antenna ratios were not graded**.

## The abutted row

`row17.gds` places the 17 cells left to right, all upright, in the table's
order, at their own widths, with pin and supply labels kept (x -130..78120 nm,
89 Metal1 labels).

* Default spec (`default/row17.json`): `erc_status: violations`,
  `erc_finding_count: 1`: `erc.missing_tie`, VSS, `substrate_tap`, bbox
  x -130..78120, y 3360..3440.
* Asserted spec (`asserted/row17.json`): `erc_status: clean`,
  `erc_findings: []`, one island for VDD and one for VSS.

The row has one well-tie region and one substrate region, so **one connected tap
anywhere in the row satisfies each**. A clean row does not show that every
cell's own tie is connected; the per-cell reports do that. Tap spacing
(latch-up) along the row is not an ERC check and was not evaluated.

## Negative controls

`controls/*.gds` are `inv_1` with one column tie (tap activ, implant and
contacts) removed; the Metal1 stays. Both run under `specs/sg13g2_inv_1.json`,
the intact cell's spec, which has no finding on it.

| Control | GDS | Result |
|---|---|---|
| `missing-tie-nwell-inv1` | `0300d69e267c7f5d` | `violations`: `erc.missing_tie`, VDD, `nwell_tap`, x -130..2100, y 1850..3360 |
| `missing-tie-substrate-inv1` | `f682c5d4a5651e55` | `violations`: `erc.missing_tie`, VSS, `substrate_tap`, x -750..2720, y -80..3440 |

## Provenance

* klt `0.10.17.dev599+ge04fb861d590` (git `e04fb861d590b6cfcb924b6715658db507bdb2e0`), KLayout `0.30.14`.
* Deck `sg13g2`, `sha256:ab07a18805eeeba05be85895e1f7f657cf6e1a67bb6850dd9d7f435c39c7756f`, `released: false`.
* **This is not the build `../toolchain.json` pins** (`c10ca4b5f898`). The
  pinned build rejects `well_boxes` together with `well_complement_of`
  ("give exactly one"), so it cannot run the asserted specs. It was also run on
  the 18 default-spec streams (deck `sha256:bcfa8067...`): `erc_status`,
  `erc_findings` and `nets` equal the committed `default/` reports on all 18.
  Those pinned-build reports are not committed.

## What is not established

* Parasitic extraction, Liberty and simulation on these cells.
* Antenna ratios (no `--pdk`), latch-up spacing, the PDK's split deck.
* Rows other than the one upright order above: mirrored, stacked or offset.
* The substrate of any real parent layout (see "The asserted substrate").

## Checks

`layout/tests/test_tie_erc.py` (in `./check-ci.sh tests`, no klt) fails if a
report is missing or stray, if a report's layout or spec hash does not match the
committed file, if a generated input is stale, or if a recorded verdict changes.
With klt, `run.py --check` runs `klt erc --check` on all 38 reports; it passed
on the build above.

## Reproduce

From the repository root. A re-run on another build is a new record; do not
overwrite these reports.

```sh
python3 layout/tie-erc/make_inputs.py --check
python3 layout/tie-erc/run.py --check
# to regenerate, with the build above first on PATH:
#   uvx --from "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@e04fb861d590b6cfcb924b6715658db507bdb2e0" \
#     python3 layout/tie-erc/run.py
```
