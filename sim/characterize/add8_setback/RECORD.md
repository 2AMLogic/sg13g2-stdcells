# The routed row-setback masters, extracted and characterized (issue #589)

Append-only. Measurements: record
[`20270102-052513-ab3b347`](../records/20270102-052513-ab3b347.md). Paired values
and deltas for every arc and edge of the five cells:
[`comparison.md`](comparison.md). The view built from them:
`flow/add8-route/inputs/row-setback/`.

This supersedes the earlier tables of that view (in git at `4566616`), which were
the tie-column view's and not measured on these masters. The records they came from
(`20261231-013907-cfcfe2e`) and the route that read them
(`flow/records/20270101-9f0018d`) are unchanged.

## Method

The workflow of the tie-column view (`../add8_tie.py`): `klt extract --parasitics`
(lumped RC, each cell alone) of each GDS in `layout/row-setback/`, one ideal 0 V
source on the extraction's global substrate, then one `klt characterize` request on
the batch fleet at TT / 1.20 V / 25 C, with the same five slews, five loads and 3 ns
settling window.

| Step | Tool |
|---|---|
| Extraction | klt `0.10.16.dev180+g0710e2eb06af` |
| Characterization | klt `0.10.4.dev57+gc10ca4b5f898`, ngspice-47 |
| PDK | IHP-Open-PDK `5cccb161f7492697cfa52eb14dc03beb00bdca9e` (worker install `0.3.0`) |

Both klt builds are the ones behind the tie-column tables, and the module refuses any
other. This matters: klt `0.10.19.dev249+g47697c8a266a` extracts the unchanged
tie-column `inv_1` with 0.295 fF on input A where the pinned build gives 0.070 fF, so
mixing builds would have put a tool change into the comparison. With the pinned
build, re-extracting the five tie-column drawings reproduced the committed netlists
byte for byte. The workers ran the same ngspice binary (sha256 `8b94cdad49b3...`).

The first attempt stopped after four of the five jobs had run; the record comes from
a resumed run that reused those four and submitted the `nor2_1` job.

## Input hashes

| Cell | GDS sha256 (first 16) | Extracted netlist | Simulated netlist |
|---|---|---|---|
| `sg13g2_inv_1` | `4ec84ff20cb63f2c` | `500947e75e7101d5` | `33f3596e212c2188` |
| `sg13g2_nand2_1` | `77fc4491d3f12960` | `6a16152e8f73feb9` | `7ede2ce0ccbedc1c` |
| `sg13g2_nor2_1` | `0d40b209a4714b21` | `6030f3543edf3f37` | `036a3460d88d5ab2` |
| `sg13g2_a21oi_1` | `fec523967d6f4a5c` | `e2853b1dfeaebab8` | `a9a447393dd68bc3` |
| `sg13g2_o21ai_1` | `f8b7ca242c631d76` | `4763372b890df46c` | `6e05cfd622dd7db9` |

Full hashes, with the layout config, extraction report, testbench, worker report and
batch receipt of each cell, are in the record and the view's sidecar.

## Result

At 0.1 ns input slew and 0.01 pF load, row-setback minus tie-column. There is no pass
threshold.

* `inv_1`, `nand2_1`, `nor2_1`, `a21oi_1`: every delay and transition is lower, by at
  most 0.9 %; internal energy is lower by 0.3 to 3.5 %.
* `o21ai_1`: every delay and transition is higher. Delay rises 1.4 to 5.5 %,
  transition 0.6 to 4.9 %, internal energy 3.3 to 10.1 %. Average leakage is 3.9 % lower.

| `o21ai_1`, `C -> Y` | Unit | Edge | Tie-column | Row-setback | Delta |
|---|---|---|---:|---:|---:|
| delay | ns | rise | 0.115752 | 0.118438 | +0.002686 (+2.32 %) |
| delay | ns | fall | 0.0953031 | 0.100586 | +0.005283 (+5.54 %) |
| transition | ns | rise | 0.0900406 | 0.0905597 | +0.0005191 (+0.58 %) |
| transition | ns | fall | 0.0597142 | 0.0625608 | +0.002847 (+4.77 %) |

## The `o21ai_1` geometry change

Input C was one NMOS finger of 1000 nm and one PMOS finger of 800 nm; it is now two
of 500 nm and two of 400 nm. The gate pitch also went from 580 to 640 nm. No total
device width changed. From the two extracted netlists:

| `o21ai_1` | Tie-column | Row-setback |
|---|---:|---:|
| Fingers on C (NMOS, PMOS) | 1, 1 | 2, 2 |
| Wire capacitance on Y (fF) | 0.701 | 0.809 |
| Wire capacitance on the internal NMOS node (fF) | 0.286 | 0.475 |
| Wire capacitance on C (fF) | 0.065 | 0.102 |
| Source/drain area on Y (um2) | 1.110 | 1.362 |
| Source/drain perimeter on Y (um) | 8.65 | 10.68 |
| Source/drain area on the internal NMOS node (um2) | 0.825 | 0.915 |
| Source/drain perimeter on the internal NMOS node (um) | 6.55 | 7.66 |

Y and the internal node between C and the A/B pair carry more wire and junction
capacitance at the same drive width. That is the direction of the slower and
higher-energy arcs, and the C fall has to discharge both nodes. The finger split and
the pitch change were made together, and this run does not separate their shares, nor
does it isolate the cause of the lower leakage.

## What is not established

* Any other corner, the other row-setback cells, or coupling to neighbours and routing.
* Post-route timing or power of `add8`; the route was not repeated with this Liberty.
* A comparison with another library, or a verdict on any row of spec 0001.

## Reproduce

From the repository root, with the klt build of each step first on `PATH`
(`uvx --from "git+https://github.com/2AMLogic/klayout-tools@<commit>"`, commits
`0710e2eb06afb86177ea0d5fdff03da857c64a46` and
`c10ca4b5f898b7099cb84bd788d2a25292dce632`):

```sh
PDK_ROOT=<root> python3 -m sim.characterize.add8_setback extract
python3 -m sim.characterize.add8_setback characterize --pdk-dir <IHP-Open-PDK>/ihp-sg13g2
python3 flow/add8-route/setback_views.py
python3 flow/add8-route/setback_views.py --check   # tool-free; also in ./check-ci.sh views
```
