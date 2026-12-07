#!/usr/bin/env bash
# Edge tests for check-evidence.sh (issues #9, #175, #190, #247 and #176). With
# no argument, runs one real klt place-and-route on a copy of request-par.json
# with `power` deleted, then asserts the check rejects it while still seeing
# status ok / stage route. Then exercises the STA / functional-verification
# gates: a passing pair is accepted, and each bad envelope alone -- a non-ok
# status, non-routed geometry, a `corners` value that is not an array, an
# unconstrained corner, incomplete or unavailable constraint_completeness,
# negative setup slack, negative hold slack, an empty corner list, a failing
# FV status, a partial pair, an unreadable report -- is rejected with
# INVALID EVIDENCE on stderr, so a usage error (exit 2) cannot pass as a
# gate rejection. The SDF-annotated FV gate (gate 6) is exercised whenever the
# record has `functional-verification-sdf.json`: a passing annotated run is
# accepted, and each defect alone -- an unannotated pass, a non-boolean
# `annotated`, a failing run, an unreadable report -- is rejected.
# `--record DIR` (issue #288) skips the live klt run and replays the same
# STA/FV edge cases against a committed record's place-and-route.json,
# lvs.json, erc.json, sta.json and functional-verification.json, minting
# mutants in a scratch dir: jq and bash only, no klt and no prior flow run,
# which is how check-ci.sh covers gates 4 and 5 in tool-free CI. A record
# without the SDF-annotated report (pre-#176) skips gate 6 and says so.
# Both modes read the reports from the record directory itself (issue #379):
# no-argument mode takes the record flow/run.sh just wrote from the path it
# left in build/record-path, so it needs a completed flow/run.sh, and mints
# its mutants in build/evidence-edge. Single local run, no grids.
set -euo pipefail
unset CDPATH
# --record DIR resolves against the invoker's cwd, before the cd "$here" below.
record=""
if [ "$#" -eq 2 ] && [ "$1" = "--record" ]; then
  [ -d "$2" ] || { echo "setup: record dir '$2' not found" >&2; exit 2; }
  record="$(cd "$2" && pwd)"
elif [ "$#" -ne 0 ]; then
  echo "usage: $0 [--record DIR]" >&2
  exit 2
fi
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$here"

# The reports the STA/FV edge cases replay over come from one record in both
# modes (issue #379): the one flow/run.sh just wrote, which it names in
# build/record-path, or a committed one with --record. Mutants go to a
# scratch dir, never the record itself: build/evidence-edge after a live run,
# a temp dir with --record.
req=request-par.json
if [ "$#" -eq 0 ]; then
  [ -s build/record-path ] || { echo "setup: run flow/run.sh first (build/record-path missing)" >&2; exit 2; }
  record="$(cat build/record-path)"
  [ -d "$record" ] || { echo "setup: build/record-path names '$record', which is not a directory; run flow/run.sh" >&2; exit 2; }
  record="$(cd "$record" && pwd)"
  t=build/evidence-edge; rm -rf "$t"; mkdir -p "$t"
else
  t=$(mktemp -d)
  trap 'rm -rf "$t"' EXIT
fi
par="$record/place-and-route.json"; lvs="$record/lvs.json"; erc="$record/erc.json"
sta="$record/sta.json"; fv="$record/functional-verification.json"
for f in "$par" "$lvs" "$erc" "$sta" "$fv"; do
  [ -s "$f" ] || { echo "setup: record $record is incomplete ($f missing)" >&2; exit 2; }
done
# The SDF-annotated FV report (gate 6, issue #176) is optional in a record:
# one minted before #176 has none. A flow/run.sh that completed carries it,
# so after a live run a missing report means the run did not complete.
fvsdf="$record/functional-verification-sdf.json"
if [ ! -s "$fvsdf" ]; then
  [ "$#" -eq 2 ] || { echo "setup: record $record is incomplete ($fvsdf missing)" >&2; exit 2; }
  fvsdf=""
fi

if [ "$#" -eq 0 ]; then
  d=build/nopower; rm -rf "$d"; mkdir -p "$d"
  jq 'del(.power) | .netlist="../add8_synth.v"' request-par.json > "$d/request-par.json"
  klt place-and-route "$d/request-par.json" ${PDK_ARGS:---pdk ihp-sg13g2} --format json > "$d/par.json"
  jq -e '.status=="ok" and .stage_reached=="route"' "$d/par.json" >/dev/null \
    || { echo "setup: no-power run did not reach route" >&2; exit 2; }
  echo "no-power run: status ok, pdn=$(jq -c '.power.pdn // "absent"' "$d/par.json")"
  if ./check-evidence.sh "$d/request-par.json" "$d/par.json" "$lvs" "$erc" "$sta" "$fv" 2>"$d/check.err"; then
    echo "FAIL: check accepted a request without power" >&2; exit 1
  fi
  cat "$d/check.err"; echo "PASS: no-power request flagged invalid"
