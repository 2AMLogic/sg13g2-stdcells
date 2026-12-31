read_liberty /home/ubuntu/GitHub/.loom-step-tmp/sg13g2-stdcells/2492028-1798695203/t/add8-benchmark/run-8ovkgzco/own/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcells/lib/sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib
read_lef /home/ubuntu/GitHub/.loom-step-tmp/sg13g2-stdcells/2492028-1798695203/t/add8-benchmark/run-8ovkgzco/own/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcells/lef/sg13g2_tech.lef
read_lef /home/ubuntu/GitHub/.loom-step-tmp/sg13g2-stdcells/2492028-1798695203/t/add8-benchmark/run-8ovkgzco/own/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcells/lef/sg13g2_stdcells.lef
read_verilog /home/ubuntu/GitHub/.loom-step-tmp/sg13g2-stdcells/2492028-1798695203/t/add8-benchmark/run-8ovkgzco/own/add8.v
link_design add8
set_cmd_units -time ns -capacitance pF
create_clock -name clk -period 10.0 [get_ports clk]
set klt_ports_by_name [dict create]
foreach klt_port [concat [all_inputs] [all_outputs]] {
    dict set klt_ports_by_name [get_full_name $klt_port] $klt_port
}
proc klt_port_problem {klt_name klt_allowed} {
    global klt_ports_by_name
    if {![dict exists $klt_ports_by_name $klt_name]} { return not_found }
    set klt_port [dict get $klt_ports_by_name $klt_name]
    set klt_dir [get_property $klt_port direction]
    if {[lsearch -exact $klt_allowed $klt_dir] < 0} {
        return "direction_$klt_dir"
    }
    return ""
}
set klt_port_errors {}
foreach {klt_side klt_name klt_allowed} [list ] {
    set klt_problem [klt_port_problem $klt_name $klt_allowed]
    if {$klt_problem ne ""} {
        lappend klt_port_errors [list $klt_side $klt_name $klt_problem]
    }
}
puts "===KLT_STA_PORT_CHECK_BEGIN==="
foreach klt_err $klt_port_errors {
    puts "[lindex $klt_err 0]\t[lindex $klt_err 1]\t[lindex $klt_err 2]"
}
puts "===KLT_STA_PORT_CHECK_END==="
if {[llength $klt_port_errors] > 0} {
    exit 3
}
set klt_clock_port [get_ports clk]
set klt_non_clock_inputs [lsearch -inline -all -not -exact [all_inputs] $klt_clock_port]
set_input_delay 2.0 -clock clk $klt_non_clock_inputs
set_output_delay 2.0 -clock clk [all_outputs]
set klt_transition_clock_port [get_ports clk]
set klt_transition_candidates [lsearch -inline -all -not -exact [all_inputs] $klt_transition_clock_port]
set klt_transition_mapped [list ]
set klt_transition_default_ports {}
foreach klt_port $klt_transition_candidates {
    if {[lsearch -exact $klt_transition_mapped [get_full_name $klt_port]] < 0} {
        lappend klt_transition_default_ports $klt_port
    }
}
if {[llength $klt_transition_default_ports] > 0} {
    set_input_transition 0.1 $klt_transition_default_ports
}
set klt_load_mapped [list ]
set klt_load_default_ports {}
foreach klt_port [all_outputs] {
    if {[lsearch -exact $klt_load_mapped [get_full_name $klt_port]] < 0} {
        lappend klt_load_default_ports $klt_port
    }
}
if {[llength $klt_load_default_ports] > 0} {
    set_load 0.006 $klt_load_default_ports
}
if {![catch {ord::openroad_version} klt_wire_build]} {puts "KLT_WIRE_LOAD_SESSION $klt_wire_build"}
report_worst_slack_metric -setup
report_worst_slack_metric -hold
report_tns_metric -setup
report_tns_metric -hold
report_fmax_metric
set klt_power_pins [dict create]
set klt_power_missing {}
foreach klt_power_name [list _055_/A _055_/B _055_/Y _056_/A _056_/B _056_/X _057_/A _057_/B _057_/X _058_/A _058_/B _058_/Y _059_/A _059_/B _059_/X _060_/A _060_/B _060_/X _061_/A _061_/B _061_/Y _062_/A _062_/B _062_/X _063_/A _063_/Y _064_/A _064_/B _064_/Y _065_/A _065_/Y _066_/A _066_/B _066_/Y _067_/A _067_/B _067_/Y _068_/A _068_/Y _069_/A _069_/B _069_/Y _070_/A _070_/B _070_/X _071_/A _071_/B _071_/Y _072_/A _072_/B _072_/X _073_/A _073_/B _073_/C _073_/Y _074_/A _074_/Y _075_/A1 _075_/A2 _075_/B1 _075_/Y _076_/A _076_/B _076_/Y _077_/A _077_/B _077_/X _078_/A _078_/Y _079_/A _079_/B _079_/C _079_/Y _080_/A _080_/B _080_/C _080_/Y _081_/A _081_/B _081_/X _082_/A _082_/B _082_/C _082_/Y _083_/A1 _083_/A2 _083_/B1 _083_/Y _084_/A _084_/B _084_/X _085_/A _085_/B _085_/Y _086_/A _086_/B _086_/X _087_/A _087_/B _087_/C _087_/Y _088_/A _088_/B _088_/X _089_/A _089_/B _089_/Y _090_/A _090_/B _090_/C _090_/Y _091_/A1 _091_/A2 _091_/B1 _091_/Y _092_/A1 _092_/A2 _092_/B1 _092_/Y _093_/A _093_/B _093_/Y _094_/A1 _094_/A2 _094_/B1 _094_/Y _095_/A _095_/B _095_/Y _096_/A _096_/B _096_/X _097_/A _097_/B _097_/X _098_/A _098_/B _098_/X _099_/A _099_/B _099_/Y _100_/A _100_/B _100_/Y _101_/A _101_/B _101_/X _102_/A _102_/B _102_/X _103_/A1 _103_/A2 _103_/B1 _103_/Y _104_/A _104_/Y _105_/A _105_/B _105_/C _105_/Y _106_/A _106_/B _106_/Y _107_/A _107_/B _107_/C _107_/Y _108_/A _108_/B _108_/X _109_/A _109_/B _109_/Y _110_/A _110_/B _110_/X _111_/A1 _111_/A2 _111_/B1 _111_/Y _112_/A _112_/Y _113_/A _113_/B _113_/X _114_/A1 _114_/A2 _114_/B1 _114_/Y _115_/A _115_/Y _116_/A _116_/B _116_/X _117_/A1 _117_/A2 _117_/B1 _117_/Y _118_/A _118_/B _118_/Y] {
    if {[string index $klt_power_name 0] ne "-"
            && ![catch {get_pins -quiet $klt_power_name} klt_power_hits]
            && [llength $klt_power_hits] == 1
            && [get_full_name [lindex $klt_power_hits 0]] eq $klt_power_name} {
        dict set klt_power_pins $klt_power_name [lindex $klt_power_hits 0]
        continue
    }
    if {![info exists klt_power_all]} {
        set klt_power_all [dict create]
        foreach klt_power_pin [get_pins -hierarchical *] {
            dict set klt_power_all [get_full_name $klt_power_pin] $klt_power_pin
        }
    }
    if {[dict exists $klt_power_all $klt_power_name]} {
        dict set klt_power_pins $klt_power_name [dict get $klt_power_all $klt_power_name]
    } else {
        lappend klt_power_missing $klt_power_name
    }
}
if {[llength $klt_power_missing] > 0} {
    puts stderr "\[ERROR KLT-POWER-PINS\] constraints.power_activity_pins: no instance pin named exactly [join $klt_power_missing {, }] in the design (pins are 'instance/PIN'; top-level ports, globs and bus ranges are not accepted)"
    exit 1
}
set_power_activity -pins [list [dict get $klt_power_pins _055_/A]] -activity 0.474 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _055_/B]] -activity 0.525 -duty 0.493
set_power_activity -pins [list [dict get $klt_power_pins _055_/Y]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _056_/A]] -activity 0.474 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _056_/B]] -activity 0.525 -duty 0.493
set_power_activity -pins [list [dict get $klt_power_pins _056_/X]] -activity 0.375 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _057_/A]] -activity 0.531 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _057_/B]] -activity 0.484 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _057_/X]] -activity 0.383 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _058_/A]] -activity 0.531 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _058_/B]] -activity 0.484 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _058_/Y]] -activity 0.383 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _059_/A]] -activity 0.531 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _059_/B]] -activity 0.484 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _059_/X]] -activity 0.398 -duty 0.736
set_power_activity -pins [list [dict get $klt_power_pins _060_/A]] -activity 0.383 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _060_/B]] -activity 0.398 -duty 0.736
set_power_activity -pins [list [dict get $klt_power_pins _060_/X]] -activity 0.525 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _061_/A]] -activity 0.504 -duty 0.478
set_power_activity -pins [list [dict get $klt_power_pins _061_/B]] -activity 0.508 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _061_/Y]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _062_/A]] -activity 0.504 -duty 0.478
set_power_activity -pins [list [dict get $klt_power_pins _062_/B]] -activity 0.508 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _062_/X]] -activity 0.38 -duty 0.748
set_power_activity -pins [list [dict get $klt_power_pins _063_/A]] -activity 0.38 -duty 0.748
set_power_activity -pins [list [dict get $klt_power_pins _063_/Y]] -activity 0.38 -duty 0.252
set_power_activity -pins [list [dict get $klt_power_pins _064_/A]] -activity 0.514 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _064_/B]] -activity 0.506 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _064_/Y]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _065_/A]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _065_/Y]] -activity 0.392 -duty 0.253
set_power_activity -pins [list [dict get $klt_power_pins _066_/A]] -activity 0.497 -duty 0.512
set_power_activity -pins [list [dict get $klt_power_pins _066_/B]] -activity 0.453 -duty 0.513
set_power_activity -pins [list [dict get $klt_power_pins _066_/Y]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _067_/A]] -activity 0.499 -duty 0.474
set_power_activity -pins [list [dict get $klt_power_pins _067_/B]] -activity 0.523 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _067_/Y]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _068_/A]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _068_/Y]] -activity 0.394 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _069_/A]] -activity 0.494 -duty 0.486
set_power_activity -pins [list [dict get $klt_power_pins _069_/B]] -activity 0.503 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _069_/Y]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _070_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _070_/B]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _070_/X]] -activity 0.362 -duty 0.241
set_power_activity -pins [list [dict get $klt_power_pins _071_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _071_/B]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _071_/Y]] -activity 0.362 -duty 0.759
set_power_activity -pins [list [dict get $klt_power_pins _072_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _072_/B]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _072_/X]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _073_/A]] -activity 0.511 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _073_/B]] -activity 0.362 -duty 0.759
set_power_activity -pins [list [dict get $klt_power_pins _073_/C]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _073_/Y]] -activity 0.371 -duty 0.757
set_power_activity -pins [list [dict get $klt_power_pins _074_/A]] -activity 0.371 -duty 0.757
set_power_activity -pins [list [dict get $klt_power_pins _074_/Y]] -activity 0.371 -duty 0.243
set_power_activity -pins [list [dict get $klt_power_pins _075_/A1]] -activity 0.511 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _075_/A2]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _075_/B1]] -activity 0.362 -duty 0.241
set_power_activity -pins [list [dict get $klt_power_pins _075_/Y]] -activity 0.503 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _076_/A]] -activity 0.362 -duty 0.759
set_power_activity -pins [list [dict get $klt_power_pins _076_/B]] -activity 0.371 -duty 0.757
set_power_activity -pins [list [dict get $klt_power_pins _076_/Y]] -activity 0.503 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _077_/A]] -activity 0.494 -duty 0.486
set_power_activity -pins [list [dict get $klt_power_pins _077_/B]] -activity 0.503 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _077_/X]] -activity 0.392 -duty 0.733
set_power_activity -pins [list [dict get $klt_power_pins _078_/A]] -activity 0.392 -duty 0.733
set_power_activity -pins [list [dict get $klt_power_pins _078_/Y]] -activity 0.392 -duty 0.267
set_power_activity -pins [list [dict get $klt_power_pins _079_/A]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _079_/B]] -activity 0.503 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _079_/C]] -activity 0.392 -duty 0.733
set_power_activity -pins [list [dict get $klt_power_pins _079_/Y]] -activity 0.323 -duty 0.791
set_power_activity -pins [list [dict get $klt_power_pins _080_/A]] -activity 0.503 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _080_/B]] -activity 0.392 -duty 0.267
set_power_activity -pins [list [dict get $klt_power_pins _080_/C]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _080_/Y]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _081_/A]] -activity 0.499 -duty 0.474
set_power_activity -pins [list [dict get $klt_power_pins _081_/B]] -activity 0.523 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _081_/X]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _082_/A]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _082_/B]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _082_/C]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _082_/Y]] -activity 0.372 -duty 0.768
set_power_activity -pins [list [dict get $klt_power_pins _083_/A1]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _083_/A2]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _083_/B1]] -activity 0.394 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _083_/Y]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _084_/A]] -activity 0.497 -duty 0.512
set_power_activity -pins [list [dict get $klt_power_pins _084_/B]] -activity 0.453 -duty 0.513
set_power_activity -pins [list [dict get $klt_power_pins _084_/X]] -activity 0.335 -duty 0.77
set_power_activity -pins [list [dict get $klt_power_pins _085_/A]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _085_/B]] -activity 0.335 -duty 0.77
set_power_activity -pins [list [dict get $klt_power_pins _085_/Y]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _086_/A]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _086_/B]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _086_/X]] -activity 0.386 -duty 0.751
set_power_activity -pins [list [dict get $klt_power_pins _087_/A]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _087_/B]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _087_/C]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _087_/Y]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _088_/A]] -activity 0.514 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _088_/B]] -activity 0.506 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _088_/X]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _089_/A]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _089_/B]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _089_/Y]] -activity 0.526 -duty 0.508
set_power_activity -pins [list [dict get $klt_power_pins _090_/A]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _090_/B]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _090_/C]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _090_/Y]] -activity 0.408 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _091_/A1]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _091_/A2]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _091_/B1]] -activity 0.392 -duty 0.253
set_power_activity -pins [list [dict get $klt_power_pins _091_/Y]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _092_/A1]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _092_/A2]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _092_/B1]] -activity 0.38 -duty 0.252
set_power_activity -pins [list [dict get $klt_power_pins _092_/Y]] -activity 0.52 -duty 0.502
set_power_activity -pins [list [dict get $klt_power_pins _093_/A]] -activity 0.525 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _093_/B]] -activity 0.52 -duty 0.502
set_power_activity -pins [list [dict get $klt_power_pins _093_/Y]] -activity 0.395 -duty 0.75
set_power_activity -pins [list [dict get $klt_power_pins _094_/A1]] -activity 0.398 -duty 0.736
set_power_activity -pins [list [dict get $klt_power_pins _094_/A2]] -activity 0.52 -duty 0.502
set_power_activity -pins [list [dict get $klt_power_pins _094_/B1]] -activity 0.383 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _094_/Y]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _095_/A]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _095_/B]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _095_/Y]] -activity 0.49 -duty 0.621
set_power_activity -pins [list [dict get $klt_power_pins _096_/A]] -activity 0.375 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _096_/B]] -activity 0.49 -duty 0.621
set_power_activity -pins [list [dict get $klt_power_pins _096_/X]] -activity 0.501 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _097_/A]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _097_/B]] -activity 0.375 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _097_/X]] -activity 0.495 -duty 0.477
set_power_activity -pins [list [dict get $klt_power_pins _098_/A]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _098_/B]] -activity 0.495 -duty 0.477
set_power_activity -pins [list [dict get $klt_power_pins _098_/X]] -activity 0.389 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _099_/A]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _099_/B]] -activity 0.495 -duty 0.477
set_power_activity -pins [list [dict get $klt_power_pins _099_/Y]] -activity 0.366 -duty 0.758
set_power_activity -pins [list [dict get $klt_power_pins _100_/A]] -activity 0.389 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _100_/B]] -activity 0.366 -duty 0.758
set_power_activity -pins [list [dict get $klt_power_pins _100_/Y]] -activity 0.503 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _101_/A]] -activity 0.525 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _101_/B]] -activity 0.52 -duty 0.502
set_power_activity -pins [list [dict get $klt_power_pins _101_/X]] -activity 0.392 -duty 0.741
set_power_activity -pins [list [dict get $klt_power_pins _102_/A]] -activity 0.395 -duty 0.75
set_power_activity -pins [list [dict get $klt_power_pins _102_/B]] -activity 0.392 -duty 0.741
set_power_activity -pins [list [dict get $klt_power_pins _102_/X]] -activity 0.511 -duty 0.491
set_power_activity -pins [list [dict get $klt_power_pins _103_/A1]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _103_/A2]] -activity 0.38 -duty 0.748
set_power_activity -pins [list [dict get $klt_power_pins _103_/B1]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _103_/Y]] -activity 0.37 -duty 0.239
set_power_activity -pins [list [dict get $klt_power_pins _104_/A]] -activity 0.37 -duty 0.239
set_power_activity -pins [list [dict get $klt_power_pins _104_/Y]] -activity 0.37 -duty 0.761
set_power_activity -pins [list [dict get $klt_power_pins _105_/A]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _105_/B]] -activity 0.38 -duty 0.748
set_power_activity -pins [list [dict get $klt_power_pins _105_/C]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _105_/Y]] -activity 0.378 -duty 0.754
set_power_activity -pins [list [dict get $klt_power_pins _106_/A]] -activity 0.37 -duty 0.761
set_power_activity -pins [list [dict get $klt_power_pins _106_/B]] -activity 0.378 -duty 0.754
set_power_activity -pins [list [dict get $klt_power_pins _106_/Y]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _107_/A]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _107_/B]] -activity 0.386 -duty 0.751
set_power_activity -pins [list [dict get $klt_power_pins _107_/C]] -activity 0.526 -duty 0.508
set_power_activity -pins [list [dict get $klt_power_pins _107_/Y]] -activity 0.387 -duty 0.739
set_power_activity -pins [list [dict get $klt_power_pins _108_/A]] -activity 0.408 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _108_/B]] -activity 0.387 -duty 0.739
set_power_activity -pins [list [dict get $klt_power_pins _108_/X]] -activity 0.505 -duty 0.482
set_power_activity -pins [list [dict get $klt_power_pins _109_/A]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _109_/B]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _109_/Y]] -activity 0.384 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _110_/A]] -activity 0.386 -duty 0.751
set_power_activity -pins [list [dict get $klt_power_pins _110_/B]] -activity 0.384 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _110_/X]] -activity 0.512 -duty 0.496
set_power_activity -pins [list [dict get $klt_power_pins _111_/A1]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _111_/A2]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _111_/B1]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _111_/Y]] -activity 0.392 -duty 0.265
set_power_activity -pins [list [dict get $klt_power_pins _112_/A]] -activity 0.392 -duty 0.265
set_power_activity -pins [list [dict get $klt_power_pins _112_/Y]] -activity 0.392 -duty 0.735
set_power_activity -pins [list [dict get $klt_power_pins _113_/A]] -activity 0.372 -duty 0.768
set_power_activity -pins [list [dict get $klt_power_pins _113_/B]] -activity 0.392 -duty 0.735
set_power_activity -pins [list [dict get $klt_power_pins _113_/X]] -activity 0.524 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _114_/A1]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _114_/A2]] -activity 0.392 -duty 0.733
set_power_activity -pins [list [dict get $klt_power_pins _114_/B1]] -activity 0.503 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _114_/Y]] -activity 0.383 -duty 0.254
set_power_activity -pins [list [dict get $klt_power_pins _115_/A]] -activity 0.383 -duty 0.254
set_power_activity -pins [list [dict get $klt_power_pins _115_/Y]] -activity 0.383 -duty 0.746
set_power_activity -pins [list [dict get $klt_power_pins _116_/A]] -activity 0.323 -duty 0.791
set_power_activity -pins [list [dict get $klt_power_pins _116_/B]] -activity 0.383 -duty 0.746
set_power_activity -pins [list [dict get $klt_power_pins _116_/X]] -activity 0.484 -duty 0.537
set_power_activity -pins [list [dict get $klt_power_pins _117_/A1]] -activity 0.362 -duty 0.759
set_power_activity -pins [list [dict get $klt_power_pins _117_/A2]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _117_/B1]] -activity 0.511 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _117_/Y]] -activity 0.356 -duty 0.238
set_power_activity -pins [list [dict get $klt_power_pins _118_/A]] -activity 0.371 -duty 0.243
set_power_activity -pins [list [dict get $klt_power_pins _118_/B]] -activity 0.356 -duty 0.238
set_power_activity -pins [list [dict get $klt_power_pins _118_/Y]] -activity 0.463 -duty 0.519
report_power_metric
puts "===KLT_STA_POWER_GROUPS_BEGIN==="
catch {report_power -format json} klt_group_report_error
puts "===KLT_STA_POWER_GROUPS_END==="
report_clock_skew_metric -setup
puts "===KLT_STA_SETUP_VIOLATIONS_BEGIN==="
report_check_types -max_delay -recovery -clock_gating_setup -violators -format end
puts "===KLT_STA_SETUP_VIOLATIONS_END==="
puts "===KLT_STA_HOLD_VIOLATIONS_BEGIN==="
report_check_types -min_delay -removal -clock_gating_hold -violators -format end
puts "===KLT_STA_HOLD_VIOLATIONS_END==="
set klt_path_pins [dict create]
proc klt_note_path_pins {path_end} {
    foreach side {startpoint endpoint} {
        catch {
            set pin [get_property $path_end $side]
            dict set ::klt_path_pins [get_full_name $pin] $pin
        }
    }
}
puts "===KLT_STA_WORST_PATHS_BEGIN==="
if {[catch {
    foreach klt_path_side {max min} {
        foreach klt_pe [find_timing_paths -path_delay $klt_path_side -group_path_count 1 -endpoint_path_count 1] {
            puts "PATH\t$klt_path_side\t[$klt_pe check_role]\t[$klt_pe slack]\t[get_full_name [get_property $klt_pe startpoint]]\t[get_full_name [get_property $klt_pe endpoint]]"
            klt_note_path_pins $klt_pe
        }
    }
} klt_worst_path_error]} {
    puts "ERROR\t[string map [list \n { } \t { }] $klt_worst_path_error]"
}
puts "===KLT_STA_WORST_PATHS_END==="
puts "===KLT_STA_PATH_STAGES_BEGIN==="
if {[catch {
    foreach klt_stage_side {max min} {
        set klt_stage_pes [find_timing_paths -path_delay $klt_stage_side -group_path_count 1 -endpoint_path_count 1]
        if {[llength $klt_stage_pes] > 0} {
            set klt_stage_worst ""
            set klt_stage_slack 0
            foreach klt_stage_pe $klt_stage_pes {
                set klt_stage_s [$klt_stage_pe slack]
                if {$klt_stage_worst eq "" || $klt_stage_s < $klt_stage_slack} {
                    set klt_stage_worst $klt_stage_pe
                    set klt_stage_slack $klt_stage_s
                }
            }
            set klt_stage_end [get_full_name [get_property $klt_stage_worst endpoint]]
            puts "PATH_STAGES\t$klt_stage_side\tBEGIN"
            report_checks -to $klt_stage_end -path_delay $klt_stage_side -group_path_count 1 -endpoint_path_count 1 -format full -digits 6
            puts "PATH_STAGES\t$klt_stage_side\tEND"
        }
    }
} klt_stage_error]} {
    puts "ERROR\t[string map [list \n { } \t { }] $klt_stage_error]"
}
puts "===KLT_STA_PATH_STAGES_END==="
proc klt_register_net {pin registers} {
    if {[$pin is_top_level_port]} { return "" }
    set cell [get_cells -of_objects $pin]
    if {![dict exists $registers [get_full_name $cell]]} { return "" }
    set nets {}
    set used {}
    foreach out [get_pins -of_objects $cell] {
        if {[get_property $out direction] ne "output"} { continue }
        set net [lindex [get_nets -quiet -of_objects $out] 0]
        if {$net eq "" || $net eq "NULL"} { continue }
        lappend nets $net
        if {[llength [get_pins -quiet -of_objects $net]] > 1 || [llength [get_ports -quiet -of_objects $net]] > 0} {
            lappend used $net
        }
    }
    if {[llength $nets] > 1} { set nets $used }
    if {[llength $nets] != 1} { return "" }
    return [get_full_name [lindex $nets 0]]
}
puts "===KLT_STA_REGISTER_NETS_BEGIN==="
catch {
    set klt_registers [dict create]
    if {[dict size $klt_path_pins] > 0} {
        foreach klt_register [all_registers -cells] {
            dict set klt_registers [get_full_name $klt_register] 1
        }
    }
    dict for {klt_pin_name klt_pin} $klt_path_pins {
        if {![catch {klt_register_net $klt_pin $klt_registers} klt_net] && $klt_net ne ""} {
            puts "NET\t$klt_pin_name\t$klt_net"
        }
    }
}
puts "===KLT_STA_REGISTER_NETS_END==="
set_cmd_units -time ns -capacitance pF
puts "===KLT_STA_MAX_SLEW_BEGIN==="
set klt_elec_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -max_slew -violators -digits 5
  set klt_elec_rep [sta::redirect_string_end]
} klt_elec_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_ELECTRICAL_UNSUPPORTED"
} else {
  foreach klt_elec_line [split $klt_elec_rep "\n"] {
    puts $klt_elec_line
    if {[string match "*(VIOLATED)*" $klt_elec_line]} {
      if {[catch {lindex $klt_elec_line 0} klt_elec_pin]} {
        set klt_elec_pin [lindex [split [string trim $klt_elec_line]] 0]
      }
      set klt_elec_obj [get_pins -quiet $klt_elec_pin]
      if {[llength $klt_elec_obj]} {
        set klt_elec_net [get_nets -quiet -of_objects $klt_elec_obj]
        set klt_elec_net_name [expr {[llength $klt_elec_net] ? [get_full_name $klt_elec_net] : $klt_elec_pin}]
      } else {
        set klt_elec_net_name $klt_elec_pin
      }
      puts "KLT_ELECTRICAL_NET $klt_elec_pin $klt_elec_net_name"
    }
  }
  puts "KLT_ELECTRICAL_OK"
}
puts "===KLT_STA_MAX_SLEW_END==="
puts "===KLT_STA_MAX_SLEW_CENSUS_BEGIN==="
set klt_census_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -max_slew -max_count 2147483647 -no_line_splits -digits 5
  set klt_census_rep [sta::redirect_string_end]
  unset -nocomplain klt_limited
  array set klt_limited {}
  set klt_in_rows 0
  foreach klt_line [split $klt_census_rep "\n"] {
    set klt_line [string trim $klt_line]
    if {$klt_line eq ""} {
      continue
    }
    set klt_fields [lsearch -all -inline -not -exact [split $klt_line] {}]
    set klt_is_row [expr {[lindex $klt_fields end] in {(MET) (VIOLATED)}}]
    if {!$klt_in_rows} {
      if {$klt_is_row} {
        error "limit census: unreadable report row"
      }
      set klt_in_rows [regexp {^-+$} $klt_line]
      continue
    }
    if {!$klt_is_row || [llength $klt_fields] != 5} {
      error "limit census: unreadable report row"
    }
    foreach klt_number [lrange $klt_fields end-3 end-1] {
      if {![string is double -strict $klt_number]} {
        error "limit census: unreadable report row"
      }
    }
    set klt_key [lindex $klt_fields 0]
    set klt_limited($klt_key) 1
  }
  if {!$klt_in_rows && [string trim $klt_census_rep] ne ""} {
    error "limit census: unreadable report row"
  }
  set klt_population 0
  set klt_unlimited 0
  set klt_skipped 0
  set klt_unlimited_sample {}
  foreach klt_pin [concat [get_pins -hierarchical *] [::sta::get_ports_or_pins *]] {
    set klt_name [get_full_name $klt_pin]
    incr klt_population
    if {[::sta::is_ideal_clock $klt_pin]} {
      incr klt_skipped
      continue
    }
    if {![info exists klt_limited($klt_name)]} {
      incr klt_unlimited
      if {[llength $klt_unlimited_sample] < 5} {
        lappend klt_unlimited_sample $klt_name
      }
    }
  }
  set klt_limited_count [array size klt_limited]
  if {$klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population} {
    error "limit census does not add up: $klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population"
  }
  puts "KLT_LIMIT_CENSUS population=$klt_population limited=$klt_limited_count unlimited=$klt_unlimited skipped=$klt_skipped"
  foreach klt_name $klt_unlimited_sample { puts "KLT_LIMIT_UNLIMITED $klt_name" }
} klt_census_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_LIMIT_CENSUS_UNSUPPORTED"
} else {
  puts "KLT_LIMIT_CENSUS_OK"
}
puts "===KLT_STA_MAX_SLEW_CENSUS_END==="
puts "===KLT_STA_MAX_CAP_BEGIN==="
set klt_elec_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -max_capacitance -violators -digits 5
  set klt_elec_rep [sta::redirect_string_end]
} klt_elec_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_ELECTRICAL_UNSUPPORTED"
} else {
  foreach klt_elec_line [split $klt_elec_rep "\n"] {
    puts $klt_elec_line
    if {[string match "*(VIOLATED)*" $klt_elec_line]} {
      if {[catch {lindex $klt_elec_line 0} klt_elec_pin]} {
        set klt_elec_pin [lindex [split [string trim $klt_elec_line]] 0]
      }
      set klt_elec_obj [get_pins -quiet $klt_elec_pin]
      if {[llength $klt_elec_obj]} {
        set klt_elec_net [get_nets -quiet -of_objects $klt_elec_obj]
        set klt_elec_net_name [expr {[llength $klt_elec_net] ? [get_full_name $klt_elec_net] : $klt_elec_pin}]
      } else {
        set klt_elec_net_name $klt_elec_pin
      }
      puts "KLT_ELECTRICAL_NET $klt_elec_pin $klt_elec_net_name"
    }
  }
  puts "KLT_ELECTRICAL_OK"
}
puts "===KLT_STA_MAX_CAP_END==="
puts "===KLT_STA_MAX_CAP_CENSUS_BEGIN==="
set klt_census_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -max_capacitance -max_count 2147483647 -no_line_splits -digits 5
  set klt_census_rep [sta::redirect_string_end]
  unset -nocomplain klt_limited
  array set klt_limited {}
  set klt_in_rows 0
  foreach klt_line [split $klt_census_rep "\n"] {
    set klt_line [string trim $klt_line]
    if {$klt_line eq ""} {
      continue
    }
    set klt_fields [lsearch -all -inline -not -exact [split $klt_line] {}]
    set klt_is_row [expr {[lindex $klt_fields end] in {(MET) (VIOLATED)}}]
    if {!$klt_in_rows} {
      if {$klt_is_row} {
        error "limit census: unreadable report row"
      }
      set klt_in_rows [regexp {^-+$} $klt_line]
      continue
    }
    if {!$klt_is_row || [llength $klt_fields] != 5} {
      error "limit census: unreadable report row"
    }
    foreach klt_number [lrange $klt_fields end-3 end-1] {
      if {![string is double -strict $klt_number]} {
        error "limit census: unreadable report row"
      }
    }
    set klt_key [lindex $klt_fields 0]
    set klt_limited($klt_key) 1
  }
  if {!$klt_in_rows && [string trim $klt_census_rep] ne ""} {
    error "limit census: unreadable report row"
  }
  set klt_population 0
  set klt_unlimited 0
  set klt_skipped 0
  set klt_unlimited_sample {}
  foreach klt_pin [concat [get_pins -hierarchical *] [::sta::get_ports_or_pins *]] {
    set klt_name [get_full_name $klt_pin]
    incr klt_population
    if {[::sta::is_ideal_clock $klt_pin] || ![$klt_pin is_driver] || [::sta::pin_sim_logic_value $klt_pin] in {0 1}} {
      incr klt_skipped
      continue
    }
    if {![info exists klt_limited($klt_name)]} {
      incr klt_unlimited
      if {[llength $klt_unlimited_sample] < 5} {
        lappend klt_unlimited_sample $klt_name
      }
    }
  }
  set klt_limited_count [array size klt_limited]
  if {$klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population} {
    error "limit census does not add up: $klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population"
  }
  puts "KLT_LIMIT_CENSUS population=$klt_population limited=$klt_limited_count unlimited=$klt_unlimited skipped=$klt_skipped"
  foreach klt_name $klt_unlimited_sample { puts "KLT_LIMIT_UNLIMITED $klt_name" }
} klt_census_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_LIMIT_CENSUS_UNSUPPORTED"
} else {
  puts "KLT_LIMIT_CENSUS_OK"
}
puts "===KLT_STA_MAX_CAP_CENSUS_END==="
puts "===KLT_STA_MIN_PULSE_BEGIN==="
set klt_elec_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -min_pulse_width -violators -digits 5
  set klt_elec_rep [sta::redirect_string_end]
} klt_elec_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_ELECTRICAL_UNSUPPORTED"
} else {
  foreach klt_elec_line [split $klt_elec_rep "\n"] {
    puts $klt_elec_line
    if {[string match "*(VIOLATED)*" $klt_elec_line]} {
      if {[catch {lindex $klt_elec_line 0} klt_elec_pin]} {
        set klt_elec_pin [lindex [split [string trim $klt_elec_line]] 0]
      }
      set klt_elec_obj [get_pins -quiet $klt_elec_pin]
      if {[llength $klt_elec_obj]} {
        set klt_elec_net [get_nets -quiet -of_objects $klt_elec_obj]
        set klt_elec_net_name [expr {[llength $klt_elec_net] ? [get_full_name $klt_elec_net] : $klt_elec_pin}]
      } else {
        set klt_elec_net_name $klt_elec_pin
      }
      puts "KLT_ELECTRICAL_NET $klt_elec_pin $klt_elec_net_name"
    }
  }
  puts "KLT_ELECTRICAL_OK"
}
puts "===KLT_STA_MIN_PULSE_END==="
puts "===KLT_STA_MIN_PULSE_CENSUS_BEGIN==="
set klt_census_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -min_pulse_width -max_count 2147483647 -no_line_splits -digits 5
  set klt_census_rep [sta::redirect_string_end]
  unset -nocomplain klt_limited
  array set klt_limited {}
  set klt_in_rows 0
  foreach klt_line [split $klt_census_rep "\n"] {
    set klt_line [string trim $klt_line]
    if {$klt_line eq ""} {
      continue
    }
    set klt_fields [lsearch -all -inline -not -exact [split $klt_line] {}]
    set klt_is_row [expr {[lindex $klt_fields end] in {(MET) (VIOLATED)}}]
    if {!$klt_in_rows} {
      if {$klt_is_row} {
        error "limit census: unreadable report row"
      }
      set klt_in_rows [regexp {^-+$} $klt_line]
      continue
    }
    if {!$klt_is_row || [llength $klt_fields] != 6} {
      error "limit census: unreadable report row"
    }
    foreach klt_number [lrange $klt_fields end-3 end-1] {
      if {![string is double -strict $klt_number]} {
        error "limit census: unreadable report row"
      }
    }
    set klt_key [lindex $klt_fields 0]
    if {[lindex $klt_fields 1] ni {(low) (high)}} {
      error "limit census: unreadable report row"
    }
    append klt_key " " [lindex $klt_fields 1]
    set klt_limited($klt_key) 1
  }
  if {!$klt_in_rows && [string trim $klt_census_rep] ne ""} {
    error "limit census: unreadable report row"
  }
  set klt_population 0
  set klt_unlimited 0
  set klt_skipped 0
  set klt_unlimited_sample {}
  foreach klt_pin [concat [get_pins -hierarchical *] [::sta::get_ports_or_pins *]] {
    set klt_has_clock [llength [get_property $klt_pin clocks]]
    if {!$klt_has_clock && ![get_property $klt_pin is_register_clock]} {
      continue
    }
    set klt_clock_end 0
    foreach klt_vertex [$klt_pin vertices] {
      set klt_is_end 1
      set klt_arc_iter [$klt_vertex out_edge_iterator]
      while {[$klt_arc_iter has_next]} {
        set klt_arc [$klt_arc_iter next]
        set klt_role [$klt_arc role]
        if {($klt_role eq "wire" || $klt_role eq "combinational")
            && ![$klt_arc is_disabled_constraint]
            && ![$klt_arc is_disabled_cond_default]
            && ![$klt_arc is_disabled_loop]} {
          set klt_is_end 0
        }
      }
      $klt_arc_iter finish
      if {$klt_is_end} {
        set klt_clock_end 1
      }
    }
    if {!$klt_clock_end} {
      continue
    }
    incr klt_population 2
    if {!$klt_has_clock} {
      incr klt_skipped 2
      continue
    }
    set klt_name [get_full_name $klt_pin]
    foreach klt_edge {low high} {
      set klt_key "$klt_name ($klt_edge)"
      if {![info exists klt_limited($klt_key)]} {
        incr klt_unlimited
        if {[llength $klt_unlimited_sample] < 5} {
          lappend klt_unlimited_sample $klt_key
        }
      }
    }
  }
  set klt_limited_count [array size klt_limited]
  if {$klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population} {
    error "limit census does not add up: $klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population"
  }
  puts "KLT_LIMIT_CENSUS population=$klt_population limited=$klt_limited_count unlimited=$klt_unlimited skipped=$klt_skipped"
  foreach klt_name $klt_unlimited_sample { puts "KLT_LIMIT_UNLIMITED $klt_name" }
} klt_census_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_LIMIT_CENSUS_UNSUPPORTED"
} else {
  puts "KLT_LIMIT_CENSUS_OK"
}
puts "===KLT_STA_MIN_PULSE_CENSUS_END==="
puts "===KLT_STA_MIN_PERIOD_BEGIN==="
set klt_elec_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -min_period -violators -digits 5
  set klt_elec_rep [sta::redirect_string_end]
} klt_elec_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_ELECTRICAL_UNSUPPORTED"
} else {
  foreach klt_elec_line [split $klt_elec_rep "\n"] {
    puts $klt_elec_line
    if {[string match "*(VIOLATED)*" $klt_elec_line]} {
      if {[catch {lindex $klt_elec_line 0} klt_elec_pin]} {
        set klt_elec_pin [lindex [split [string trim $klt_elec_line]] 0]
      }
      set klt_elec_obj [get_pins -quiet $klt_elec_pin]
      if {[llength $klt_elec_obj]} {
        set klt_elec_net [get_nets -quiet -of_objects $klt_elec_obj]
        set klt_elec_net_name [expr {[llength $klt_elec_net] ? [get_full_name $klt_elec_net] : $klt_elec_pin}]
      } else {
        set klt_elec_net_name $klt_elec_pin
      }
      puts "KLT_ELECTRICAL_NET $klt_elec_pin $klt_elec_net_name"
    }
  }
  puts "KLT_ELECTRICAL_OK"
}
puts "===KLT_STA_MIN_PERIOD_END==="
puts "===KLT_STA_MIN_PERIOD_CENSUS_BEGIN==="
set klt_census_rep {}
if {[catch {
  sta::redirect_string_begin
  report_check_types -min_period -max_count 2147483647 -no_line_splits -digits 5
  set klt_census_rep [sta::redirect_string_end]
  unset -nocomplain klt_limited
  array set klt_limited {}
  set klt_in_rows 0
  foreach klt_line [split $klt_census_rep "\n"] {
    set klt_line [string trim $klt_line]
    if {$klt_line eq ""} {
      continue
    }
    set klt_fields [lsearch -all -inline -not -exact [split $klt_line] {}]
    set klt_is_row [expr {[lindex $klt_fields end] in {(MET) (VIOLATED)}}]
    if {!$klt_in_rows} {
      if {$klt_is_row} {
        error "limit census: unreadable report row"
      }
      set klt_in_rows [regexp {^-+$} $klt_line]
      continue
    }
    if {!$klt_is_row || [llength $klt_fields] != 5} {
      error "limit census: unreadable report row"
    }
    foreach klt_number [lrange $klt_fields end-3 end-1] {
      if {![string is double -strict $klt_number]} {
        error "limit census: unreadable report row"
      }
    }
    set klt_key [lindex $klt_fields 0]
    set klt_limited($klt_key) 1
  }
  if {!$klt_in_rows && [string trim $klt_census_rep] ne ""} {
    error "limit census: unreadable report row"
  }
  set klt_population 0
  set klt_unlimited 0
  set klt_skipped 0
  set klt_unlimited_sample {}
  foreach klt_pin [concat [get_pins -hierarchical *] [::sta::get_ports_or_pins *]] {
    set klt_has_clock [llength [get_property $klt_pin clocks]]
    if {!$klt_has_clock && ![get_property $klt_pin is_register_clock]} {
      continue
    }
    set klt_clock_end 0
    foreach klt_vertex [$klt_pin vertices] {
      set klt_is_end 1
      set klt_arc_iter [$klt_vertex out_edge_iterator]
      while {[$klt_arc_iter has_next]} {
        set klt_arc [$klt_arc_iter next]
        set klt_role [$klt_arc role]
        if {($klt_role eq "wire" || $klt_role eq "combinational")
            && ![$klt_arc is_disabled_constraint]
            && ![$klt_arc is_disabled_cond_default]
            && ![$klt_arc is_disabled_loop]} {
          set klt_is_end 0
        }
      }
      $klt_arc_iter finish
      if {$klt_is_end} {
        set klt_clock_end 1
      }
    }
    if {!$klt_clock_end} {
      continue
    }
    incr klt_population 1
    if {!$klt_has_clock} {
      incr klt_skipped 1
      continue
    }
    set klt_name [get_full_name $klt_pin]
    if {![info exists klt_limited($klt_name)]} {
      incr klt_unlimited
      if {[llength $klt_unlimited_sample] < 5} {
        lappend klt_unlimited_sample $klt_name
      }
    }
  }
  set klt_limited_count [array size klt_limited]
  if {$klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population} {
    error "limit census does not add up: $klt_limited_count + $klt_unlimited + $klt_skipped != $klt_population"
  }
  puts "KLT_LIMIT_CENSUS population=$klt_population limited=$klt_limited_count unlimited=$klt_unlimited skipped=$klt_skipped"
  foreach klt_name $klt_unlimited_sample { puts "KLT_LIMIT_UNLIMITED $klt_name" }
} klt_census_msg]} {
  catch {sta::redirect_string_end}
  puts "KLT_LIMIT_CENSUS_UNSUPPORTED"
} else {
  puts "KLT_LIMIT_CENSUS_OK"
}
puts "===KLT_STA_MIN_PERIOD_CENSUS_END==="
puts "===KLT_STA_CONSTRAINT_COMPLETENESS_BEGIN==="
foreach {klt_cc_check klt_cc_flags} {unconstrained_endpoints {0 0 0 0 1 0 0} unclocked_registers {0 0 0 1 0 0 0}} {
    if {[catch {
        set klt_cc_pins {}
        foreach klt_cc_record [sta::check_timing_cmd {*}$klt_cc_flags] {
            lappend klt_cc_pins {*}[lrange $klt_cc_record 1 end]
        }
        puts "CHECK\t$klt_cc_check\t[llength $klt_cc_pins]"
        foreach klt_cc_pin [lrange $klt_cc_pins 0 19] {
            puts "ITEM\t$klt_cc_check\t[string map [list \n { } \t { }] $klt_cc_pin]"
        }
    } klt_cc_error]} {
        puts "ERROR\t$klt_cc_check\t[string map [list \n { } \t { }] $klt_cc_error]"
    }
}
puts "===KLT_STA_CONSTRAINT_COMPLETENESS_END==="
