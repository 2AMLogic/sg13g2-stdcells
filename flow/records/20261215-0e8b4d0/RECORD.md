# `klt drc` and `klt erc` re-run of the routed add8 GDS on the deck klt `0.10.4.dev57` ships (issue #437; T1 digital items 3 and 11)

Append-only: this record re-runs `klt drc` and `klt erc` on the routed GDS
committed in `../20261107-a1a4ec6/` and edits no earlier record. `drc.json`
here supersedes `../20261210-8def458/drc.json` as the T1 item 3 digital
citation, and `erc.json` here supersedes `../20261210-a2ba5ec/erc.json` as
the ERC member of the T1 item 11 digital group, because both of those
reports ran against a deck that the pinned klt build does not ship. Produced
by hand, not by `flow/run.sh`: nothing upstream (synthesis, place-and-route,
STA, the functional regressions) and no LVS was re-run. Run on `0e8b4d0`
with every tracked file unmodified (the only untracked path was the new
`layout/tests/test_digital_deck_citations.py`, which neither run reads),
with klt `0.10.4.dev57+gc10ca4b5f898` (git
`c10ca4b5f898b7099cb84bd788d2a25292dce632`, the build `pins.tools.klt` has
named since PR #424 landed for #415, installed into a throwaway venv, never
a host install), KLayout `0.30.14`, IHP-Open-PDK `fetched:0.3.0`
(`PDK_ROOT=~/share/pdk`). No ETH Zurich / EZ130 figure appears here, and
this is not a result for this library's own cells.

## Why this record exists

Issue #415 (PR #424) moved `pins.tools.klt` to `0.10.4.dev57` and
re-recorded the analog DRC, LVS and ERC citations on the deck that build
ships, `sha256:bcfa8067...`. The digital partition's two deck-bearing
citations were left on reports minted with `0.10.1.dev1514` on deck
`sha256:715dfae1...`, so `manifests/signoff-report.txt` carried a
`deck_drift: stale` line under both `T1 #3 [digital]` and
`T1 #11 [digital]`, and `layout/tests/` asserted the pinned build and the
shipped deck for the analog citations only. Measured on `0e8b4d0` before
this re-run, with the pinned build:

```
$ klt drc --check flow/records/20261210-8def458/drc.json
report: flow/records/20261210-8def458/drc.json
status: drifted
  [OK] provenance.input.content_hash
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7
      actual:   sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208
```

```
$ klt erc --check flow/records/20261210-a2ba5ec/erc.json
report: flow/records/20261210-a2ba5ec/erc.json
status: drifted
  [OK] provenance.input.content_hash
  [OK] provenance.spec.content_hash
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7
      actual:   sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208
  [DRIFT] provenance.klt_version: 0.10.1.dev1514+g361873286a7c (report) vs 0.10.4.dev57+gc10ca4b5f898 (current)
```

Both exit `3`. In each the input row is `[OK]`: the committed GDS is the
byte both old and new reports grade. The deck is what moved.

## Inputs, and what this record does not contain