fi

./check-evidence.sh "$req" "$par" "$lvs" "$erc" "$sta" "$fv"
echo "PASS: passing STA + functional-verification pair accepted"

assert_rejected() { # assert_rejected <stderr-file> <exit> <label>: non-zero
  # exit AND INVALID EVIDENCE on stderr, so a usage error (exit 2) or a missing
  # file cannot pass as a gate rejection.
  if [ "$2" -eq 0 ]; then
    echo "FAIL: check accepted $3" >&2; exit 1
  fi
  if ! grep -q 'INVALID EVIDENCE' "$1"; then
    echo "FAIL: $3 rejected (exit $2) without INVALID EVIDENCE:" >&2
    sed 's/^/  /' "$1" >&2; exit 1
  fi
  sed 's/^/  /' "$1"; echo "PASS: $3 rejected"
}
reject() { # reject <sta> <fv> <label>: the six-argument form
  local rc=0
  ./check-evidence.sh "$req" "$par" "$lvs" "$erc" "$1" "$2" 2>"$t/err" || rc=$?
  assert_rejected "$t/err" "$rc" "$3"
}
reject_sdf() { # reject_sdf <fvsdf> <label>: the seven-argument form (gate 6)
  local rc=0
  ./check-evidence.sh "$req" "$par" "$lvs" "$erc" "$sta" "$fv" "$1" 2>"$t/err" || rc=$?
  assert_rejected "$t/err" "$rc" "$2"
}
reject_sta() {
  jq "$2" "${4:-$sta}" > "$t/$1.json"
  reject "$t/$1.json" "$fv" "$3"
}
reject_fv() {
  jq "$2" "$fv" > "$t/$1.json"
  reject "$sta" "$t/$1.json" "$3"
}

reject_sta sta-unconstrained '(.corners[0]).timing_status="unconstrained"' "an unconstrained corner"
reject_sta sta-negsetup '(.corners[0]).worst_slack_ns=-0.001' "negative setup slack"
reject_sta sta-neghold '(.corners[0]).worst_hold_slack_ns=-0.001' "negative hold slack"
reject_sta sta-nocorners '.corners=[]' "an empty corner list"
reject_sta sta-status '.status="error"' "an STA envelope with status error"
reject_sta sta-geom '.geometry_source="synthesized"' "non-routed STA geometry"
reject_sta sta-objcorners '.corners|=(map({key:(.corner),value:.})|from_entries)' "a corners object in place of an array"
reject_sta sta-nullcorners '.corners=null' "a null corners field"
reject_sta sta-flat-nullcorners '. + .corners[0] | del(.corner) | .corners=null' "a null corners field alongside passing top-level timing fields"
reject_fv fv-fail '.status="fail"' "a failing functional-verification run"
reject "$t/missing.json" "$fv" "an unreadable STA report"
reject "$sta" "$t/missing.json" "an unreadable FV report"
reject_sta sta-strsetup '(.corners[0]).worst_slack_ns="-1"' "string-valued setup slack"
reject_sta sta-strhold '(.corners[0]).worst_hold_slack_ns="-1"' "string-valued hold slack"
reject_sta sta-nohold 'del(.corners[0].worst_hold_slack_ns)' "a missing hold-slack field"
reject_sta sta-incomplete '(.corners[0]).constraint_completeness.status="incomplete"' "incomplete constraint_completeness"
grep -qi "constraint.completeness" "$t/err" \
  || { echo "FAIL: gate 4 message did not name constraint completeness" >&2; exit 1; }
