# 0002 — Attestation pin granularity

Status: RATIFIED

Issue: #110. This record is ratified by its own PR being reviewed and merged with
both reviewer keys (`ratification/ee-key/`, `ratification/market-key/`), neither
held by an author of the PR or the design. The `Status:` line above is flipped to
`RATIFIED` in that PR after both keys post and before merge (`CLAUDE.md`).

## Question

Should a `klt signoff --attest` envelope bind every inventory input by byte hash,
when the check that accompanies the input is a predicate whose truth does not
depend on the file's bytes? While the drift was silent this was a hygiene
question; PR #112's CI gate (`check_attestations.py`, merged in `206dac1`) makes
pin drift loud and **blocking**, so the cost of a coarser-than-needed pin is now
paid on every ordinary edit to a pinned file.

## Measured state at this PR's head

On 2026-12-12 at `d441a9d`, after the merge of `main` at `49d8f7e`,
`./check-ci.sh attestations` verified 45 hashes across seven envelopes and
`./check-ci.sh manifest-pins` verified all 29 evidence pins. The pin table and
manifest comparison below use this revision.

At the earlier snapshot `ee114ac` (2026-12-07), the same counts passed after
the README relocation (`4c0a867`) and item 10 re-mint (`58892d4`). Since
then the generator digest has changed in two envelopes and the report and
analog item 9 inventory have moved to a newer klt build.

The policy covers five envelopes (items 1, 2, 9 digital, 9 analog and 10).
Together they contain 33 member pins (6 item 1, 4 item 2, 3 digital item 9,
16 analog item 9, 4 item 10). The measurement also includes the two
item 8 envelopes because `check_attestations.py` checks every envelope on disk.
Issue #110 leaves item 8's characterization and flow evidence to #82 / PR #98.

Earlier observations explain the cost this policy addresses. On 2026-11-15
(`206dac144633`), 19 recorded hashes across four envelopes matched, yet the
committed T1 count was 11 against a fresh 10. Issue #110 also records four
drifted member pins at `ef9e57f` and two at filing. On 2026-11-23
(`396de0f`), the policy covered 16 pins in four envelopes.

### Envelope member pins vs the tree

```
$ python3 manifests/check_attestations.py
check_attestations: 45 recorded hashes across 7 envelopes all match the tree
(exit 0)
```

At `d441a9d` the loop below finds 33 matching member pins across the five
policy envelopes. Item 8 adds six more (two analog and four digital). Six
inventory-backed envelopes each record one inventory hash. The checker
deduplicates repeated (path, digest) pairs within each envelope, giving
33 + 6 + 6 = **45 recorded hashes**. (At `51026b1` the count was 32 + 6 + 6 = 44;
the 33rd pin is `sim/harness/klt.py`, added to the item 9 analog envelope since.) At `396de0f` the same loop found 16
policy member pins and three item 8 member pins, and the checker reported
23 hashes across five envelopes.

### Committed grade vs fresh grade

At `d441a9d`, both `.build.version` in `manifests/signoff-report.json`
and `.pins.tools.klt` in `manifests/inventories/item9.analog.json` record
`0.10.1.dev1514+g361873286a7c`. Running that build on 2026-12-12 reproduced
the committed grade of **19/22 T1 items met** and one `not_applicable`.

```
$ klt signoff --manifest manifests/sg13g2-stdcells.json \
      --check manifests/signoff-report.json
status: match
doc_drift: false
(exit 0)
```

Running the same command at `d441a9d` with the comparison build
(`0.10.1.dev112+g995164d46fa5`) returned `status: drifted` (exit 3).
The recorded build reports the DRC deck as current for both item 3 partitions.
The comparison build returned `None` for `items.4.citation.deck_drift`
(analog) and `items.5.citation.deck_drift` (digital). These differences caused
the drift verdict even though the T1 counts agreed. The checker reported
`doc_drift: true` for checklist wording and `build_skew` separately.

