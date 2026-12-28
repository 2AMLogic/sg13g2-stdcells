#!/usr/bin/env bash
# Pin-access smoke run for the generated cell LEF (issue #510): OpenROAD reads
# the SG13G2 technology LEF of the installed IHP-Open-PDK and
# views/sg13g2_stdcells.lef, builds the 0.42 um x 0.42 um track setup, and
# places and detail-routes flow/lef-smoke/smoke.v -- every signal pin of every
# shipped cell on a routed net, at a utilisation that makes the cells abut.
# The run passes only if the placement is legal, every standard-cell pin has an
# access point, the design is fully routed and the detailed router reports no
# violation. It exercises pin access on the shipped geometry; it is not a
# foundry DRC signoff (no klt drc, no LVS) and it is not a benchmark result.
#
# Records: flow/records/<UTC date>-<short HEAD>/ (refuses to overwrite one):
#   lef-smoke.json         the figures below, with every input's sha256
#   lef-smoke.openroad.txt the OpenROAD session, including its pin-access report
#   lef-smoke.def          the routed DEF (TRACKS, rows, placement, wiring)
#   lef-smoke.drc.rpt      the detailed router's violation report (empty on pass)
#   RECORD.md              the human-readable record, rendered from lef-smoke.json
#
# Usage: flow/lef-smoke/run.sh [--pdk-root DIR]   (PDK_ROOT must hold ihp-sg13g2)
# `openroad` on PATH must be the Docker wrapper flow/run.sh also relies on: it
# mounts $PWD and $PDK_ROOT, so run this from any cwd with the repo's own
# OpenROAD. REUSE_RECORD=1 reruns into the existing record (debugging only).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; repo="$(cd "$here/../.." && pwd)"; cd "$repo"
PDK_ROOT="${PDK_ROOT:-}"; [ "${1:-}" = "--pdk-root" ] && PDK_ROOT="$2"
[ -n "$PDK_ROOT" ] && [ -f "$PDK_ROOT/ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef" ] || {
  echo "set PDK_ROOT (or pass --pdk-root) to the directory holding ihp-sg13g2" >&2; exit 2; }
export PDK_ROOT
variant="$PDK_ROOT/ihp-sg13g2"
rec="flow/records/${RECORD_ID:-$(date -u +%Y%m%d)-$(git rev-parse --short HEAD)}"
if [ -e "$rec" ] && [ "${REUSE_RECORD:-0}" != 1 ]; then
  echo "refusing to overwrite $rec (append-only; REUSE_RECORD=1 to debug into it)" >&2; exit 2
fi
mkdir -p "$rec" flow/build/lef-smoke; rm -f flow/build/lef-smoke/*
out="$(pwd)/flow/build/lef-smoke"
# The wrapper forwards no environment into the container, so the paths travel
# in a generated prelude. They must be the host's own (the mount is identical).
cat > flow/build/lef-smoke/env.tcl <<EOF
set ::env(SMOKE_TECH_LEF) "$variant/libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef"
set ::env(SMOKE_CELL_LEF) "$(pwd)/views/sg13g2_stdcells.lef"
set ::env(SMOKE_LIBERTY) "$(pwd)/views/sg13g2_stdcells_tt_1p20v_25c.lib"
set ::env(SMOKE_NETLIST) "$(pwd)/flow/lef-smoke/smoke.v"
set ::env(SMOKE_OUT) "$out"
source "$(pwd)/flow/lef-smoke/smoke.tcl"
EOF
sha() { sha256sum "$1" | cut -d' ' -f1; }
openroad_version="$(openroad -version 2>/dev/null | head -1 | tr -d ' \r')"
image="$(head -c 65536 "$(command -v openroad)" 2>/dev/null | grep -o 'openroad/[a-z-]*@sha256:[0-9a-f]*' | head -1 || true)"
rc=0; timeout 1800 openroad -no_splash -exit flow/build/lef-smoke/env.tcl > "$rec/lef-smoke.openroad.txt" 2>&1 || rc=$?
cp "$out/smoke.def" "$rec/lef-smoke.def"; cp "$out/route_drc.rpt" "$rec/lef-smoke.drc.rpt"
log="$rec/lef-smoke.openroad.txt"
fig() { grep -m1 -E "^SMOKE $1 = |^#$1 += " "$log" | sed -E 's/^[^=]*= *//' | tr -d '\r'; }
# The 0.42 um track setup, read back from the routed DEF: every routing layer
# of the grid at the site width in both directions.
site="$(awk '/^SITE /{s=1} s&&/SIZE/{print $2; exit}' views/sg13g2_stdcells.lef)"
site_dbu="$(jq -n --arg s "$site" '$s|tonumber*1000|round')"
tracks_ok=1
for layer in Metal1 Metal2 Metal3 Metal4 Metal5; do
  # the layer pitch the routers were given, and the track grid the routed DEF read back
  [ "$(fig "pitch $layer")" = "$site_dbu" ] || tracks_ok=0
  for dir in X Y; do
    step="$(grep -E "^TRACKS $dir .* LAYER $layer ;" "$rec/lef-smoke.def" | sed -E 's/.*STEP ([0-9]+).*/\1/')"
    [ "$step" = "$site_dbu" ] || tracks_ok=0
  done
