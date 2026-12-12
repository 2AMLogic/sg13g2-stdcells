# Fresh `flow/run.sh` record whose LVS / ERC / DRC citations name committed inputs (issue #393; T1 items 4 and 11 digital)

Append-only: a new full run of `flow/run.sh`, run on `a2ba5ec` with klt
`0.10.1.dev1514+g361873286a7c` (throwaway venv, `[functional-verification]`
extra) and `PDK_ROOT=~/share/pdk`. It edits no earlier record. Its `lvs.json`
supersedes `../20261104-df96543/lvs.json` as the T1 item 4 digital citation, and
its `erc.json`, `lvs.json` and `place-and-route.json` supersede the
`../20261203-9b914d4/` trio as the T1 item 11 digital group. No ETH Zurich /
EZ130 figure appears here.

## Why

The superseded reports could not be re-derived. `20261104-df96543/lvs.json` had
no `provenance.deck` and named paths not in the tree (`klt lvs --check`:
`unverifiable`, exit 4). `20261203-9b914d4/erc.json` drifted on the deck row
(`sha256:9ba87a3f...` recorded vs shipped `sha256:715dfae1...`) and named
gitignored `.klt/` scratch as its input.

The cause of the scratch inputs was `flow/run.sh`: it extracted, LVS'd and
ERC'd the P&R output where it was written. It now copies the routed GDS and
Verilog into the record first and runs extract, LVS, ERC and DRC on the copies
from the repository root, so each report names a repo-relative committed path
(`add8.gate.spice` joins the record). With `GDS_HASH_ONLY=1` the citations name
scratch again, as before.

## Result and verification

| report | result |
|---|---|
| `lvs.json` | `status: match`, `error_count: 0` |
| `erc.json` | `erc_status: clean`, 0 findings |
| `drc.json` | `klt drc --check`: `match` |

From the repository root, `klt lvs --check`, `klt erc --check` and
`klt drc --check` on this record's reports are all `match` (layout, reference,
spec and deck rows `[OK]`). The run's own gates held (`check-evidence.sh`).
The deck is unreleased (`provenance.deck.released: false`).
Items 3, 5 and 7 digital still cite their own records; this one is not
re-pointed for them.
