# Work Log

Chronological record of merged PRs and closed issues. Maintained by the Guide role.

## Entries

### 2027-01-01

- **PR #579**: flow: reroute the frozen add8 netlist on the row-setback masters, DRC clean (#572)
- **PR #576**: layout: extend staggered-row abutment closure to all 17 tie-column masters (#573)
- **PR #575**: layout: close offset abutment for the five add8 masters
- **Issue #572** (closed): flow: reroute the frozen add8 netlist on the DRC-closed tie-column masters
- **Issue #570** (closed): layout/tie-closure: close row-to-row x-offset nwell and pSD DRC violations on the 17 tie-column cells and re-verify routed add8
- **Issue #573** (closed): layout: extend staggered-row abutment closure to all 17 tie-column masters
- **Issue #571** (closed): layout: close offset abutment for the five routed add8 masters

### 2026-12-31

- **PR #568**: Place and route add8 on the tie-column LEF and record the routed own-library result (#565)
- **PR #566**: Characterize all 17 tie-column cells and re-measure add8 with the 17-cell tie view
- **PR #563**: Ground the add8_ext substrate and re-measure the mixed-view add8 benchmark
- **PR #556**: Characterize the tie-column cells from extracted netlists and re-measure add8
- **PR #559**: docs: bring ROADMAP.md and STATUS.md up to date with main
- **PR #560**: Supply and body-tie ERC on the 17 tie-column cells and an abutted row (#557)
- **Issue #565** (closed): Place and route add8 on the tie-column LEF and record the routed own-library result
- **Issue #564** (closed): Extract and characterize the ten tie-maze and tie-closure cells and re-measure add8 with the 17-cell tie view
- **Issue #562** (closed): add8_ext view was characterized with a floating substrate shared by all test instances
- **Issue #546** (closed): Characterize the tie-column cells from extracted netlists and re-measure add8
- **Issue #558** (closed): Bring ROADMAP.md and the stale parts of STATUS.md up to date with main
- **Issue #557** (closed): Run supply and body-tie ERC on the 17 tie-column cells and an abutted row of them

### 2026-12-30

- **PR #554**: Reuse one folded GDS abstract build for both extended add8 views
- **Issue #549** (closed): Reuse one folded GDS abstract build for both extended add8 views

### 2026-12-29

- **PR #552**: views: add the FF and SS Liberty views and the three-corner delay comparison (#544)
- **PR #551**: layout: close nor3_1 abutment DRC and check all pairs of the 17 tie-column cells (#550)
- **PR #548**: layout/tie-maze: draw the remaining maze-routable cells with the tie column (#545)
- **PR #547**: sim/characterize: record netlist hashes and settling window; add the corner delay comparator (#544)
- **PR #543**: docs: Guide document maintenance update
- **PR #541**: layout/tie: draw the inverters and folded NOR/AOI/OAI cells with the in-cell tie column
- **Issue #550** (closed): layout/tie-maze: close sg13g2_nor3_1 abutment DRC and run pairwise abutment checks across all 17 tie-column cells
- **Issue #545** (closed): Draw the remaining maze-routable cells with the in-cell tie column
- **Issue #544** (closed): Characterize the shipped cells at the FF and SS corners and commit both Liberty views
- **Issue #539** (closed): Draw the inverters and folded NOR/AOI/OAI cells with the in-cell tie column so they pass DRC when abutted
- **PR #542**: Add nor2_1, a21oi_1 and o21ai_1 at TT and re-measure the add8 benchmark (#540)
- **PR #537**: flow/benchmark: measure seeded-vector switching energy in configured comparisons and gate committed records
- **PR #538**: layout: let the maze plan draw folded devices so more cells place (#531)
- **PR #533**: Draw the three SG13CMOS5L NAND cells with their 1680 nm output PMOS
- **PR #532**: layout: nand2_1 passes DRC beside, above and below a copy of itself (#529)
- **PR #536**: Cite all four cell DRC reports and attest add8 digital design sources (#534)
- **Issue #540** (closed): Characterize nor2_1, a21oi_1 and o21ai_1 at TT and re-measure the add8 benchmark with the larger cell set
- **Issue #535** (closed): flow/benchmark: measure seeded-vector switching energy (spec row 11) in configured comparisons and gate committed benchmark records
- **Issue #531** (closed): Let the maze-routed cell plan draw folded devices so more SG13G2 cells place
- **Issue #530** (closed): Place the three SG13CMOS5L NAND cells with their 1680 nm output PMOS
- **Issue #529** (closed): Make nand2_1 pass DRC when placed beside, above and below another cell
- **Issue #534** (closed): T1 items 3 [analog] and 1 [digital]: cite all four shipped cell DRC reports and attest add8 digital design sources in manifests/sg13g2-stdcells.json

### 2026-12-28

- **PR #528**: layout: place s5l_mux4_1, the last unplaced SG13CMOS5L catalog cell
- **PR #504**: layout: target the maximal DRC deck — spec 0005 (proposed) and a pilot nand2_1 clean on both decks
- **PR #527**: benchmark: allow for OpenROAD's rounding in the path delay check
- **PR #522**: erc: grade cells through one supply and tie path
- **PR #524**: layout: scan the Liberty cells once for the areas and the freshness check
- **PR #525**: benchmark: explicit design metadata and per-output equivalence evidence for pinned reuse (#521)
- **PR #519**: benchmark: generalize the runner to configured designs, PDK variant, legs and LEF-based area (#518)
- **PR #514**: Measure the three add8 benchmark ratios against the re-characterized sg13g2_stdcell baseline (#286)
- **PR #517**: Drop the discarded report-directory result from LVS/ERC argument parsing
- **Issue #496** (closed): layout: place s5l_mux4_1, the last unplaced cell of the 40-cell SG13CMOS5L catalog
- **Issue #494** (closed): layout: target the PDK's maximal DRC deck — amend spec row 7 and draw one pilot cell clean on both decks
- **Issue #526** (closed): benchmark: worst_path rejects valid runs because OpenROAD rounds arrivals and slack
- **Issue #520** (closed): Use one supply and tie grading path in the ERC runner
- **Issue #516** (closed): Use one Liberty area scan for abstract generation and freshness checks
- **Issue #521** (closed): benchmark: explicit design metadata and per-output equivalence evidence for pinned reuse
- **Issue #518** (closed): benchmark: generalize flow/benchmark/run_benchmark.py -- designs, PDK variant, legs and LEF-based area as inputs
- **Issue #286** (closed): Measure the three add8 benchmark ratios against re-characterized sg13g2_stdcell
- **Issue #515** (closed): Drop the discarded report-directory result from LVS/ERC argument parsing
- **PR #511**: feat(views): write LEF abstracts and Liberty cell areas from the generated layouts
- **Issue #510** (closed): Write LEF abstracts and cell areas from the generated layouts

