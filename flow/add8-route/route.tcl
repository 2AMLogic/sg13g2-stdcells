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

# The supply network (issue #588), run only when run.py sets ROUTE_POWER_GRID
# (the row-setback view). It follows placement, so the placed DEF above does not
# depend on it. The Metal1 rails run along every row edge and cross the gaps
# between cells; the cells carry their own ties and no filler, tap, endcap or
# decap master exists in the LEF, so none is placed.
# The strap widths, spacings, pitches and offsets are those of IHP's LibreLane
# config (libs.tech/librelane/config.tcl, PDN_VWIDTH ... PDN_HOFFSET): one
# VDD/VSS pair per direction on this core. Its 0.44 um rail is for the stock
# cells. `o21ai_1` draws Metal1 0.27 um from the VSS row edge, and Metal1 space is
# 0.18 um, so the rails here keep the drawn 0.16 um. pdngen puts no Via1 on a
# rail that narrow (PDN-0110), so it runs with 0.22 um, which encloses the
# cut, and the rails are then narrowed to 0.16 um: the 0.22 um Metal1 stays
# only as the via pads under the straps. A pad that ends less than 0.18 um from
# one of its own net's cell fingers would leave a notch there, so it is drawn on
# to that finger.
set rail_width 0.16
set metal1_space 0.18
# Extend [x1, x2] over every finger of `net` (cell pin shape beyond the rail)
# that starts or ends within the Metal1 space of it, on the row edge at y.
proc pad_extent {block net y half_rail space x1 x2} {
  set low $x1
  set high $x2
  foreach iterm [[$block findNet $net] getITerms] {
    foreach geometry [$iterm getGeometries] {
      # {layer rectangle}, placed; every cell pin is on Metal1 (stream.py checks it)
      set r [lindex $geometry 1]
      set left [odb::Rect_xMin $r]
      set right [odb::Rect_xMax $r]
      set bottom [odb::Rect_yMin $r]
      set top [odb::Rect_yMax $r]
      if { $bottom > $y + $half_rail || $top < $y - $half_rail } { continue }
      if { $bottom >= $y - $half_rail && $top <= $y + $half_rail } { continue }
      if { $left >= $x2 && $left - $x2 < $space } { set high [expr {max($high, $left)}] }
      if { $right <= $x1 && $x1 - $right < $space } { set low [expr {min($low, $right)}] }
    }
  }
  return [list $low $high]
}
if { $::env(ROUTE_POWER_GRID) } {
  puts "ROUTE stage = power_grid"
  add_global_connection -net VDD -pin_pattern {^VDD$} -power
  add_global_connection -net VSS -pin_pattern {^VSS$} -ground
  global_connect
  set_voltage_domain -name CORE -power VDD -ground VSS
  define_pdn_grid -name grid -voltage_domains CORE -pins {TopMetal1 TopMetal2}
  add_pdn_stripe -grid grid -layer Metal1 -width 0.22 -followpins
  add_pdn_stripe -grid grid -layer TopMetal1 -width 2.2 -spacing 4.0 -pitch 75.6 -offset 13.6
  add_pdn_stripe -grid grid -layer TopMetal2 -width 2.2 -spacing 4.0 -pitch 75.6 -offset 13.6
  add_pdn_connect -grid grid -layers {Metal1 TopMetal1}
  add_pdn_connect -grid grid -layers {TopMetal1 TopMetal2}
  pdngen
  set half [expr {round($rail_width * $dbu / 2)}]
  set metal1 [$tech findLayer Metal1]
  set space [expr {round($metal1_space * $dbu)}]
  foreach name {VDD VSS} {
    set swire [lindex [[$block findNet $name] getSWires] 0]
    # Read every shape before changing any.
    set rail_boxes {}
    set pad_boxes {}
    foreach box [$swire getWires] {
      if { [$box isVia] } {
        lassign [$box getViaXY] x y
        foreach shape [[$box getBlockVia] getBoxes] {
          if { [[$shape getTechLayer] getName] ne "Metal1" } { continue }
          lappend pad_boxes [list $y [expr {$x + [$shape xMin]}] [expr {$y + [$shape yMin]}] \
            [expr {$x + [$shape xMax]}] [expr {$y + [$shape yMax]}]]
        }
      } elseif { [$box getWireShapeType] eq "FOLLOWPIN" } {
        lappend rail_boxes $box
      }
    }
    foreach box $rail_boxes {
      set y [expr {([$box yMin] + [$box yMax]) / 2}]
      set x1 [$box xMin]
      set x2 [$box xMax]
      odb::dbSBox_destroy $box
      odb::dbSBox_create $swire $metal1 $x1 [expr {$y - $half}] $x2 [expr {$y + $half}] FOLLOWPIN
    }
    set extended 0
    foreach pad $pad_boxes {
      lassign $pad y x1 y1 x2 y2
      lassign [pad_extent $block $name $y $half $space $x1 $x2] low high
      if { $low < $x1 || $high > $x2 } {
        odb::dbSBox_create $swire $metal1 $low $y1 $high $y2 DRCFILL
        incr extended
      }
    }
    puts "ROUTE rails_$name = [llength $rail_boxes]"
    puts "ROUTE rail_via_pads_$name = [llength $pad_boxes]"
    puts "ROUTE rail_via_pads_extended_$name = $extended"
  }
  # Every instance's supply pin by the net it is on; `check_power_grid` errors on
  # a shape or instance pin of the net that the grid does not reach.
  set off_net 0
  foreach inst [$block getInsts] {
    foreach pin {VDD VSS} {
      set net [[$inst findITerm $pin] getNet]
      if { $net eq "NULL" || [$net getName] ne $pin } {
        incr off_net
        puts "ROUTE supply_pin_off_net = [$inst getName]/$pin"
      }
    }
  }
  puts "ROUTE supply_pins_off_net = $off_net"
  foreach net {VDD VSS} { check_power_grid -net $net }
  puts "ROUTE power_grid_connected = 1"
}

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
