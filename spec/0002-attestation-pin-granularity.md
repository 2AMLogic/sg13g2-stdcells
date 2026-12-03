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

Measured on 2026-12-03 at `e94279e`, after merging `main` at `8d3db53`.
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

At `e94279e` the loop below finds 32 matching member pins across the five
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

This run used the build recorded in `manifests/signoff-report.json`,
`klt 0.9.3.dev6167+g368d3dedaf37`. Both grades give **17/22 T1 items met**
and one `not_applicable`. A matching report can still disclose stale evidence.
The analog item 5 citations record stale SPICE includes for the inv_2 and inv_4
netlists, and the fresh grade reproduces that assessment.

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
that was still true. It matched a fourth pair at the 2026-11-15 snapshot and matches a fifth
(`00ae975fee0365d0d`) at this head: the churn continued after the snapshot.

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
| item9.digital | `verification/test_add8.py` | `095bf6541170ee425` | content-bearing | the file is the bench. The digest identifies the exact bench bytes that were reviewed; the item's `cold_start` command (`sh verification/cold_start.sh`, `timeout_s` 1800) separately verifies their behavior, and it **does run** under `--check` (the inventory does not declare `local_only`; measured below). Two different guarantees, both kept: an edit to the bench stales the pin even if the rerun still passes, which is the point of reviewing bench bytes |
| item9.digital | `verification/Makefile` | `c9e504120822d2c10` | content-bearing | drives the same bench; same two guarantees |
| item9.digital | `verification/cold_start.sh` | `7bf48dc164e2f6fc6` | content-bearing | provisions and runs the bench, and is itself the command the rerun executes; same two guarantees |
| item10 | `.github/workflows/ci.yml` | `42495d4a48f73f78b` | predicate-bearing | the inventory checks presence and runs the three audit commands in `check-ci.sh`. Those commands do not inspect which gates the workflow schedules. The recommended canonical-YAML hash preserves that coverage |
| item10 | `README.md` | `00ae975fee0365d0d` | predicate-bearing | the inventory checks that the path exists. Three observed edits invalidated the digest while the checks still passed |
| item10 | `LICENSE` | `cfc7749b96f63bd31` | predicate-bearing | the inventory checks that a licence file exists. It does not validate licence text or identity. Only one commit touched this file through the snapshot (`git log --follow -- LICENSE`), so the reason for presence-only is the scope of the check |
| item10 | `check-ci.sh` | `8145173163f7aa75a` | content-bearing | the file's bytes *are* the three audit gates the inventory's `netlists-fresh`, `layouts-fresh` and `flow-evidence-accepts-committed-record` checks run (`./check-ci.sh <stage>`); its own inventory description says it is pinned so that a weakening edit to a stage function stales the attestation. A presence-only entry would let a gutted gate keep a passing attestation, so it keeps its byte pin (`README.md` already states this: editing it "requires re-minting the item 10 envelope") |
| item9.analog | `design/gen_netlists.py` | `3368146511ff0b26d` | content-bearing | generates the reference cell netlists used for measurements. The item 5 request builder also imports its Boolean parser and evaluator |
| item9.analog | `layout/example_config.json` | `a9431e088eebbca9b` | content-bearing | defines the measured cells. The characterization tests build requests from it and the freshness checker verifies its hash against the committed provenance |
| item9.analog | `sim/characterize/__main__.py` | `a60b7526de2d6fca4` | content-bearing | dispatches the full characterization command to the runner. The inventory records this entry point in `documented_argv` |
| item9.analog | `sim/characterize/check_library.py` | `64256c062f0ff3db9` | content-bearing | the cold start runs this checker on the committed Liberty view, sidecar and evidence record. The pin identifies the reviewed checker |
| item9.analog | `sim/characterize/cold_start.sh` | `df5e9a92f2678cf51` | content-bearing | the inventory executes this script as `cold_start.argv`. Its bytes specify which tests and freshness checks run |
| item9.analog | `sim/characterize/request.py` | `432aa501dbdf51cea` | content-bearing | builds the characterization request. The cold-start tests call the builder and check cell entries, corner settings and lookup-table axes |
| item9.analog | `sim/characterize/runner.py` | `b617298bcdfad7235` | content-bearing | drives klt and writes measurement records. The cold-start tests exercise record construction and appending with synthetic responses |
| item9.analog | `sim/characterize/tests/test_request.py` | `0df999ec8aab400ad` | content-bearing | the cold start runs this unittest module directly. Its assertions define which changes to requests and records the tests detect |
| item9.analog | `sim/harness/corners.py` | `34003179d1a15168b` | content-bearing | supplies the corner parameters. The cold-start tests compare the generated request with the process, voltage and temperature in this table |
| item9.analog | `sim/harness/evidence.py` | `8cc00316d8b59bea8` | content-bearing | defines the characterization evidence fields and their validation. The cold-start record tests construct and validate these fields |
| item9.analog | `sim/harness/report.py` | `a616f08ff790f4216` | content-bearing | allocates evidence record IDs and handles provenance stamps. The cold-start tests exercise append behavior and the freshness checker reads the stamps |
| item9.analog | `sim/item5/__main__.py` | `a60b7526de2d6fca4` | content-bearing | dispatches the separate item 5 simulation command. The analog cold start does not invoke this entry point |
| item9.analog | `sim/item5/request.py` | `fea6f8a5879abfc98` | content-bearing | builds the function and timing requests and SPICE stimuli for item 5. CI exercises these builders in the item 5 tests |
| item9.analog | `sim/item5/runner.py` | `98cefdb99c61e2534` | content-bearing | drives the item 5 klt simulations and writes their evidence. The analog cold start does not run these sweeps |
| item9.analog | `sim/item5/tests/test_request.py` | `a10569a6739a96b9d` | content-bearing | contains the item 5 builder assertions that CI collects through `./check-ci.sh tests`. The analog cold start runs a different test module |