### 2026-12-25

- **PR #508**: feat(characterize): add the matched SG13G2 baseline for add8
- **Issue #506** (closed): Characterize the sg13g2_stdcell cells used by add8 as the matched baseline Liberty

### 2026-12-23

- **PR #427**: feat(sim): add n=1440 inv_1_tpdhl yield campaign, reconcile spec 0003
- **PR #471**: Bump Repo Skills 0.29.20 -> 0.29.29
- **PR #500**: test(layout): fold the MUX4 CLI refusal check into the loop
- **PR #499**: fix(layout): refuse a gate over two diffusion heights
- **Issue #419** (closed): spec 0003-R1: resolve the inv_1_tpdhl miss and reconcile the record's evidence table with the full campaign
- **Issue #498** (closed): Fold the MUX4 CLI refusal check into the mux/XOR track-setting loop (about 20 s of CPU off the test suite)
- **Issue #501** (closed): layout_cell raises IndexError, not a named PlaceError, when order_strips yields no pairing
- **Issue #495** (closed): layout: a chain that steps in height can put two diffusion heights under one gate, unseen by the drawn-rule check
- **PR #493**: feat(layout): route XOR2 and XNOR2 on one Metal1 track
- **PR #492**: refactor: share one input-inverter recognizer between folded stacks
- **PR #491**: test(layout): share fallback, evidence-byte and channel-level checks
- **PR #488**: fix(layout): measure finished drawings against the config's rules
- **PR #489**: refactor(layout): put compound-gate contact rows in one place
- **PR #486**: docs(layout): fix the revision cited for the 37-cell MUX2 result
- **Issue #384** (closed): layout: support multi-track channel routing on 3360 nm SG13CMOS5L rows (25 cells blocked)
- **Issue #490** (closed): Share one input-inverter recognizer between the folded two- and three-device stacks
- **Issue #482** (closed): Share the fallback, evidence-byte and channel-level checks copied across eight folded-stack test classes
- **Issue #483** (closed): layout: gen_layouts.py writes GDS that breaks its own configured rules for some non-default rule values
- **Issue #487** (closed): Share the compound-gate contact-row rule used by AOI and MUX2 placement
- **Issue #484** (closed): Correct the baseline revision for the 37-cell MUX2 result in layout/README.md
- **PR #480**: feat(layout): route MUX2 on one Metal1 track by joining the select inverter in poly
- **PR #481**: test: share one pairing search per cell in the MUX/XOR limit test
- **Issue #479** (closed): Share one pairing search per cell in the mux/XOR track-setting test (about 45 s off the test suite)

### 2026-12-22

- **PR #478**: test(layout): measure the gate contact sites of the MUX2 candidate with its two lanes apart
- **PR #476**: test(layout): measure the MUX2 S_b gate contact in the break beside the output inverter
- **PR #474**: refactor(layout): order folded plan strips NMOS-first in one place
- **Issue #472** (closed): Use one NMOS/PMOS ordering rule for folded layout plans
- **PR #470**: feat: add per-cell output-stage PMOS width override to gen_netlists
- **Issue #469** (closed): design: support a per-cell output-stage PMOS width in gen_netlists.py

### 2026-12-21

- **Issue #178** (closed): T1 item 9 analog: attest the cell characterization testbench with a cold-start command and a recorded, pinned PDK revision

### 2026-12-19

- **PR #467**: refactor(layout): compute the channel's track capacity in one place
- **PR #465**: test(layout): pin that no ordered MUX2 pairing packs under three lane heights
- **PR #464**: refactor(layout): anchor series-stack contact rows at the rail
- **PR #462**: test(layout): bound the mux and XOR family on the one-track row
- **PR #461**: feat(layout): route folded NAND2 and NOR2 on one Metal1 track
- **PR #460**: refactor(layout): reuse the chain validator in two-input stages
- **Issue #317** (closed): Loom config-resolver passes the 203 KiB defaults tier as one jq argv entry (Argument list too long)
- **Issue #466** (closed): Use one vertical-capacity calculation for Metal1 channel tracks
- **Issue #463** (closed): Compute folded-series contact rows from the rail endpoint
- **Issue #459** (closed): Reuse the shared chain validator for folded two-input stages

### 2026-12-18

- **PR #458**: feat(layout): route AOI22 and AOI221 on one Metal1 track
- **PR #457**: refactor(layout): share the single-stage plan for three-input AND/OR
- **Issue #456** (closed): Reuse the single-stage strip plan for three-input AND/OR
- **PR #121**: docs(spec): add decision record on attestation pin granularity (0002)
- **Issue #110** (closed): T1 item 10's hygiene envelope pins high-churn files, so every merge of main silently overstates the signoff count
- **PR #453**: feat(layout): route AO21 with an output inverter on one Metal1 track
- **PR #452**: feat(layout): route single-stage AOI and OAI on one Metal1 track

### 2026-12-17

- **PR #450**: Bump Repo Skills 0.27.8 -> 0.29.20
- **PR #449**: feat(layout): route the NAND3B folded stack on one Metal1 track
- **PR #448**: refactor(layout): share the folded-stack series-chain check
- **PR #447**: test: extract a shared helper for folded-stack DRC and LVS reports
- **Issue #446** (closed): Share the folded-stack series-chain validation
- **Issue #445** (closed): Share the folded-stack DRC and LVS report assertions

