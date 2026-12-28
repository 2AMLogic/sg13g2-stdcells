# Pin-access smoke run on `views/sg13g2_stdcells.lef` (issue #510)

**Status: `pass`.** Produced by `flow/lef-smoke/run.sh`; every figure below
is in `lef-smoke.json`, every line of the session in `lef-smoke.openroad.txt`.
Append-only: a later run gets a new `records/<id>/`; it does not edit this one.

OpenROAD `26Q3-1510-g6cb3f2b704` (image `openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b`), IHP-Open-PDK `ihp-sg13g2` `0.3.0`
(store `b3943b5757f106b62bf54d3477f76e4ea6deed9ff3e9772dab598e03b9f4b863`), technology LEF `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080` read unmodified, cell LEF
`977e9505139335d4d6300b7b1bc4637ffce62a4f98edee32961dd75c088cb7d7`, Liberty `cfbcc5d13d870534f9ddfd09a6a2d8f5eeb237d54f5afb9f4f3f09a06391d376`, netlist `ce1db86033370d53d1e8c8ad88f6cf9b1906d5004bcb6b4b885bf5e56535ed03`.
Run on `c4e1012` (+ the issue-510 working tree).

| Quantity | Value | Where it comes from |
|---|---|---|
| Track setup | 0.42 um on Metal1-Metal5, X and Y, all at the site pitch: yes | `TRACKS` of `lef-smoke.def` against the LEF `SITE` width |
| Placement | 16 instances, 0.810 utilisation, legal | `check_placement`; IFP-0104 |
| Signal pins / pins without an access point | 36 / 0 | `pin_access`: `#stdCellPinCnt`, `#stdCellPinNoAp` |
| Valid access points (via / planar) | 38 / 0 | `pin_access`: `#stdCellValidViaAp`, `#stdCellValidPlanarAp` |
| Routed | 1 | `design_is_routed` after `detailed_route` |
| Detailed-router violations | 0 (DRT-0199 count) / 0 in `lef-smoke.drc.rpt` | `detailed_route_num_drvs`; `-output_drc` |
| Wire length | 182 | detailed router summary |

The 0.42 um grid is built in `smoke.tcl` from the LEF site width before
`make_tracks`: the stock tech LEF pitches the vertical Metal2 and Metal4 at
0.48 um. This exercises pin access on the shipped geometry and is not a
foundry DRC signoff (no `klt drc`, no LVS) and not a benchmark result.
