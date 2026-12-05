# 0002 — Attestation pin granularity

Status: proposed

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

Measured on 2026-12-05 at `51026b1`, after merging `main` at `d43b03c`. This PR changes only this record and `spec/README.md`, so every measured file is identical at the delivering commit.
The commands below read the committed envelopes, their inputs and the signoff
report from that tree.
The policy covers five envelopes (items 1, 2, 9 digital, 9 analog and 10).
Together they contain 32 member pins. The measurement also includes the two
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
check_attestations: 44 recorded hashes across 7 envelopes all match the tree
(exit 0)
```

At `51026b1` the loop below finds 32 matching member pins across the five
policy envelopes. Item 8 adds six more (two analog and four digital). Six
inventory-backed envelopes each record one inventory hash. The checker
deduplicates repeated (path, digest) pairs within each envelope, giving
32 + 6 + 6 = **44 recorded hashes**. At `396de0f` the same loop found 16
policy member pins and three item 8 member pins, and the checker reported
23 hashes across five envelopes.

### Committed grade vs fresh grade

```
$ klt signoff --manifest manifests/sg13g2-stdcells.json \
      --check manifests/signoff-report.json
status: match
doc_drift: false
(exit 0)
```

The report records `klt 0.10.1.dev15+gc883ff3fa255`. The output above is
from that build. The committed and fresh grades agree on **19/22 T1 items
met** and one `not_applicable`. Digital items 7 and 11 are now met. Analog
item 5 still discloses four `input CHANGED` citations. They are input members
3-6 of 8: the `klt sim` reports
`sim/item5/records/20261121-135717-f5cb68a/sg13g2_inv_{2,4}.{function,timing}.report.json`,
not the `inv_2` and `inv_4` netlists. The artifact class decides whether the
remedy is a re-run or a re-pin. With `klt 0.10.1.dev112+g995164d46fa5`, the same command
also returned `match` (exit 0) and `doc_drift: false`, with `build_skew`
reported separately. [Recorded klt source](https://github.com/2AMLogic/klayout-tools/commit/c883ff3fa2554da374c3ea1b35fe1cc9239b4e33) · [Comparison klt source](https://github.com/2AMLogic/klayout-tools/commit/995164d46fa51190438df194d8a75507420982e9)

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

## Classification of every pinned path

Two classes:

- **content-bearing** — the exact bytes identify a design source, generated
  artifact, reviewed bench or gate implementation. A passing rerun alone
  cannot establish which version was reviewed.
- **predicate-bearing** — the check verifies a property such as a hygiene
  file's presence. A byte pin also detects edits that preserve that property.

All 32 member pins across the five policy envelopes
(`manifests/envelopes/{item1.analog,item2.analog,item9.digital,item9.analog,item10}.attest.json`),
re-hashed at the merged head (all 32 match; the loop was first run at `396de0f`) with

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

(the two commands this section and the previous one summarize are #110's own
implementation guidance, re-run at this head; the loop also prints item 8's 6
member pins (`item8.analog` 2, `item8.digital` 4), which are outside this table).

| envelope | pinned path | pin (sha256:…) | class | why |
|---|---|---|---|---|
| item1.analog | `design/gen_netlists.py` | `3368146511ff0b26d` | content-bearing | the generator also implements the freshness check. Its byte pin identifies the reviewed check even when a change leaves its output identical |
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
| item10 | `.github/workflows/ci.yml` | `3ce3c2053da7ac0db` | predicate-bearing | the inventory checks presence and runs the three audit commands in `check-ci.sh`. Those commands do not inspect which gates the workflow schedules. Under the proposed binding, klt checks the workflow's canonical YAML at grading time. Deletion detection depends on an independent invocation if the workflow stops running |
| item10 | `README.md` | `ed51367139c18dd1a` | predicate-bearing | the inventory checks presence, but item 10 grades the README itself, so its bytes keep their pin (see Policy). A presence-only entry would reduce the graded artifact to "a file exists" |
| item10 | `LICENSE` | `cfc7749b96f63bd31` | predicate-bearing | the inventory checks presence. The file has zero measured churn, so its byte pin costs nothing and keeps the licence text identity bound (see Policy) |
| item10 | `check-ci.sh` | `7e1d1855198a8f2a1` | content-bearing | the file's bytes *are* the three audit gates the inventory's `netlists-fresh`, `layouts-fresh` and `flow-evidence-accepts-committed-record` checks run (`./check-ci.sh <stage>`); its own inventory description says it is pinned so that a weakening edit to a stage function stales the attestation. A presence-only entry would let a gutted gate keep a passing attestation, so it keeps its byte pin (`README.md` already states this: editing it "requires re-minting the item 10 envelope") |
| item9.analog | `design/gen_netlists.py` | `3368146511ff0b26d` | content-bearing | generates the reference cell netlists used for measurements. The item 5 request builder also imports its Boolean parser and evaluator |
| item9.analog | `layout/example_config.json` | `a9431e088eebbca9b` | content-bearing | defines the measured cells. The characterization tests build requests from it and the freshness checker verifies its hash against the committed provenance |
| item9.analog | `sim/characterize/__main__.py` | `a60b7526de2d6fca4` | content-bearing | dispatches the full characterization command to the runner. The inventory records this entry point in `documented_argv`. It is a 5-line import shim, byte-identical to `sim/item5/__main__.py` (shared digest), so the digest binds the dispatch bytes only; the two files' roles differ by path, not by bytes |
| item9.analog | `sim/characterize/check_library.py` | `64256c062f0ff3db9` | content-bearing | the cold start runs this checker on the committed Liberty view, sidecar and evidence record. The pin identifies the reviewed checker |
| item9.analog | `sim/characterize/cold_start.sh` | `df5e9a92f2678cf51` | content-bearing | the inventory executes this script as `cold_start.argv`. Its bytes specify which tests and freshness checks run |
| item9.analog | `sim/characterize/request.py` | `432aa501dbdf51cea` | content-bearing | builds the characterization request. The cold-start tests call the builder and check cell entries, corner settings and lookup-table axes |
| item9.analog | `sim/characterize/runner.py` | `b617298bcdfad7235` | content-bearing | drives klt and writes measurement records. The cold-start tests exercise record construction and appending with synthetic responses |
| item9.analog | `sim/characterize/tests/test_request.py` | `0df999ec8aab400ad` | content-bearing | the cold start runs this unittest module directly. Its assertions define which changes to requests and records the tests detect |
| item9.analog | `sim/harness/corners.py` | `34003179d1a15168b` | content-bearing | supplies the corner parameters. The cold-start tests compare the generated request with the process, voltage and temperature in this table |
| item9.analog | `sim/harness/evidence.py` | `8cc00316d8b59bea8` | content-bearing | defines the characterization evidence fields and their validation. The cold-start record tests construct and validate these fields |
| item9.analog | `sim/harness/report.py` | `a616f08ff790f4216` | content-bearing | allocates evidence record IDs and handles provenance stamps. The cold-start tests exercise append behavior and the freshness checker reads the stamps |
| item9.analog | `sim/item5/__main__.py` | `a60b7526de2d6fca4` | content-bearing | dispatches the separate item 5 simulation command. A 5-line import shim, byte-identical to `sim/characterize/__main__.py`; the digest binds the dispatch bytes only. Coverage note, not a property of the bytes: the analog cold start does not invoke this entry point |
| item9.analog | `sim/item5/request.py` | `fea6f8a5879abfc98` | content-bearing | builds the function and timing requests and SPICE stimuli for item 5. CI exercises these builders in the item 5 tests |
| item9.analog | `sim/item5/runner.py` | `98cefdb99c61e2534` | content-bearing | drives the item 5 klt simulations and writes their evidence. The analog cold start does not run these sweeps |
| item9.analog | `sim/item5/tests/test_request.py` | `a10569a6739a96b9d` | content-bearing | contains the item 5 builder assertions that CI collects through `./check-ci.sh tests`. The analog cold start runs a different test module |

**Analog cold-start coverage.** In
`manifests/inventories/item9.analog.json`, `testbenches` lists the 15 paths
whose bytes the envelope identifies. The executed command is
`sh sim/characterize/cold_start.sh`. It runs
`python3 -m unittest sim.characterize.tests.test_request` (14 tests at
`51026b1`) and `python3 -m sim.characterize.check_library` (fresh). The
inventory's `documented_argv` records how to run full SPICE characterization
with the pinned PDK. Item 5 has its own simulation driver and its builder
tests run separately in CI (`python3 -m pytest -q sim/item5/tests/test_request.py`,
29 passed). With the inventory's pinned klt (`368d3dedaf37`), the item 9
analog envelope check returned `status: match` and `fresh_status: pass`. Full characterization and the item 5
sweeps require separate runs. Each digest identifies the reviewed bytes even
where the cold start exercises only part of the implementation.

**Count at `51026b1`.** Three of the 32 entries are predicate-bearing
(`README.md`, `LICENSE` and `.github/workflows/ci.yml`). The 29 content-bearing
entries comprise two item 1 sources and four derived netlists, four item 2 GDS
files, three digital and 15 analog item 9 bench files, and item 10's
`check-ci.sh`. The generator and its config each occur in two envelopes.
Item 1 verifies their relationship to the netlists, and item 9 identifies
the inputs to the reviewed bench. The stricter requirement governs both pins.

Count at `396de0f` (superseded by the merged-head count above): **5 predicate-bearing, 11 content-bearing**. The content-bearing set is
the generated artifacts (4 LVS netlists, 4 GDS) plus the 3 item 9 bench files,
which are content-bearing because the digest identifies the reviewed bench
bytes, a guarantee the cold-start rerun does not give (the rerun checks
behavior, not which bytes were reviewed). The
predicate-bearing set is the 2 item 1 inputs and the 3 item 10 hygiene files.

## Policy

**Recommend option (b). Only the workflow binding changes, in #362.** Keep
the 29 content-bearing entries byte-pinned. A change to the reviewed bench
or generator requires a re-mint even when the bench passes or its generated
netlists are identical. For `.github/workflows/ci.yml`, adopt the
canonical-YAML binding together with the checker change below. A change to
a job, step, command, permission or trigger then stales item 10. Comments,
formatting and mapping-key order can change without a re-mint.

**Keep the byte pins on `README.md` and `LICENSE`, unconditionally.**
This record does not migrate either to presence-only.

- `README.md` is what item 10 grades: the block description, the spec table
  and the reproduction instructions. A presence-only entry would grade "a
  file exists" and replace a mechanical binding with an author-review
  promise. In a copy of `24819dc`, item 10 minted with presence on both
  documents still returned `status: match` and `fresh_status: pass` after
  both were emptied. The measured cost of the byte pin is a re-mint after a
  README edit (three stale observations above), and that re-mint is the
  point at which a reviewer sees the edited bytes. Reducing that churn by
  moving volatile content out of the README (upstream's "stable by
  construction" route, klayout-tools#5603) is a separate content decision
  and is not taken here.

  **Conformance cost, named.** The tier document's item 10 definition
  (`docs/design-evidence-tiers.md`) says inventoried hygiene files "must be
  stable by construction — living status belongs in an uninventoried file".
  This README carries a `## Status` section, so keeping it inventoried and
  byte-pinned does not meet that clause: the repo accepts the clause as unmet
  for `README.md` and pays for it in re-mints (seven distinct pin/tree pairs
  above, the latest forced by `257e6a4`). The record keeps that cost
  deliberately because the alternatives either empty the graded artifact
  (presence-only) or change what the README is for (the #5603 split). A later
  record may take the split and retire the cost; this one does not claim
  conformance.
- `LICENSE` has one commit in its history (`8851ab2`, initial;
  `git log --follow -- LICENSE` through `51026b1`). Its byte pin has cost
  nothing measured, so there is no churn to relieve, and a presence-only
  entry would trade a byte pin for a licence-text checker to maintain. It
  keeps the pin.

Neither document needs a checker change: the existing byte-pin verification
already covers them.

Today `manifests/inventories/item10.json` lists four bare paths. The only
proposed change is the workflow binding. In #362, update its inventory
entry and re-mint
`manifests/envelopes/item10.attest.json` with klt. `check-ci.sh` keeps its
byte pin. Upstream added the presence binding on 2026-11-17.
[klayout-tools#6216](https://github.com/2AMLogic/klayout-tools/pull/6216).

**Item 10 hygiene supports three bindings.** In addition to bare paths (byte
hashes), upstream's `docs/cli/signoff.md` at `368d3dedaf37` documents a
`{"path", "attest": "presence"|"content"|"yaml", "select"?}` object, with
`"yaml"` added by klayout-tools#5862 (closed as completed 2026-11-18, one day
after #5615). The `yaml` binding hashes the canonical representation of the
selected YAML content, so a comment-only, whitespace-only, key-reorder or
anchor/alias refactor is not drift, but a change to the workflow's gates is.
Upstream names `.github/workflows/ci.yml` as the motivating case: presence
"could not catch a `continue-on-error: true` added to the signoff job, a
removed step or a changed command".

### The `ci.yml` pin

For `.github/workflows/ci.yml`, #362 pairs **`attest: "yaml"`** with a
change to `manifests/check_attestations.py`. Under the proposed deferral,
tool-free CI checks file existence and klt detects changed gates at grading
time. A future comment, formatting or mapping-key-order edit that preserves
the parsed workflow would avoid a re-mint. Through `51026b1`,
all eleven revisions from `git log -- .github/workflows/ci.yml` have distinct
raw and canonical digests, so none would have saved a re-mint.

The current tool-free checker would reject the proposed binding. At `51026b1`, klt's
`signoff_attest_canonical_yaml.content_digest` gives
`84adff6179a40a40b…` for this workflow with no `select`, while SHA-256 of
the file's raw bytes gives `3ce3c2053da7ac0db…`. In a copy of the item 10
envelope, switching just the workflow to the klt YAML form
(`attest: "yaml"`, `hash_algorithm: "sha256-canonical-yaml-v1"`, canonical
`content_hash`, original `raw_content_hash`) gave one mismatch in five hashes
through `verify_records()`. The single mismatch was the workflow.
`collect_records()` reads the path and content hash and the checker compares
it to SHA-256 of the raw bytes regardless of the algorithm. Upstream's grading-time
consumer, `signoff.py` `_attested_check_members()`, already excludes
`attest: "yaml"` checks and routes them to
`signoff_attest_canonical_yaml.rehash_checks`, so the gap is local to this
repo's tool-free checker. A presence-only workflow entry is a fallback if
canonical verification or scoped deferral is declined. It would still need the
file-existence check below and gives up automated detection of changes to
workflow commands. Keep the raw pin until the chosen checker support exists.

### Scope: what upstream will actually accept

Upstream (2AMLogic/klayout-tools#5615) accepts a presence-only entry (and, per
#5862, a canonical-YAML entry) for the item 10 `hygiene` field only —
"the motivating case and the only one where the property is meaningful" — and
refuses item 1 `sources` and item 9 `testbenches` outright (an
`AttestationError` naming the accepted set). This record's own filing of the
gap, 2AMLogic/klayout-tools#5831, was closed as a duplicate of #5615, so
#5615 is the live route and its scoping is upstream's measurement, not a
position this record can argue away by re-stating its classification. Policy
(b) is therefore implementable upstream for **all three predicate-bearing
pins**. Item 1 and item 9 both retain byte pins. Upstream also constrains
those inventories independently of this policy.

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
  but `checks.33` rejected the running klt version (`drifted`, exit 3).

Under **policy (b)**, all 29 content-bearing entries keep byte pins.
The upstream schema supports narrower bindings for the three predicate-bearing
entries in item 10. Only the workflow moves (to `yaml`, #362); `README.md` and
`LICENSE` keep byte pins.

Rejected alternatives, one line each:

- **(a) keep byte pins everywhere and re-mint on churn** (the post-#112 status
  quo) would require a re-mint even for a workflow comment that leaves every
  gate intact. No such edit has occurred: all eleven `ci.yml` revisions changed
  the parsed workflow, so (a) and (b) would have cost the same re-mints to
  date. Option (b)'s `yaml` binding is therefore a forward-looking bet that a
  comment-, formatting- or key-order-only edit will eventually happen. It is not
  a measured saving. Its price is stated in "What the tool-free checker must
  verify at adoption": the per-PR lane compares presence only. If the
  ratifying keys judge that price too high for an unobserved benefit, (a) is
  the conservative alternative, and the `ci.yml` row (#362) can be deferred
  until such an edit is observed. The other six rows stand independently of
  this choice.
- **(c) automate the re-mint on merge** — rejected: `.github/workflows/ci.yml`
  is tool-free by constraint (`ci.yml:1`), so the automaton must live off-CI and
  would mint evidence on a trigger with no one reviewing the re-run; it also
  hides the moment the envelope changes behind machinery.
- **shrink the item 10 inventory to stop naming the churny files** — rejected:
  that trades away the predicate itself (the attestation would stop claiming
  README/workflow hygiene at all), which is worse than re-minting for them.
- **keep the file listed but move the churning content out of it** (upstream's
  "stable by construction" guidance, klayout-tools#5603: keep the content in an
  uninventoried file such as `STATUS.md` and link to it) — not adopted for
  `README.md`: it changes what the README is for rather than how it is pinned,
  and is a content decision outside this record. It is a different alternative
  from the one above, since it keeps the predicate. Available to a later record.
- **presence-only for `README.md`** — rejected: item 10 grades the README, so
  presence would cut the graded artifact to "a file exists" (an emptied README
  still graded `match`). The re-mint cost is the review point.
- **presence-only for `LICENSE`** — rejected: one commit in its history, zero
  measured churn, so it would be motivated by nothing measured and would add a
  licence checker to maintain.
- **presence-only for `ci.yml`** — the fallback, not the recommendation: it
  gives up gate-gutting coverage that `attest: "yaml"` keeps. Chosen only if the
  canonical-YAML change (#362) is declined and the checker verifies presence.
- **Hand-edit the committed envelopes to drop the hashes.** The envelope is
  generated evidence. In #362 the contributor updates the workflow's inventory
  entry, adds checker support and re-mints item 10 with `klt signoff --attest`.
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
   `51026b1` they passed for 44 hashes across seven envelopes and 29 manifest
   evidence pins, respectively.
3. Regenerate both reports and check the JSON report. Using the text
   rendering as the input to `--check` fails JSON parsing.

   ```sh
   manifest=manifests/sg13g2-stdcells.json
   klt signoff --manifest "$manifest" --format json > manifests/signoff-report.json
   klt signoff --manifest "$manifest" --format text --no-color > manifests/signoff-report.txt
   klt signoff --manifest "$manifest" --check manifests/signoff-report.json
   ```

### What the tool-free checker must verify at adoption (#362)

The workflow is the only hygiene entry proposed for a canonical hash. Today's
`collect_records()` reads its path and content hash and compares the hash to
SHA-256 of the raw bytes. The change in #362 must still require `is_file()`
on that path, and add a test that deleting it fails the checker. `README.md`,
`LICENSE` and `check-ci.sh` stay byte-pinned and need no checker change.

For the workflow, either recompute the canonical digest or defer that one
comparison to klt. The stdlib runner has no YAML parser, so the proposed
deferral applies only to item 10's `.github/workflows/ci.yml` with both
`attest: "yaml"` and `hash_algorithm: "sha256-canonical-yaml-v1"`. The
checker must still require `is_file()` on that path. Reject any other
unrecognised hash algorithm. Under deferral, a semantic workflow edit
stales item 10 at the next `klt signoff --attest 10 … --check` or
`--manifest` grading and requires a re-mint. The tool-free run checks only
existence for this entry. **Accepted gap, stated openly:** the only lane that
runs on every PR drops `ci.yml` from byte comparison to presence, and klt
grading cannot run in that lane. Nothing in CI closes this gap, so a gutted
gate is caught only at the next klt grading or by the reviewer. This is the
same reviewer-inspection substitution the record rejects for `README.md`,
accepted here because the workflow's semantics, unlike the README's, are
re-derived by klt at grading. The record claims presence-only parity for
`ci.yml` in the tool-free lane, not equal coverage. A presence-only workflow fallback would lose the
semantic comparison even at grading time.

**Workflow deletion requires an independent invocation.** At `51026b1`,
`git ls-files .github/workflows` lists only `ci.yml`. If a PR deletes it,
disables its trigger or removes the attestation step, that workflow cannot
be relied on to report the change. An independently invoked checker can
report a missing workflow file. For PRs changing the workflow, the reviewer
must inspect the proposed triggers and steps and run
`./check-ci.sh attestations` on the proposed tree. This policy assumes no
separate required workflow or branch-protection rule performs that check.

The klt manifest grader re-hashes the recorded members of `present` checks
(`_attested_check_members()` and `_attested_checks_refusal()` in `signoff.py`,
klayout-tools#4197). Because `README.md` and `LICENSE` stay byte-pinned, a
changed file makes its item 10 evidence stale at the next `--manifest`
grading even if nobody ran the CI stage.

## Related records and issues

- #110 records the original drift observations. The measurements above
  identify the later tree used to verify the pins and grade.
- #103 / PR #112 — the loud gate (merged `206dac1`); the current checker verifies
  byte pins. Checker and inventory changes belong to #362.
- #362 — the follow-up that adopts `attest: "yaml"` for `ci.yml` and teaches
  `check_attestations.py` the binding.
- #82 / PR #98 — the same shape on item 8's Liberty-view config pin; cited as
  the second data point for the argument, a separate lane.
- 2AMLogic/klayout-tools#5615 — the upstream gap: an inventory could only
  enumerate bare-path entries, so a presence-only input could not be declared and
  every entry was content-hashed and diffed. The schema change (b) needs;
  implemented for `hygiene` by klayout-tools#6216 (merged 2026-11-17), and the
  item 10 `hygiene`-only scoping (b) adopts is its curatorial verdict.
- 2AMLogic/klayout-tools#5862 — the canonical-YAML inventory mode
  (`"attest": "yaml"`, optional `select`), closed as completed 2026-11-18; the
  third value of the item 10 `hygiene` schema and the recommended binding for
  `ci.yml` (see "The `ci.yml` pin").
- 2AMLogic/klayout-tools#5831 — this record's original generic filing of the
  same gap (an attestation inventory binds a content hash to a check whose
  predicate does not depend on the file's bytes), closed as a duplicate of
  #5615; kept named so the friction-protocol trail stays intact.
- Format model: `spec/0001-target-specification.md` (this repo's
  decision-record shape, including its provenance caveat practice).