### 2026-12-16

- **PR #444**: feat(layout): route folded NAND2B and NOR2B on one Metal1 track
- **PR #443**: feat: place drive-2 three-input AND/OR stacks with a folded inverter
- **PR #442**: feat: place drive-2 two-input AND/OR stacks with a folded inverter
- **PR #441**: feat: place single-stage three-input NAND/NOR stacks on the Metal1 row
- **PR #440**: feat: place three-input folded AND/OR stacks on the Metal1 row
- **PR #439**: feat: place two-input folded AND/OR stacks on the Metal1 row

### 2026-12-15

- **PR #438**: fix: re-record digital DRC/ERC on the pinned deck, guard citations
- **Issue #437** (closed): flow(add8): clear digital partition deck_drift in signoff-report and assert digital citations match shipped_deck()
- **PR #435**: feat(design): select a cell subset for width-scaled fixture sets
- **PR #434**: fix: name the unit fixture scale; correct signoff check examples
- **PR #433**: test(layout): pin the roadmap's 23-cell placement census
- **Issue #430** (closed): generator gap: the pilot campaign's two known-bad fixtures are still hand-written and ungated (needs a cell-subset selector)
- **Issue #431** (closed): docs: README inverts the known-bad fixture derivation direction; layout/README quotes a klt signoff form that exits 2; --scale-w 1 blames the config
- **Issue #428** (closed): Pin the 23-cell placement census the ROADMAP table rests on in layout/tests/
- **PR #429**: feat(design): emit width-scaled fixture sets from the generator
- **Issue #421** (closed): generator gap: dut-knownbad negative-control fixtures are hand-written drive-strength variants with no freshness check
- **PR #425**: docs: re-derive STATUS DRC caveat and ROADMAP items from records
- **Issue #418** (closed): STATUS.md DRC caveat and ROADMAP 'Now' items disagree with the committed reports
- **PR #424**: chore: re-record DRC/LVS/ERC on klt 0.10.4.dev57, move the item 9 pin
- **PR #423**: chore: gitignore klt runtime scratch under sim/, layout/ and flow/
- **PR #417**: feat(sim): extend yield campaign to all four cells and both NAND arcs
- **Issue #415** (closed): Re-run DRC/LVS/ERC on klt 0.10.4.dev57+gc10ca4b5f898 so item9.analog.json's klt pin can leave 0.10.1.dev1514
- **Issue #420** (closed): gitignore: klt batch receipts under sim/ can be swept into a commit beside committed evidence
- **Issue #414** (closed): T1 item 6 [analog]: extend sim/yield mismatch campaign from 2-cell pilot to all four committed cells and both sg13g2_nand2_1 switching arcs
- **PR #416**: feat(sim): add reproducible item7 pex bench, attest it, sync status
- **Issue #413** (closed): T1 item 9 [analog]: add reproducible sim/item7 pex runner, register it in item9.analog.json, and sync STATUS.md/ROADMAP.md with 20261214 records
- **PR #400**: docs(spec): draft second intra-cell routing layer decision record
- **Issue #348** (closed): layout: decide the model change that places folded nand2/nor2 on a 3360 nm row (n1 and Y interleave inside the series device)

### 2026-12-14

- **PR #411**: chore(views): re-characterize TT Liberty view from reconciled netlists and re-run pex
- **Issue #332** (closed): Item 5 analog grades MET on four sim records whose netlist closure is stale (surfaced by the klt pin roll in PR #330)
- **Issue #275** (closed): T1 item 7 analog: decide how to clear the check_failed pex delta (re-characterize Liberty vs re-finger)

### 2026-12-13

- **PR #409**: refactor(layout): share gate-run helper between pairing and drawing
- **Issue #408** (closed): layout: share gate-run detection between pairing and drawing

### 2026-12-11

- **PR #406**: fix(layout): match greedy-pairing fingers and record mux4 M1 limit
- **PR #405**: feat(layout): join four-input folded stacks with local Metal1 straps
- **Issue #385** (closed): layout: handle diffusion-contact height floor for folded 4-finger SG13CMOS5L cells (5 cells blocked)

### 2026-12-10

- **PR #404**: refactor(layout): reuse detected notch neighbors in the n-well bridge
- **PR #402**: docs(layout): drop the open-issue claim from the T1Fixture docstring
- **Issue #403** (closed): layout: reuse the detected notch neighbors when bridging the n-well
- **Issue #401** (closed): layout: test docstring still names #348 an open follow-up issue owning the four folded nand2/nor2 shapes
- **PR #398**: docs(layout): record routing limits for the five 4-finger cells (Part of #385)
- **PR #397**: fix(evidence): re-cite T1 items 4/11 LVS/ERC from re-runs on the shipped klt deck
- **Issue #395** (closed): main is red: FoldedSeriesFingerInterleave patches gn.build with the pre-#385 2-argument signature (4 subtests error)
- **Issue #393** (closed): T1 items 4 and 11 grade MET on LVS/ERC reports that do not verify under the shipped klt (deck drift), and the sign-off report cannot show it
- **PR #389**: feat(layout): bridge PMOS n-well notches instead of refusing them
- **Issue #387** (closed): layout: avoid N-well notch spacing violation (< 620 nm) on mixed-height PMOS strips (s5l_mux2_1)
- **PR #394**: fix: re-cite T1 item 3 DRC from re-runs against the shipped klt deck
- **PR #391**: test(layout): measure interleaved fingers for folded nand2/nor2
- **PR #388**: fix(layout): keep shared finger fold above the contact floor (part of #385)
- **PR #390**: feat(layout): join side-by-side same-gate devices with a poly bridge
- **Issue #392** (closed): T1 #3 DRC clean (both partitions) grades MET on reports whose deck this klt no longer ships (surfaced by the klt pin roll in PR #388)
- **Issue #386** (closed): layout: support routing a gate net shared by columns of two different devices (3 cells blocked)

### 2026-12-07