Digital items 7 and 11 are met. Analog item 5 still discloses four
`input CHANGED` citations for input members 3–6 of 8, the `klt sim` reports
`sim/item5/records/20261121-135717-f5cb68a/sg13g2_inv_{2,4}.{function,timing}.report.json`,
which cite the `inv_2` and `inv_4` netlists. Issue #332 tracks the stale
netlist closure in those reports.

**Earlier manifest checks.** At `ee114ac` on 2026-12-07 the report recorded
`0.10.1.dev692+g460e0d96fbae` and 19/22 with one `not_applicable`. The
two-build comparison ran at `33789d6` later that day.

| build | `status` | `doc_drift` | `build_skew` | exit |
|---|---|---|---|---|
| `460e0d96fbae` (recorded) | `match` | `false` | none | 0 |
| `995164d46fa5` (comparison) | `match` | **`true`** | yes | 0 |

At `33789d6` the comparison build reported only checklist wording differences
in `items.6.text`, `items.7.text`, `items.20.notes.0`, `items.21.notes.0`
and `source_doc_content_hash`, which the checker excludes from the verdict.

At `51026b1` on 2026-12-05, the recorded build (`c883ff3fa255`) and the
comparison build both returned `match`, `doc_drift: false` and exit 0 for
19/22 with one `not_applicable`. The comparison build also reported
`build_skew`. [December 5 recorded klt source](https://github.com/2AMLogic/klayout-tools/commit/c883ff3fa2554da374c3ea1b35fe1cc9239b4e33) · [Comparison klt source](https://github.com/2AMLogic/klayout-tools/commit/995164d46fa51190438df194d8a75507420982e9)

On 2026-12-03 at `24819dc`, the committed grade was **17/22**. Its recorded
build (`368d3dedaf37`) matched with `doc_drift: false`. The comparison
build (`5b4b265961f6`) matched with `doc_drift: true` and `build_skew`
because the checklist wording and source document hash had changed.

The 2026-11-30 comparison at `62ff430` returned `drifted` (exit 3) with
17 differences under `items.8.*` and the same T1 count in both grades.
Here `items.8` is the report's zero-based index for T1 item 5 analog.
The 2026-11-15 comparison instead found a stale item 1 citation after an
envelope was re-minted. A re-mint can change the digest the manifest pins
even when the underlying checks still pass.

### Churn history of one predicate pin

`README.md`'s item 10 pin was observed stale at **three distinct (committed,
tree) hash pairs** during this issue's lifetime (one per 2026-11-15 observation
point: the filing, the body's `ef9e57f` table, and the champion's re-measure),
with `fresh_status: pass` every time it was checked — every one of those drifts
came from an ordinary README edit, and every one invalidated an attestation
that was still true. The pin and file matched at a fourth pair on 2026-11-15,
a fifth at `24819dc` (`00ae975fee0365d0d`), a sixth at `bc36147`
(`2a48eeaee12b6fad9`) and a seventh at `51026b1` (`ed51367139c18dd1a`).
An eighth pair, **matching**, was observed after the relocation: the item 10
README pin and `git show <rev>:README.md | sha256sum` share the prefix
`6fa9eff6b9e5b74ca` at `4c0a867`, `58892d4` and `33789d6`. The three stale
observations above stand; the eighth shows the pin holding once status updates
moved to `STATUS.md`.

## Classification of every pinned path

Two classes:

- **content-bearing** — the exact bytes identify a design source, generated
  artifact, reviewed bench or gate implementation. A passing rerun alone
  cannot establish which version was reviewed.
- **predicate-bearing** — the check verifies a property such as a hygiene
  file's presence. A byte pin also detects edits that preserve that property.

At `d441a9d` on 2026-12-12, all 33 member digests in the five policy envelopes
(`manifests/envelopes/{item1.analog,item2.analog,item9.digital,item9.analog,item10}.attest.json`)
matched the file bytes. Only the two pins for `design/gen_netlists.py`
changed since `ee114ac`, where both had the prefix `3368146511ff0b26d`.

```bash
for f in manifests/envelopes/*.json; do python3 -I -c "
import json,sys,hashlib,pathlib
d=json.load(open(sys.argv[1]))
for c in d['attestation']['checks']:
    p,h=c.get('path'),c.get('content_hash')
    if p and h:
        fresh='sha256:'+hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
        print(('MATCH' if fresh==h else 'DRIFT'), p, h[:24], fresh[:24])
" "$f"; done
```

