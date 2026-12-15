# `klt erc` re-run of the four committed cells on the deck klt `0.10.4.dev57` ships (issue #415; T1 item 11 analog)

Append-only: this record re-runs `klt erc` on the GDS committed under
`layout/gds/` against `layout/erc-spec.json` (the curated `sg13g2` deck,
which declares the substrate-isolation layer, so substrate continuity is
evaluated), plus the two negative-control streams under
`layout/erc/controls/`. It edits no earlier report. The four cell reports
here supersede `../20261210-414bbb4/` (issue #393) as the ERC half of
every T1 item 11 analog group, because those reports ran against a deck
that klt `0.10.4.dev57` does not ship (`sha256:715dfae1...`; the shipped
deck is `sha256:bcfa8067...`). `../20261210-414bbb4/` stays where it is,
unedited, and still supersedes the in-place set `../../<cell>.json`
(deck `sha256:b2634caf...`). Produced by

```
python3 layout/run_erc.py --config layout/example_config.json --out layout/erc/records/20261215-247f00a
```

on the clean tree of `247f00a`, klt `0.10.4.dev57+gc10ca4b5f898` (git
`c10ca4b5f898b7099cb84bd788d2a25292dce632`, KLayout `0.30.14`), from a
throwaway venv (never a host install). Runner exit status 0. The paired
LVS half is `../../../lvs/records/20261215-247f00a/`, whose `RECORD.md`
quotes the pre-run drift; both saw one deck, the one
`../../../drc/records/20261215-247f00a/` names.

## Why this record exists

Issue #415, for the reason the DRC and LVS records above give:
`pins.tools.klt` has to leave `0.10.1.dev1514`, and since #393
`layout/tests/test_run_erc.py` asserts every cited ERC report is the pinned
build's, on the deck the cited LVS report ran on. Measured on `247f00a`
before this re-run, with the target build:

```
$ klt erc --check layout/erc/records/20261210-414bbb4/sg13g2_inv_1.json   # same on the other 3 cells and both controls
report: layout/erc/records/20261210-414bbb4/sg13g2_inv_1.json
status: drifted
  [OK] provenance.input.content_hash
  [OK] provenance.spec.content_hash
  [DRIFTED] provenance.deck.content_hash
      expected: sha256:715dfae188f8c4ced9340241da689d3c23066afb8af4a502a8eed5f57a5492c7
      actual:   sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208
  [DRIFT] provenance.klt_version: 0.10.1.dev1514+g361873286a7c (report) vs 0.10.4.dev57+gc10ca4b5f898 (current)
(exit 3)
```

Both input rows are `[OK]`. Under that build `python3 layout/run_erc.py
--config layout/example_config.json --check`, with the pointer still on
`20261210-414bbb4`, exited 1 with all six reports (`4 cells + 2 controls`)
reported as `klt erc --check exit 3`.

## Result (quoted from the reports)

| report | `erc_status` | findings |
|---|---|---|
| `sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4`, `sg13g2_nand2_1` | `clean` | 0 |
| `controls/missing-tie-nwell-inv1` | `violations` | shows `erc.missing_tie` (`VDD`, `nwell_tap`) |
| `controls/missing-tie-substrate-inv1` | `violations` | shows `erc.missing_tie` (`VSS`, `substrate_tap`) |

| Field | Value (all six reports) |
|---|---|
| `provenance.deck` | `name: sg13g2`, `content_hash: sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208`, `released: false` |
| `provenance.klt_version` / `klt_git_commit` | `0.10.4.dev57+gc10ca4b5f898` / `c10ca4b5f898b7099cb84bd788d2a25292dce632` |
| `provenance.klayout_version` | `0.30.14` |
| `provenance.spec.content_hash` | `sha256:f7a23a9f8de30b047b087c3d914a012b8bcb393248ba6ea5d0ca59355211fd6b` (the committed `layout/erc-spec.json`) |

Each cell reports exactly `VDD` and `VSS` with one island each, an empty
`erc_coverage.skipped`, and both ties in `erc_coverage.checked`
(`erc.missing_tie:["nwell_tap"]`, `erc.missing_tie:["substrate_tap"]`). Each
report's `provenance.input.content_hash` is the committed GDS hash the
superseded report graded (e.g. `sg13g2_inv_1`: `e5942af4...`; the two
controls `6e97152c...` and `9c7db937...`), so the item 11 manifest pins
still speak about the same layout bytes.

The reports are the superseded record's reports in every field but
`provenance`: compared report by report with `../20261210-414bbb4/`,
nothing else differs -- not the verdicts, the nets, the coverage or the
controls' findings. The controls still fail as designed, so the spec can
still fail.

**Not a released deck.** `provenance.deck.released` is `false`. `klt
signoff` grades on status and inputs, not release, so the item stays
`[MET]`; this is the caveat that grade does not carry.

## Verification

All from the repository root on klt `0.10.4.dev57+gc10ca4b5f898`:

| Command | Result |
|---|---|
| `klt erc --check layout/erc/records/20261215-247f00a/<cell>.json` (4 cells, 2 controls) | `status: match`; input, spec and deck rows `[OK]`; exit 0 |
| `python3 layout/run_erc.py --config layout/example_config.json --out layout/erc/records/20261215-247f00a --check` | exit 0 |
| `klt erc --check layout/erc/records/20261210-414bbb4/<cell>.json` (the superseded record) | `status: drifted`, exit 3, on the deck row alone |

## Reproduce

From the repository root, with that build's `bin` first on `PATH`:

```sh
uv venv /tmp/erc-verify
uv pip install --python /tmp/erc-verify/bin/python \
  'klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@c10ca4b5f898b7099cb84bd788d2a25292dce632'
PATH=/tmp/erc-verify/bin:$PATH \
  python3 layout/run_erc.py --config layout/example_config.json \
  --out layout/erc/records/<date>-<sha>
```

A new record is adopted by writing its directory into
`layout/erc/current-record` and re-pointing the ERC half of
`evidence["11.analog"]` in `manifests/sg13g2-stdcells.json` at it;
`layout/tests/test_run_erc.py` checks that the manifest and the pointer
agree, and that every report here is the pinned build's, on the cited LVS
report's deck.