- **Issue #69** (closed): Write characterization records in one shape: drop the first-cell copy and per-cell run-level repeats in sim/characterize/runner.py
- **Issue #215** (closed): Parse the Liberty evidence record once per freshness check
- **Issue #223** (closed): Share klt_version and BATCH_CAPACITY_WAIT_S between the item5 and characterize runners
- **Issue #379** (closed): Drop the flow/build report copies flow/run.sh makes for test-check-evidence.sh and read the record instead
- **PR #380**: refactor(flow): read the edge suite's reports from the record instead of build/ copies
- **PR #382**: chore: pin klt_install to the ERC report build, drop ERC_INSTALL
- **Issue #378** (closed): Remove the runner-local ERC install pin: point klt_install at the build the layout reports were produced with
- **PR #376**: docs: move the living Status block out of README.md into STATUS.md
- **Issue #371** (closed): item 10's hygiene inventory pins README.md, whose living Status block the evidence-tier document forbids in a hygiene path

### 2026-12-06

- **PR #230**: refactor: write characterization records in one run-level-plus-cells shape
- **PR #231**: refactor: collapse evidence.py to the characterization record, fix stale DRAFT corner markers
- **PR #245**: refactor: share klt_version and batch capacity wait between sim runners
- **PR #216**: perf: hoist the record parse out of check_library's per-cell loop
- **Issue #282** (closed): Remove unused extra/notes slot from sim/harness/evidence.py (logged as done in #111, still present)
- **Issue #59** (closed): Collapse sim/harness/evidence.py to the one record kind in use and drop stale DRAFT corner markers
- **PR #373**: test(flow): compare the whole request in the add8 settle override
- **Issue #372** (closed): Simplify the routed add8 settle-override test by comparing the whole request

### 2026-12-04

- **PR #369**: Install Repo Skills 0.27.8
- **PR #367**: fix(flow): refuse multi-value JSON input in routed FV generator
- **PR #365**: feat(flow): derive the routed add8 FV request from the RTL request
- **Issue #366** (closed): Reject multiple top-level JSON values in the routed add8 request generator
- **Issue #363** (closed): Derive the routed add8 verification request from the RTL testbench settings

### 2026-12-03

- **PR #359**: feat(flow): export the post-route SDF and run the SDF-annotated add8 regression for T1 item 7
- **Issue #176** (closed): T1 item 7 digital: SDF-annotated klt functional-verification on the routed add8 netlist
- **PR #358**: feat(flow): compute the digital ERC tie check and cite it for T1 item 11
- **Issue #173** (closed): T1 item 11 digital: declare well/substrate ties in flow/erc-spec.json, re-run the flow and re-cite
- **PR #205**: spec: add proposed statistical delay row 0003-R1 with pilot klt yield mismatch campaign
- **Issue #182** (closed): T1 item 6 analog: propose a statistical spec row for the cells (decision record 0003) backed by a pilot klt yield campaign
- **PR #354**: feat(layout): share channel track heights over bounded pairing retries
- **PR #355**: refactor(layout): unify gate-pad placers and drop dead bookkeeping
- **PR #353**: feat(layout): retry bounded strip pairings when placement fails
- **PR #351**: docs(layout): reconcile 3360 nm routing table and pin CLI checks
- **Issue #347** (closed): layout: no strip pairing routes a four-finger output stage on the 3360 nm row (fx_buf_4)
- **Issue #352** (closed): Consolidate duplicate gate-pad placement and drop unread bookkeeping in layout/gen_layouts.py
- **Issue #349** (closed): layout: retry strip pairing with a deeper break budget when the fewest-break pairing cannot route (places buf_2 and and2_1)
- **Issue #171** (closed): layout: gen_layouts.py cannot join two nets in the Metal1 channel of a 3.36 um / 0.42 um-pitch row (buf, folded nand2/nor2, and2)
- **PR #341**: feat(layout): route single-finger buffer gate pad via direct join and outer bar offset
- **PR #346**: refactor: use netlist device tuples directly in the layout generator
- **Issue #256** (closed): layout: place a buffer's output-stage input pad on a 3360 nm row at 420 nm pitch
- **Issue #344** (closed): Drop unread device index, duplicate gate grouping, and unused config_name in layout/gen_layouts.py

### 2026-12-02

- **Issue #210** (closed): layout: a poly stripe that stops in the channel is not checked against poly_endcap_nm
- **PR #342**: refactor: simplify gate column and diffusion node records
- **PR #340**: fix: snap common-fold diffusion contacts to the manufacturing grid
- **PR #184**: fix: keep per-device netlist finger counts when the common fold misses the grid
- **Issue #285** (closed): Drop unread finger ordinals and diffusion chain numbers from layout placement
- **Issue #209** (closed): layout: common-fold diffusion contact stacks can land off the manufacturing grid
- **Issue #170** (closed): layout: gen_layouts.py refuses a cell when the complementary device's width does not divide by the larger finger count on the width grid

### 2026-11-30

- **PR #330**: refactor: remove unused build_timing/function_request wrappers
- **Issue #333** (closed): Liberty view stale for inv_2/inv_4 after the 67f6c15 finger fold: timing drifts up to 8.6 %, re-characterize then re-mint the item 5 record
- **Issue #329** (closed): Remove unused build_timing_request/build_function_request wrappers from sim/item5/request.py
- **PR #327**: refactor: dedupe helpers in test_runner_provenance.py
- **PR #311**: refactor(flow): share jq-mutant helpers in test-check-evidence.sh
- **Issue #325** (closed): Share config, header-line, PDK-checkout, and fake-klt helpers in sim/tests/test_runner_provenance.py
- **Issue #310** (closed): Share jq-mutant helpers and drop duplicate empty-STA test in flow/test-check-evidence.sh

### 2026-11-29

- **PR #322**: refactor: call gen_layouts in-process and share layout test helpers
- **Issue #321** (closed): Call gen_layouts in-process and consolidate refusal, census, and fake-process helpers in layout/tests/test_gen_layouts.py

### 2026-11-28

