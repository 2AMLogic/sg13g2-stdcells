# `klt drc` of all four shipped cells on the curated `sg13g2` deck (issue #534; T1 item 3 analog)

Append-only: this record runs `klt drc` on the four GDS streams committed under
`layout/gds/` and edits no earlier report. Its four reports are the T1 #3
analog citation, one per cell of `layout/example_config.json`. They supersede
`../20261215-247f00a/sg13g2_inv_1.json` as that citation, because it was the
only cell cited. That record and the earlier in-place reports
(`../../<cell>.json`, `../../sg13g2_inv_1.20261210-8def458.json`) stay where
they are, unedited.

## Command

From the repository root, on the clean tree of `2304661`, for each of
`sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4` and `sg13g2_nand2_1`:

```
klt drc layout/gds/<cell>.gds --deck sg13g2 --format json > <cell>.json
```

on klt `0.10.4.dev57+gc10ca4b5f898` (git
`c10ca4b5f898b7099cb84bd788d2a25292dce632`, the build
`manifests/inventories/item9.analog.json` pins), KLayout `0.30.14`, from a
throwaway venv (never a host install):

```
uv venv v && VIRTUAL_ENV=$PWD/v uv pip install \
  "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@c10ca4b5f898b7099cb84bd788d2a25292dce632" \
  "klayout==0.30.14"
```

Each report is `klt drc`'s own stdout, unedited. No rule was selected with
`--rules` and no waiver was applied.

## Result

| cell | status | violations | `provenance.input.content_hash` |
|---|---|---|---|
| `sg13g2_inv_1` | clean | 0 | `sha256:e5942af4...` |
| `sg13g2_inv_2` | clean | 0 | `sha256:73f8d732...` |
| `sg13g2_inv_4` | clean | 0 | `sha256:9ef5817b...` |
| `sg13g2_nand2_1` | clean | 0 | `sha256:12f02067...` |

All four ran on deck `sha256:bcfa8067d9f73bdf8a5918df39d0209799a1b422e7191274f401bd5e8b01d208`,
the deck of the cited item 4 LVS and item 11 ERC reports
(`../../../{lvs,erc}/records/20261215-247f00a/`). A second run of each command
wrote byte-identical output, and `klt drc --check` on each report is `match`.

The deck is unreleased (`provenance.deck.released: false`) and curated: clean
here says nothing about the PDK's `sg13g2_maximal.drc`, on which these cells
are not clean (spec 0005 row 0005-R1).