| Artifact | Role |
|---|---|
| `../20261107-a1a4ec6/add8.routed.gds` (112150 B, committed, **not copied here**) | the layout both reports check: sha256 `3a3336d6ce0bf0383fad65c3ad885f68a3cbbd83fde0971721a5daea61f2f1fd`, equal to both reports' `provenance.input.content_hash`, to the T1 item 2 digital citation's pin (`../20261107-a1a4ec6/layout-attest.json`) and to the byte the superseded reports graded |
| `erc-spec.json` | a copy of `flow/erc-spec.json`, byte-identical (sha256 `096839a3d91ab279add74a09d729f613797fbef9a6e446605a3ee544b6718c47`), copied here first so `erc.json` names the spec it read inside its own record (`flow/run.sh` does the same; `klt signoff` resolves the spec beside the report, issue #173) |
| `drc.json` | `klt drc` on that GDS: `status: clean`, `violation_count: 0` |
| `erc.json` | `klt erc` on that GDS with that spec: `erc_status: clean`, 0 findings |

The layout is the one the superseded DRC report checked and the byte the
superseded ERC report graded (`../20261210-a2ba5ec/add8.routed.gds` is
byte-identical to it), so T1 items 2, 3 and 11 digital still speak about one
layout. This record has no `lvs.json`, `place-and-route.json`, `sta.json` or
functional reports: the LVS and place-and-route members of the item 11 group
keep naming `../20261210-a2ba5ec/`, and items 5 and 7 keep their own records.

## Commands

From the repository root, with the pinned build's `bin` first on `PATH`, on
the tree of `0e8b4d0`:

```sh
cp flow/erc-spec.json flow/records/20261215-0e8b4d0/erc-spec.json
PDK_ROOT=~/share/pdk klt drc flow/records/20261107-a1a4ec6/add8.routed.gds \
  --deck sg13g2 --top add8 --pdk ihp-sg13g2 --format json \
  > flow/records/20261215-0e8b4d0/drc.json
klt erc flow/records/20261107-a1a4ec6/add8.routed.gds \
  flow/records/20261215-0e8b4d0/erc-spec.json \
  --top add8 --deck sg13g2 --format json \
  > flow/records/20261215-0e8b4d0/erc.json
```

These are the two `flow/run.sh` invocations (`flow/run.sh:72,74`) on a
committed GDS instead of a freshly routed one. Each report is `klt`'s own
stdout, written by a shell redirect and never edited. No rule was selected
with `--rules`, no waiver was applied, and the deck is klt's built-in curated
`sg13g2` deck, unchanged.

## Result

Quoted from `drc.json`:

| Field | Value |
|---|---|
| `status` / `violation_count` / `metrics.drc__error__count` | `clean` / 0 / 0 |
| `klt drc` exit status | 0 |
| `file` | `{"path": "flow/records/20261107-a1a4ec6/add8.routed.gds", "scope": "repo"}` |
| `provenance.input.content_hash` | `sha256:3a3336d6ce0bf0383fad65c3ad885f68a3cbbd83fde0971721a5daea61f2f1fd` |
| `provenance.deck` | `name: sg13g2`, `content_hash: sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208`, `released: false` |
| `provenance.klt_version` / `klt_git_commit` | `0.10.4.dev57+gc10ca4b5f898` / `c10ca4b5f898b7099cb84bd788d2a25292dce632` |
| `provenance.klayout_version` / `klayout_version_mismatch` | `0.30.14` / `false` |
| `provenance.pdk` | `ihp-sg13g2`, `fetched:0.3.0`, via `PDK_ROOT`, install `sha256:b3943b57...` (the same install the superseded report names) |

Quoted from `erc.json`:

| Field | Value |
|---|---|
| `erc_status` / `erc_finding_count` | `clean` / 0 |
| `nets` | `VDD` and `VSS`, one matched island each against one expected |
| `gate_count` / `erc_coverage.checked` / `erc_coverage.skipped` | 69 / 75 entries / `[]` |
| `erc_coverage.missing_tie_checked` | `true` |
| `status` / `klt erc` exit status | `not_checked` / 4 |
| `file` | `{"path": "flow/records/20261107-a1a4ec6/add8.routed.gds", "scope": "repo"}` |
| `spec` | `flow/records/20261215-0e8b4d0/erc-spec.json` |
| `provenance.input` / `provenance.spec` `content_hash` | `sha256:3a3336d6...` / `sha256:096839a3...` |
| `provenance.deck` | `name: sg13g2`, `content_hash: sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208`, `released: false` |
| `provenance.klt_version` / `klt_git_commit` | `0.10.4.dev57+gc10ca4b5f898` / `c10ca4b5f898b7099cb84bd788d2a25292dce632` |
| `provenance.klayout_version` | `0.30.14` |

The ERC exit status of `4` is by design, not a failure: `flow/run.sh` runs
`klt erc` without `--pdk`, so the antenna half is `not_checked` and the CLI
exits `4` on an otherwise clean run (`klt erc --help`, "Exit codes"); the
flow gates on `erc_status` and the supply reads (`flow/check-evidence.sh`,
gate 3), which hold here. The superseded `erc.json` was produced the same
way and reads the same. `klt signoff` grades T1 item 11 on the report's
verdict and inputs, and records `exit_status: 0` for it.

The `klt erc` run prints three warnings, that the `Metal4`, `Metal5` and
`TopMetal1` stackup entries declare a label layer (`50/25`, `67/25`,
`126/25`) carrying no text anywhere in the analysed top cell: the routed
`add8` draws on those metals but carries no net labels on them, so no net
is matched through those three entries. Both supplies resolve through other
label layers to one labelled island each, and the same three warnings
accompany the superseded report's `--rerun` under this build.

## What changed since the superseded reports

Nothing in either verdict. `erc.json` is identical to
`../20261210-a2ba5ec/erc.json` in every field except `provenance`, `file`
and `spec`. `drc.json` is identical to `../20261210-8def458/drc.json` except
`provenance` and one list:

| Field | `../20261210-8def458/drc.json` | this `drc.json` |
|---|---|---|
| `rules_checked` | 60 | 60 (same ids) |
| `rules_skipped` | 8 | 8 (same ids) |
| `layers_in_stream_without_rules` | 9 | 9 (same) |
| `deck_scope` | 25 | 25 (same) |
| `unmodeled_rules` | 46 | 46 (same ids) |
| `unchecked_rules` | 5 (`NW.b1`, `pSD.c`, `pSD.c1`, `pSD.d`, `pSD.d1`) | 7 (`+Cnt.g1`, `+Cnt.g2`) |
| `provenance.klayout_version_mismatch` | `false` | `false` |

`Cnt.g1` / `Cnt.g2` are two Cont-vs-pSD-implant rules the newer deck
*declares but does not evaluate*; the superseded deck said nothing about
them. This is the same deck transition `layout/drc/records/20261215-247f00a/RECORD.md`
records for the analog citation (`klt deck diff` between the two builds:
`no differences`, 68 enforced rules on both sides; `UNCHECKED_RULES` gained
the two ids), observed here on the digital layout: the same verdict under
the same enforced rules, with the deck disclosing two more things it does
not check.

## DRC coverage (quoted from `drc.json` `coverage`)

A clean verdict here is bounded by what the deck covers. It is the
superseded report's coverage with the two ids above added to `unchecked_rules`:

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
- `unchecked_rules` (7): `Cnt.g1`, `Cnt.g2`, `NW.b1` (net-aware; only the
  geometric `nwell.space.1` ran), `pSD.c`, `pSD.c1`, `pSD.d`, `pSD.d1`.
- `unmodeled_rules` (46): `LU.a`, `LU.c`, `LU.c1`, `LU.d`, `LU.d1`; the
  `.c1`, `.d`, `.e`, `.f` rule of `M1` and the `.c`, `.c1`, `.d`, `.e`, `.f`
  rule of each of `M2`, `M3`, `M4`, `M5` (24 ids); `Pad.a1`, `Pad.aR`,
  `Pad.bR`, `Pad.d`, `Pad.d1R`, `Pad.dR`, `Pad.gR`, `Pad.jR`, `Pad.kR`; the
  `.b1` and `.c1` rule of each of `V1`, `V2`, `V3`, `V4` (8 ids).
- `rules_checked`: 60.

The skipped n-well/n-active and MIM rules are not exercised on this layout.
This is the curated deck, not the full IHP signoff deck.

**Not a released deck.** `provenance.deck.released` is `false` and
`klt deck hash --deck sg13g2` reports `released: no`: klt `0.10.4.dev57` is
an unreleased build. `klt signoff` grades the items on the reports' status
and inputs, not on deck release, so both stay `[MET]`; this paragraph is the
caveat that grade does not carry.

## Verification

All from the repository root on klt `0.10.4.dev57+gc10ca4b5f898`:

| Command | Result |
|---|---|
| `klt drc --check flow/records/20261215-0e8b4d0/drc.json` | `status: match`; input and deck rows `[OK]`; exit 0 |
| `klt drc --check flow/records/20261215-0e8b4d0/drc.json --rerun` | `status: match`; exit 0 |
| `klt erc --check flow/records/20261215-0e8b4d0/erc.json` | `status: match`; input, spec and deck rows `[OK]`; exit 0 |
| `klt erc --check flow/records/20261215-0e8b4d0/erc.json --rerun` | `status: match`; exit 0 |
| `klt drc --check flow/records/20261210-8def458/drc.json` (superseded) | `status: drifted`, exit 3, on the deck row alone |
| `klt erc --check flow/records/20261210-a2ba5ec/erc.json` (superseded) | `status: drifted`, exit 3, on the deck row and `klt_version` |
| `klt signoff --manifest manifests/sg13g2-stdcells.json --check manifests/signoff-report.json` | `status: match`, `doc_drift: false`; exit 0 |

`manifests/signoff-report.{json,txt}` were regenerated with the same build
(`klt signoff --manifest manifests/sg13g2-stdcells.json`, JSON with `-o`,
text with a stdout redirect; both exit `3` because the block is below T1 as
a whole, which is the verdict of record and not a failed citation). The
report's `deck_drift` fields at every depth now read `current` (24) or
`unverifiable` (2: the item 11 LVS and place-and-route members, which carry
no deck), and none `stale`. The T1 item 3 digital citation and both copies
of the item 11 ERC citation carry `deck_drift.state: "current"`, cited and
running deck both `sha256:bcfa8067...`, `cited_klt_version
0.10.4.dev57+gc10ca4b5f898`. The tally is unchanged at **T1: 19/22 items
met, 1 not_applicable**.

`layout/tests/test_digital_deck_citations.py` now asserts, for the DRC
report `evidence["3.digital"]` cites and the ERC member of
`evidence["11.digital"]`, that `provenance.klt_version == pins.tools.klt`
and `provenance.deck.content_hash == shipped_deck()`, that the two reports
sit in one record beside `RECORD.md` and the spec and graded the one
committed layout the item 2 citation binds, and that the committed
`manifests/signoff-report.json` was rendered by the pinned build, carries no
`deck_drift` state `stale` at any depth and cites the paths the manifest
does (CI has no klt, so `klt signoff --check` cannot run there). Its
negative controls: a flipped deck hash or build alone is named, and the two
superseded reports fail on both fields. It failed on the citations above
before this record -- the provenance assertion on both items, and the report
walker on `items[5].citation`, `items[21].citation` and
`items[21].citation.parts[0]` -- and passes on them now.

## Reproduce

From the repository root, with `PDK_ROOT` naming a directory containing
`ihp-sg13g2`, on klt `0.10.4.dev57+gc10ca4b5f898`:

```sh
uv venv /tmp/drc-verify
uv pip install --python /tmp/drc-verify/bin/python \
  'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@c10ca4b5f898b7099cb84bd788d2a25292dce632'
PATH=/tmp/drc-verify/bin:$PATH \
  klt drc flow/records/20261107-a1a4ec6/add8.routed.gds \
  --deck sg13g2 --top add8 --pdk ihp-sg13g2 --format json > drc.json
```

and the `klt erc` line under "Commands" for the ERC report.
`PDK_ROOT=<dir containing ihp-sg13g2> flow/run.sh` mints a full new record
under a new `<date>-<sha>`, with these two reports written on a freshly
routed GDS.