- **PR #328**: refactor: share envelope builders and item-9 setup in attestation tests
- **Issue #326** (closed): Share envelope builders, empty-repo fixture, run_manifest, and run_item9 in manifests/tests/test_check_attestations.py
- **PR #320**: refactor: call gen_netlists in-process in run_lvs and netlist tests
- **Issue #319** (closed): Call gen_netlists in-process and share demo-config helpers across design/tests/test_gen_netlists.py and layout/run_lvs.py
- **PR #307**: refactor: share layout test fixtures and failure checks
- **Issue #303** (closed): Share CLI temp-config, wide-row config, strip-run, and driven-route helpers in layout/tests/test_gen_layouts.py

### 2026-11-27

- **PR #316**: refactor(layout): generate only the requested control set
- **Issue #315** (closed): Simplify target selection, row loops, and CLI/patch-restoration tests in layout/gen_controls.py
- **PR #314**: refactor: share run_lvs/run_erc runner plumbing via toolchain_pin
- **Issue #312** (closed): Consolidate run_lvs and run_erc preflight, check-mode, and config plumbing in layout/toolchain_pin.py
- **PR #309**: refactor: share provenance-input, pin-check and report helpers in check_attestations
- **Issue #308** (closed): Share provenance-input validation, manifest pin dispatch, and CLI reporting in manifests/check_attestations.py
- **PR #305**: refactor: count shared diffusion breaks during strip pairing
- **Issue #304** (closed): Count diffusion breaks once per column in the bounded pairing search
- **PR #294**: refactor: share evidence and single-envelope setup in manifest tests
- **Issue #292** (closed): Share manifest evidence wrapper and single-envelope setup in manifests/tests/test_check_attestations.py

### 2026-11-26

- **PR #300**: fix(sim): assemble item 5 requests once and reject an off-corner rail
- **Issue #299** (closed): Share the item 5 transient request builder and check its stimulus voltage against TT
- **PR #287**: feat: attest the add8 stock-library characterization across three corners
- **Issue #177** (closed): T1 item 8 digital: aggregate the add8 baseline delay, area and power into one attested characterization report (rows 10-12 declared unmeasured)
- **PR #296**: refactor(sim): dedupe fixture-mutation helpers in test_check_library
- **Issue #295** (closed): Share record-header, sidecar, and text-replace helpers in sim/tests/test_check_library.py
- **PR #291**: refactor(sim): grade item 5 reports with targets from each request
- **Issue #290** (closed): Reuse item 5 measurement targets when grading simulation reports
- **PR #289**: ci: delegate evidence-sta-fv-reject to the shared flow edge suite
- **Issue #288** (closed): Share STA/FV jq mutation suite between check-ci.sh and flow/test-check-evidence.sh

### 2026-11-24

- **PR #281**: chore(layout): drop unread pin fields, append correction paragraph
- **Issue #62** (closed): Remove two unused layout toolchain fields and append a correction to the bootstrap note
- **PR #214**: fix(sim): make run_klt workdir required, drop leaking mkdtemp fallback
- **Issue #202** (closed): Remove leaking workdir=None mkdtemp fallback in sim/characterize/runner.py:run_klt and pass tmp_path from test_runner_batch_flags.py
- **PR #278**: test: add substrate-tap ERC negative control (missing-tie-substrate-inv1)
- **Issue #232** (closed): ERC: no negative control for the substrate tie, the one tie the grader says rests on a caller assertion
- **PR #187**: Add klt erc supply/tie evidence: T1 item 11 analog MET (groups 4/4)
- **Issue #179** (closed): T1 item 11 analog: run klt erc supply checks on the four generated cells and cite them with their LVS reports
- **PR #276**: refactor: drop the layout-side gate-finger fold duplicated by gen_netlists
- **Issue #272** (closed): gen_layouts' per-gate finger fold is now redundant with the netlist generator's
- **PR #273**: layout: pick each strip independently in the greedy pairing fallback
- **Issue #269** (closed): Simplify greedy strip pairing by choosing each strip independently
- **PR #270**: tests: reuse gen_controls.forced_break for DiffusionBreaks forcing
- **Issue #268** (closed): Share gen_controls.forced_break with DiffusionBreaks in layout tests
- **PR #266**: fix(flow): time the committed routed DEF so STA geometry is re-hashable
- **Issue #235** (closed): Item 5 digital's STA geometry cannot be re-derived from the repo: the timed DEF is uncommitted scratch
- **Issue #181** (closed): T1 item 7 analog: klt pex schematic-vs-extracted delta on the four generated cells
- **PR #267**: feat: cite graded klt pex reports for item 7 after finger reconciliation
- **PR #265**: test: exhaust the pairing space to re-name the folded series stack limit
- **Issue #257** (closed): layout: join the internal node of a folded series stack without crossing the output
- **PR #263**: docs: name both flow-record variables in the CI section
- **Issue #264** (closed): Remove unused extra/notes slot and as_dict from sim/harness BaseExtensions
- **Issue #260** (closed): Share the simulation report setup in manifest list-pin tests
- **PR #262**: refactor(manifests): share report setup in list-pin tests via item5 fixture
- **Issue #255** (closed): README names only FLOW_RECORD, but CI now gates on two flow records
- **PR #254**: fix: require ok status, routed geometry and array corners in evidence gate 4
- **Issue #190** (closed): A degraded klt sta envelope still grades met: neither the evidence gate nor the signoff grader pins status or geometry_source
- **PR #252**: docs: add add8 baseline characterization report for T1 item 8 digital
- **PR #251**: refactor(sim): delegate item-5 function parse/eval to design.gen_netlists
- **Issue #239** (closed): Deduplicate boolean function parser/evaluator in sim/item5/request.py using design/gen_netlists.py
- **PR #248**: feat(sim): record klt pex post-layout deltas as findings for the four cells
- **PR #241**: test: assert merge.treeChecks entries match check-ci.sh stage commands
- **Issue #237** (closed): merge.treeChecks and check-ci.sh stage commands are kept in step only by a comment
- **PR #204**: layout: place multi-chain strips via rule-derived diffusion breaks
- **Issue #169** (closed): layout: place cells that need a diffusion break in gen_layouts.py (XOR/mux, AOI/OAI, AND/OR, even-finger series stacks)

### 2026-11-23

