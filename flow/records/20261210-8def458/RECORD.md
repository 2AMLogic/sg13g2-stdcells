# `klt drc` re-run of the routed add8 GDS on the deck klt `0.10.1.dev1514` ships (issue #392; T1 digital item 3)

Append-only: this record re-runs `klt drc` on the routed GDS committed in
`../20261107-a1a4ec6/` and edits no earlier record. `drc.json` here supersedes
`../20261107-a1a4ec6/drc.json` as the T1 item 3 digital citation, because that
report ran against a deck that current klt builds do not ship. Produced by
hand, not by `flow/run.sh`: nothing upstream of DRC (synthesis, place-and-route,
STA, the functional regressions) was re-run. Run on `8def458`, stock
`sg13g2_stdcell` layout bytes, klt `0.10.1.dev1514+g361873286a7c`, KLayout
`0.30.14`, IHP-Open-PDK `fetched:0.3.0` (`PDK_ROOT=~/share/pdk`). No ETH
Zurich / EZ130 figure appears here, and this is not a result for this
library's own cells.

## Why this record exists

Issue #392: the sign-off report graded `[MET] T1 #3 [digital] DRC clean` on a
report whose deck the shipped klt no longer carries. Measured on `8def458`
before this re-run, with klt `0.10.1.dev1514+g361873286a7c` (git
`361873286a7c5a8ec7183f1d12c1d4889cc74969`, the build `pins.tools.klt` has
named since PR #388 landed at `1f8d35b`, run from a throwaway `uvx`
environment built from that commit):

```
$ klt drc --check flow/records/20261107-a1a4ec6/drc.json
report: flow/records/20261107-a1a4ec6/drc.json
status: drifted
  [DRIFTED] provenance.input.content_hash
      expected: sha256:3a3336d6ce0bf0383fad65c3ad885f68a3cbbd83fde0971721a5daea61f2f1fd
      actual:   None (input not found: <repo>/flow/.klt/place-and-route/add8.gds)
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:1c95db40596afc5412e216009bcf0b775d1d74895b32738447eccbc76336dd15
      actual:   sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7
```

Exit `3`. The input row fails only because that report names its layout as
`flow/.klt/place-and-route/add8.gds`, gitignored place-and-route scratch. Given
the committed GDS positionally it reads `[OK]`, and the deck row alone stays
`[DRIFTED]`:

```
$ klt drc flow/records/20261107-a1a4ec6/add8.routed.gds --check flow/records/20261107-a1a4ec6/drc.json
status: drifted
  [OK] provenance.input.content_hash
  [DRIFTED] provenance.deck.content_hash
```

Under the same build `klt signoff --manifest` rendered the item `[MET]` with
this line beneath it:

```
deck_drift: stale -- the cited report ran against a deck this klt does not ship (cited_deck_content_hash=sha256:1c95db40596afc5412e216009bcf0b775d1d74895b32738447eccbc76336dd15, running_deck_content_hash=sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7, cited_klt_version=0.9.2.dev244+g92e2b15a66f2)
```

The drift predates the pin roll. On `8def458` the repo's `pins.tools.klt`
(`manifests/inventories/item9.analog.json`) was still
`0.10.1.dev692+g460e0d96fbae`, a build that performs no deck-drift check,
which is why the sign-off report committed there carried no `deck_drift` line
at all. PR #388 landed at `1f8d35b` with the pin on `0.10.1.dev1514`, and the
report it regenerated carries this same `stale` line; this record removes it.

## The layout, and what this record does not contain

| Artifact | Role |
|---|---|
| `../20261107-a1a4ec6/add8.routed.gds` (112150 B, committed, **not copied here**) | the layout checked: sha256 `3a3336d6ce0bf0383fad65c3ad885f68a3cbbd83fde0971721a5daea61f2f1fd`, equal to this report's `provenance.input.content_hash` and byte-identical to the copies in `../20261121-be3a384/`, `../20261124-32b1130/`, `../20261203-9b914d4/` and `../20261203-d0b7a0a/` |
| `drc.json` | `klt drc` on that GDS: `status: clean`, `violation_count: 0` |

