#!/usr/bin/env bash
# Baseline run of the klt digital flow on IHP SG13G2 / sg13g2_stdcell (issue #9):
# synthesize -> place-and-route (target_stage route, with power; post-route SPEF
# + SDF export, issue #176) -> extract -> LVS (gate-level-verilog) -> ERC supply
# read -> routed-GDS export + klt drc -> standalone multi-corner STA + klt
# functional-verification (issue #175) -> SDF-annotated functional-verification
# on the routed netlist (issue #176) -> check-evidence.sh.
# Single local runs only; no corner or Monte Carlo grids, no SPICE.
#
# Usage: flow/run.sh [--pdk-root DIR]   (PDK_ROOT must resolve ihp-sg13g2)
# Records: flow/records/<UTC date>-<short HEAD>/ (refuses to overwrite one).
# SETTLE_NS overrides the annotated bench's settle interval (issue #176).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$here"
PDK_ARGS=(--pdk ihp-sg13g2); [ "${1:-}" = "--pdk-root" ] && PDK_ARGS+=(--pdk-root "$2")
# The bench samples each output SETTLE_NS after the stimulus. Its 1 ns default is
# shorter than the worst carry path once the post-route SDF is annotated (the
# record's RECORD.md quotes the figure from its own sta.json), so the annotated
# run waits 2 ns: the smallest whole-ns interval above the slowest corner's
# worst-case input-to-output path.
SETTLE_NS="${SETTLE_NS:-2}"
rec="records/${RECORD_ID:-$(date -u +%Y%m%d)-$(git rev-parse --short HEAD)}"
[ -e "$rec" ] && { echo "refusing to overwrite $rec (append-only)" >&2; exit 2; }
mkdir -p "$rec" build; rm -rf .klt

klt synthesize request-synth.json "${PDK_ARGS[@]}" --format json > "$rec/synthesize.json"
netlist="$(jq -r '.netlist_path.path' "$rec/synthesize.json")"
cp "../$netlist" build/add8_synth.v
klt place-and-route request-par.json "${PDK_ARGS[@]}" --format json > "$rec/place-and-route.json"
gds="$(jq -r .gds_path "$rec/place-and-route.json")"; vlog="$(jq -r .verilog_path "$rec/place-and-route.json")"
# post_route_sdf (issue #176): the SDF comes from the same post-read_spef OpenSTA
# session of the run that wrote the routed netlist, so the two artifacts describe
# one layout. spef_sta.sdf_path names .klt/ scratch, which is gitignored and can
# never be re-hashed, so the file is copied into the record next to the netlist.
sdf="$(jq -r '.spef_sta.sdf_path // empty' "$rec/place-and-route.json")"
[ -n "$sdf" ] && [ -s "$sdf" ] || { echo "place-and-route reported no SDF (post_route_sdf / spef_sta.sdf_path)" >&2; exit 1; }
klt extract "$gds" --deck sg13g2 --top add8 --abstract-cells 'sg13g2_*' --def-net-names \
    -o build/add8.gate.spice --format json > "$rec/extract.json"
jq --arg l add8.gate.spice --arg v "$vlog" '.layout.netlist=$l | .reference.netlist=$v' \
    request-lvs.json > build/lvs.json
# klt exits non-zero on a mismatch/violation; keep the envelope and gate on it below.
klt lvs build/lvs.json --format json > "$rec/lvs.json" || true
# klt signoff resolves the envelope's spec path ('erc-spec.json', relative to
# this directory) against the ERC report's own directory first and then the
# grading process's cwd, which is the repository root -- so a record without
# the spec beside erc.json grades T1 item 11 supply_spec_incomplete even when
# the ties were declared and checked (issue #173). The copy is the exact
# document klt erc read: the envelope's provenance.spec.content_hash pins it.
cp erc-spec.json "$rec/erc-spec.json"
klt erc "$gds" erc-spec.json --top add8 --deck sg13g2 --format json > "$rec/erc.json" || true
# Preserve the routed GDS (rm -rf .klt above discards it next run) and DRC it.
# Small GDS is committed; set GDS_HASH_ONLY=1 to keep only sha256+size in git.
if [ "${GDS_HASH_ONLY:-0}" = 1 ]; then
    { sha256sum "$gds" | cut -d' ' -f1; stat -c %s "$gds"; } > "$rec/add8.routed.gds.sha256"
