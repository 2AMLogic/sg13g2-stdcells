# Place and route the recorded add8 own leg on the tie-column LEF (issue #565).
# Driven by run.py, which writes a prelude setting ::env(ROUTE_*): the
# `openroad` on PATH is a Docker wrapper that forwards no environment.
# Every figure run.py quotes is printed as a `ROUTE <key> = <value>` line, and
# the last `ROUTE stage = <name>` line names the stage a failed run stopped in.

puts "ROUTE stage = read_inputs"
read_lef $::env(ROUTE_TECH_LEF)
read_lef $::env(ROUTE_CELL_LEF)
read_liberty $::env(ROUTE_LIBERTY)
read_verilog $::env(ROUTE_NETLIST)
link_design add8

puts "ROUTE stage = floorplan"
# 10 rows of 87 sites (36.54 um x 33.60 um), 75.9 % utilisation. The core
# origin is one 5-site margin in x and one row height in y, so it is on the grid.
# (global_placement raises its 0.75 target to the utilisation: GPL-0302.)
initialize_floorplan -site CoreSite \
  -die_area {0 0 40.74 41.16} -core_area {2.1 3.36 38.64 36.96}

# The 0.42 um x 0.42 um routing grid, built as in flow/lef-smoke/smoke.tcl: the
# tech LEF pitches Metal2 and Metal4 at 0.48 um, so their pitch is set from the
# site width before make_tracks.
set tech [ord::get_db_tech]
set site_width 0
foreach lib [[ord::get_db] getLibs] {
  foreach site [$lib getSites] { if { [$site getName] eq "CoreSite" } { set site_width [$site getWidth] } }
}
if { $site_width == 0 } { error "SITE CoreSite not found in the LEF inputs" }
foreach layer {Metal2 Metal4} { [$tech findLayer $layer] setPitch $site_width }
make_tracks

puts "ROUTE stage = placement"
place_pins -hor_layers Metal3 -ver_layers Metal2
global_placement -random_seed 1 -density 0.75
detailed_placement
puts "ROUTE stage = check_placement"
check_placement -verbose
puts "ROUTE placement_legal = 1"
write_def $::env(ROUTE_OUT)/add8.placed.def

set block [ord::get_db_block]
set dbu [$block getDbUnitsPerMicron]
proc um2 {w h} { global dbu; return [expr {double($w) / $dbu * double($h) / $dbu}] }
set core [$block getCoreArea]
puts "ROUTE core_area_um2 = [format %.4f [um2 [$core dx] [$core dy]]]"
set die [$block getDieArea]
puts "ROUTE die_area_um2 = [format %.4f [um2 [$die dx] [$die dy]]]"
set area 0.0
foreach inst [$block getInsts] {
  set master [$inst getMaster]
  set area [expr {$area + [um2 [$master getWidth] [$master getHeight]]}]
}
puts "ROUTE instance_area_um2 = [format %.4f $area]"
puts "ROUTE instances = [llength [$block getInsts]]"

puts "ROUTE stage = global_route"
global_route -guide_file $::env(ROUTE_OUT)/route.guide
puts "ROUTE stage = pin_access"
# One access point per pin (the tie-column run) leaves no valid access pattern
# for the row-setback `nand2_1` (DRT-0085, issue #572): run.py sets
# ROUTE_DEFAULT_ACCESS_POINTS to 1 there, to take the router's default, and to
# 0 for the tie-column view.
set access {-min_access_points 1}
if { $::env(ROUTE_DEFAULT_ACCESS_POINTS) } { set access {} }
pin_access -verbose 1 {*}$access
puts "ROUTE stage = detailed_route"
detailed_route -output_drc $::env(ROUTE_OUT)/route.drc.rpt -verbose 1
puts "ROUTE stage = report"
puts "ROUTE design_is_routed = [design_is_routed]"
puts "ROUTE drt_violations = [detailed_route_num_drvs]"

# Signal nets (every non-supply net with two or more terminals) without a wire.
set signal_nets 0
set unrouted 0
foreach net [$block getNets] {
  set type [$net getSigType]
  if { $type eq "POWER" || $type eq "GROUND" } { continue }
  if { [llength [$net getITerms]] + [llength [$net getBTerms]] < 2 } { continue }
  incr signal_nets
  if { [$net getWire] eq "NULL" } {
    incr unrouted
    puts "ROUTE unrouted_net = [$net getName]"
  }
}
puts "ROUTE signal_nets = $signal_nets"
puts "ROUTE unrouted_signal_nets = $unrouted"
write_def $::env(ROUTE_OUT)/add8.routed.def
puts "ROUTE stage = done"
exit
