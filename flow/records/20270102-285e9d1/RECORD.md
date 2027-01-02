# add8 routed on the row-setback LEF, with a power grid (issue #588)

**Routing verdict: `pass`.** DRC, LVS and ERC are reported separately below.
Produced by `flow/add8-route/run.py` on `285e9d1`; the figures are
in `route.json`. Append-only: a later run gets a new `records/<id>/`.

```
PDK_ROOT=<dir containing ihp-sg13g2> python3 flow/add8-route/run.py --views row-setback --record <new id>
```

Input netlist: the own leg of [`../20261231-b7c841a`](../20261231-b7c841a/RECORD.md),
85 instances: sg13g2_a21oi_1 x8, sg13g2_inv_1 x24, sg13g2_nand2_1 x30, sg13g2_nor2_1 x19, sg13g2_o21ai_1 x4.
OpenROAD `26Q3-1510-g6cb3f2b704`, KLayout 0.30.12, `klt 0.10.19.dev249+g47697c8a266a`,
IHP-Open-PDK `ihp-sg13g2` `0.3.0` (store `b3943b5757f106b62bf54d3477f76e4ea6deed9ff3e9772dab598e03b9f4b863`).

## Masters and views

The masters are the five verified by [issue #571](../../../layout/row-setback/RECORD.md),
frozen in `flow/add8-route/inputs/row-setback/` with their LEF. The floorplan of
`route.tcl` is unchanged from record `20261231-7bfb3d2`: die 40.74 x 41.16 um,
core 36.54 x 33.60 um; `o21ai_1` is 0.84 um wider, so utilisation rises.
One router setting differs: `pin_access` takes OpenROAD's default number of
access points instead of `-min_access_points 1`, which finds no valid access
pattern for `nand2_1` on these masters (`DRT-0085`).
**Timing data is retained, not measured:** the Liberty's tables are those of the
tie-column view (characterized on the earlier drawings); only cell `area` is
new. The placer and router read it, but no timing figure here follows from it.

## Place and route

| Quantity | Value | Source |
|---|---|---|
| Placed instances | 85 | `ROUTE instances` in the log; DEF `COMPONENTS` |
| Instance names and masters equal the recorded netlist | True | `add8.placed.def` against the recorded `add8.v` |
| Rows occupied / in floorplan | 10 / 10 | DEF `ROW` and component y |
| Placement legal | True | `check_placement` |
| Core area (um2) | 1227.744 | OpenDB core rectangle |
| Die area (um2) | 1676.8584 | OpenDB die rectangle |
| Instance area (um2) | 942.6816 | sum of LEF master width x height |
| Instance / core area | 0.7678 | the two rows above |
| Standard-cell pins / without access point | 243 / 0 | the detailed router's pin access: `#stdCellPinCnt`, `#stdCellPinNoAp` |
| Without access point in the explicit `pin_access` stage | 0 | `#stdCellPinNoAp` |
| Signal nets / unrouted | 102 / 0 | non-supply nets with two or more terminals; those without a wire (`route.tcl`) |
| Detail routing completed | True | `DRT-0198` |
| Final detailed-router violations | 0 (count) / 0 (report) | `detailed_route_num_drvs`; `route.drc.rpt` |
| Routed wirelength (um) | 1563.0 | last `Total wire length` in the log |

Orientations: {'FS': 43, 'N': 42}. Gaps between horizontal
neighbours, in 0.42 um sites (gap: pairs): {'0': 45, '2': 6, '3': 5, '4': 6, '5': 3, '6': 6, '7': 2, '8': 1, '9': 1}.

## DRC on the streamed layout

`add8.gds` (sha256 `f819ef172fe131dedbce3dad15d1eb397953cc6b0ef2e0382fd82030623e679b`): routed DEF with each LEF macro replaced by its drawn row-setback cell; every LEF pin rectangle lies on that cell's Metal1.

| Deck | Result |
|---|---|
| curated `sg13g2` (`drc-curated.json`) | clean, 0 violations (none), 0 of them across a row boundary |
| PDK maximal (`drc-maximal.json`) | clean, 0 violations (none), 0 of them across a row boundary; negative control passed |

## Power grid

`global_connect`, then `pdngen`, after placement, so the placement does not depend
on the grid. Strap widths, spacings, pitches and offsets are those of IHP's LibreLane
config; the rail is this library's drawn 0.16 um, with 0.22 um pads under the via
stacks (`route.tcl` says why). Pads drawn on to a neighbouring finger of their own
net, to leave no notch: VDD 2, VSS 1.

| Net | `USE` in `SPECIALNETS` | Row rails | Shapes (vias not counted) |
|---|---|---|---|
| VDD | POWER | 5 x 0.16 um | Metal1 x7, Metal5 x5, TopMetal1 x1, TopMetal2 x1 |
| VSS | GROUND | 6 x 0.16 um | Metal1 x7, Metal5 x6, TopMetal1 x1, TopMetal2 x1 |

- Every row has one unbroken Metal1 VDD rail and one VSS rail over its whole width, so both cross every gap between cells.
- Instance supply pins not on the net of their name: 0. OpenROAD
  `check_power_grid` passed on both nets: True.
- **Support masters in the LEF: filler: none, tap: none, endcap: none.** The library has none, so none was placed and
  none was drawn by hand. The cells carry their own well and substrate ties.

## Gate-level LVS

`klt lvs` of the streamed layout against the frozen `add8.v`, each cell a black box
and each VDD / VSS pin expected on the net of its name.

| Layout | `status` | `power_connectivity.status` |
|---|---|---|
| `add8.gds` (`lvs.json`) | `match` | `match` |
| control: the no-grid stream of `20270101-9f0018d` (`no-grid-lvs.json`) | `match` | `mismatch` (standard-cell power/ground pin 'VDD' must reach net 'VDD' (options.power_connectivity.expected_nets) but 85 instance(s) reach a different net) |

## Supply ERC

`klt erc` with `erc-spec.json` (copied from `flow/add8-route/`). The spec has no
`well_boxes`: the substrate is the layout's own bounding box minus the n-wells drawn in it.
klt lists the substrate tie under `checked_by_well_assertion` for that subtraction.

| Layout | `erc_status` | Findings | Islands VDD / VSS | Ties |
|---|---|---|---|---|
| `add8.gds` (`erc.json`) | `clean` | none | 1 / 1 | nwell_tap checked, substrate_tap checked |
| control: no grid (`no-grid-erc.json`) | `violations` | erc.unconnected_net x2 | 11 / 14 | nwell_tap checked, substrate_tap checked |
| `sg13g2_a21oi_1` alone | `violations` | erc.missing_tie x1 | 1 / 1 | nwell_tap checked, substrate_tap checked |
| `sg13g2_inv_1` alone | `violations` | erc.missing_tie x1 | 1 / 1 | nwell_tap checked, substrate_tap checked |
| `sg13g2_nand2_1` alone | `violations` | erc.missing_tie x1 | 1 / 1 | nwell_tap checked, substrate_tap checked |
| `sg13g2_nor2_1` alone | `violations` | erc.missing_tie x1 | 1 / 1 | nwell_tap checked, substrate_tap checked |
| `sg13g2_o21ai_1` alone | `violations` | erc.missing_tie x1 | 1 / 1 | nwell_tap checked, substrate_tap checked |

**`erc.missing_tie` clears in this parent.** Each of the five masters alone reports it on VSS: its
n-well spans the cell, which cuts the strip above it off from the tapped substrate. In the routed
block both ties are checked and there is no finding. It is also absent from the same placement without
a grid: the placement clears it, where substrate continues around the n-wells, not the grid.
The stream has 40 separate n-well regions and 1 substrate region(s). ERC asks for one connected tap per
region, so it does not show that every cell's own substrate tap is connected.
This is about these five row-setback masters, not the 17 streams of `layout/tie-erc/`.
Report `status` with the PDK antenna rules, `add8.gds`: `clean`.

## Scope

- **No filler, tap, endcap or decap cell**: the gaps between cells hold the Metal1
  rails and nothing else. Metal density was not checked (the maximal deck's category
  list has no density rule); latch-up was checked only by that deck's `LU.*` rules.
- **Connectivity only.** No IR drop, electromigration or current limit was computed;
  one strap pair per direction is what fits this core, not a sized grid.
- The LVS treats each cell as a black box, so it does not see a route touching
  metal inside a cell. Each master has its own transistor-level LVS (issue #571).
- ERC joins a tap to its rail by overlap with Metal1, not through the contact.
- One netlist, one floorplan, one placement seed. It
  covers the cell pairs and offsets this placement exercises and no others.
- No parasitic extraction, post-route timing or power; no comparison with a
  baseline library. This is not a verdict on any row of spec 0001.

## Inputs (sha256)

| File | sha256 |
|---|---|
| `$PDK_ROOT/ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef` | `a12fecdead5721dc3bd14fb75bd0915c61afba064e38af8c7b69d59d9da05080` |
| `$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc` | `9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db` |
| `$PDK_ROOT/ihp-sg13g2/libs.tech/klayout/tech/sg13g2.map` | `7a359ddacd8f4517b5986e6cc46c436ba2232aaf6951f7d0f2849c920f338207` |
| `flow/add8-route/erc-spec.json` | `03328feafa23198e17030cb0638cd408ff493fa59905ee57c0243c746f16e8e6` |
| `flow/add8-route/inputs/row-setback/sg13g2_a21oi_1.gds` | `fec523967d6f4a5c9566a8708fa6ee490e4f0a86750f9ccf0365aa64db218cd6` |
| `flow/add8-route/inputs/row-setback/sg13g2_inv_1.gds` | `4ec84ff20cb63f2c9b9c0aaccd86a07e7b7729f6d63a8a3dd3247c02acc62722` |
| `flow/add8-route/inputs/row-setback/sg13g2_nand2_1.gds` | `77fc4491d3f12960f36233202c9c8f803757fb7f52e244dfb8c8fdfc8d9aa6fd` |
| `flow/add8-route/inputs/row-setback/sg13g2_nor2_1.gds` | `0d40b209a4714b21428dff4dd7103d5b06a30512eb0ae5c94d18786bddd74ebd` |
| `flow/add8-route/inputs/row-setback/sg13g2_o21ai_1.gds` | `f8b7ca242c631d76a19751a24c71213a46ef54990e48521772f79bbf480c7435` |
| `flow/add8-route/inputs/row-setback/sg13g2_stdcells_add8_setback.lef` | `7b4b2299c7c1fcc6edf6c81d5e82747fb3b32b24308d367b25528a76cebebef1` |
| `flow/add8-route/inputs/row-setback/sg13g2_stdcells_add8_setback_tt_1p20v_25c.lib` | `2bba98c852a1d74e1899ff35efc0c5a0173eb52e20a5955deb12113ca297a14a` |
| `flow/add8-route/inputs/row-setback/sg13g2_stdcells_add8_setback_tt_1p20v_25c.lib.provenance` | `ab21cbded4efaf3cbcdcf9a0c1e3fd03a21e9ee8d46bba274e664e0cff858b06` |
| `flow/add8-route/route.tcl` | `79adef63e247e0468c8b9a1d95ed9492cd363d458b221826261fa87afabc061e` |
| `flow/add8-route/run.py` | `c94da3329226a8a22b7cc9f949de7402d66dc6abc82a0cb62eb415ce9b37b687` |
| `flow/add8-route/setback_views.py` | `53757f2dfe6e31ac42b4e9cb8fbf1265e744c483c56dfe05f8f87e6967ce7dbf` |
| `flow/add8-route/stream.py` | `40b2f79b371ad567c8f3bd178b8574ed080e3c6eaab6a37274614a7bafdc81e2` |
| `flow/records/20261231-b7c841a/benchmark.json` | `915eafa58478b9ee7876f4190959aef6980a6c36a78020fdc44082b5489d505f` |
| `flow/records/20261231-b7c841a/own/add8.v` | `a2e21073400fdfab0ed35b1df57f5f6f84e49c28189a672bfe9cdad922ead45c` |
| `flow/records/20270101-9f0018d/add8.gds` | `3946f05579ab2b470e7688c43439af9065c9eb6afe04f64ab65327a43edba891` |
| `layout/pilot/drc/sg13g2_maximal.categories.txt` | `39d118cb6cca7dd57859a46c59c9d1fb9ca759d3ba3a72b3c25e136018769915` |
| `layout/row-setback/lvs/netlists/sg13g2_a21oi_1.spice` | `a495027b44a79a47f4a7b26905f1c6b1ed0e9635e863a5886a54699600910f4c` |
| `layout/row-setback/lvs/netlists/sg13g2_inv_1.spice` | `48b0c644a252f1159138327b96144649221c17f85a577ed9c6ed9b5ecd8da9b2` |
| `layout/row-setback/lvs/netlists/sg13g2_nand2_1.spice` | `ee86c3e268b5c7ce22e6b7284193233238962ecfd766327bf7af4eed5d96f23b` |
| `layout/row-setback/lvs/netlists/sg13g2_nor2_1.spice` | `0111e4a5f111fdef146a5752fcb1feabf1bcebe19dc9967eff99a70da7c13a5f` |
| `layout/row-setback/o21ai/lvs/netlists/sg13g2_o21ai_1.spice` | `5c64ee99c994c1b3ad96d04f52308d9debc18a1055fffb84c5ec6c250199d753` |
| `layout/tie/control/gds/sg13g2_a21oi_1.gds` | `bd10983d25cd36ba8e8eac0d90cb70e2e8c6f32972a13df5fbbee034fb02b464` |
| `layout/tie/drc/sg13g2_a21oi_1.maximal.request.json` | `ca946c83dbc5683970b89c30e6364f82cdf82567b61eadf5e0b49af29777969a` |