The routed GDS is the same bytes the superseded report checked and the same
bytes the T1 item 2 digital citation binds (`../20261107-a1a4ec6/layout-attest.json`),
so items 2 and 3 still speak about one layout. This record has no
`place-and-route.json`, `lvs.json`, `erc.json`, `sta.json` or functional
reports: those citations are unchanged and keep naming their own records.

One consequence of checking the committed path rather than scratch: the
report's `file` names a tracked file, so `klt signoff` re-hashes it and the
citation reads `input_verified: true`. The superseded report's citation could
only have its hash claim compared (`input_verified: null`).

## Result (quoted from `drc.json`)

| Field | Value |
|---|---|
| `status` / `violation_count` / `metrics.drc__error__count` | `clean` / 0 / 0 |
| `klt drc` exit status | 0 |
| `file` | `{"path": "flow/records/20261107-a1a4ec6/add8.routed.gds", "scope": "repo"}` |
| `provenance.input.content_hash` | `sha256:3a3336d6ce0bf0383fad65c3ad885f68a3cbbd83fde0971721a5daea61f2f1fd` |
| `provenance.deck` | `name: sg13g2`, `content_hash: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7`, `released: false` |
| `provenance.klt_version` / `klt_git_commit` | `0.10.1.dev1514+g361873286a7c` / `361873286a7c5a8ec7183f1d12c1d4889cc74969` |
| `provenance.klayout_version` / `klayout_version_mismatch` | `0.30.14` / `false` |
| `provenance.pdk` | `ihp-sg13g2`, `fetched:0.3.0`, via `PDK_ROOT` |

The report is `klt drc`'s own stdout, written by a shell redirect. It was not
edited, no rule was selected with `--rules`, no waiver was applied, and the
deck is klt's built-in curated `sg13g2` deck, unchanged.

## What changed in the deck since the superseded report

`klt deck diff`, run on the pinned build between `klt deck rules --deck sg13g2`
reports saved from each build (`0.9.2.dev244+g92e2b15a66f2` for the superseded
report, `0.10.1.dev1514+g361873286a7c` for this one):

- **6 enforced rules added, 0 removed** (enforced 62 -> 68):
  `cont.ongrid.1` (Cont vertices on the 0.005 um manufacturing grid, scope
  `Offgrid`), and the curated upper-landing containment rules
  `metal1.enclosing.cont.1`, `metal2.enclosing.via1.1`, `metal3.enclosing.via2.1`,
  `metal4.enclosing.via3.1`, `metal5.enclosing.via4.1` (every cut must lie
  fully inside the metal above it).
- **1 rule changed, description only**: `nwell.enclosing.pactiv.1` now reads
  "... excluding text-recognised SVaricap varactors (as PDK NW.c does)". No
  threshold field moved.
- **32 unmodeled rules declared**: the 24 `M1` .. `M5` and 8 `V1` .. `V4`
  ids listed under DRC coverage below.

What that does to the two reports' `coverage` blocks:

| Field | `../20261107-a1a4ec6/drc.json` | this `drc.json` |
|---|---|---|
| `rules_checked` | 54 | 60 (`+cont.ongrid.1`, `+metal1.enclosing.cont.1`, `+metal2.enclosing.via1.1`, `+metal3.enclosing.via2.1`, `+metal4.enclosing.via3.1`, `+metal5.enclosing.via4.1`) |
| `rules_skipped` | 8 | 8 (same ids) |
| `layers_in_stream_without_rules` | 9 | 9 (same) |
| `deck_scope` | 19 | 25 (`+Offgrid`, `+Cont upper-landing containment (curated)`, `+Via1` .. `Via4 upper-landing containment (curated)`) |
| `unmodeled_rules` | 14 | 46 |
| `unchecked_rules` | 1 (`NW.b1`) | 5 (`NW.b1`, `pSD.c`, `pSD.c1`, `pSD.d`, `pSD.d1`) |
| `provenance.klayout_version_mismatch` | `true` | `false` |

All six rules the newer deck adds were exercised on this layout and are clean;
the rest of the verdict is unchanged. The wider disclosure lists are the deck
saying more about what it does not check, not this layout getting worse.