- **PR #259**: docs: record as-built on-grid cell widths and row 10 implication
- **Issue #244** (closed): Record the (columns + 2) cell-width cost of the row-4 grid phasing against row 10's area target
- **PR #258**: docs: measure why buf and folded nand2/nor2 do not place, pin with a fixture
- **PR #253**: ci: replay six-argument STA/FV evidence gate on the committed record
- **Issue #189** (closed): CI never exercises the six-argument STA/FV evidence gate
- **PR #250**: fix: require complete STA constraint_completeness in evidence gate 4
- **Issue #247** (closed): flow/check-evidence.sh gate 4 does not check STA constraint_completeness
- **PR #246**: docs(layout): document klt pin semantics and item 9 analog re-mint sequence
- **Issue #243** (closed): item 9 analog klt pin churns: the attested envelope cannot be re-minted once the workers' klt rolls past pins.tools.klt
- **PR #240**: feat(layout): place every pin label on the 420 nm routing grid
- **Issue #225** (closed): layout: place the 15 off-grid pin labels on the 0.42 µm routing grid across the four shipped cells
- **PR #238**: refactor(sim): remove single-cell characterization mode, one-mode CLI
- **Issue #211** (closed): Remove bootstrap single-cell mode in sim/characterize: build_request, characterize_and_record and SG13G2_INV_1
- **PR #226**: fix(manifests): check pinned-object elements of list evidence entries
- **Issue #220** (closed): manifest-pin CI check skips list-shaped evidence entries, so the eight item-5 citation pins are unguarded in tool-free CI
- **PR #242**: feat(manifests): content-pin check-ci.sh in item 10 hygiene inventory
- **Issue #233** (closed): Consider content-pinning check-ci.sh in the T1 item 10 hygiene inventory
- **PR #236**: docs(roadmap): cite rows 1/2 tests by name, not stale line numbers
- **Issue #229** (closed): ROADMAP rows 1/2 cite stale test line numbers (test_gen_layouts.py:113,127,129,133)
- **PR #234**: ci: run attestation checks on the merge tree before merge
- **Issue #228** (closed): Attestation content-hash gate can go red on main from two green PRs (semantic merge conflict)
- **PR #227**: test: check every pin label against the routing grid and record the off-grid labels
- **Issue #221** (closed): spec row 4 (pin access on the routing grid) has no check and no tracking issue
- **PR #224**: docs(sim): correct the item 5 timing tolerance rationale
- **Issue #222** (closed): sim/item5/request.py's 2 % tolerance rationale quotes a stale worst-case drift (~0.03 %, not the recorded 0.058 %)
- **PR #219**: refactor(manifests): route item10 audit checks through check-ci.sh stages
- **Issue #218** (closed): Route manifests/inventories/item10.json checks through check-ci.sh instead of duplicating CI commands
- **Issue #213** (closed): fix: re-attest item9.analog.attest.json after PR #199 updated design/gen_netlists.py
- **PR #197**: feat(sim): grade T1 item 5 analog met with klt sim row-9 corner evidence
- **Issue #180** (closed): T1 item 5 analog: commit klt sim corner evidence for the four generated cells with a declared spec-row set
- **PR #195**: refactor: share one forced_strip_profile context manager between gen_controls and ForcedNotch
- **Issue #192** (closed): Share the notch profile override between DRC controls and layout tests
- **PR #191**: docs: link roadmap evidence grade to the committed signoff report
- **Issue #188** (closed): Link the roadmap evidence grade to the committed signoff report
- **PR #186**: feat: add multi-corner STA and functional-verification evidence to the add8 flow (T1 item 5 digital)
- **Issue #175** (closed): T1 item 5 digital: add klt sta and klt functional-verification to the add8 flow and cite both
- **PR #212**: docs: give the signoff-manifest and characterization tails their own headings in layout/README.md
- **Issue #208** (closed): layout/README.md: the LVS-evidence section's tail outlines signoff-manifest and characterization records as part of the #42/#73 LVS result
- **PR #207**: docs: give the recorded LVS result its own heading in layout/README.md
- **Issue #206** (closed): layout/README.md: the #198 re-verification subsection outlines the LVS signoff result under itself
- **PR #203**: fix: route a diffusion-driven gate as a terminal of its net's Metal1 track
- **Issue #201** (closed): layout: generated buffer leaves its internal gate disconnected from the Metal1 track
- **PR #193**: feat: pin IHP-Open-PDK in characterization records and attest T1 item 9 analog

### 2026-11-22

- **PR #200**: docs(layout): document isolated re-verification of committed LVS reports
- **Issue #198** (closed): Document how to reproduce the committed LVS checks and diagnose deck drift
- **PR #199**: fix: compare generated netlists byte-for-byte and gate LVS --check on the generator
- **Issue #196** (closed): Reuse the generator freshness check for LVS reference netlists

### 2026-11-21

- **PR #185**: feat: verify document pins for digital item 6 signoff
- **Issue #174** (closed): T1 item 6 digital: record not_applicable for the add8 partition by citing the ratified spec table directly, and teach check_attestations.py the form

### 2026-11-18

- **Issue #159** (closed, not planned): Trim merge-lap narrative from layout/README.md: history already in git, WORK_LOG and the signoff report

### 2026-11-17

- **PR #165**: check_library: report an empty provenance stamp instead of passing fresh
- **Issue #154** (closed): check_library: an empty provenance stamp reports fresh on both sides
- **PR #146**: fix(sim): pass --wait-for-capacity on batch klt characterize submits
- **Issue #142** (closed): sim/characterize: run_klt never passes --wait-for-capacity on a batch klt characterize submit
- **Issue #115** (closed): Report upstream: generate-agents-md.sh is shipped into installed .loom/scripts/, where it cannot run

### 2026-11-16

