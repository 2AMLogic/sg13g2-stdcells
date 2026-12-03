# SDF-annotated post-route regression (issue #176; T1 digital item 7)

Append-only: a new record; no earlier record is edited. Produced by
`flow/run.sh` on `d0b7a0a`, stock `sg13g2_stdcell`, `klt
0.10.1.dev15+gc883ff3fa255`, KLayout 0.30.13, Yosys 0.67+post, OpenROAD
`26Q3-1510-g6cb3f2b704`, Icarus 13.0 / cocotb 2.0.1, IHP-Open-PDK
`fetched:0.3.0` (`PDK_ROOT=~/share/pdk`). No ETH Zurich / EZ130 figure appears
here, and this is not a result for this library's own cells.

## What this record is

The post-layout check of the digital partition: the exhaustive
`verification/test_add8.py` bench (2^17 = 131072 `a`/`b`/`cin` cases), the
same file the RTL cold start runs, re-run on the **routed gate-level
netlist** with the **post-route SDF** back-annotated. `request-par.json` now
sets `post_route_spef` and `post_route_sdf`, so one OpenSTA session reads the
SPEF extracted from the routed GDS and writes the SDF; the netlist is that
run's `write_verilog`. One layout, one netlist, one delay file.

| Artifact | Role |
|---|---|
| `add8.routed.sdf` | The post-route SDF, `write_sdf -divider . -include_typ` after `read_spef` (TT / 1.20 V / 25 C, the flow's own `pdk.corner`), `(TIMESCALE 1ns)` |
| `add8.routed.v` | The routed gate-level netlist the SDF was written for (39 instances, 12 cell types) |
| `request-fv-sdf.json` | The annotated `klt functional-verification` request, committed beside the two inputs it names; `pdk` block resolves the `sg13g2_stdcell` models from the install |
| `functional-verification-sdf.json` | **The item 7 citation.** `status: pass`, `environment.sdf.annotated: true` |
| `request-fv-sdf.settle-1ns.json`, `functional-verification-sdf.settle-1ns.json` | Negative control: the same request at the bench's 1 ns default. **Fails** |
| `request-fv-sdf.settle-1p1ns.json`, `functional-verification-sdf.settle-1p1ns.json` | Boundary control: the same request at 1.1 ns. Passes |
| `add8.routed.def`, `add8.routed.gds`, `sta.json`, `functional-verification.json`, `add8_synth.v`, `synthesize.json`, `place-and-route.json`, `extract.json`, `lvs.json`, `erc.json`, `drc.json` | The full flow baseline, re-run unchanged (`../20261124-32b1130/RECORD.md`) |

## Checking the recorded inputs

From this directory, with `PDK_ROOT` set to the directory containing
`ihp-sg13g2`, run the offline input check.

```sh
klt functional-verification request-fv-sdf.json \
  --check functional-verification-sdf.json --pdk-root "$PDK_ROOT" --format json
```

For the controls, insert `.settle-1ns` or `.settle-1p1ns` before `.json` in
both filenames. For each report, verify that the four `checks` entries for
`provenance.request_sha256`, `environment.sources[0].sha256` (PDK cell model),
`environment.sources[1].sha256` (routed netlist) and `provenance.sdf_sha256`
all have `match: true`. A mismatch on any of these identifies input drift.

The remaining entry, `provenance.input.content_hash`, combines the two source
hashes in absolute-path order in klt `c883ff3`. All three reports gave the
same result for each layout with identical input files.

| Resolved cell-model path sorts | Overall `--check` result | Actual aggregate SHA-256 |
|---|---|---|
| After the routed netlist (recorded order) | `match`, exit 0 | `e1060a62…` |
| Before the routed netlist | `drifted`, exit 3, only the aggregate differs | `d23451d4…` |

## Result

| Run | `ADD8_SETTLE_NS` | Status | Cases | Sim time (ns) |
|---|---|---|---|---|
| `functional-verification-sdf.json` | 2 | **pass** | 2^17, one `exhaustive` test | 262144 |
| `.settle-1p1ns.json` | 1.1 | pass | 2^17 | 144179.2 |
| `.settle-1ns.json` | 1 (default) | **fail** at case 383 | stopped at `1+126+0` | 383 |

The report names no host path: both inputs are `scope: "repo"` under this
directory, and the PDK model is `scope: "external"` with `path: null` and
`sha256: 9c91c5311e0b…280f8`, the digest of the install's
`libs.ref/sg13g2_stdcell/verilog/sg13g2_stdcell.v`. The RTL run
(`functional-verification.json`, default 1 ns, 131072 ns) is unchanged.

## What the annotation applied, and what it did not

`environment.sdf.annotated` is `true` and `partial` is `true`. The second
flag is the honest half, and it is quoted here rather than left in the JSON:

- **Cell delays.** The SDF has 173 `IOPATH` entries. The 90 unconditional
  ones are annotated. The 83 `COND`-wrapped (state-dependent) ones are removed
  before annotation and counted as `iopath_cond_expression` (Icarus rejects an
  operator-expression `COND` as malformed, which would abort the whole
  annotation). Every dropped
  arc has a kept unconditional twin for the same instance and port pair, and
  comparing the two (typ delays) says exactly what the run is missing: on
  `sg13g2_xor2_1` and `sg13g2_xnor2_1` (24 arcs, the adder's core) the
  dropped arc is up to **0.037 ns slower** than the kept one, so a simulated
  xor/xnor transition can be optimistic by that much per arc; on
  `sg13g2_a21oi_1` and `sg13g2_a221oi_1` (24 arcs) it is up to 0.041 ns
  faster, so the simulation is conservative there; the remaining 35 equal the
  kept arc. Side-check, a single-cell Icarus probe that is not committed: an
  SDF carrying only those `COND` arcs produced no delay and no diagnostic on
  `sg13g2_xor2_1`, so they are arcs Icarus could not have applied.
- **Wire delays.** All 99 `INTERCONNECT` entries are `0.000` ns. 40 are
  removed as `zero_delay_bus_port_source_interconnect` (an Icarus
  intermodpath workaround, timing-neutral because the entries are zero); the
  other 59 are annotated at zero. That zero is physical, not a failed
  annotation: the SPEF carries the 57 signal nets at 0.07–4.1 fF and
  0.02–7 Ω (VDD/VSS, 25–26 fF, are not timed), an RC of a few femtoseconds
  against the SDF's 1 ps resolution, and the OpenSTA session read it with
  `design_nets_annotated` 59 / 59 and no warning.
- **Timing checks.** The SDF has no `TIMINGCHECK` section (combinational
  cells only), so none were dropped.

The settle interval below is therefore sized on the STA figure, which does
carry the state-dependent arcs, and not on the simulation's own delays.

## Settle interval: the figure and its source

The bench samples each output `ADD8_SETTLE_NS` after the stimulus. At the 1 ns
default the annotated run fails at case 383, `1+126+0: got 255, expected 127`
(`.settle-1ns.json`). That case is a sampling artifact, not a logic fault:
the inputs move from `1 + 125` to `1 + 126`, so `b` goes 0x7D → 0x7E and bits
0 and 1 change together; under real delay the netlist briefly sees `b = 0x7F`,
`1 + 0x7F = 0x80` sends a carry up all eight bits, and at 1 ns bit 7 has not
fallen while bits 6..0 have risen -- 0xFF.

The figure is this record's own `sta.json`, which now carries the worst
path's per-stage table (`request-sta.json` sets `report_path_stages`).
`corners[].worst_setup_path.stages`, an `output_setup` check from `a[0]` to
`sum[7]`:

| Corner | Arrival at `sum[7]` | Input delay | Combinational path |
|---|---|---|---|
| `typ_1p20V_25C` (TT, the SDF's corner) | 3.086284 ns | 2.0 ns | **1.086284 ns** |
| `fast_1p32V_m40C` (FF) | 2.714867 ns | 2.0 ns | 0.714867 ns |
| `slow_1p08V_125C` (SS) | 3.695303 ns | 2.0 ns | **1.695303 ns** |

The TT path, 9 cells: `or2_1` 0.101794, `a21oi_1` 0.118936, `o21ai_1` 0.119650,
`a21oi_1` 0.127937, `o21ai_1` 0.135469, `a221oi_1` 0.183741, `nor3_1`
0.079694, `a21oi_1` 0.113361, `xnor2_1` 0.105703 ns.

**The interval is 2 ns**: the smallest whole-ns interval above the slowest
corner's figure (SS 1.695303 ns), and 1.84x the TT figure the SDF carries. It
is not a long wait that hides anything: the same request passes at 1.1 ns
(`.settle-1p1ns.json`) and fails at 1.0 ns, so the simulated boundary falls
where the STA figure says it does. A longer interval cannot mask a logic
mismatch -- a wrong netlist fails at every interval.

## STA results (quoted from `sta.json` `corners[]`)

| Corner | timing_status | setup WNS (ns) | hold WNS (ns) | fmax (MHz) |
|---|---|---|---|---|
| `typ_1p20V_25C` (TT) | constrained | 4.91372 | 4.03743 | 196.607 |
| `fast_1p32V_m40C` (FF) | constrained | 5.28513 | 4.02772 | 212.095 |
| `slow_1p08V_125C` (SS) | constrained | 4.3047 | 4.05772 | 175.583 |

Identical to `../20261124-32b1130/` and `../20261121-be3a384/`, corner for
corner: same constraints (`clk` 10.0 ns, 2.0 ns input/output delays), same
geometry. The P&R envelope's own `spef_sta.timing_status` is `unconstrained`
(`clk` drives nothing there), which is why the figure is taken from this
standalone run.

## Reproducibility

- `add8.routed.gds` sha256 `3a3336d6ce0bf0383fad65c3ad885f68a3cbbd83fde0971721a5daea61f2f1fd`,
  `add8.routed.def` `3c692108ddda21013a3e4c69cc219b41516a7367c000a79601f2825de7d7aa68`,
  `add8.routed.v` `6da47c0f69e87dc9788a2aef718830ce2895c623c32df122511b91d3e7f52949`
  -- all three byte-identical to `../20261124-32b1130/` and
  `../20261121-be3a384/`: enabling SPEF/SDF export moved no geometry and no
  netlist. The DEF hash is the `5.digital` STA pin.
- `add8.routed.sdf` sha256
  `19b363438c853c05070d2158104785d5f75bac47606178744880902a3e1ab12c`, equal
  to the report's `environment.sdf.file.sha256` and `provenance.sdf_sha256`.
  The file embeds its write `DATE`, so the hash is per-run; the delays come
  from the same liberty and the same SPEF geometry as every run of this
  request.
- `add8_synth.v` differs from `../20261124-32b1130/` in its first line only,
  the Yosys build banner (`GNU` for `Clang /usr/bin/c++` builds of the same
  Yosys commit `b8e7da6f40`), and is byte-identical to
  `../20261104-df96543/add8_synth.v`. The routed netlist is identical either
  way.

## Gates

`flow/run.sh` ends in `flow/check-evidence.sh` (seven-argument form); all six
gates hold on this record: `power.pdn: true`, LVS `match`/`match`, ERC 0
findings / one island per supply, every STA corner constrained with complete
`constraint_completeness` and non-negative setup and hold slack, a passing
exhaustive RTL FV run, and a passing SDF-annotated FV run whose
`environment.sdf.annotated` is the JSON boolean `true`.
