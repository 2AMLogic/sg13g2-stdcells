# Work Plan

This backlog snapshot comes from GitHub labels. The [project roadmap](ROADMAP.md) describes the milestones and their rationale.

<!-- guide:plan-body:start -->
_Generated: 2026-12-15T19:49:43Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#121**: docs(spec): add decision record on attestation pin granularity (0002) *(held: champion merge hold: market key missing at 377fbbe)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#384**: layout: support multi-track channel routing on 3360 nm SG13CMOS5L rows (25 cells blocked)
- **#419**: spec 0003-R1: resolve the inv_1_tpdhl miss and reconcile the record's evidence table with the full campaign
- **#286**: Measure the three add8 benchmark ratios against re-characterized sg13g2_stdcell *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#384**: layout: support multi-track channel routing on 3360 nm SG13CMOS5L rows (25 cells blocked)

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#414**: T1 item 6 [analog]: extend sim/yield mismatch campaign from 2-cell pilot to all four committed cells and both sg13g2_nand2_1 switching arcs
- **#415**: Re-run DRC/LVS/ERC on klt 0.10.4.dev57+gc10ca4b5f898 so item9.analog.json's klt pin can leave 0.10.1.dev1514
- **#418**: STATUS.md DRC caveat and ROADMAP 'Now' items disagree with the committed reports

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#417**: feat(sim): extend yield campaign to all four cells and both NAND arcs

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#121**: docs(spec): add decision record on attestation pin granularity (0002) — closes #110 *(held: champion merge hold: market key missing at 377fbbe)*

## Proposed

Issues carrying `loom:curated`.

- **#3**: Gap-to-T1 tracker: sg13g2-stdcells artifact-presence survey *(curated)*
- **#110**: T1 item 10's hygiene envelope pins high-churn files, so every merge of main silently overstates the signoff count *(curated)* *(held)*
- **#178**: T1 item 9 analog: attest the cell characterization testbench with a cold-start command and a recorded, pinned PDK revision *(curated)* *(held)*
- **#384**: layout: support multi-track channel routing on 3360 nm SG13CMOS5L rows (25 cells blocked) *(curated)*
- **#414**, **#415**, **#418** *(curated, in progress)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 2 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 7 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