- **PR #151**: fix: reap characterize_and_record's klt scratch dir via caller-owned workdir
- **Issue #149** (closed): sim: run_klt leaves an unreaped /tmp scratch dir when called without workdir
- **PR #155**: docs: point ROADMAP Liberty row at the current characterize record
- **PR #153**: check_library: flag a sidecar repo_commit that disagrees with the record's stamp
- **PR #148**: fix: derive the Liberty view name from the characterization corner
- **Issue #147** (closed): check_library never relates the sidecar's repo_commit to the record stamp, so a sidecar repointed at another tree's record passes
- **Issue #144** (closed): ROADMAP.md still cites superseded (dirty) record 20261115-171205-3462cc8 in the present tense
- **Issue #143** (closed): Liberty library name and default view path are hard-coded to tt, so --corner ff|ss cannot produce a correctly-named library view
- **PR #150**: test: pin characterize_library's capture-before-write provenance ordering
- **PR #145**: fix: fail check_library on dirty provenance stamps
- **PR #141**: feat: add --corner selection to the sim.characterize CLI
- **PR #139**: fix: guard non-object JSON top level in check_attestations --manifest mode
- **PR #135**: fix: make manifest-pins fail on zero pins and unreadable manifests
- **PR #98**: fix: regenerate the TT Liberty view's provenance against the current config (T1 #8 [analog] MET)
- **Issue #140** (closed): Add --corner to the sim.characterize CLI the docs say selects FF/SS
- **Issue #138** (closed): test_runner_provenance pins the shared-snapshot contract but not the capture-before-write ordering it exists to protect
- **Issue #137** (closed): check_attestations --manifest tracebacks on a valid-JSON manifest that is not an object
- **Issue #134** (closed): Committed Liberty evidence on main stamps a dirty tree, and no check can fail on it
- **Issue #129** (closed): manifest-pins stage passes vacuously when a manifest carries zero object pins
- **Issue #124** (closed): test_committed_tree_config_pin_is_fresh docstring names a superseded record id
- **Issue #82** (closed): Liberty view provenance pins a config SHA-256 that no longer matches the tree, blocking T1 item 8

### 2026-11-15

- **PR #131**: sim/characterize: record the simulator version in evidence records and the Liberty sidecar
- **Issue #125** (closed): Characterization records never record the simulator version (ngspice); only klt's is captured
- **PR #128**: ci: gate manifest evidence pins against the envelopes they name
- **PR #127**: docs: record items 1 and 10 fix-round re-attestations in the #103 note
- **PR #122**: check_library: pin the view's declared corner and narrow the freshness claim to what is checked
- **PR #126**: fix: regenerate the recorded notch controls from a committed, CI-checked table
- **PR #118**: layout: record the notch predicate's merged admit (opening <= 0) as a fourth DRC control
- **PR #113**: refactor: fold process section into CHAR_CORNER_PVT, drop unused Corner/FAMILIES/CORNERS layer
- **PR #112**: ci: gate attestation envelopes against the committed files and re-attest items 1, 9 and 10
- **PR #108**: verification: implement the documented RTL_DIR override
- **PR #107**: fix: require cell and corner inside one record block in check_library step 4
- **PR #106**: docs: correct design/ and views/ sub-README summaries to tracked content
- **PR #105**: fix: enforce schema_version == 1 in gen_netlists.validate
- **PR #104**: layout: make the strip-notch refusal pitch-, layer- and strip-aware
- **PR #101**: docs: re-derive ROADMAP snapshot against main @ 176f794
- **PR #100**: fix: require the nsd layer and classify its absence as an exit-2 config error
- **PR #97**: refactor: remove never-read locals, dead CellSpec field and keep_artifacts knob
- **PR #94**: sim/characterize: derive check_library default paths from LIBRARY_NAME and __file__
- **PR #90**: build: hold the CI check list once in check-ci.sh and call it from all three places
- **Issue #130** (closed): Mint the T1 item 8 attestation envelope for the refreshed Liberty view (view is now fresh)
- **Issue #117** (closed): layout/README.md re-attestation note omits item 1 (added in PR #112's fix round)
- **Issue #116** (closed): main's committed signoff report overstates T1 by six partitions (11/22 committed vs 5/22 re-graded)
- **Issue #119** (closed): check_library: the freshness check claims to catch a hand-edited Liberty view but never reads the view's contents
- **Issue #120** (closed): layout: recorded DRC controls have no committed regeneration recipe (the stream's cell-name override is undocumented)
- **Issue #114** (closed): layout: the notch predicate's `opening <= 0` (merged-shapes) admit row has no DRC control behind it
- **Issue #111** (closed): Remove unused generality in sim/harness: corner-matrix kind, extra/notes slot, fs/sf corners
- **Issue #109** (closed): Remove unused Corner/FAMILIES/CORNERS generality in sim/harness/corners.py
- **Issue #103** (closed): T1 item 10 attestation hashes drift silently from the files they attest
- **Issue #102** (closed): check_library: the evidence-record step matches cell and corner as loose substrings, so a record with no tt measurements passes as fresh
- **Issue #96** (closed): ROADMAP: the Now list's item 4 and the blocked entry describe work main has already delivered
- **Issue #95** (closed): Enforce or drop schema_version: both generators advertise a config contract version they never check
- **Issue #89** (closed): verification: the documented RTL_DIR override is read by nothing, so a gate-level run silently tests the behavioral RTL
- **Issue #88** (closed): sim/characterize: derive the Liberty view and records paths in check_library.py instead of retyping them
- **Issue #87** (closed): Sub-READMEs still claim xschem schematics and LEF views the repo does not track
- **Issue #86** (closed): layout: the notch refusal is pitch-independent, but a notch only violates when the opening is narrower than activ_space_nm
- **Issue #81** (closed): Hold the CI check list in one place: ci.yml, package.json and README.md each carry their own copy
- **Issue #80** (closed): gen_layouts: nsd is in OPTIONAL_LAYERS but the tap code requires it, so a missing nsd exits 3 instead of 2
- **Issue #77** (closed): Remove never-read locals, a dead CellSpec field and the keep_artifacts knob in layout/gen_layouts.py and sim/characterize/request.py

### 2026-11-14

