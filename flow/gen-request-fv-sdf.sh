#!/usr/bin/env bash
# The SDF-annotated post-route functional-verification request, derived from
# the RTL one (issue #363). The RTL and the routed regression run the same
# exhaustive bench (issues #175, #176), so every setting the RTL request
# declares -- engine, HDL top, testbench module and testcase, coverage, trace,
# timescale -- is read from it here instead of being declared a second time
# (flow/test-gen-request-fv-sdf.sh proves each one reaches the routed request).
# Only what the post-route run adds is supplied: the routed netlist in place
# of the RTL sources, the record-relative testbench search path, the pdk block
# that resolves the cell models, the bench's settle interval and the SDF
# options.
#
# Usage: flow/gen-request-fv-sdf.sh <rtl-request.json> <settle-ns>
# Prints the request to stdout for flow/records/<id>/, which is where its
# relative paths resolve from. The field order is the one the committed
# records carry. jq only.
set -euo pipefail
[ "$#" -eq 2 ] || { echo "usage: $0 <rtl-request.json> <settle-ns>" >&2; exit 2; }
[ -r "$1" ] || { echo "$0: cannot read '$1'" >&2; exit 2; }
# jq runs a filter once per top-level value of its input and -e reads only the
# last output, so per value, an empty file is "no input, success" and two
# objects in a row are two requests. A request that is not an object has no
# bench to read. The input is slurped: one object, or nothing is printed.
jq -es 'length==1 and (.[0]|type=="object")' "$1" >/dev/null || { echo "$0: '$1' is not one JSON object" >&2; exit 2; }
jq --arg settle "$2" '
  # options is lifted out only so the routed additions land before it.
  .options as $options
  | del(.options)
  | .sources = ["add8.routed.v"]
  | .testbench.search_path = "../../../verification"
  | . + {
      pdk: {variant: "ihp-sg13g2", cell_library: "sg13g2_stdcell"},
      env: ((.env // {}) + {ADD8_SETTLE_NS: $settle}),
      options: ($options + {sdf: {file: "add8.routed.sdf", corner: "typ"}})
    }
' "$1"