done
design_routed="$(fig design_is_routed)"; drt_violations="$(fig drt_violations)"
pin_no_ap="$(fig stdCellPinNoAp)"; pin_cnt="$(fig stdCellPinCnt)"
via_ap="$(fig stdCellValidViaAp)"; planar_ap="$(fig stdCellValidPlanarAp)"
drc_count="$(grep -c 'violation type' "$rec/lef-smoke.drc.rpt" || true)"
instances="$(grep -m1 'Number of instances:' "$log" | sed -E 's/.*Number of instances: *//')"
util="$(grep -m1 'IFP-0104' "$log" | sed -E 's/.*utilization: *//')"
wire="$(grep -m1 '^Total wire length = ' "$log" | sed -E 's/Total wire length = *//; s/ *um\.?//')"
nets="$(grep -m1 '^Number of nets:' "$log" | sed -E 's/.*Number of nets: *//')"
complete=0; if grep -q "DRT-0198\] Complete detail routing" "$log"; then complete=1; fi
verdict=pass; tracks_yesno=$([ "$tracks_ok" = 1 ] && echo yes || echo no)
[ "$complete" = 1 ] || verdict=fail
tech_lef="$variant/libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef"
tech_sha="$(sha "$tech_lef")"; cell_sha="$(sha views/sg13g2_stdcells.lef)"
lib_sha="$(sha views/sg13g2_stdcells_tt_1p20v_25c.lib)"; net_sha="$(sha flow/lef-smoke/smoke.v)"
script_sha="$(sha flow/lef-smoke/smoke.tcl)"
pdk_version="$(tr -d '\n' < "$variant/.fetched-version" 2>/dev/null || echo unknown)"
pdk_store="$(jq -r '.sha256 // "unknown"' "$variant/.pdk-store.json" 2>/dev/null || echo unknown)"
[ "$rc" = 0 ] && [ "$design_routed" = 1 ] && [ "$drt_violations" = 0 ] && [ "$drc_count" = 0 ] \
  && [ "$pin_no_ap" = 0 ] && [ "$tracks_ok" = 1 ] && [ -n "$instances" ] || verdict=fail