- **PR #93**: chore: remove stale ngspice-harness gitignore rules and duplicate flow/build entry
- **PR #85**: feat: step the diffusion outline so one strip can hold mixed finger widths
- **PR #72**: docs: roadmap as of 2026-11-13
- **Issue #91** (closed): Remove .gitignore rules left over from the removed local-ngspice harness half, and the duplicate flow scratch-dir entry
- **Issue #74** (closed): layout: place devices of different finger widths in one diffusion strip (and2, or2, a21oi, o21ai)
- **PR #84**: docs: state the recorded cell evidence in the README Status block
- **PR #83**: feat: cite the cocotb testbench and hygiene inventory for T1 items 9 and 10
- **PR #79**: feat: generate well and substrate taps, closing analog LVS on all four cells
- **Issue #76** (closed): README: bring the Status section and repo-layout tree in line with what is on main
- **Issue #75** (closed): manifests: cite the committed Liberty view, cocotb testbench and hygiene inventory for T1 items 8, 9, 10 and regrade
- **Issue #73** (closed): layout: draw well and substrate taps in gen_layouts.py and re-run LVS on the four cells

### 2026-11-13

- **PR #71**: ci: pin pytest to 9.2.0 and split the harness README's dependency claim
- **PR #68**: build: point check:ci and test at the real CI commands, collapse four test runs into one
- **PR #67**: chore: gate the committed SG13G2 netlists in CI, drop the demo placeholders
- **PR #63**: refactor(characterize): one cell-entry builder, and docs that match the committed .lib
- **Issue #70** (closed): Pin the pytest version CI installs and fix the 'no third-party dependencies' contradiction in sim/harness/README.md
- **Issue #66** (closed): Wire package.json check scripts to the real CI commands: they print 'No checks configured' and exit 0
- **Issue #65** (closed): Remove committed demo_* placeholder netlists from design/netlists and gate the real cell netlists in CI instead
- **Issue #58** (closed): Deduplicate cell-entry building in sim/characterize/request.py and fix stale 'no cells / writes no Liberty' docs
- **PR #61**: refactor(sim/harness): drop the unused tb.json manifest adapter
- **Issue #54** (closed): Remove unused from_manifest and MANIFEST_KEYS from sim/harness/evidence.py

### 2026-11-12

- **PR #53**: refactor(sim): remove unused corner-set registry and PVT grid
- **Issue #51** (closed): Remove unused corner-set registry and PvtPoint grid from sim/harness/corners.py

### 2026-11-10

- **PR #50**: refactor(sim): remove unused constants from sim/harness/__init__.py
- **Issue #34** (closed): Remove unused harness constants and test-only corner-set layer in sim/harness

### 2026-11-07

- **PR #46**: feat(layout): LVS runner, recorded LVS reports and analog T1 citations
- **PR #48**: refactor(gen): share check/write/prune logic between generators
- **PR #43**: ci: add tool-free CI workflow and README reproduction commands
- **PR #45**: feat(views): characterize generated cells to a committed TT Liberty view
- **PR #44**: feat(flow): record routed add8 GDS and klt drc evidence for T1 digital items 2, 3
- **Issue #42** (closed): Analog T1 evidence: LVS on generated cells and manifest citations for items 1, 2, 4
- **Issue #47** (closed): Dedupe check/main sync logic shared by gen_netlists.py and gen_layouts.py
- **Issue #38** (closed): No open work toward T1 after #27, and no CI workflow on main
- **Issue #39** (closed): CI workflow on main and T1 item 10 inventory
- **Issue #40** (closed): Characterize generated cells to a committed Liberty view in views/ (spec row 9)
- **Issue #41** (closed): Digital T1 evidence: routed add8 GDS and klt drc report (items 2, 3)

### 2026-11-06

- **PR #36**: feat(layout): place multi-finger devices as adjacent poly columns
- **Issue #35** (closed): layout: place multi-finger devices in gen_layouts.py so drive-2 and 4-input cells lay out
- **PR #32**: refactor(sim): remove dead PVT-grid and sabotage helpers
- **Issue #31** (closed): Remove dead grid helpers left in sim/harness/corners.py after #21
- **PR #29**: refactor(sim): remove unexercised local-ngspice half of sim/harness
- **PR #28**: feat(manifests): add block manifest and graded klt signoff T1 report
- **PR #12**: docs(spec): add target-specification decision record and sync README table
- **Issue #21** (closed): Remove unexercised local-ngspice half of sim/harness (cli, runner, testbench, pdk, toolchain)
- **Issue #27** (closed): manifests: block manifest and first graded klt signoff T1 verdict
- **Issue #1** (closed): Ratify the target specification

### 2026-11-05

- **PR #23**: feat: add config-driven static-CMOS cell layout generator with --check
- **PR #20**: fix: preload psp103.osdi and record first real klt characterize run
- **PR #19**: refactor: route characterization driver through harness corners and validated evidence
- **Issue #22** (closed): Add a config-driven cell layout generator (netlist + process config -> GDS) with --check
- **Issue #17** (closed): Consolidate characterize driver onto harness corners and CharacterizationExtensions
- **Issue #8** (closed): sim: drive klt characterize for a baseline sg13g2_stdcell cell and record evidence
- **Issue #2** (closed): Harness bootstrap

### 2026-11-04

- **PR #18**: feat: reject generator-colliding pin names and add configurable width grid
- **PR #15**: feat: add add8 baseline flow on sg13g2_stdcell with recorded power gates
- **PR #14**: feat: add klt characterize driver and append-only per-arc evidence records
- **PR #13**: feat: add draft characterization corner set and validated characterization evidence
- **PR #11**: feat: add PDK-independent static-CMOS netlist generator
- **PR #10**: feat: add __main__.py so the sim harness runs as a module
- **PR #6**: Resync Loom 0.19.382 → 0.19.1263 ahead of fleet admission
- **Issue #16** (closed): gen_netlists: reject pin names colliding with generated nodes; make width grid a config key
- **Issue #9** (closed): flow: synthesis + place-and-route skeleton and baseline benchmark against sg13g2_stdcell
- **Issue #7** (closed): sim/harness: register characterization corners and validated evidence fields
- **Issue #5** (closed): Land a PDK-independent static-CMOS netlist generator (topology from boolean functions)
- **Issue #4** (closed): sim/harness: no __main__.py, so documented 'python -m sim.harness' fails
