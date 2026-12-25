# views

Generated Liberty views, one per library and characterization corner. The view name is
derived from the corner's supply/temperature pairing in
`sim.harness.corners.CHAR_CORNER_PVT` (`sim.characterize.request.library_view_name`):
`sg13g2_stdcells_<corner>_<supply>v_<temp>c`, with negative temperatures
spelling `m` for minus — so TT/1.20 V/25 C is `sg13g2_stdcells_tt_1p20v_25c.lib`
and FF/1.32 V/-40 C is `sg13g2_stdcells_ff_1p32v_m40c.lib`. LEF abstracts are
future work (ROADMAP.md).

## Liberty: `sg13g2_stdcells_tt_1p20v_25c.lib`

NLDM Liberty at TT / 1.20 V / 25 C for the cells in `layout/example_config.json`
(spec row 9), emitted by `klt characterize`. Do not edit it by hand; regenerate:

```
python3 -m sim.characterize --pdk-dir <ihp-sg13g2 dir>
```

The command regenerates each cell's SPICE with `design/gen_netlists.py` from the
same config, runs one `cells`-form `klt characterize` request (a single corner,
so it runs locally), rewrites the `.lib` and its `.lib.provenance` sidecar
(klt version, repo commit, corner, config path and SHA-256, the IHP-Open-PDK
commit the `--pdk-dir` checkout was at, evidence record id), and appends a
record under `sim/characterize/records/`. Combinational arcs only. The
`--pdk-dir` must be a clean IHP-Open-PDK git checkout — the run refuses
otherwise, and how to make one at the pinned commit is in the root README
("Reproducing the characterization").

The committed four-cell view used klt's default 2 ns settling window.
The shared request now specifies 3 ns for both libraries because the
heaviest load on `sg13g2_a221oi_1` exceeded klt's 1.8 ns safety limit.
Regenerating the four-cell view uses that longer window and can change
the measured values. Use the shared settings for both benchmark legs.

## Matched add8 baseline

[`sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib`](sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib)
is a restricted TT view of the PDK cells for the benchmark in
[spec 0001](../spec/0001-target-specification.md). It covers the 12 types in
the original `add8` maps, `sg13g2_inv_1` for ABC inversion and `sg13g2_buf_4`
for the default driver. ABC failed without the inverter in a trial with the
PDK tables. This restriction limits the mapper's choices.

The [config](../sim/characterize/baseline.json) pins the signal pins,
functions and areas from the PDK's `sg13g2_stdcell_typ_1p20V_25C.lib`.
The runner verifies them against that file before characterizing the
shared schematic `sg13g2_stdcell.spice` with the same models, options and
5×5 grid as the four-cell request. The [sidecar](sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib.provenance)
names the [append-only record](../sim/characterize/records/20261225-182208-26ff124.md). It includes
the mapped counts and a separate comparison with PDK delays at 0.1 ns and
1 fF. Only the re-characterized view supplies the benchmark baseline.

From the repository root, use the [pinned checkout](../README.md#reproducing-the-characterization)
and the same klt revision as the four-cell view. The default backend for
`--baseline` is batch. Set `PDK_ROOT` to the parent of `ihp-sg13g2` and
configure the klt batch fleet. For the single TT run on a host with the
compiled PSP103 model, `--backend local` uses that checkout directly.
Both paths need Yosys with ABC for synthesis and equivalence.

```sh
python3 -m sim.characterize --baseline --pdk-dir "$PDK_ROOT/ihp-sg13g2"
python3 -m sim.characterize.check_library --baseline
```

The runner uses [the flow request](../flow/request-synth.json) with an
isolated `--pdk-root` containing only a link to the staged view under its
own corner name. It runs `klt synthesize --verify-equivalence` and checks
the reported Liberty digest, all mapped types and the equivalence verdict before
publishing. The 10 ns target, `sg13g2_buf_4` driver and 6 fF load describe
this mapping check. Both legs of the future benchmark need matching
constraints. Rows 10–12 remain unmeasured.