jq -n \
  --arg verdict "$verdict" --arg openroad "$openroad_version" --arg image "${image:-unknown}" \
  --arg pdk_name "IHP-Open-PDK" --arg pdk_variant "ihp-sg13g2" \
  --arg pdk_version "$pdk_version" --arg pdk_store "$pdk_store" \
  --arg tech_lef "$tech_lef" --arg tech_lef_sha256 "$tech_sha" \
  --arg cell_lef "views/sg13g2_stdcells.lef" --arg cell_lef_sha256 "$cell_sha" \
  --arg liberty "views/sg13g2_stdcells_tt_1p20v_25c.lib" --arg liberty_sha256 "$lib_sha" \
  --arg netlist "flow/lef-smoke/smoke.v" --arg netlist_sha256 "$net_sha" \
  --arg script "flow/lef-smoke/smoke.tcl" --arg script_sha256 "$script_sha" \
  --arg site_um "$site" --argjson tracks_ok "$tracks_ok" --argjson instances "$instances" \
  --arg utilization "$util" --argjson exit_status "$rc" --argjson design_is_routed "${design_routed:-null}" \
  --argjson drt_violations "${drt_violations:-null}" --argjson drc_report_violations "${drc_count:-0}" \
  --argjson std_cell_pins "${pin_cnt:-null}" --argjson std_cell_pins_without_access_point "${pin_no_ap:-null}" \
  --argjson valid_via_access_points "${via_ap:-null}" \
  --argjson valid_planar_access_points "${planar_ap:-null}" --arg wire "$wire" \
  --argjson nets "${nets:-null}" --argjson complete "$complete" \
  '{status: $verdict, openroad: {version: $openroad, image: $image},
    pdk: {name: $pdk_name, variant: $pdk_variant, version: $pdk_version, store_sha256: $pdk_store},
    inputs: {tech_lef: {path: $tech_lef, sha256: $tech_lef_sha256},
             cell_lef: {path: $cell_lef, sha256: $cell_lef_sha256},
             liberty: {path: $liberty, sha256: $liberty_sha256},
             netlist: {path: $netlist, sha256: $netlist_sha256},
             script: {path: $script, sha256: $script_sha256}},
    track_setup: {site_um: $site_um, layers: ["Metal1", "Metal2", "Metal3", "Metal4", "Metal5"],
                  pitch_um: $site_um, all_layers_at_site_pitch: $tracks_ok},
    placement: {instances: $instances, utilization: $utilization, check: "legal"},
    pin_access: {std_cell_pins: $std_cell_pins, std_cell_pins_without_access_point: $std_cell_pins_without_access_point,
                 valid_via_access_points: $valid_via_access_points, valid_planar_access_points: $valid_planar_access_points},
    route: {exit_status: $exit_status, design_is_routed: $design_is_routed, drt_violations: $drt_violations,
            drc_report_violations: $drc_report_violations, nets: $nets, complete: $complete, wire_length: $wire}}' \
  > "$rec/lef-smoke.json"
cat > "$rec/RECORD.md" <<EOF
# Pin-access smoke run on \`views/sg13g2_stdcells.lef\` (issue #510)

**Status: \`$verdict\`.** Produced by \`flow/lef-smoke/run.sh\`; every figure below
is in \`lef-smoke.json\`, every line of the session in \`lef-smoke.openroad.txt\`.
Append-only: a later run gets a new \`records/<id>/\`; it does not edit this one.

OpenROAD \`$openroad_version\` (image \`$image\`), IHP-Open-PDK \`ihp-sg13g2\` \`$pdk_version\`
(store \`$pdk_store\`), technology LEF \`$tech_sha\` read unmodified, cell LEF
\`$cell_sha\`, Liberty \`$lib_sha\`, netlist \`$net_sha\`.
Run on \`$(git rev-parse --short HEAD)\` (+ the issue-510 working tree).

| Quantity | Value | Where it comes from |
|---|---|---|
| Track setup | $site um on Metal1-Metal5, X and Y, all at the site pitch: $tracks_yesno | \`TRACKS\` of \`lef-smoke.def\` against the LEF \`SITE\` width |
| Placement | $instances instances, $util utilisation, legal | \`check_placement\`; IFP-0104 |
| Signal pins / pins without an access point | $pin_cnt / $pin_no_ap | \`pin_access\`: \`#stdCellPinCnt\`, \`#stdCellPinNoAp\` |
| Valid access points (via / planar) | $via_ap / $planar_ap | \`pin_access\`: \`#stdCellValidViaAp\`, \`#stdCellValidPlanarAp\` |
| Routed | $design_routed | \`design_is_routed\` after \`detailed_route\` |
| Detailed-router violations | $drt_violations (DRT-0199 count) / $drc_count in \`lef-smoke.drc.rpt\` | \`detailed_route_num_drvs\`; \`-output_drc\` |
| Wire length | $wire | detailed router summary |

The 0.42 um grid is built in \`smoke.tcl\` from the LEF site width before
\`make_tracks\`: the stock tech LEF pitches the vertical Metal2 and Metal4 at
0.48 um. This exercises pin access on the shipped geometry and is not a
foundry DRC signoff (no \`klt drc\`, no LVS) and not a benchmark result.
EOF
echo "lef-smoke: $verdict; record: $rec"
[ "$verdict" = pass ]
