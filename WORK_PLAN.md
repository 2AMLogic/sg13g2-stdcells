# Work Plan

This backlog snapshot comes from GitHub labels. The [project roadmap](ROADMAP.md) describes the milestones and their rationale.

<!-- guide:plan-body:start -->
_Generated: 2026-12-25T04:16:02Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#504**: layout: target the maximal DRC deck — spec 0005 (proposed) and a pilot nand2_1 clean on both decks *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#286**: Measure the three add8 benchmark ratios against re-characterized sg13g2_stdcell *(held)*
- **#494**: layout: target the PDK's maximal DRC deck — amend spec row 7 and draw one pilot cell clean on both decks
- **#506**: Characterize the sg13g2_stdcell cells used by add8 as the matched baseline Liberty

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#506**: Characterize the sg13g2_stdcell cells used by add8 as the matched baseline Liberty

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#494**: layout: target the PDK's maximal DRC deck — amend spec row 7 and draw one pilot cell clean on both decks

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#504**: layout: target the maximal DRC deck — spec 0005 (proposed) and a pilot nand2_1 clean on both decks — closes #494 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#3**: Gap-to-T1 tracker: sg13g2-stdcells artifact-presence survey *(curated)*
- **#494**: layout: target the PDK's maximal DRC deck — amend spec row 7 and draw one pilot cell clean on both decks *(curated)*
- **#506**: Characterize the sg13g2_stdcell cells used by add8 as the matched baseline Liberty *(curated)*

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
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 3 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 3 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
