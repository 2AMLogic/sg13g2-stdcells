read_liberty /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/baseline/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_add8_baseline_tt_1p20v_25c.lib
read_lef /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/baseline/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_tech.lef
read_lef /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/baseline/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef
read_verilog /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/baseline/add8.v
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
foreach klt_power_name [list _30_/A _30_/B _30_/Y _31_/A _31_/B _31_/Y _32_/A _32_/B _32_/Y _33_/A _33_/B _33_/Y _34_/A _34_/B _34_/X _35_/A _35_/B _35_/Y _36_/A _36_/B _36_/X _37_/A _37_/B _37_/Y _38_/A _38_/B _38_/X _39_/A _39_/B _39_/X _40_/A_N _40_/B _40_/Y _41_/A1 _41_/A2 _41_/B1 _41_/Y _42_/A _42_/B _42_/Y _43_/A _43_/B _43_/X _44_/A1 _44_/A2 _44_/B1 _44_/Y _45_/A _45_/B _45_/X _46_/A_N _46_/B _46_/Y _47_/A1 _47_/A2 _47_/B1 _47_/Y _48_/A _48_/B _48_/Y _49_/A _49_/B _49_/X _50_/A1 _50_/A2 _50_/B1 _50_/Y _51_/A _51_/B _51_/X _52_/A_N _52_/B _52_/Y _53_/A1 _53_/A2 _53_/B1 _53_/Y _54_/A1 _54_/A2 _54_/B1 _54_/B2 _54_/C1 _54_/Y _55_/A _55_/B _55_/C _55_/Y _56_/A1 _56_/A2 _56_/B1 _56_/Y _57_/A1 _57_/A2 _57_/B1 _57_/Y _58_/A _58_/B _58_/X _59_/A _59_/B _59_/Y _60_/A1 _60_/A2 _60_/B1 _60_/Y _61_/A _61_/B_N _61_/Y _62_/A _62_/B _62_/X _63_/A _63_/B _63_/Y _64_/A _64_/B _64_/Y _65_/A _65_/B _65_/Y _66_/A _66_/B _66_/Y _67_/A _67_/B _67_/Y _68_/A _68_/B _68_/Y] {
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
set_power_activity -pins [list [dict get $klt_power_pins _30_/A]] -activity 0.474 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _30_/B]] -activity 0.525 -duty 0.493
set_power_activity -pins [list [dict get $klt_power_pins _30_/Y]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _31_/A]] -activity 0.474 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _31_/B]] -activity 0.525 -duty 0.493
set_power_activity -pins [list [dict get $klt_power_pins _31_/Y]] -activity 0.375 -duty 0.257
set_power_activity -pins [list [dict get $klt_power_pins _32_/A]] -activity 0.531 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _32_/B]] -activity 0.484 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _32_/Y]] -activity 0.525 -duty 0.511
set_power_activity -pins [list [dict get $klt_power_pins _33_/A]] -activity 0.504 -duty 0.478
set_power_activity -pins [list [dict get $klt_power_pins _33_/B]] -activity 0.508 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _33_/Y]] -activity 0.38 -duty 0.252
set_power_activity -pins [list [dict get $klt_power_pins _34_/A]] -activity 0.514 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _34_/B]] -activity 0.506 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _34_/X]] -activity 0.392 -duty 0.253
set_power_activity -pins [list [dict get $klt_power_pins _35_/A]] -activity 0.497 -duty 0.512
set_power_activity -pins [list [dict get $klt_power_pins _35_/B]] -activity 0.453 -duty 0.513
set_power_activity -pins [list [dict get $klt_power_pins _35_/Y]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _36_/A]] -activity 0.499 -duty 0.474
set_power_activity -pins [list [dict get $klt_power_pins _36_/B]] -activity 0.523 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _36_/X]] -activity 0.394 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _37_/A]] -activity 0.494 -duty 0.486
set_power_activity -pins [list [dict get $klt_power_pins _37_/B]] -activity 0.503 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _37_/Y]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _38_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _38_/B]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _38_/X]] -activity 0.362 -duty 0.241
set_power_activity -pins [list [dict get $klt_power_pins _39_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _39_/B]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _39_/X]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _40_/A_N]] -activity 0.362 -duty 0.241
set_power_activity -pins [list [dict get $klt_power_pins _40_/B]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _40_/Y]] -activity 0.49 -duty 0.476
set_power_activity -pins [list [dict get $klt_power_pins _41_/A1]] -activity 0.511 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _41_/A2]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _41_/B1]] -activity 0.362 -duty 0.241
set_power_activity -pins [list [dict get $klt_power_pins _41_/Y]] -activity 0.503 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _42_/A]] -activity 0.494 -duty 0.486
set_power_activity -pins [list [dict get $klt_power_pins _42_/B]] -activity 0.503 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _42_/Y]] -activity 0.392 -duty 0.267
set_power_activity -pins [list [dict get $klt_power_pins _43_/A]] -activity 0.494 -duty 0.486
set_power_activity -pins [list [dict get $klt_power_pins _43_/B]] -activity 0.503 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _43_/X]] -activity 0.487 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _44_/A1]] -activity 0.503 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _44_/A2]] -activity 0.392 -duty 0.267
set_power_activity -pins [list [dict get $klt_power_pins _44_/B1]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _44_/Y]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _45_/A]] -activity 0.499 -duty 0.474
set_power_activity -pins [list [dict get $klt_power_pins _45_/B]] -activity 0.523 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _45_/X]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _46_/A_N]] -activity 0.394 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _46_/B]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _46_/Y]] -activity 0.522 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _47_/A1]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _47_/A2]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _47_/B1]] -activity 0.394 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _47_/Y]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _48_/A]] -activity 0.497 -duty 0.512
set_power_activity -pins [list [dict get $klt_power_pins _48_/B]] -activity 0.453 -duty 0.513
set_power_activity -pins [list [dict get $klt_power_pins _48_/Y]] -activity 0.335 -duty 0.23
set_power_activity -pins [list [dict get $klt_power_pins _49_/A]] -activity 0.497 -duty 0.512
set_power_activity -pins [list [dict get $klt_power_pins _49_/B]] -activity 0.453 -duty 0.513
set_power_activity -pins [list [dict get $klt_power_pins _49_/X]] -activity 0.49 -duty 0.515
set_power_activity -pins [list [dict get $klt_power_pins _50_/A1]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _50_/A2]] -activity 0.335 -duty 0.23
set_power_activity -pins [list [dict get $klt_power_pins _50_/B1]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _50_/Y]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _51_/A]] -activity 0.514 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _51_/B]] -activity 0.506 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _51_/X]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _52_/A_N]] -activity 0.392 -duty 0.253
set_power_activity -pins [list [dict get $klt_power_pins _52_/B]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _52_/Y]] -activity 0.526 -duty 0.508
set_power_activity -pins [list [dict get $klt_power_pins _53_/A1]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _53_/A2]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _53_/B1]] -activity 0.392 -duty 0.253
set_power_activity -pins [list [dict get $klt_power_pins _53_/Y]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _54_/A1]] -activity 0.504 -duty 0.478
set_power_activity -pins [list [dict get $klt_power_pins _54_/A2]] -activity 0.508 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _54_/B1]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _54_/B2]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _54_/C1]] -activity 0.392 -duty 0.253
set_power_activity -pins [list [dict get $klt_power_pins _54_/Y]] -activity 0.5 -duty 0.377
set_power_activity -pins [list [dict get $klt_power_pins _55_/A]] -activity 0.525 -duty 0.511
set_power_activity -pins [list [dict get $klt_power_pins _55_/B]] -activity 0.38 -duty 0.252
set_power_activity -pins [list [dict get $klt_power_pins _55_/C]] -activity 0.5 -duty 0.377
set_power_activity -pins [list [dict get $klt_power_pins _55_/Y]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _56_/A1]] -activity 0.531 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _56_/A2]] -activity 0.484 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _56_/B1]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _56_/Y]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _57_/A1]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _57_/A2]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _57_/B1]] -activity 0.375 -duty 0.257
set_power_activity -pins [list [dict get $klt_power_pins _57_/Y]] -activity 0.501 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _58_/A]] -activity 0.474 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _58_/B]] -activity 0.525 -duty 0.493
set_power_activity -pins [list [dict get $klt_power_pins _58_/X]] -activity 0.495 -duty 0.477
set_power_activity -pins [list [dict get $klt_power_pins _59_/A]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _59_/B]] -activity 0.495 -duty 0.477
set_power_activity -pins [list [dict get $klt_power_pins _59_/Y]] -activity 0.503 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _60_/A1]] -activity 0.38 -duty 0.252
set_power_activity -pins [list [dict get $klt_power_pins _60_/A2]] -activity 0.5 -duty 0.377
set_power_activity -pins [list [dict get $klt_power_pins _60_/B1]] -activity 0.525 -duty 0.511
set_power_activity -pins [list [dict get $klt_power_pins _60_/Y]] -activity 0.392 -duty 0.741
set_power_activity -pins [list [dict get $klt_power_pins _61_/A]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _61_/B_N]] -activity 0.392 -duty 0.741
set_power_activity -pins [list [dict get $klt_power_pins _61_/Y]] -activity 0.511 -duty 0.491
set_power_activity -pins [list [dict get $klt_power_pins _62_/A]] -activity 0.504 -duty 0.478
set_power_activity -pins [list [dict get $klt_power_pins _62_/B]] -activity 0.508 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _62_/X]] -activity 0.502 -duty 0.517
set_power_activity -pins [list [dict get $klt_power_pins _63_/A]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _63_/B]] -activity 0.502 -duty 0.517
set_power_activity -pins [list [dict get $klt_power_pins _63_/Y]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _64_/A]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _64_/B]] -activity 0.526 -duty 0.508
set_power_activity -pins [list [dict get $klt_power_pins _64_/Y]] -activity 0.505 -duty 0.482
set_power_activity -pins [list [dict get $klt_power_pins _65_/A]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _65_/B]] -activity 0.49 -duty 0.515
set_power_activity -pins [list [dict get $klt_power_pins _65_/Y]] -activity 0.512 -duty 0.496
set_power_activity -pins [list [dict get $klt_power_pins _66_/A]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _66_/B]] -activity 0.522 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _66_/Y]] -activity 0.524 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _67_/A]] -activity 0.503 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _67_/B]] -activity 0.487 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _67_/Y]] -activity 0.484 -duty 0.537
set_power_activity -pins [list [dict get $klt_power_pins _68_/A]] -activity 0.511 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _68_/B]] -activity 0.49 -duty 0.476
set_power_activity -pins [list [dict get $klt_power_pins _68_/Y]] -activity 0.463 -duty 0.519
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
