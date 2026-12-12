# `klt erc` re-run of the four committed cells on the deck klt `0.10.1.dev1514` ships (issue #393; T1 item 11 analog)

Append-only: this record re-runs `klt erc` (with `--pdk`, so substrate
continuity is evaluated) on the GDS committed under `layout/gds/` against
`layout/erc-spec.json`, plus the two negative-control streams under
`layout/erc/controls/`. It edits no earlier report. The four cell reports here
supersede the in-place set `../../<cell>.json` as the ERC half of every T1
item 11 analog group, because those reports ran against a deck that current
klt builds do not ship (`sha256:b2634caf...`; the shipped deck is
`sha256:715dfae1...`). The in-place reports stay where they are, unedited.
Produced by `layout/run_erc.py --out layout/erc/records/20261210-414bbb4` on
klt `0.10.1.dev1514+g361873286a7c` from a throwaway venv (never a host
install). The paired LVS half is `../../../lvs/records/20261210-414bbb4/`,
whose `RECORD.md` quotes the pre-run drift and the deck diff; they saw one deck.

## Result (quoted from the reports)

| report | `erc_status` | findings |
|---|---|---|
| `sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4`, `sg13g2_nand2_1` | `clean` | 0 |
| `controls/missing-tie-nwell-inv1` | `violations` | shows `erc.missing_tie` |
| `controls/missing-tie-substrate-inv1` | `violations` | shows `erc.missing_tie` |

The verdicts are the in-place set's verdicts. Each report's
`provenance.input.content_hash` is the committed GDS hash the in-place report
graded (e.g. `sg13g2_inv_1`: `e5942af4...`), so the item 11 manifest pins
still speak about the same layout bytes. The controls still fail as designed,
so the spec can still fail.

## Verification

`python3 layout/run_erc.py --config layout/example_config.json --check` exits 0
(it was exit 1 on the in-place set); `klt erc --check` on each report is
`match`. `klt erc --check` on the in-place reports stays `drifted` on the deck
row alone.

Not a released deck: `provenance.deck.released` is `false`. `klt signoff` grades
on status and inputs, not release, so the item stays `[MET]`; this is the
caveat that grade does not carry.
