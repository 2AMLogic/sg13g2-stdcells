#!/usr/bin/env bash
# Edge tests for flow/gen-request-fv-sdf.sh (issue #363), the generator that
# derives the SDF-annotated post-route request from the RTL one
# (../verification/request-fv.json). The RTL and the routed regression run the
# same exhaustive bench (issues #175, #176), so the bench settings are declared
# once, in the RTL request, and read from there. jq and bash only: no klt, no
# PDK and no flow run. The fixtures are an append-only flow record whose
# request-fv-sdf*.json were written by the flow before the generator existed:
#
#  - golden: for every request-fv-sdf*.json the record carries (the run's own
#    and each settle-interval control beside it), the generator reproduces it
#    byte for byte (cmp) at the settle interval it names;
#  - override: a 3 ns settle interval leaves the recorded request with exactly
#    one JSON difference, env.ADD8_SETTLE_NS "<recorded>" -> "3";
#  - derivation: a change to a shared setting in the RTL request (engine, HDL
#    top, testbench module, testcase, coverage, trace, timescale, a field it
#    does not carry today) reaches the routed request, while the routed inputs
#    (netlist, search path, pdk, settle interval, SDF) are the generator's
#    whatever the RTL request carries under those keys;
#  - wiring: flow/run.sh builds its request through the generator;
#  - input: a wrong argument count, an unreadable, empty, non-object or
#    multi-value RTL request fails and prints no request.
#
# Usage: flow/test-gen-request-fv-sdf.sh <record-dir>
set -euo pipefail
unset CDPATH
if [ "$#" -ne 1 ] || [ ! -d "$1" ]; then
  echo "usage: $0 <record-dir>" >&2
  exit 2
fi
record="$(cd "$1" && pwd)"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$here"

rtl=../verification/request-fv.json
for f in gen-request-fv-sdf.sh "$rtl"; do
  [ -s "$f" ] || { echo "setup: $f missing" >&2; exit 2; }
done
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }
# gen <rtl-request> <settle-ns> <out>: the generator, as flow/run.sh calls it.
gen() { ./gen-request-fv-sdf.sh "$1" "$2" > "$3"; }
# only_settle_differs <generated> <recorded> <expected settle>: the generated
# file holds one document, the recorded one with only env.ADD8_SETTLE_NS
# changed, from the recorded value to <expected settle>. Recorded file first:
# .[0] is the recorded request, .[1] the generated, and length == 2 refuses a
# second generated request.
only_settle_differs() {
  jq -es --arg settle "$3" '
    length == 2
    and (.[0].env.ADD8_SETTLE_NS | type == "string" and . != $settle)
    and ((.[0] | .env.ADD8_SETTLE_NS = $settle | tojson) == (.[1] | tojson))
  ' "$2" "$1" >/dev/null
}

# Golden: the generator reproduces what the flow wrote, byte for byte -- the
# run's own request and every settle-interval control the record keeps beside
# it, each at the interval it names.
for f in "$record"/request-fv-sdf*.json; do
  [ -e "$f" ] || { echo "setup: $record carries no request-fv-sdf*.json" >&2; exit 2; }
  ns="$(jq -r '.env.ADD8_SETTLE_NS' "$f")"
  gen "$rtl" "$ns" "$t/request.json"
  cmp "$t/request.json" "$f" || fail "SETTLE_NS=$ns: generated request differs from $(basename "$f")"
  echo "PASS: SETTLE_NS=$ns request is byte-identical to $(basename "$f")"
done
recorded="$(jq -r '.env.ADD8_SETTLE_NS' "$record/request-fv-sdf.json")"
# klt hashes the parsed request with sorted keys, so this JSON-equal rewrite
# would run the same bench; cmp still refuses it, which is what makes the
# checks above a claim about the recorded document and not only about its data.
jq -c . "$record/request-fv-sdf.json" > "$t/compact.json"
if cmp "$t/compact.json" "$record/request-fv-sdf.json" 2>/dev/null; then
  fail "cmp accepted a JSON-equal request that is not the recorded bytes"
fi
echo "PASS: byte comparison refuses a JSON-equal but differently formatted request"

# Override: the settle interval is the one thing SETTLE_NS may change.
gen "$rtl" 3 "$t/settle-3.json"
only_settle_differs "$t/settle-3.json" "$record/request-fv-sdf.json" 3 \
  || fail "SETTLE_NS=3: the generated request is not the recorded one with only env.ADD8_SETTLE_NS \"$recorded\" -> \"3\""
echo "PASS: SETTLE_NS=3 differs from the recorded request only in env.ADD8_SETTLE_NS (\"$recorded\" -> \"3\")"
# ...so the comparison must refuse a second difference, a missing key, and a
# second request: the generator prints one.
jq '.options.sdf.corner = "slow"' "$t/settle-3.json" > "$t/settle-3-corner.json"
if only_settle_differs "$t/settle-3-corner.json" "$record/request-fv-sdf.json" 3; then
  fail "the JSON comparison accepted a changed options.sdf.corner beside the settle interval"
