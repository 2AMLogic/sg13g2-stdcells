# Work Plan

This backlog snapshot comes from GitHub labels. The [project roadmap](ROADMAP.md) describes the milestones and their rationale.

<!-- guide:plan-body:start -->
_Generated: 2026-12-07T00:02:27Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#121**: docs(spec): add decision record on attestation pin granularity (0002) *(held: champion ratification hold)*
- **#376**: docs: move the living Status block out of README.md into STATUS.md *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#348**: layout: decide the model change that places folded nand2/nor2 on a 3360 nm row (n1 and Y interleave inside the series device)

## Important

`loom:important`; taken before unlabelled work.

_None._

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#348**: layout: decide the model change that places folded nand2/nor2 on a 3360 nm row (n1 and Y interleave inside the series device)

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#110**: T1 item 10's hygiene envelope pins high-churn files, so every merge of main silently overstates the signoff count — open PR #121 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#371**: item 10's hygiene inventory pins README.md, whose living Status block the evidence-tier document forbids in a hygiene path

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#121**: docs(spec): add decision record on attestation pin granularity (0002) — closes #110 *(held: champion ratification hold)*
- **#376**: docs: move the living Status block out of README.md into STATUS.md — closes #371 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#3**: Gap-to-T1 tracker: sg13g2-stdcells artifact-presence survey *(curated)*
- **#59**: Collapse sim/harness/evidence.py to the one record kind in use and drop stale DRAFT corner markers *(curated)* *(held)*
- **#69**: Write characterization records in one shape: drop the first-cell copy and per-cell run-level repeats in sim/characterize/runner.py *(curated)* *(held)*
- **#110**: T1 item 10's hygiene envelope pins high-churn files, so every merge of main silently overstates the signoff count *(curated)*
- **#178**: T1 item 9 analog: attest the cell characterization testbench with a cold-start command and a recorded, pinned PDK revision *(curated)* *(held)*
- **#275**: T1 item 7 analog: decide how to clear the check_failed pex delta (re-characterize Liberty vs re-finger) *(curated)* *(held)*
- **#332**: Item 5 analog grades MET on four sim records whose netlist closure is stale (surfaced by the klt pin roll in PR #330) *(curated)* *(held)*
- **#348**: layout: decide the model change that places folded nand2/nor2 on a 3360 nm row (n1 and Y interleave inside the series device) *(curated)*
- **#371**: item 10's hygiene inventory pins README.md, whose living Status block the evidence-tier document forbids in a hygiene path *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 1 |
| Important | 0 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 6 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 2 |
| Curated | 9 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
