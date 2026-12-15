# `klt lvs` re-run of the four committed cells on the deck klt `0.10.4.dev57` ships (issue #415; T1 item 4 analog)

Append-only: this record re-runs `klt lvs` on the GDS committed under
`layout/gds/` against the reference netlists committed under
`layout/lvs/netlists/`, and edits no earlier report. The four reports here
supersede `../20261210-414bbb4/` (issue #393) as the T1 item 4 analog
citation and as the LVS half of every T1 item 11 analog group, because
those reports ran against a deck that klt `0.10.4.dev57` does not ship.
`../20261210-414bbb4/` stays where it is, unedited, and still supersedes
the in-place set `../../<cell>.json`; its `RECORD.md` quotes that earlier
supersession and is not repeated here. Produced by

```
python3 layout/run_lvs.py --config layout/example_config.json --out layout/lvs/records/20261215-247f00a
```

on the clean tree of `247f00a`, klt `0.10.4.dev57+gc10ca4b5f898` (git
`c10ca4b5f898b7099cb84bd788d2a25292dce632`), KLayout `0.30.14`, from a
throwaway venv (the runner shells out to `klt` by name, so that build's
`bin` was first on `PATH`; never a host install). Runner exit status 0.

## Why this record exists

Issue #415, for the reason `../../../drc/records/20261215-247f00a/RECORD.md`
records: `pins.tools.klt` has to leave `0.10.1.dev1514` for the build the
`20261214-*` analog records were produced with, and since #393 the cited
layout reports are asserted to be the pinned build's, on the deck it ships.
Measured on `247f00a` before this re-run, with the target build:

```
$ klt lvs --check layout/lvs/records/20261210-414bbb4/sg13g2_inv_1.json   # same on inv_2, inv_4, nand2_1
report: layout/lvs/records/20261210-414bbb4/sg13g2_inv_1.json
status: drifted
  [OK] environment.layout_sha256
  [OK] environment.reference_sha256
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7
      actual:   sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208
  [DRIFT] provenance.klt_version: 0.10.1.dev1514+g361873286a7c (report) vs 0.10.4.dev57+gc10ca4b5f898 (current)
(exit 3)
```

Both input rows are `[OK]`: the committed GDS and reference netlists are
the bytes the superseded reports graded, and the deck is what moved. Under
that build `python3 layout/run_lvs.py --config layout/example_config.json
--check`, with the pointer still on `20261210-414bbb4`, exited 1 with each
cell reported as `klt lvs --check exit 3`. `klt signoff --manifest`
rendered `deck_drift: stale (member N of 4: ...)` under `T1 #4 [analog]`
and under `T1 #11 [analog]`: under klt `0.10.4.dev57` the sign-off report
prints the deck-drift line for LVS and ERC citations too, where the
superseded record, on klt `0.10.1.dev1514`, saw it for `kind=drc` only.

## The inputs, and what this record does not contain

| Artifact | Role |
|---|---|
| `layout/gds/<cell>.gds` (committed, **not copied here**) | the four layouts checked: `e5942af4...`, `73f8d732...`, `9ef5817b...`, `12f02067...`, each equal to its report's `provenance.input.content_hash` and to the byte the superseded report graded |
| `layout/lvs/netlists/<cell>.spice` (committed, **not copied here**) | the item 1 reference netlists compared against: `65aa1e3c...`, `1eadd5b3...`, `18fcc23d...`, `1fc9770a...`, each equal to its report's `environment.reference_sha256` |
| `<cell>.json` (4) | `klt lvs` on that pair: `status: match`, `error_count: 0` |

Before the run, `layout/gen_layouts.py --check` reported 4 GDS fresh and
`design/gen_netlists.py --check` 4 netlists fresh; the runner regenerates
the netlists before comparing, and the run left both directories
unchanged. Every report names its inputs by the paths the superseded
reports name, so items 1, 2, 4 and 11 still speak about the same bytes.

## Result (quoted from the reports)

| cell | `status` | `error_count` | `body_verification` | `power_connectivity` | nets layout / reference / matched | devices layout / reference / matched |
|---|---|---|---|---|---|---|
| `sg13g2_inv_1` | `match` | 0 | `verified` | `unchecked` | 4 / 4 / 4 | 2 / 2 / 2 |
| `sg13g2_inv_2` | `match` | 0 | `verified` | `unchecked` | 4 / 4 / 4 | 2 / 2 / 2 |
| `sg13g2_inv_4` | `match` | 0 | `verified` | `unchecked` | 4 / 4 / 4 | 2 / 2 / 2 |
| `sg13g2_nand2_1` | `match` | 0 | `verified` | `unchecked` | 6 / 6 / 6 | 4 / 4 / 4 |

| Field | Value |
|---|---|
| `layout` | `{"path": "layout/gds/<cell>.gds", "scope": "repo"}` |
| `reference` | `{"path": "layout/lvs/netlists/<cell>.spice", "scope": "repo"}` |
| `reference_conversion` | `form: subckt-call`, `deck: sg13g2` |
| `options.combine_devices` | `true` (the request's one option; the generator folds a device into F fingers) |
| `provenance.deck` | `name: sg13g2`, `content_hash: sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208`, `released: false` |
| `provenance.klt_version` / `klt_git_commit` | `0.10.4.dev57+gc10ca4b5f898` / `c10ca4b5f898b7099cb84bd788d2a25292dce632` |
| `provenance.klayout_version` / `klayout_version_mismatch` | `0.30.14` / `false` |
| `warnings` | `[]` on all four |

The verdict fields are the superseded record's verdict fields, field for
field: compared report by report, these differ from `../20261210-414bbb4/`
in `provenance`, and in fields the newer build adds to each
`net_correspondence` row (`layout_anchor` with its bbox, `layout_circuit`,
`reference_circuit`, `reference_anchor`) and nowhere else -- not in
`status`, `error_count`, `body_verification`, `counts`, `options`
(`combine_devices_max_attempts` is 25 on both) or `warnings`.
`device_parameter_coverage` is still empty, so these remain
topology-and-body matches, not W/L-verified ones (klayout-tools #5653).
`power_connectivity` reads `unchecked` on both records for the reason each
report states: the reference form is `subckt-call`, whose netlist carries
its own power nets.

**Not a released deck.** `provenance.deck.released` is `false`: klt
`0.10.4.dev57` is an unreleased build and `klt deck hash` reports
`released: no`. `klt signoff` grades the item on the report's status and
inputs, not on deck release, so the item stays `[MET]`; this paragraph is
the caveat that grade does not carry.

## What changed in the deck since the superseded reports

The superseded reports ran on klt `0.10.1.dev1514+g361873286a7c` with deck
`sha256:715dfae1...`; this record on klt `0.10.4.dev57+gc10ca4b5f898` with
`sha256:bcfa8067...`. `klt deck diff` between `klt deck rules --deck sg13g2`
reports saved from each build reports `no differences` (68 enforced rules
on both sides, none added, removed or re-thresholded), and `klt deck
devices --deck sg13g2` differs between the builds in its `content_hash`
field alone, so this re-run extracted with the same device recognition the
superseded reports used. The hash covers "extraction + curated DRC rule
table"; what moved is itemised in
`../../../drc/records/20261215-247f00a/RECORD.md` (two rules the deck
newly declares unchecked, and the `PARASITICS` table klt #9653 grew).

## Verification

All from the repository root on klt `0.10.4.dev57+gc10ca4b5f898`:

| Command | Result |
|---|---|
| `klt lvs --check layout/lvs/records/20261215-247f00a/<cell>.json` (4 cells) | `status: match`; layout, reference and deck rows `[OK]`; exit 0 |
| `klt lvs --check <report> --rerun` (`inv_1`, `nand2_1`) | `status: match`; exit 0 |
| `python3 layout/run_lvs.py --config layout/example_config.json --out layout/lvs/records/20261215-247f00a --check` | exit 0 |
| `klt lvs --check layout/lvs/records/20261210-414bbb4/<cell>.json` (the superseded record) | `status: drifted`, exit 3, on the deck row alone |

## Reproduce

From the repository root, with that build's `bin` first on `PATH`:

```sh
uv venv /tmp/lvs-verify
uv pip install --python /tmp/lvs-verify/bin/python \
  'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@c10ca4b5f898b7099cb84bd788d2a25292dce632'
PATH=/tmp/lvs-verify/bin:$PATH \
  python3 layout/run_lvs.py --config layout/example_config.json \
  --out layout/lvs/records/<date>-<sha>
```

A new record is adopted by writing its directory into
`layout/lvs/current-record` and re-pointing `evidence["4.analog"]` and the
LVS half of `evidence["11.analog"]` in `manifests/sg13g2-stdcells.json` at
it; `layout/tests/test_run_lvs.py` checks that the manifest and the pointer
agree, and that every report here is the pinned build's, on the deck
`SHIPPED_DECK_RECORD` names.
