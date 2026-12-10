# `klt lvs` re-run of the four committed cells on the deck klt `0.10.1.dev1514` ships (issue #393; T1 item 4 analog)

Append-only: this record re-runs `klt lvs` on the GDS committed under
`layout/gds/` against the reference netlists committed under
`layout/lvs/netlists/`, and edits no earlier report. The four reports here
supersede the in-place set `../../<cell>.json` as the T1 item 4 analog
citation and as the LVS half of every T1 item 11 analog group, because those
reports ran against a deck that current klt builds do not ship. The in-place
reports stay where they are, unedited. Produced by
`layout/run_lvs.py --out layout/lvs/records/20261210-414bbb4` on the tree of
`414bbb4`, klt `0.10.1.dev1514+g361873286a7c`, KLayout `0.30.14`, from a
throwaway environment (the runner shells out to `klt` by name, so that
build's `bin` was first on `PATH`; never a host install).

## Why this record exists

Issue #393: the sign-off report graded `[MET] T1 #4 [analog]` and
`[MET] T1 #11 [analog]` on reports whose deck the shipped klt no longer
carries. Measured on `414bbb4` before this re-run, with klt
`0.10.1.dev1514+g361873286a7c` (git
`361873286a7c5a8ec7183f1d12c1d4889cc74969`, the build `pins.tools.klt` has
named since PR #388 landed at `1f8d35b`):

```
$ klt lvs --check layout/lvs/sg13g2_inv_1.json     # same on inv_2, inv_4, nand2_1
report: layout/lvs/sg13g2_inv_1.json
status: drifted
  [OK] environment.layout_sha256
  [OK] environment.reference_sha256
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:b2634caf6d96c00579ce3340e47a24b84d8671937d9886ff3aa92f7cdc539ea8
      actual:   sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7
  [DRIFT] provenance.klt_version: 0.9.3.dev4954+g093d4f7a60a9 (report) vs 0.10.1.dev1514+g361873286a7c (current)
  [DRIFT] provenance.klayout_version: 0.30.13 (report) vs 0.30.14 (current)
(exit 3)
```

Both input rows are `[OK]`: the committed GDS and reference netlists are the
bytes the in-place reports graded, and the deck is what moved. The same two
hashes were recorded on the in-place ERC reports (issue #393's ERC half is
`layout/erc/records/20261210-414bbb4/`).

Under that build `python3 layout/run_lvs.py --config
layout/example_config.json --check` exited 1, each cell reported as
`klt lvs --check exit 3`. `klt signoff --manifest` still rendered both items
`[MET]`, with nothing to act on: the sign-off report prints a
`deck_drift: stale` line for `kind=drc` citations only
(2AMLogic/klayout-tools#9650), so an LVS citation carries no deck line at
all. A reader had to know to run each verb's own `--check`.

## The inputs, and what this record does not contain

| Artifact | Role |
|---|---|
| `layout/gds/<cell>.gds` (committed, **not copied here**) | the four layouts checked: `e5942af4...`, `73f8d732...`, `9ef5817b...`, `12f02067...`, each equal to its report's `provenance.input.content_hash` and to the byte the in-place report graded |
| `layout/lvs/netlists/<cell>.spice` (committed, **not copied here**) | the item 1 reference netlists compared against: `65aa1e3c...`, `1eadd5b3...`, `18fcc23d...`, `1fc9770a...`, each equal to its report's `environment.reference_sha256` |
| `<cell>.json` (4) | `klt lvs` on that pair: `status: match`, `error_count: 0` |

Every report names its inputs by the paths the in-place reports name, so
items 1, 2, 4 and 11 still speak about the same bytes. Before the run,
`layout/gen_layouts.py --check` reported 4 GDS fresh and
`design/gen_netlists.py --check` 4 netlists fresh, and the run left both
directories unchanged.

## Result (quoted from the reports)

| cell | `status` | `error_count` | `body_verification` | `power_connectivity` | nets layout / reference / matched | devices layout / reference / matched |
|---|---|---|---|---|---|---|
| `sg13g2_inv_1` | `match` | 0 | `verified` | `unchecked` | 4 / 4 / 4 | 2 / 2 / 2 |
| `sg13g2_inv_2` | `match` | 0 | `verified` | `unchecked` | 4 / 4 / 4 | 2 / 2 / 2 |
| `sg13g2_inv_4` | `match` | 0 | `verified` | `unchecked` | 4 / 4 / 4 | 2 / 2 / 2 |
| `sg13g2_nand2_1` | `match` | 0 | `verified` | `unchecked` | 6 / 6 / 6 | 4 / 4 / 4 |

| Field | Value |
|---|---|
| runner exit status | 0 |
| `layout` | `{"path": "layout/gds/<cell>.gds", "scope": "repo"}` |
| `reference` | `{"path": "layout/lvs/netlists/<cell>.spice", "scope": "repo"}` |
| `reference_conversion` | `form: subckt-call`, `deck: sg13g2` |
| `options.combine_devices` | `true` (the request's one option; the generator folds a device into F fingers) |
| `provenance.deck` | `name: sg13g2`, `content_hash: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7`, `released: false` |
| `provenance.klt_version` / `klt_git_commit` | `0.10.1.dev1514+g361873286a7c` / `361873286a7c5a8ec7183f1d12c1d4889cc74969` |
| `provenance.klayout_version` / `klayout_version_mismatch` | `0.30.14` / `false` |
| `warnings` | `[]` on all four |

The verdict fields are the in-place set's verdict fields. `power_connectivity`
reads `unchecked` on both sets for the reason each report states: the
reference form is `subckt-call`, whose netlist carries its own power nets, so
they take part in the ordinary compare.

## What changed in the deck since the superseded reports

The in-place reports were recorded on klt `0.9.3.dev4954+g093d4f7a60a9` with
deck `sha256:b2634caf...`; this record on klt `0.10.1.dev1514+g361873286a7c`
with `sha256:715dfae1...`. `klt deck diff`, run on the pinned build between
`klt deck rules --deck sg13g2` reports saved from each deck (the older from a
throwaway install of `db1e2f17146d`, whose deck carries the same
`sha256:b2634caf...`):

```
different: 32 added, 0 removed, 0 changed, 0 enforcement, 0 deck-level, 0 not comparable (enforced: 68 -> 68)
added (32): M1.c1, M1.d, M1.e, M1.f, M2.c, M2.c1, M2.d, M2.e, M2.f, M3.c, M3.c1, M3.d, M3.e, M3.f, M4.c, M4.c1, M4.d, M4.e, M4.f, M5.c, M5.c1, M5.d, M5.e, M5.f, V1.b1, V1.c1, V2.b1, V2.c1, V3.b1, V3.c1, V4.b1, V4.c1
```

The 32 are rules the newer deck *declares but does not enforce* (DRC
disclosure, the same move `flow/records/20261210-8def458/RECORD.md` records
for issue #392): `unmodeled_rules` grew 14 -> 46. The enforced table is
rule-for-rule identical (68), and so are `layer_table`, `marker_blind_layers`
and `nominal_dbu_um`. `klt deck devices --deck sg13g2`, the drawn-layer
predicates each device class is recognised by, differs between the two decks
in its `content_hash` field alone. So this re-run extracted with the same
device recognition the superseded reports used; the hash moved because the
deck says more about the DRC rules it does not check.

The reports differ from the in-place set in `provenance`, in
`environment.engine_version` (`0.30.13` -> `0.30.14`), in fields the older
build did not write (`top_level_pin_anchoring`,
`environment.reference_netlist_closure`, each `net_correspondence` row's
`layout_structural_id` / `reference_structural_id`,
`options.normalize_stacks`, `power_connectivity.well_pin_method` /
`substrate_pin_method`), and in one default the newer build echoes:
`options.combine_devices_max_attempts` 5 -> 25. The request set neither.

**Not a released deck.** `provenance.deck.released` is `false`: klt
`0.10.1.dev1514` is an unreleased build and `klt deck hash` reports
`released: no`. `klt signoff` grades the item on the report's status and
inputs, not on deck release, so the item stays `[MET]`; this paragraph is
the caveat that grade does not carry.

## Verification

All from the repository root on klt `0.10.1.dev1514+g361873286a7c`:

| Command | Result |
|---|---|
| `klt lvs --check layout/lvs/records/20261210-414bbb4/<cell>.json` (4 cells) | `status: match`; layout, reference and deck rows `[OK]`; exit 0 |
| `klt lvs --check <report> --rerun` (`inv_1`, `nand2_1`) | `status: match`, `drift: []`; exit 0 |
| `python3 layout/run_lvs.py --config layout/example_config.json --check` | exit 0 (was exit 1 on the in-place set) |
| `klt lvs --check layout/lvs/<cell>.json` (the in-place set) | still `status: drifted`, exit 3, on the deck row alone |

## Reproduce

From the repository root, with that build's `bin` first on `PATH`:

```sh
uv venv /tmp/lvs-verify
uv pip install --python /tmp/lvs-verify/bin/python \
  'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@361873286a7c5a8ec7183f1d12c1d4889cc74969'
PATH=/tmp/lvs-verify/bin:$PATH \
  python3 layout/run_lvs.py --config layout/example_config.json \
  --out layout/lvs/records/<date>-<sha>
```

A new record is adopted by writing its directory into
`layout/lvs/current-record` and re-pointing `evidence["4.analog"]` and
`evidence["11.analog"]` in `manifests/sg13g2-stdcells.json` at it;
`layout/tests/test_run_lvs.py` checks that the manifest and the pointer
agree.
