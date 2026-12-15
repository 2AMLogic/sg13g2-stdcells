# item7 — T1 item 7 analog post-layout evidence (`klt pex`)

`klt pex` runs that grade **T1 item 7 [analog]** (post-layout verification) on
the four committed cells (`sg13g2_inv_1`, `sg13g2_inv_2`, `sg13g2_inv_4`,
`sg13g2_nand2_1`). Per cell, `klt pex` extracts the committed GDS
(`layout/gds/<cell>.gds`) to a lumped-RC parasitic-annotated netlist and re-runs
that cell's two item-5 `klt sim` testbenches -- `timing`, then `function` --
once on the extracted netlist and once on the schematic, per corner, and
reports the per-row schematic-vs-extracted delta. The limits are the
testbenches' own: the committed Liberty view +/- 2 % (`sim/item5/README.md`).
Nothing here edits the spec or relaxes a bound.

## Running it

```
PDK_ROOT=<IHP-Open-PDK root> python3 -m sim.item7 --item5-record 20261214-054632-512b1b4
python3 -m unittest sim.item7.tests.test_request      # pure builders, no tools
```

- `--item5-record <id>` (required) selects an **existing** Item 5 record,
  `sim/item5/records/<id>/`: each cell is paired with `<cell>.timing.request.json`
  and `<cell>.function.request.json` from that one record, re-run unmodified.
  The runner refuses a record whose request is not the cell's own testbench
  (its deck must `.include` `layout/lvs/netlists/<cell>.spice`) before klt is
  ever run.
- `--pdk-root <dir>` (or `$PDK_ROOT`) is the IHP-Open-PDK root, the directory
  holding `ihp-sg13g2/`. It is passed through as `--pdk-root`, so the PDK the
  extraction consumed is recorded in every envelope.
- `--backend local|batch` (default `local`, the committed record's backend).
  A batch submit waits for fleet capacity (`--wait-for-capacity 600`), per the
  host rule; `klt` rejects that flag on the local backend.

Pin order declared to extraction follows the config, never retyped: inputs in
`layout/example_config.json` order, sorted outputs, then the `process` block's
`vdd_net` and `vss_net` -- `A,Y,VDD,VSS` for the inverters, `A,B,Y,VDD,VSS`
for the NAND. The full command is derived in `request.py` (pure, no klt, no
filesystem) and pinned by `tests/test_request.py` argument for argument
against the command `records/20261214-054847-d1adf7e.md` documents.

## Records

One record per invocation, append-only: `sim/item7/records/<id>/` holds each
cell's `.extracted.spice` and `klt pex` envelope (`.pex.report.json`) exactly
as klt emitted them, and `<id>.md` summarises the run -- per cell `pass /
fail / error`, schematic-side limit failures, body bias, the failing-row delta
range, the device-model comparison, and the manifest citation block
(`evidence."7.analog"`: one `{file, content_hash}` per envelope, pinning
`provenance.input.content_hash`).

A fresh record id is claimed before klt runs, and an id that is already taken
-- its directory or its summary -- is refused, never reused. `klt pex` also
writes its scratch (the re-pointed extracted-side requests and testbenches)
under `layout/gds/.klt/pex/`; that is not evidence and is not committed.

**A graded failure is recorded, not discarded.** Unlike `sim/item5`, whose
runners commit nothing unless every measurement passes, the post-layout
parasitic delta is a finding to keep: T1 #7 [analog] stands at `[UNMET]
reason: check_failed` (operator ruling #275), and the record is where the
failing rows live. Only a run in which klt itself failed and wrote no
envelope raises; that is detected per cell after all inputs are validated, so
a bad Item 5 record or a missing GDS claims no record at all.

## Where it stands

The current record is `records/20261214-054847-d1adf7e.md`, re-run against
the re-characterized Liberty view (`20261214-054421-c0c15e3`) and the item 5
record `20261214-054632-512b1b4`. **All four cells grade, none passes.**
Schematic-side limit failures are `0` on every cell (down from 44 on `inv_2`
and 45 on `inv_4`, which were the stale pre-fold Liberty view, not the cells);
what remains is the post-layout parasitic delta at light to medium loads --
`inv_1` 25, `inv_2` 41, `inv_4` 62 and `nand2_1` 29 failing rows of 152, 152,
152 and 304. The record lists every one.
