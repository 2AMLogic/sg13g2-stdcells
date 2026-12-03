# Work Plan

This backlog snapshot comes from GitHub labels. The [project roadmap](ROADMAP.md) describes the milestones and their rationale.

<!-- guide:plan-body:start -->
_Generated: 2026-12-03T04:58:46Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#121**: docs(spec): add decision record on attestation pin granularity (0002) *(held: champion ratification hold)*
- **#205**: spec: add proposed statistical delay row 0003-R1 with pilot klt yield mismatch campaign *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#171**: layout: gen_layouts.py cannot join two nets in the Metal1 channel of a 3.36 um / 0.42 um-pitch row (buf, folded nand2/nor2, and2)

## Important

`loom:important`; taken before unlabelled work.

- **#173**: T1 item 11 digital: declare well/substrate ties in flow/erc-spec.json, re-run the flow and re-cite
- **#349**: layout: retry strip pairing with a deeper break budget when the fewest-break pairing cannot route (places buf_2 and and2_1)

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#173**: T1 item 11 digital: declare well/substrate ties in flow/erc-spec.json, re-run the flow and re-cite
- **#176**: T1 item 7 digital: SDF-annotated klt functional-verification on the routed add8 netlist
- **#347**: layout: no strip pairing routes a four-finger output stage on the 3360 nm row (fx_buf_4)
- **#349**: layout: retry strip pairing with a deeper break budget when the fewest-break pairing cannot route (places buf_2 and and2_1)

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#110**: T1 item 10's hygiene envelope pins high-churn files, so every merge of main silently overstates the signoff count — open PR #121 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#59**: Collapse sim/harness/evidence.py to the one record kind in use and drop stale DRAFT corner markers
- **#69**: Write characterization records in one shape: drop the first-cell copy and per-cell run-level repeats in sim/characterize/runner.py
- **#171**: layout: gen_layouts.py cannot join two nets in the Metal1 channel of a 3.36 um / 0.42 um-pitch row (buf, folded nand2/nor2, and2)
- **#182**: T1 item 6 analog: propose a statistical spec row for the cells (decision record 0003) backed by a pilot klt yield campaign
- **#215**: Parse the Liberty evidence record once per freshness check
- **#223**: Share klt_version and BATCH_CAPACITY_WAIT_S between the item5 and characterize runners

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#121**: docs(spec): add decision record on attestation pin granularity (0002) — closes #110 *(held: champion ratification hold)*
- **#205**: spec: add proposed statistical delay row 0003-R1 with pilot klt yield mismatch campaign — closes #182 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#3**: Gap-to-T1 tracker: sg13g2-stdcells artifact-presence survey *(curated)*
- **#59**: Collapse sim/harness/evidence.py to the one record kind in use and drop stale DRAFT corner markers *(curated)*
- **#69**: Write characterization records in one shape: drop the first-cell copy and per-cell run-level repeats in sim/characterize/runner.py *(curated)*
- **#110**: T1 item 10's hygiene envelope pins high-churn files, so every merge of main silently overstates the signoff count *(curated)*
- **#171**: layout: gen_layouts.py cannot join two nets in the Metal1 channel of a 3.36 um / 0.42 um-pitch row (buf, folded nand2/nor2, and2) *(curated)*
- **#178**: T1 item 9 analog: attest the cell characterization testbench with a cold-start command and a recorded, pinned PDK revision *(curated)* *(held)*
- **#182**: T1 item 6 analog: propose a statistical spec row for the cells (decision record 0003) backed by a pilot klt yield campaign *(curated)*
- **#275**: T1 item 7 analog: decide how to clear the check_failed pex delta (re-characterize Liberty vs re-finger) *(curated)* *(held)*
- **#332**: Item 5 analog grades MET on four sim records whose netlist closure is stale (surfaced by the klt pin roll in PR #330) *(curated)* *(held)*
- **#347**: layout: no strip pairing routes a four-finger output stage on the 3360 nm row (fx_buf_4) *(curated)*
- **#349**: layout: retry strip pairing with a deeper break budget when the fewest-break pairing cannot route (places buf_2 and and2_1) *(curated)*

## Proposed (Architect / Hermit)

- **#282**: Remove unused extra/notes slot from sim/harness/evidence.py (logged as done in #111, still present) *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 4 |
| In Progress (`loom:building`) | 6 |
| Held, no other bucket | 4 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 2 |
| Curated | 11 |
| Architect / Hermit proposals | 1 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