else
    cp "$gds" "$rec/add8.routed.gds"
fi
# Non-clean DRC exits non-zero: keep the envelope, record as is (like lvs/erc).
klt drc "$gds" --deck sg13g2 --top add8 "${PDK_ARGS[@]}" --format json > "$rec/drc.json" || true
cp build/add8_synth.v "$rec/add8_synth.v"; cp "$vlog" "$rec/add8.routed.v"; cp "$sdf" "$rec/add8.routed.sdf"
cp "$rec/place-and-route.json" build/par.out.json
cp "$rec/lvs.json" build/lvs.out.json; cp "$rec/erc.json" build/erc.json
# Standalone multi-corner STA on this run's routed DEF (issue #175): the P&R
# envelope's own timing fields stay unconstrained (clk drives nothing and no
# I/O delays are set there), so the same geometry is timed explicitly at the
# three spec row 9 corners -- TT/1.20 V/25 C, FF/1.32 V/-40 C, SS/1.08 V/125 C
# -- with 2.0 ns input/output delays against the same 10 ns clock.
def="$(jq -r 'if (.def_path|type)=="object" then .def_path.path else .def_path end' "$rec/place-and-route.json")"
case "$def" in /*) ;; *) def="$(cd .. && pwd)/$def";; esac
# Time a copy committed with the record, not the .klt/ scratch original
# (issue #235): flow/.klt/ is gitignored, so a def_path naming it can never
# be re-hashed and klt signoff leaves the geometry at input_verified: null.
# The copy lands next to add8.routed.gds/.v and, unlike the GDS, has no
# hash-only mode: a hash without bytes cannot be re-hashed, which is the
# whole point of the copy.
cp "$def" "$rec/add8.routed.def"
jq --arg d "$(pwd)/$rec/add8.routed.def" '.def=$d' request-sta.json > build/sta.json
klt sta build/sta.json "${PDK_ARGS[@]}" --format json > "$rec/sta.json"
# Exhaustive cocotb regression (verification/test_add8.py, 2^17 cases) through
# the FV verb. klt exits 3 on failing tests: keep the envelope and gate on it
# below, like lvs/erc. Paths in request-fv.json resolve from verification/.
klt functional-verification ../verification/request-fv.json --format json > "$rec/functional-verification.json" || true
# SDF-annotated post-route regression (issue #176, T1 item 7): the same exhaustive
# bench on this run's routed gate-level netlist with the post-route SDF
# back-annotated. The request is written into the record beside the two inputs
# it names, so `klt functional-verification <request> --check <report>` re-verifies
# the committed report from a clean checkout. The pdk block resolves the
# sg13g2_stdcell behavioural models from the install; no cell model is tracked
# here. Paths resolve from the record directory; scratch goes to build/ (-o).
jq -n --arg settle "$SETTLE_NS" '{
  engine: "icarus",
  sources: ["add8.routed.v"],
  hdl_toplevel: "add8",
  testbench: {"module": "test_add8", "testcase": null, "search_path": "../../../verification"},
  pdk: {"variant": "ihp-sg13g2", "cell_library": "sg13g2_stdcell"},
  env: {"ADD8_SETTLE_NS": $settle},
  options: {"coverage": false, "trace": false, "timescale": ["1ns", "1ps"],
            "sdf": {"file": "add8.routed.sdf", "corner": "typ"}}
}' > "$rec/request-fv-sdf.json"
klt functional-verification "$rec/request-fv-sdf.json" "${PDK_ARGS[@]}" -o build/fv-sdf --format json > "$rec/functional-verification-sdf.json" || true
cp "$rec/sta.json" build/sta.json; cp "$rec/functional-verification.json" build/fv.json
cp "$rec/functional-verification-sdf.json" build/fv-sdf.json
./check-evidence.sh request-par.json "$rec/place-and-route.json" "$rec/lvs.json" "$rec/erc.json" "$rec/sta.json" "$rec/functional-verification.json" "$rec/functional-verification-sdf.json"
echo "power, timing, functional and post-route-annotation gates hold; record: flow/$rec"