The loop also prints item 8's six member pins (two analog and four digital).
The table covers the five policy envelopes.

| envelope | pinned path | pin (sha256:…) | class | why |
|---|---|---|---|---|
| item1.analog | `design/gen_netlists.py` | `c71bd4eb760215251` | content-bearing | the generator also implements the freshness check. Its byte pin identifies the reviewed check even when a change leaves its output identical |
| item1.analog | `layout/example_config.json` | `a9431e088eebbca9b` | content-bearing | the generator checks the netlists derived from this config. Item 9 analog also uses the config as a measurement input, so both envelopes retain its exact bytes |
| item1.analog | `layout/lvs/netlists/sg13g2_inv_1.spice` | `65aa1e3c6e10bc76c` | content-bearing | the attested design source itself; the check regenerates and compares these bytes |
| item1.analog | `layout/lvs/netlists/sg13g2_inv_2.spice` | `1eadd5b3f14c1a474` | content-bearing | as above |
| item1.analog | `layout/lvs/netlists/sg13g2_inv_4.spice` | `18fcc23dcf1c42005` | content-bearing | as above |
| item1.analog | `layout/lvs/netlists/sg13g2_nand2_1.spice` | `1fc9770ab7c6d2a87` | content-bearing | as above |
| item2.analog | `layout/gds/sg13g2_inv_1.gds` | `e5942af435743be27` | content-bearing | the attested layout artifact; the DRC/LVS evidence was produced from these bytes |
| item2.analog | `layout/gds/sg13g2_inv_2.gds` | `73f8d732af8418431` | content-bearing | as above |
| item2.analog | `layout/gds/sg13g2_inv_4.gds` | `9ef5817bbba510eab` | content-bearing | as above |
| item2.analog | `layout/gds/sg13g2_nand2_1.gds` | `12f02067276b8d3c9` | content-bearing | as above |
| item9.digital | `verification/test_add8.py` | `7c8b826232f08fc00` | content-bearing | the file is the bench. The digest identifies the exact bench bytes that were reviewed; the item's `cold_start` command (`sh verification/cold_start.sh`, `timeout_s` 1800) separately verifies their behavior, and it **does run** under `--check` (the inventory does not declare `local_only`; measured below). Two different guarantees, both kept: an edit to the bench stales the pin even if the rerun still passes, which is the point of reviewing bench bytes |
| item9.digital | `verification/Makefile` | `6d3d7d71a0f07a8eb` | content-bearing | drives the same bench; same two guarantees |
| item9.digital | `verification/cold_start.sh` | `7bf48dc164e2f6fc6` | content-bearing | provisions and runs the bench, and is itself the command the rerun executes; same two guarantees |
| item10 | `.github/workflows/ci.yml` | `3ce3c2053da7ac0db` | predicate-bearing | the inventory checks presence and runs the three audit commands in `check-ci.sh`. Its byte pin lets the tool-free checker detect edits to the triggers and steps that schedule the gates. A reviewer runs the checker independently if the workflow cannot run it |
| item10 | `README.md` | `6fa9eff6b9e5b74ca` | predicate-bearing | the inventory checks presence, but item 10 grades the README itself, so its bytes keep their pin (see Policy). A presence-only entry would reduce the graded artifact to "a file exists" |
| item10 | `LICENSE` | `cfc7749b96f63bd31` | predicate-bearing | the inventory checks presence. The file has zero measured churn, so its byte pin costs nothing and keeps the licence text identity bound (see Policy) |
| item10 | `check-ci.sh` | `7e1d1855198a8f2a1` | content-bearing | the file's bytes *are* the three audit gates the inventory's `netlists-fresh`, `layouts-fresh` and `flow-evidence-accepts-committed-record` checks run (`./check-ci.sh <stage>`); its own inventory description says it is pinned so that a weakening edit to a stage function stales the attestation. A presence-only entry would let a gutted gate keep a passing attestation, so it keeps its byte pin (`README.md` already states this: editing it "requires re-minting the item 10 envelope") |
| item9.analog | `design/gen_netlists.py` | `c71bd4eb760215251` | content-bearing | generates the reference cell netlists used for measurements. The item 5 request builder also imports its Boolean parser and evaluator |
| item9.analog | `layout/example_config.json` | `a9431e088eebbca9b` | content-bearing | defines the measured cells. The characterization tests build requests from it and the freshness checker verifies its hash against the committed provenance |
| item9.analog | `sim/characterize/__main__.py` | `a60b7526de2d6fca4` | content-bearing | dispatches the full characterization command to the runner. The inventory records this entry point in `documented_argv`. It is a 5-line import shim, byte-identical to `sim/item5/__main__.py` (shared digest), so the digest binds the dispatch bytes only; the two files' roles differ by path, not by bytes |
| item9.analog | `sim/characterize/check_library.py` | `60c8f790902f7395d` | content-bearing | the cold start runs this checker on the committed Liberty view, sidecar and evidence record. The pin identifies the reviewed checker |
| item9.analog | `sim/characterize/cold_start.sh` | `df5e9a92f2678cf51` | content-bearing | the inventory executes this script as `cold_start.argv`. Its bytes specify which tests and freshness checks run |
| item9.analog | `sim/characterize/request.py` | `432aa501dbdf51cea` | content-bearing | builds the characterization request. The cold-start tests call the builder and check cell entries, corner settings and lookup-table axes |
| item9.analog | `sim/characterize/runner.py` | `b10c30781a4f44059` | content-bearing | drives klt and writes measurement records. The cold-start tests exercise record construction and appending with synthetic responses |
| item9.analog | `sim/characterize/tests/test_request.py` | `6e7d3691ef1bc2c36` | content-bearing | the cold start runs this unittest module directly. Its assertions define which changes to requests and records the tests detect |
| item9.analog | `sim/harness/corners.py` | `9117e46cae3cce8fe` | content-bearing | supplies the corner parameters. The cold-start tests compare the generated request with the process, voltage and temperature in this table |
| item9.analog | `sim/harness/evidence.py` | `cbca58ced79323902` | content-bearing | defines the characterization evidence fields and their validation. The cold-start record tests construct and validate these fields |
| item9.analog | `sim/harness/klt.py` | `29ac7cf728d551b38` | content-bearing | runner code shared by the klt-driving runners: the batch capacity-wait rule and the `klt --version` probe whose text the simulation records carry. The item 9 attester takes its tool version from its own `build_version()`, not from this helper (changing the helper's output changed this digest but left check 35 passing), so the pin identifies the reviewed runner code rather than feeding the pinned-klt check |
| item9.analog | `sim/harness/report.py` | `a616f08ff790f4216` | content-bearing | allocates evidence record IDs and handles provenance stamps. The cold-start tests exercise append behavior and the freshness checker reads the stamps |
| item9.analog | `sim/item5/__main__.py` | `a60b7526de2d6fca4` | content-bearing | dispatches the separate item 5 simulation command. A 5-line import shim, byte-identical to `sim/characterize/__main__.py`; the digest binds the dispatch bytes only. Coverage note, not a property of the bytes: the analog cold start does not invoke this entry point |
| item9.analog | `sim/item5/request.py` | `fea6f8a5879abfc98` | content-bearing | builds the function and timing requests and SPICE stimuli for item 5. CI exercises these builders in the item 5 tests |
| item9.analog | `sim/item5/runner.py` | `111c1cea88e1063a2` | content-bearing | drives the item 5 klt simulations and writes their evidence. The analog cold start does not run these sweeps |
| item9.analog | `sim/item5/tests/test_request.py` | `a10569a6739a96b9d` | content-bearing | contains the item 5 builder assertions that CI collects through `./check-ci.sh tests`. The analog cold start runs a different test module |

**Analog cold-start coverage.** In
`manifests/inventories/item9.analog.json`, `testbenches` lists the 16 paths
whose bytes the envelope identifies. The executed command is
`sh sim/characterize/cold_start.sh`. It runs
`python3 -m unittest sim.characterize.tests.test_request` (14 tests at
`d441a9d`) and `python3 -m sim.characterize.check_library` (fresh). The
inventory's `documented_argv` records how to run full SPICE characterization
with the pinned PDK. Item 5 has its own simulation driver and its builder
tests run separately in CI (`python3 -m pytest -q sim/item5/tests/test_request.py`,
29 passed at `d441a9d`). At that revision, the item 9 analog envelope
`--check` with its pinned klt (`0.10.1.dev1514+g361873286a7c`) returned
`status: match` and `fresh_status: pass` (exit 0). With `995164d46fa5` the
cold start also passed, but check 35 detected the tool-version mismatch
(35 of 36 checks passed, exit 3). At `51026b1`, the envelope matched its
then-pinned klt (`368d3dedaf37`). Full characterization and the item 5
sweeps require separate runs. Each digest identifies the reviewed bytes even
where the cold start exercises only part of the implementation.

**Count at `d441a9d`.** Three of the 33 entries are predicate-bearing
(`README.md`, `LICENSE` and `.github/workflows/ci.yml`). The 30 content-bearing
entries comprise two item 1 sources and four derived netlists, four item 2 GDS
files, three digital and 16 analog item 9 bench files, and item 10's
`check-ci.sh`. The generator and its config each occur in two envelopes.
Item 1 verifies their relationship to the netlists, and item 9 identifies
the inputs to the reviewed bench. The stricter requirement governs both pins.

Count at `396de0f`: **5 predicate-bearing, 11 content-bearing**. The content-bearing set is
the generated artifacts (4 LVS netlists, 4 GDS) plus the 3 item 9 bench files,
which are content-bearing because the digest identifies the reviewed bench
bytes, a guarantee the cold-start rerun does not give (the rerun checks
behavior, not which bytes were reviewed). The
predicate-bearing set is the 2 item 1 inputs and the 3 item 10 hygiene files.

## Policy

**Recommend option (a). Keep raw SHA-256 byte pins on all 33 entries.**
For the 30 content-bearing entries, the digest identifies the reviewed
source, artifact, bench or gate implementation. Contributors re-mint after
an edit even when the bench still passes or the generated bytes are identical.
The other three entries check for the presence of the README, licence and CI
workflow. Their byte pins also bind what readers, users and CI rely on inside
those files.

**Keep the byte pins on `README.md` and `LICENSE`, unconditionally.**
This record does not migrate either to presence-only.

- `README.md` is what item 10 grades: the block description, the spec table
  and the reproduction instructions. A presence-only entry would grade "a
  file exists" and replace a mechanical binding with an author-review
  promise. In a copy of `24819dc`, item 10 minted with presence on both
  documents still returned `status: match` and `fresh_status: pass` after
  both were emptied. The measured cost of the byte pin is a re-mint after a
  README edit (three stale observations above). The re-mint gives a reviewer
  a chance to inspect the edited bytes.

  Item 10 of `docs/design-evidence-tiers.md` also requires inventoried
  hygiene files to be stable by construction. Until 2026-12-07 this README
  carried a living `## Status` section, and the grader reported item 10 as
  `met` in both partitions even so, because its inventory checks measure
  presence, digests and the listed commands, not whether status belongs in
  the README. That stability clause was tracked as an open gap in #371. #371
  is decided and closed (`state_reason: completed`). Its resolution (comment
  7465555839, 2026-12-06) chose option `a`: move the living status to an
  uninventoried `STATUS.md` and have the README link to it, as described in
  klayout-tools#5603. The choice of relocating over dropping the README from
  the hygiene inventory is that resolution's, not this record's, and this
  record does not alter it. The relocation landed on `main` as `4c0a867` and
  the item 10 envelope was re-minted at `58892d4`. At `ee114ac`, `README.md:16`
  points to `STATUS.md`. The layout in which the README held the status is
  history: the README churn counted above (seven pin/tree pairs before the
  relocation, the seventh following `257e6a4`, which added a bullet to the CI stage list) was measured
  under it. The README keeps its byte pin, which is the pin-granularity
  decision this record makes; ordinary status updates now go in `STATUS.md`,
  which is not inventoried, so they no longer stale item 10.
- `LICENSE` has one commit in its history (`8851ab2`, initial;
  `git log --follow -- LICENSE` through `51026b1`). Its byte pin has cost
  nothing measured, so there is no churn to relieve, and a presence-only
  entry would trade a byte pin for a licence-text checker to maintain. It
  keeps the pin.

### The `ci.yml` pin

`check-ci.sh` implements the gates and `.github/workflows/ci.yml` determines
when and whether they run. Item 10 keeps a byte pin on each. When
`./check-ci.sh attestations` runs, an edit to a stage function, the workflow
command that invokes it, or a trigger makes the corresponding pin stale.
The contributor reviews the diff and re-mints item 10. This also applies to
a formatting-only edit.

**Defer #362 until this repository observes a formatting-only workflow
edit.** Through `fa674ff`, `git log -- .github/workflows/ci.yml` lists eleven
revisions. Hashing each version's bytes and applying klt's
`signoff_attest_canonical_yaml.content_digest` to the same bytes with no
`select` gives eleven distinct raw hashes and eleven distinct canonical
hashes. Canonical YAML would have spared zero re-mints here. A future
revision whose raw hash changes while its canonical hash matches its
predecessor would give the keys a concrete case for reconsideration. This
threshold uses local history because it is this workflow whose per-PR
coverage and re-mint cost would change.

Under #362, the tool-free checker would verify only the workflow’s existence
on each PR.
Klt can detect a changed workflow command at grading time, but this CI has
no scheduled klt grading step. At `fa674ff` the workflow's raw digest starts
with `3ce3c2053da7ac0db` and its canonical digest with `84adff6179a40a40b`.
Substituting the canonical digest in a copy of item 10 gives one mismatch
in five hashes in the current tool-free checker. The mismatch is the
workflow itself. Skipping that comparison would also let a present workflow
with a required step removed pass the checker. Retaining the raw digest
preserves that check for both the scheduler and the script it runs.

Both sibling libraries use bare item 10 paths for the README, licence
and workflow. Their envelopes record `sha256-raw-bytes`. At `0cf04c3`,
sg13cmos5l also greps the README for reproduction instructions and uses
`ci-runs-signoff-check` to look for the literal `scripts/check_signoff.sh`
in `ci.yml`. These checks can run without a YAML parser and supplement the
byte pin. A commented-out command would also match the grep.

This record cites the siblings only for the raw-byte pin practice. It draws
no conclusion about whether either sibling satisfies the item 10 stability
clause: at the cited revisions both inventory their README and update status
text in it, so the clause question applies to them as well and is not
decided here. For this repository the stability clause was an open gap
tracked in #371, since resolved by relocating the status to `STATUS.md`. The sg13cmos5l ruling in its record `0008` not to record item 5 as
accepted-unmet is cited only as the precedent for recording a gap, not
accepting it.
[sg13cmos5l inventory](https://github.com/2AMLogic/sg13cmos5l-stdcells/blob/0cf04c3/manifests/item-10-inventory.json) · [sg13cmos5l envelope](https://github.com/2AMLogic/sg13cmos5l-stdcells/blob/0cf04c3/manifests/evidence/item-10-repo-hygiene.json) · [asap7 inventory](https://github.com/2AMLogic/asap7-stdcells/blob/39b3311d/manifests/t1-item10-inventory.json) · [asap7 envelope](https://github.com/2AMLogic/asap7-stdcells/blob/39b3311d/manifests/t1-item10.envelope.json)

### Scope: what upstream will actually accept

Upstream (2AMLogic/klayout-tools#5615) accepts a presence-only entry (and, per
#5862, a canonical-YAML entry) for the item 10 `hygiene` field only —
"the motivating case and the only one where the property is meaningful" — and
refuses item 1 `sources` and item 9 `testbenches` outright (an
`AttestationError` naming the accepted set). This record's own filing of the
gap, 2AMLogic/klayout-tools#5831, was closed as a duplicate of #5615, so
#5615 and its implementation in klayout-tools#6216 establish where the
alternatives are available. All three predicate-bearing paths are item 10
hygiene entries. The schema also constrains items 1 and 9 independently
of this policy.

- **Item 1 `sources` — the option would silently not work.** The manifest
  input binding (`signoff_attest_input.py` `input_binding()`) is not
  key-driven: it reads `normalized["sources"]` and hashes each path itself,
  ignoring the check dict, so a presence-only source's bytes would still be
  folded into the input-set digest the manifest pins — the same binding whose
  re-mint/re-stale sequence is measured above. #5615 records this as a hard
  constraint on any future extension.
- **Item 9 `testbenches`.** Upstream issue #5615 gives the schema rationale
  for keeping byte pins on benches. Each partition inventory separately
  defines the behavior its cold start exercises. At `51026b1`,
  `klt signoff --attest 9 --inventory manifests/inventories/item9.digital.json --check manifests/envelopes/item9.digital.attest.json`
  ran the exhaustive adder bench via `sh verification/cold_start.sh` with
  klt `c883ff3fa255`. It returned `status: match` and `fresh_status: pass`
  (exit 0). The digital envelope now passes all nine checks, including the
  three `dependency_binding` checks absent from the six-check envelope at
  `24819dc`. The analog envelope matched with its own pinned klt. With
  `995164d46fa5`, its cold start passed and all 15 bench hashes matched,
  but the tool-version check (`checks.33` in that envelope at `51026b1`;
  `checks.35` at `ee114ac`, after `sim/harness/klt.py` joined the table) rejected the running klt version (`drifted`, exit 3).

### Alternatives considered

- **(b) bind predicate-bearing inputs by presence or canonical content.**
  Presence would accept an empty README, a replaced licence or a workflow
  that merely exists. The canonical workflow variant in #362 would defer
  detection of changed gates to klt grading for zero observed re-mints saved.
- **(c) automate the re-mint on merge** — rejected: `.github/workflows/ci.yml`
  is tool-free by constraint (`ci.yml:1`), so the automaton must live off-CI and
  would mint evidence on a trigger with no one reviewing the re-run; it also
  hides the moment the envelope changes behind machinery.
- **shrink the item 10 inventory to stop naming the churny files** — rejected
  as an answer to the *pin-granularity* question: that trades away the
  predicate itself (the attestation would stop claiming README/workflow
  hygiene at all), which is worse than re-minting for them. This rejection
  is scoped to pin granularity; it does not foreclose the stability-clause
  path, which #371 has since decided separately (option `a`, relocation).
- **keep the file listed but move the churning content out of it** (upstream's
  "stable by construction" guidance, klayout-tools#5603: keep the content in an
  uninventoried file such as `STATUS.md` and link to it) — not adopted by
  this record: it changes what the README is for rather than how it is pinned,
  and is a content decision outside this record. It was taken in #371
  (option `a`, comment 7465555839, closed 2026-12-07) and landed on `main`
  as `4c0a867`. It is a different alternative from the one above, since it
  keeps the predicate.
- **Hand-edit the committed envelopes to drop the hashes.** The envelopes
  are generated evidence. Contributors review the changed inputs and
  regenerate the affected envelopes with klt.
- **declare presence-only entries in the item 1 / item 9 inventories anyway** —
  not a choice this record can make: #5615's schema accepts the key on
  `hygiene` only and errors elsewhere, and no inventory form expresses it
  today.

## CI consequence of the recommendation

The current `.github/workflows/ci.yml` schedules `./check-ci.sh attestations`
and `./check-ci.sh manifest-pins` on pull requests and pushes to `main`.
The runner has stdlib Python, pytest and jq. With today's byte pins, when
the workflow runs, even a README typo makes the attestation stage fail
until item 10 is re-minted. A merge carrying a stale pin produces the same
failure on `main`. The runner has no klt installation to repair it.

### Re-mint in dependency order

The contributor changing a pinned input reviews the change and re-mints in
an environment with klt installed. For inventory-backed items, use
`klt signoff --attest <item> --inventory <inventory> -o <envelope>`.
The `--check <envelope>` form only compares a fresh result with the saved
one and exits 3 on drift, "never rewriting it" (`klt signoff --help`).

1. Re-mint affected envelopes in dependency order. For an analog bench
   change, re-mint **item 9 analog first**. Whenever that envelope's bytes
   change, **re-mint item 8 analog next**. Item 8 records the SHA-256 of
   the whole `manifests/envelopes/item9.analog.attest.json` file. In a copy
   of `24819dc`, adding a comment to `sim/characterize/request.py` and
   re-minting item 9 passed the cold start. All 28 manifest pins still matched because the inventory hash
   stayed the same. The attestation stage identified item 8's stale
   `73ff91bf…` pin on the item 9 file. Re-minting the dependent
   envelope restored that binding.

   ```sh
   klt signoff --attest 9 --inventory manifests/inventories/item9.analog.json -o manifests/envelopes/item9.analog.attest.json
   klt signoff --attest 8 --inventory manifests/inventories/item8.analog.json -o manifests/envelopes/item8.analog.attest.json
   ```

2. Once the envelopes are final, update affected manifest evidence pins.
   `klt signoff --manifest manifests/sg13g2-stdcells.json --repin` rewrites
   eligible pins whose live hashes the grader re-derived. Run **both**
   `./check-ci.sh attestations` and `./check-ci.sh manifest-pins`. At
   `d441a9d` they passed for 45 hashes across seven envelopes and 29 manifest
   evidence pins, respectively.
3. Regenerate both reports and check the JSON report. Using the text
   rendering as the input to `--check` fails JSON parsing.

   ```sh
   manifest=manifests/sg13g2-stdcells.json
   klt signoff --manifest "$manifest" --format json > manifests/signoff-report.json
   klt signoff --manifest "$manifest" --format text --no-color > manifests/signoff-report.txt
   klt signoff --manifest "$manifest" --check manifests/signoff-report.json
   ```

### Checking a change to the workflow

`manifests/check_attestations.py` checks the raw digest of the inventory
and each of its four hygiene files, including the workflow and `check-ci.sh`.
The five comparisons run in the tool-free attestation stage. Klt grading
also re-hashes the recorded members of `present` checks through
`_attested_check_members()` and `_attested_checks_refusal()` in
`signoff.py` (klayout-tools#4197).

**A workflow can disable its own check.** At `fa674ff`,
`git ls-files .github/workflows` lists only `ci.yml`. If a PR deletes it,
disables its trigger or removes the attestation step, that workflow cannot
be relied on to report the change. An independently invoked checker can
detect a changed or missing workflow file. For PRs changing the workflow, the reviewer
must inspect the proposed triggers and steps and run
`./check-ci.sh attestations` on the proposed tree. This policy assumes no
separate required workflow or branch-protection rule performs that check.

## Related records and issues

- #110 records the original drift observations. The measurements above
  identify the later tree used to verify the pins and grade.
- #103 / PR #112 — the loud gate (merged `206dac1`); the current checker verifies
  byte pins in tool-free CI.
- #362 records the deferred canonical-YAML alternative. Reconsider it after a
  local formatting-only edit yields the same canonical digest as its predecessor.

- #82 / PR #98 — the same shape on item 8's Liberty-view config pin; cited as
  the second data point for the argument, a separate lane.
- 2AMLogic/klayout-tools#5615 — the upstream gap: an inventory could only
  enumerate bare-path entries, so a presence-only input could not be declared and
  every entry was content-hashed and diffed. Implemented for item 10
  `hygiene` by klayout-tools#6216 (merged 2026-11-17).
- 2AMLogic/klayout-tools#5862 added the canonical-YAML hygiene binding
  (`"attest": "yaml"`, optional `select`) considered in #362.

- 2AMLogic/klayout-tools#5831 — this record's original generic filing of the
  same gap (an attestation inventory binds a content hash to a check whose
  predicate does not depend on the file's bytes), closed as a duplicate of
  #5615; kept named so the friction-protocol trail stays intact.
- Format model: `spec/0001-target-specification.md` (this repo's
  decision-record shape, including its provenance caveat practice).