## DRC coverage (quoted from `drc.json` `coverage`)

A clean verdict here is bounded by what the deck covers.

- `deck_scope` (25): Act, Cnt, Cont upper-landing containment (curated), Gat,
  M1, M2, M3, M4, M5, MIM, NW, Offgrid, TM1, TM2, TV1, TV2, V1, V2, V3, V4,
  Via1 upper-landing containment (curated), Via2 upper-landing containment
  (curated), Via3 upper-landing containment (curated), Via4 upper-landing
  containment (curated), pSD.
- `layers_in_stream_without_rules` (9): 8/2, 8/25, 10/2, 10/25, 30/2, 30/25,
  134/2, 134/25, 189/4.
- `rules_skipped` (8): metal5.enclosing.mim.1, mim.enclosing.topvia1.1,
  nwell.enclosing.nactiv.1, nwell.enclosing.nactiv.dig.1,
  nwell.enclosing.nactiv.hv.1, nwell.space.nactiv.1, nwell.space.nactiv.dig.1,
  nwell.space.nactiv.hv.1.
- `unchecked_rules` (5): `NW.b1` (net-aware; only the geometric
  `nwell.space.1` ran), `pSD.c`, `pSD.c1`, `pSD.d`, `pSD.d1`.
- `unmodeled_rules` (46): `LU.a`, `LU.c`, `LU.c1`, `LU.d`, `LU.d1`; the
  `.c1`, `.d`, `.e`, `.f` rule of `M1` and the `.c`, `.c1`, `.d`, `.e`, `.f`
  rule of each of `M2`, `M3`, `M4`, `M5` (24 ids); `Pad.a1`, `Pad.aR`,
  `Pad.bR`, `Pad.d`, `Pad.d1R`, `Pad.dR`, `Pad.gR`, `Pad.jR`, `Pad.kR`; the
  `.b1` and `.c1` rule of each of `V1`, `V2`, `V3`, `V4` (8 ids).
- `rules_checked`: 60.

The skipped n-well/n-active and MIM rules are not exercised on this layout.
This is the curated deck, not the full IHP signoff deck.

**Not a released deck.** `provenance.deck.released` is `false`: klt
`0.10.1.dev1514` is an unreleased build and `klt deck resolve` finds no release
shipping `sha256:715dfae1...`. The superseded report's deck was the `v0.9.1`
release deck (`released: true`). `klt signoff` grades the item on the report's
status and input, not on deck release, so the item stays `[MET]`; this
paragraph is the caveat that grade does not carry.

## Verification

All on klt `0.10.1.dev1514+g361873286a7c`:

| Command | Result |
|---|---|
| `klt drc --check flow/records/20261210-8def458/drc.json` | `status: match`; input and deck rows `[OK]`; exit 0 |
| `klt drc --check flow/records/20261210-8def458/drc.json --rerun` | `status: match`, `drift: []`; exit 0 |
| `klt signoff --manifest manifests/sg13g2-stdcells.json --check manifests/signoff-report.json` | `status: match`, `doc_drift: false`; exit 0 |

In `manifests/signoff-report.json` the T1 item 3 digital citation now carries
`deck_drift.state: "current"` (cited and running deck hash both
`sha256:715dfae1...`) and `input_verified: true`; the text report prints no
`deck_drift: stale` line for the item. The tally is unchanged at
**T1: 19/22 items met, 1 not_applicable**.

## Reproduce

From the repository root, with `PDK_ROOT` naming a directory containing
`ihp-sg13g2`, on klt `0.10.1.dev1514+g361873286a7c`:

```sh
uvx --from "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@361873286a7c5a8ec7183f1d12c1d4889cc74969" \
  klt drc flow/records/20261107-a1a4ec6/add8.routed.gds \
  --deck sg13g2 --top add8 --pdk ihp-sg13g2 --format json > drc.json
```

`flow/run.sh` writes its `drc.json` with the same flags on a freshly routed
GDS; `PDK_ROOT=<dir containing ihp-sg13g2> flow/run.sh` mints a full new
record under a new `<date>-<sha>`.