**Analog cold-start coverage.** In
`manifests/inventories/item9.analog.json`, `testbenches` lists the 15 paths
whose bytes the envelope identifies. The executed command is
`sh sim/characterize/cold_start.sh`. It runs
`python3 -m unittest sim.characterize.tests.test_request` (14 tests at
`e94279e`) and `python3 -m sim.characterize.check_library` (fresh). The
inventory's `documented_argv` records how to run full SPICE characterization
with the pinned PDK. Item 5 has its own simulation driver and its builder
tests run separately in CI (`python3 -m pytest -q sim/item5/tests/test_request.py`,
29 passed). The item 9 analog envelope check returned `status: match` and
`fresh_status: pass` at the measured head. Full characterization and the item 5
sweeps require separate runs. Each digest identifies the reviewed bytes even
where the cold start exercises only part of the implementation.

**Count at `e94279e`.** Three of the 32 entries are predicate-bearing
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

**Recommended: (b) — pin content-bearing paths; record predicate-bearing
inputs without a raw-byte hash** (name plus the check that verifies them). This
is the only option that stops the churn instead of scheduling it, with a split
among the three predicate-bearing item 10 entries. An edit to `README.md` or `LICENSE`
(recorded presence-only, no hash) stops touching the envelope at all; deleting
one is not caught by the hash gate. `.github/workflows/ci.yml` (recommended
`attest: "yaml"`, see "The `ci.yml` pin") keeps a canonical-YAML hash: a
comment, whitespace or key-order edit stops touching the envelope, but a
semantic edit (a job, step, command, permission or trigger) still stales
`item10.attest.json` and requires re-minting item 10. A re-mint
is also needed whenever any of the 29 content-bearing entries changes,
including a bench edit that still passes its tests or a generator edit that
leaves the reference netlists identical. Upstream's
presence-only `hygiene` implementation merged on 2026-11-17
([klayout-tools#6216](https://github.com/2AMLogic/klayout-tools/pull/6216)). The
remaining step is local: this repo's `manifests/inventories/item10.json` still
lists all four hygiene paths as bare strings, so each is still byte-hashed.
The gate script `check-ci.sh` keeps that binding. Adoption means
re-authoring that inventory and re-minting
`manifests/envelopes/item10.attest.json` from an environment with klt installed
(the tool-free CI runner does not install klt). `README.md` and `LICENSE` can adopt
`"attest": "presence"` immediately. A fallback fixture that also set the
workflow to presence left two hashes for `verify_records()` to check at
`e94279e`, `check-ci.sh` and `manifests/inventories/item10.json`. Both matched.
The recommended workflow binding is `"attest": "yaml"` together with the
checker change below.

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

For `.github/workflows/ci.yml` the recommendation is **`attest: "yaml"`, not
presence-only**, adopted together with a follow-up to
`manifests/check_attestations.py` (see the CI consequence). `yaml` is strictly
better than presence on the merits this record argues: it keeps the gate-gutting
coverage that presence gives up, and still does not stale on comment or
formatting edits. Until that follow-up lands, adopting `yaml` would turn
`main` red in tool-free CI. At `e94279e`, klt's
`signoff_attest_canonical_yaml.content_digest` gives
`996472e2d98ea6cae…` for this workflow with no `select`, while SHA-256 of
the file's raw bytes gives `42495d4a48f73f78b…`. In a copy of the item 10
envelope, switching just the workflow to the klt YAML form
(`attest: "yaml"`, `hash_algorithm: "sha256-canonical-yaml-v1"`, canonical
`content_hash`, original `raw_content_hash`) gave one mismatch in five hashes
through `verify_records()`. The single mismatch was the workflow.
`collect_records()` reads the path and content hash and the checker compares
it to SHA-256 of the raw bytes regardless of the algorithm. Upstream's grading-time
consumer, `signoff.py` `_attested_check_members()`, already excludes
`attest: "yaml"` checks and routes them to
`signoff_attest_canonical_yaml.rehash_checks`, so the gap is local to this
repo's tool-free checker. Presence-only for `ci.yml` is the fallback if the
follow-up is declined, with the gate-gutting cost stated in "What the adoption
gives up and gains". `README.md` and `LICENSE` take presence-only either way.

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
  defines the behavior its cold start exercises. At `e94279e`, the digital
  command `klt signoff --attest 9 --inventory manifests/inventories/item9.digital.json
  --check manifests/envelopes/item9.digital.attest.json` ran the exhaustive
  adder bench via `sh verification/cold_start.sh`. It reported
  `fresh_status: pass`. The envelope comparison returned `drifted` (exit 3)
  because this klt build adds three dependency checks to the older digital
  envelope's six checks. All three bench hashes matched. On the analog side,
  the envelope comparison matched and the cold start exercised the subset
  listed beneath the table. In both partitions the pin identifies the exact
  implementation that was reviewed.

Under **policy (b)**, all 29 content-bearing entries keep byte pins.
The three predicate-bearing entries in item 10 use the presence or canonical-YAML
bindings above. Upstream already implements both modes. The remaining work is
local adoption in item 10's inventory and checker.

Rejected alternatives, one line each:

- **(a) keep byte pins everywhere and re-mint on churn** (the post-#112 status
  quo) — rejected as the target policy for the hygiene pins: every re-mint
  re-runs predicates that measurably still pass and changes nothing verified;
  `README.md` alone drifted three times during this issue's lifetime.
  Items 1 and 9 keep byte pins because their sources, derived artifacts
  and bench implementations are content-bearing.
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
- **presence-only for `ci.yml`** — the fallback, not the recommendation: it
  gives up gate-gutting coverage that `attest: "yaml"` keeps. Chosen only if the
  `check_attestations.py` follow-up is declined.
- **hand-edit the committed envelopes to drop the hashes** — rejected: the
  envelope is `klt signoff --attest` output, generated never hand-edited, so the
  change comes from re-authoring the inventory in the presence-only form for
  `README.md` and `LICENSE` (#5615) and the canonical-YAML form for `ci.yml`
  (#5862, with the `check_attestations.py` follow-up), and re-minting with `klt signoff --attest`.
- **declare presence-only entries in the item 1 / item 9 inventories anyway** —
  not a choice this record can make: #5615's schema accepts the key on
  `hygiene` only and errors elsewhere, and no inventory form expresses it
  today.

### Interim, until item 10's inventory adopts the presence-only and `yaml` forms

(a) remains the operative practice everywhere until the local adoption step
lands; for item 10 it is a hold, not an endorsement. This
record changes no manifest and relaxes nothing. What #112
changed is that the churn is no longer *silent*: the gate names the stale
envelope on every PR that touches a pinned path. Adopting the merged #5615
form (`README.md`, `LICENSE`) and the #5862 `attest: "yaml"` form (`ci.yml`,
which also needs the `check_attestations.py` follow-up) in item 10's inventory
ends this interim for the three predicate-bearing entries. The item 1 and
item 9 inputs keep their byte pins under the adopted policy as well.

## CI consequence of the recommendation

`.github/workflows/ci.yml:1` reads `# Tool-free CI: stdlib Python + pytest + jq
only. No klt, ngspice or PDK.`, and #112's gate step
(`./check-ci.sh attestations` → `python3 manifests/check_attestations.py`)
compares recorded hashes to the tree. Under the interim (a):

- **Trigger**: any commit editing a pinned path turns the gate red on that PR;
  the checker's output names the stale envelope.
- **Who re-mints**: anyone in an environment with klt installed (the
  tool-free CI runner does not install klt). Mechanically, for an inventory-backed item: `klt
  signoff --attest <item> --inventory <inventory> -o <envelope>` writes the
  envelope. (`--check <envelope>` is **not** a repair command: `klt signoff
  --help` says it re-attests and exits 0 only if the envelope still
  reproduces, 3 otherwise, "never rewriting it".) Then update any manifest
  evidence pin that names the envelope: `klt signoff --repin` is the mechanical
  half of that step (klayout-tools#5527), rewriting only pins whose live hash
  the grader re-derived (`./check-ci.sh manifest-pins` checks
  those bindings separately and reports 28 matching pins at this head; nine at `396de0f`), then
  regenerate both formats, `manifests/signoff-report.json` and
  `manifests/signoff-report.txt`, then verify with `klt signoff --manifest
  manifests/sg13g2-stdcells.json --check manifests/signoff-report.json`.
  `--check` accepts only the JSON report; passing the `.txt` exits 1 with
  `klt signoff: request 'manifests/signoff-report.txt' is not valid JSON:
  Expecting value: line 1 column 1 (char 0)`. The report regeneration must follow the
  re-mint, or the committed report can retain stale citations, as it did
  for item 1 on 2026-11-15.
- **What turns `main` red meanwhile**: after a merge that moved a pinned path,
  `main`'s own tree fails the gate until a klt-capable re-mint lands; a one-line
  README typo keeps `main` red until then. No CI job can clear it — the runner
  has no `klt`.

Under (b), now that #5615 and #5862 have merged upstream and once item 10's
inventory is re-authored: the `README.md` and `LICENSE` pins disappear from the
gate's and grader's input, so their triggers vanish. The `ci.yml` entry, if
bound with `attest: "yaml"`, stays in the gate's input under a different
algorithm: **`check_attestations.py` must first learn
`sha256-canonical-yaml-v1`, or defer exactly that binding**, otherwise it reports a
false drift on `ci.yml` and `main` goes red (measured above). Deferral is scoped,
not general: the checker may skip a hash comparison only for an entry that is
both (i) `attest: "yaml"` with `hash_algorithm: "sha256-canonical-yaml-v1"` and
(ii) the item 10 `.github/workflows/ci.yml` entry. For a deferred entry it must
still check that the file exists (`is_file()`), and the record states what is
deferred: `klt` detects semantic drift at the next `--check` or `--manifest`
grading or re-attestation, not on each PR. **Any other unrecognised
`hash_algorithm`, on any path, is an error**, never a skip: a skip rule keyed
on "unrecognised algorithm" would let a content-bearing design artifact be
stamped with an unknown algorithm and silently drop out of verification. That
checker change is a follow-up to this record and, like the inventory change,
outside this PR. Recomputing canonical YAML would need a YAML parser, which the
tool-free gate (`ci.yml:1`, stdlib only) does not have, so the cheaper variant
is the scoped deferral above, leaving the canonical-YAML comparison to `klt
signoff --attest 10 … --check` and to `--manifest` grading. A re-mint is still
required for a canonical-YAML (semantic) change to `.github/workflows/ci.yml`,
which stales `item10.attest.json` at `--check` and `--manifest` grading time,
and for an edit to any of the 29 byte-pinned pin entries: the 4
netlists and 4 GDS, the 3 item 9 digital bench files (including a
`verification/test_add8.py` edit that leaves the bench passing), the 15 item 9
analog bench files, `check-ci.sh`, and the 2 item 1 sources (including a
generator edit that leaves its netlists identical).
Their triggers remain (policy scope above).

**What the adoption gives up and gains.** The gain is avoided re-mints: any edit to
`README.md` or `LICENSE`, and a comment, whitespace or key-order edit to
`ci.yml`, no longer stales a pin; a semantic YAML edit to `ci.yml` under
`attest: "yaml"` still does. The cost is
twofold. First, byte coverage of the files: under presence-only, a gutted
`ci.yml` (or edited `README.md` / `LICENSE`) no longer stales a pin, and no
check in the inventory reads them. With `attest: "yaml"` on `ci.yml` the
gate-gutting part of that cost does not arise for that file, but the tool-free
gate does not check it until the checker follow-up lands. Second, the hash gate loses a second opportunity to catch a
deletion between attestation runs. Deletion detection is existing coverage, not
a gain: an attestation rerun already checks existence. The Judge ran
`verify_records` with all three predicate-bearing files missing and the inventory and gate script present:
the committed (hash-bearing) envelope reported 3 missing files across 5 checked
hashes, while an otherwise equivalent presence-only fixture reported zero
mismatches and checked two hashes, `check-ci.sh` and the inventory
(`manifests/inventories/item10.json`) (originally reported in review on
2026-11-23 as 4 hashes / inventory only, before `check-ci.sh` joined the
hygiene list; re-measured at `e94279e` through `verify_records`). The tool-free hash stage
(`check_attestations.py`) therefore stops reporting a deleted `README.md` or
`LICENSE` once their hashes are gone (`ci.yml` keeps its `content_hash`, so
the scoped deferral above requires `f.is_file()`, so a missing `ci.yml` is caught), and a presence-only deletion is no longer caught by the
hash gate between attestation runs. It is caught only when someone reruns
`klt signoff --attest 10 … --check` or re-mints, not on every PR. The
inventory does not define "recognized" licence or "passes the hygiene gate", so
presence is all the predicate asserts.

A third consumer of the stamped hash, worth naming because the interim pays it
today and (b) must disarm it too: at `--manifest` grading time,
`signoff.py`'s `_attested_check_members()` / `_attested_checks_refusal()`
(#4197 in klayout-tools) re-hashes every `present` check that recorded a
`sha256:` hash — all items, item 10 included — and grades a drifted file
`stale_evidence`. An ordinary README edit therefore does not merely turn the
CI gate red on that PR; it leaves the committed manifest row red at the next
grading even where `--check` is not run. #5615's fix (omit the
`content_hash` key, stamp `"attest": "presence"`) disarms this consumer and
the `--check` diff together, because both are key-driven.

## Related records and issues

- #110 — this record's issue, with the measured drift history this record
  re-verified at its own head.
- #103 / PR #112 — the loud gate (merged `206dac1`); its gate is correct under
  either policy, and its gate, checker and items 9/10 re-attestations are out of
  scope here.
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