fi
echo "PASS: JSON comparison refuses a second difference"
jq 'del(.pdk)' "$t/settle-3.json" > "$t/settle-3-nopdk.json"
if only_settle_differs "$t/settle-3-nopdk.json" "$record/request-fv-sdf.json" 3; then
  fail "the JSON comparison accepted a request without its pdk block"
fi
echo "PASS: JSON comparison refuses a missing key"
cat "$t/settle-3.json" "$t/settle-3.json" > "$t/settle-3-twice.json"
if only_settle_differs "$t/settle-3-twice.json" "$record/request-fv-sdf.json" 3; then
  fail "the JSON comparison accepted a second request beside the first"
fi
echo "PASS: JSON comparison refuses a second request"

# Derivation: a shared setting edited in the RTL request reaches the routed one.
# reaches <label> <jq edit of the RTL request> <path in the routed request> <expected JSON>
reaches() {
  jq "$2" "$rtl" > "$t/rtl.json"
  gen "$t/rtl.json" "$recorded" "$t/routed.json"
  got="$(jq -c "$3" "$t/routed.json")"
  [ "$got" = "$4" ] || fail "$1: $3 is $got in the routed request, expected $4"
  echo "PASS: $1 reaches the routed request ($3 = $4)"
}
reaches "another engine" '.engine = "verilator"' '.engine' '"verilator"'
reaches "another HDL top" '.hdl_toplevel = "add8r"' '.hdl_toplevel' '"add8r"'
reaches "another testbench module" '.testbench.module = "test_add8_fast"' '.testbench.module' '"test_add8_fast"'
reaches "a testcase filter" '.testbench.testcase = "exhaustive"' '.testbench.testcase' '"exhaustive"'
reaches "coverage on" '.options.coverage = true' '.options.coverage' 'true'
reaches "trace on" '.options.trace = true' '.options.trace' 'true'
reaches "a finer time precision" '.options.timescale = ["1ns", "1fs"]' '.options.timescale' '["1ns","1fs"]'
reaches "a seed, a field the RTL request does not carry" '.options.random_seed = 1785780800' '.options.random_seed' '1785780800'
reaches "an env var beside the settle interval" '.env = {ADD8_CASES: "all"}' '.env' "{\"ADD8_CASES\":\"all\",\"ADD8_SETTLE_NS\":\"$recorded\"}"
# The routed inputs are the generator's, whatever the RTL request carries under
# those keys: with every one of them set in the RTL request the result is
# still the recorded request.
jq '.sources = ["../rtl/other.v"]
  | .testbench.search_path = "/elsewhere"
  | .pdk = {variant: "sky130A", cell_library: "sky130_fd_sc_hd"}
  | .env = {ADD8_SETTLE_NS: "9"}
  | .options.sdf = {file: "other.sdf", corner: "slow"}' "$rtl" > "$t/rtl-carrying.json"
gen "$t/rtl-carrying.json" "$recorded" "$t/carrying.json"
cmp "$t/carrying.json" "$record/request-fv-sdf.json" \
  || fail "a routed-only key set in the RTL request changed the generated request"
echo "PASS: routed-only keys in the RTL request are replaced by the generator's"

# Wiring: the flow runs what these tests ran. Fixed string, not a pattern: the
# RTL request and the settle interval are what run.sh must hand the generator.
needle="gen-request-fv-sdf.sh ../verification/request-fv.json \"\$SETTLE_NS\""
grep -qF -- "$needle" run.sh \
  || fail "flow/run.sh no longer derives request-fv-sdf.json through gen-request-fv-sdf.sh"
echo "PASS: flow/run.sh derives its routed request through the generator"

# Input: nothing that is not one JSON object becomes a request.
refused() { # refused <args...>: non-zero exit, zero bytes on stdout
  local rc=0
  ./gen-request-fv-sdf.sh "$@" > "$t/stdout" 2>/dev/null || rc=$?
  if [ "$rc" -eq 0 ] || [ -s "$t/stdout" ]; then
    fail "arguments [$*] exited $rc with stdout '$(cat "$t/stdout")', expected a refusal"
  fi
  echo "PASS: arguments [$*] refused"
}
refused
refused "$rtl"
refused "$rtl" 3 extra
refused "$t/missing.json" 3
: > "$t/empty.json"
refused "$t/empty.json" 3
echo '["../rtl/add8.v"]' > "$t/array.json"
refused "$t/array.json" 3
printf '{}\n{}\n' > "$t/two-objects.json"
refused "$t/two-objects.json" 3
echo "all routed-request edge cases hold"
