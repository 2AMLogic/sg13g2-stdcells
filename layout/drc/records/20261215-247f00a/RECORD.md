# `klt drc` re-run of `sg13g2_inv_1` on the deck klt `0.10.4.dev57` ships (issue #415; T1 item 3 analog)

Append-only: this record re-runs `klt drc` on the GDS committed under
`layout/gds/` and edits no earlier report. `sg13g2_inv_1.json` here
supersedes `../../sg13g2_inv_1.20261210-8def458.json` (issue #392) as the
T1 #3 analog citation, because that report ran against a deck that klt
`0.10.4.dev57` does not ship. The #392 report stays where it is, unedited,
and still supersedes the four 2026-11-14 reports beside it
(`../../<cell>.json`, deck `sha256:e5459fe9...`) for this item. Produced on
the clean tree of `247f00a` by

```
klt drc layout/gds/sg13g2_inv_1.gds --deck sg13g2 --format json > sg13g2_inv_1.json
```

on klt `0.10.4.dev57+gc10ca4b5f898` (git
`c10ca4b5f898b7099cb84bd788d2a25292dce632`), KLayout `0.30.14`, from a
throwaway venv (never a host install). The report is `klt drc`'s own
stdout, unedited; the same command with `-o` writes byte-identical JSON
(checked). No rule was selected with `--rules` and no waiver was applied.

## Why this record exists

Issue #415. Every `20261214-*` record (`sim/characterize/records/
20261214-054421-c0c15e3`, `sim/item5/records/20261214-054632-512b1b4`,
`sim/item7/records/20261214-054847-d1adf7e`) was produced with klt
`0.10.4.dev57+gc10ca4b5f898`, so `pins.tools.klt` in
`manifests/inventories/item9.analog.json` has to leave
`0.10.1.dev1514+g361873286a7c` (#413). Since #392/#393 the pin is not only
the build `klt signoff --attest 9` compares literally against the running
`klt --version`: `layout/tests/test_run_lvs.py` and
`layout/tests/test_run_erc.py` assert that every cited layout report was
minted with the pinned build on the deck that build ships
(`provenance.klt_version == pins.tools.klt`,
`provenance.deck.content_hash == shipped_deck()`). So the records have to
move to this build before the pin can.

The target build ships deck `sha256:bcfa8067...`; the cited reports carry
`sha256:715dfae1...`. Measured on `247f00a` before this re-run, with the
target build:

```
$ klt drc --check layout/drc/sg13g2_inv_1.20261210-8def458.json
report: layout/drc/sg13g2_inv_1.20261210-8def458.json
status: drifted
  [OK] provenance.input.content_hash
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7
      actual:   sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208
(exit 3)
```

The input row is `[OK]`: the committed GDS is the byte both reports grade.
The deck is what moved. `klt signoff --manifest` on the same build
rendered `deck_drift: stale` under `T1 #3 [analog]`, `T1 #3 [digital]`,
`T1 #4 [analog]` and both `T1 #11` partitions, every line naming
`cited_deck_content_hash=sha256:715dfae1...` and
`running_deck_content_hash=sha256:bcfa8067...`. This record removes that
line from `T1 #3 [analog]`; its LVS and ERC halves are
`../../../lvs/records/20261215-247f00a/` and
`../../../erc/records/20261215-247f00a/`, and the three saw one deck.

## The layout, and what this record does not contain

| Artifact | Role |
|---|---|
| `layout/gds/sg13g2_inv_1.gds` (committed, **not copied here**) | the layout checked: `e5942af4...`, equal to this report's `provenance.input.content_hash` and to the byte the #392 report graded |
| `sg13g2_inv_1.json` | `klt drc` on that GDS: `status: clean`, `violation_count: 0` |

Before the run, `layout/gen_layouts.py --config layout/example_config.json
--check` reported 4 GDS fresh, and the run left `layout/gds/` unchanged.
No new report was recorded for `inv_2`, `inv_4` or `nand2_1`: none of them
is cited for T1 item 3 (the citation names `sg13g2_inv_1` only), and their
2026-11-14 reports are untouched.

## Result (quoted from `sg13g2_inv_1.json`)

| Field | Value |
|---|---|
| `status` / `violation_count` / `metrics.drc__error__count` | `clean` / 0 / 0 |
| `klt drc` exit status | 0 |
| `file` | `{"path": "layout/gds/sg13g2_inv_1.gds", "scope": "repo"}` |
| `provenance.input.content_hash` | `sha256:e5942af435743be27558fe427f8990c28d376d20ae7b86f13263e701e805f217` |
| `provenance.deck` | `name: sg13g2`, `content_hash: sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208`, `released: false` |
| `provenance.klt_version` / `klt_git_commit` | `0.10.4.dev57+gc10ca4b5f898` / `c10ca4b5f898b7099cb84bd788d2a25292dce632` |
| `provenance.klayout_version` / `klayout_version_mismatch` | `0.30.14` / `false` |

This is the #392 report's verdict on the same bytes. It is a result
against the rules the curated deck models, not a sign-off, and the caveats
`layout/README.md` records for this directory (unmodeled latch-up and pad
rules; no tap-density grade) apply unchanged. `provenance.deck.released`
is `false` and `klt deck hash` reports `released: no`: klt `0.10.4.dev57`
is an unreleased build. `klt signoff` grades the item on the report's
status and inputs, not on deck release, so the item stays `[MET]`; this
paragraph is the caveat that grade does not carry.

## What changed in the deck since the superseded report

`klt deck diff --from <rules saved from 361873286a7c> --to <rules saved
from c10ca4b5f898>` (`klt deck rules --deck sg13g2 --format json`, one
report per build, each from its own throwaway install) reports:

```
deck: sg13g2
from: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7 (schema 1)
to:   sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208 (schema 1)
no differences
```

`status: identical`: 68 enforced rules on both sides, 46 unmodeled on both,
0 added, 0 removed, 0 changed, 0 enforcement changes. The two `deck rules`
reports are byte-identical apart from their `content_hash` line, and
`klt deck devices --deck sg13g2` differs between the builds in its
`content_hash` field alone, so this re-run checked the same rules with the
same device recognition the #392 report used. The hash still moved,
because it covers "extraction + curated DRC rule table" and the rule table
is only the second half. Read from the two installed builds' deck modules
(`decks/sg13g2.py`, a source diff, not a klt verb), what moved is:

- `UNCHECKED_RULES` gained `Cnt.g1` and `Cnt.g2` (rules the deck *declares
  but does not evaluate*, the same disclosure class as the `pSD.*` ids);
- the `PARASITICS` table (the `klt extract --parasitics` coefficients)
  moved to a new `decks/sg13g2_parasitics.py` with a `metal_sidewalls`
  lateral-coupling table (klayout-tools #9653).

What that does to the report's `coverage` block:

| Field | `../../sg13g2_inv_1.20261210-8def458.json` | this report |
|---|---|---|
| `rules_checked` | 30 | 30 (same ids) |
| `rules_skipped` | 38 | 38 (same ids) |
| `layers_in_stream_without_rules` | 1 (`8/25`) | 1 (same) |
| `deck_scope` | 25 | 25 (same) |
| `unmodeled_rules` | 46 | 46 (same ids) |
| `unchecked_rules` | 5 | 7 (`+Cnt.g1`, `+Cnt.g2`) |

`Cnt.g1` / `Cnt.g2` are two Cont-vs-pSD-implant rules from
`feol/5_14_cont.drc` (per the report: one space, one overlap, both 0.09
um) that the deck now names as unchecked on `14/0`, which this stream
draws; before, it said nothing about them. So the verdict is
the same verdict under the same enforced rules, with the deck disclosing
two more things it does not check. The reports differ in `provenance` and
in that one list; nothing else moved.

## Verification

All from the repository root on klt `0.10.4.dev57+gc10ca4b5f898`:

| Command | Result |
|---|---|
| `klt drc --check layout/drc/records/20261215-247f00a/sg13g2_inv_1.json` | `status: match`; input and deck rows `[OK]`; exit 0 |
| `klt drc --check layout/drc/records/20261215-247f00a/sg13g2_inv_1.json --rerun` | `status: match`; exit 0 |
| `klt drc --check layout/drc/sg13g2_inv_1.20261210-8def458.json` (the superseded report) | `status: drifted`, exit 3, on the deck row alone |

## Reproduce

From the repository root, with that build's `bin` first on `PATH`:

```sh
uv venv /tmp/drc-verify
uv pip install --python /tmp/drc-verify/bin/python \
  'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@c10ca4b5f898b7099cb84bd788d2a25292dce632'
PATH=/tmp/drc-verify/bin:$PATH \
  klt drc layout/gds/sg13g2_inv_1.gds --deck sg13g2 --format json \
  > layout/drc/records/<date>-<sha>/sg13g2_inv_1.json
```

A new record is adopted by re-pointing `evidence["3.analog"]` in
`manifests/sg13g2-stdcells.json` at it and by moving `SHIPPED_DECK_RECORD`
in `layout/tests/test_run_lvs.py`, whose `shipped_deck()` reads this
report's deck hash; the cited LVS and ERC records are bound to it.