reject_sta sta-cc-unknown '(.corners[0]).constraint_completeness.status="unknown"' "unknown constraint_completeness"
reject_sta sta-unconstrained-ep '(.corners[0]).constraint_completeness.unconstrained_endpoints.count=1' "non-zero unconstrained_endpoints.count under complete status"
reject_sta sta-unclocked-unavail '(.corners[0]).constraint_completeness.unclocked_registers={status:"unavailable",count:null}' "unavailable unclocked_registers with null count under complete status"
reject_sta sta-no-cc 'del(.corners[0].constraint_completeness)' "a missing constraint_completeness block"
reject_sta sta-unclocked-reg '(.corners[0]).constraint_completeness.unclocked_registers.count=1' "non-zero unclocked_registers.count under complete status"
reject_sta sta-unconstrained-unavail '(.corners[0]).constraint_completeness.unconstrained_endpoints={status:"unavailable",count:null}' "unavailable unconstrained_endpoints with null count under complete status"
jq '. + .corners[0] | del(.corners, .corner)' "$sta" > "$t/sta-flat-ok.json"
./check-evidence.sh "$req" "$par" "$lvs" "$erc" "$t/sta-flat-ok.json" "$fv"
echo "PASS: flat single-corner STA envelope accepted"
reject_sta sta-flat-incomplete '.constraint_completeness.status="incomplete"' "a flat single-corner STA envelope with incomplete constraint_completeness" "$t/sta-flat-ok.json"
: > "$t/empty.json"
reject "$t/empty.json" "$fv" "an empty STA file"
reject "$sta" "$t/empty.json" "an empty FV file"
reject_fv fv-testfailed '.tests[0].status="failed"' "a failed test under a passing summary"
reject_fv fv-allskipped '.tests[0].status="skipped" | .passed_count=0 | .skipped_count=1' "an all-skipped envelope"
reject_fv fv-strcount '.test_count="0"' "a string-valued test_count"
# Argument forms: a six-argument call with an empty optional path is an
# unreadable report (rejected with INVALID EVIDENCE like any other), while
# five arguments, empty or not, is a usage error (exit 2) -- the check picks
# its mode by argument count, never by emptiness.
reject "" "" "empty STA and FV paths"
reject "" "$fv" "an empty STA path with a valid FV report"
reject "$sta" "" "a valid STA report with an empty FV path"
base=("$req" "$par" "$lvs" "$erc")
for five in "" "$sta"; do
  rc=0
  ./check-evidence.sh "${base[@]}" "$five" >/dev/null 2>/dev/null || rc=$?
  if [ "$rc" -ne 2 ]; then
    echo "FAIL: five arguments [${five:-<empty>}] exited $rc, expected usage error 2" >&2
    exit 1
  fi
  echo "PASS: five arguments [${five:-<empty>}] rejected as a usage error"
done
# Gate 6 (issue #176): the SDF-annotated report is judged by the same strict
# predicate klt signoff applies to a digital item 7 citation, so each of the
# values that are not the JSON boolean true is rejected on its own.
if [ -n "$fvsdf" ]; then
  ./check-evidence.sh "$req" "$par" "$lvs" "$erc" "$sta" "$fv" "$fvsdf"
  echo "PASS: passing SDF-annotated functional-verification accepted"
  sdf_mutant() { jq "$2" "$fvsdf" > "$t/$1.json"; reject_sdf "$t/$1.json" "$3"; }
  sdf_mutant fvsdf-unannotated '.environment.sdf=null' "an unannotated passing run (environment.sdf null)"
  sdf_mutant fvsdf-false '.environment.sdf.annotated=false' "environment.sdf.annotated false"
  sdf_mutant fvsdf-string '.environment.sdf.annotated="true"' 'the string "true" in environment.sdf.annotated'
  sdf_mutant fvsdf-one '.environment.sdf.annotated=1' "the number 1 in environment.sdf.annotated"
  sdf_mutant fvsdf-nokey 'del(.environment.sdf.annotated)' "a missing environment.sdf.annotated"
  sdf_mutant fvsdf-noenv 'del(.environment)' "a missing environment block"
  sdf_mutant fvsdf-fail '.status="fail" | .failed_count=1 | .passed_count=0 | .tests[0].status="failed"' "a failing SDF-annotated run"
  sdf_mutant fvsdf-pass-count '.passed_count += 1' "an SDF-annotated pass count greater than the number of passing tests"
  reject_sdf "" "an empty SDF-annotated FV path"
  : > "$t/fvsdf-empty.json"
  reject_sdf "$t/fvsdf-empty.json" "an empty SDF-annotated FV file"
  # Without the seventh argument this is the six-argument mode, not an error.
  ./check-evidence.sh "$req" "$par" "$lvs" "$erc" "$sta" "$fv"
  echo "PASS: six arguments accepted without the SDF-annotated report"
  rc=0
  ./check-evidence.sh "$req" "$par" "$lvs" "$erc" "$sta" "$fv" "$fvsdf" extra >/dev/null 2>/dev/null || rc=$?
  if [ "$rc" -ne 2 ]; then
    echo "FAIL: eight arguments exited $rc, expected usage error 2" >&2
    exit 1
  fi
  echo "PASS: eight arguments rejected as a usage error"
else
  echo "SKIP: no functional-verification-sdf.json in this record; gate 6 not exercised"
fi
echo "all evidence edge cases hold"
