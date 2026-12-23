# Work Plan

This backlog snapshot comes from GitHub labels. The [project roadmap](ROADMAP.md) describes the milestones and their rationale.

<!-- guide:plan-body:start -->
_Generated: 2026-12-23T10:06:13Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#427**: feat(sim): add n=1440 inv_1_tpdhl yield campaign, reconcile spec 0003 *(held: champion ratification hold)*
- **#471**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#286**: Measure the three add8 benchmark ratios against re-characterized sg13g2_stdcell *(held)*
- **#419**: spec 0003-R1: resolve the inv_1_tpdhl miss and reconcile the record's evidence table with the full campaign
- **#494**: layout: no folded-stack cell passes the PDK's maximal DRC deck; decide whether the library targets it *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#419**: spec 0003-R1: resolve the inv_1_tpdhl miss and reconcile the record's evidence table with the full campaign
- **#495**: layout: a chain that steps in height can put two diffusion heights under one gate, unseen by the drawn-rule check

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#427**: feat(sim): add n=1440 inv_1_tpdhl yield campaign, reconcile spec 0003 — closes #419 *(held: champion ratification hold)*
- **#471**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#3**: Gap-to-T1 tracker: sg13g2-stdcells artifact-presence survey *(curated)*
- **#419**: spec 0003-R1: resolve the inv_1_tpdhl miss and reconcile the record's evidence table with the full campaign *(curated)*
- **#495**: layout: a chain that steps in height can put two diffusion heights under one gate, unseen by the drawn-rule check *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 0 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 3 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 2 |
| Curated | 3 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
