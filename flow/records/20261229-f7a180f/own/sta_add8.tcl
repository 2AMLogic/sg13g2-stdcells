read_liberty /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/own/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcells/lib/sg13g2_stdcells_add8_ext_tt_1p20v_25c.lib
read_lef /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/own/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcells/lef/sg13g2_tech.lef
read_lef /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/own/overlay/ihp-sg13g2/libs.ref/sg13g2_stdcells/lef/sg13g2_stdcells.lef
read_verilog /home/ubuntu/.cache/loom/session-scratch/f1bd42c1-656b-472a-b337-97e25b3a583c/issue540/bench/run-9ycubuz6/own/add8.v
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
foreach klt_power_name [list _083_/A _083_/Y _084_/A _084_/Y _085_/A _085_/Y _086_/A _086_/Y _087_/A _087_/Y _088_/A _088_/Y _089_/A _089_/Y _090_/A _090_/Y _091_/A _091_/Y _092_/A _092_/Y _093_/A _093_/Y _094_/A _094_/Y _095_/A _095_/Y _096_/A _096_/Y _097_/A _097_/Y _098_/A _098_/Y _099_/A _099_/Y _100_/A _100_/B _100_/Y _101_/A _101_/B _101_/Y _102_/A _102_/B _102_/Y _103_/A _103_/Y _104_/A _104_/B _104_/Y _105_/A _105_/B _105_/Y _106_/A _106_/B _106_/Y _107_/A _107_/B _107_/Y _108_/A _108_/B _108_/Y _109_/A _109_/B _109_/Y _110_/A _110_/Y _111_/A _111_/B _111_/Y _112_/A _112_/B _112_/Y _113_/A _113_/Y _114_/A _114_/B _114_/Y _115_/A _115_/B _115_/Y _116_/A _116_/B _116_/Y _117_/A _117_/B _117_/Y _118_/A _118_/Y _119_/A _119_/B _119_/Y _120_/A _120_/B _120_/C _120_/Y _121_/A _121_/Y _122_/A _122_/B _122_/Y _123_/A _123_/B _123_/Y _124_/A _124_/Y _125_/A _125_/B _125_/Y _126_/A1 _126_/A2 _126_/B1 _126_/Y _127_/A _127_/B _127_/Y _128_/A _128_/B _128_/Y _129_/A _129_/B _129_/Y _130_/A _130_/B _130_/Y _131_/A _131_/B _131_/C _131_/Y _132_/A _132_/Y _133_/A _133_/B _133_/Y _134_/A _134_/B _134_/Y _135_/A _135_/Y _136_/A _136_/B _136_/Y _137_/A1 _137_/A2 _137_/B1 _137_/Y _138_/A _138_/B _138_/Y _139_/A _139_/B _139_/Y _140_/A _140_/B _140_/Y _141_/A _141_/B _141_/Y _142_/A1 _142_/A2 _142_/B1 _142_/Y _143_/A _143_/B _143_/C _143_/Y _144_/A _144_/B _144_/Y _145_/A _145_/B _145_/Y _146_/A1 _146_/A2 _146_/B1 _146_/Y _147_/A _147_/B _147_/Y _148_/A _148_/B _148_/C _148_/Y _149_/A _149_/B _149_/Y _150_/A _150_/B _150_/Y _151_/A _151_/Y _152_/A _152_/B _152_/C _152_/Y _153_/A _153_/B _153_/Y _154_/A _154_/B _154_/Y _155_/A1 _155_/A2 _155_/B1 _155_/Y _156_/A _156_/B _156_/Y _157_/A _157_/B _157_/Y _158_/A _158_/Y _159_/A _159_/B _159_/Y _160_/A _160_/B _160_/Y _161_/A _161_/B _161_/Y _162_/A1 _162_/A2 _162_/B1 _162_/Y _163_/A _163_/B _163_/Y _164_/A _164_/B _164_/Y _165_/A _165_/B _165_/Y _166_/A _166_/Y _167_/A1 _167_/A2 _167_/B1 _167_/Y _168_/A _168_/B _168_/Y _169_/A _169_/B _169_/Y _170_/A _170_/B _170_/Y _171_/A _171_/Y _172_/A _172_/B _172_/Y _173_/A _173_/B _173_/Y _174_/A _174_/Y] {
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
set_power_activity -pins [list [dict get $klt_power_pins _083_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _083_/Y]] -activity 0.485 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _084_/A]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _084_/Y]] -activity 0.487 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _085_/A]] -activity 0.474 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _085_/Y]] -activity 0.474 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _086_/A]] -activity 0.525 -duty 0.493
set_power_activity -pins [list [dict get $klt_power_pins _086_/Y]] -activity 0.525 -duty 0.507
set_power_activity -pins [list [dict get $klt_power_pins _087_/A]] -activity 0.504 -duty 0.478
set_power_activity -pins [list [dict get $klt_power_pins _087_/Y]] -activity 0.504 -duty 0.522
set_power_activity -pins [list [dict get $klt_power_pins _088_/A]] -activity 0.508 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _088_/Y]] -activity 0.508 -duty 0.499
set_power_activity -pins [list [dict get $klt_power_pins _089_/A]] -activity 0.497 -duty 0.512
set_power_activity -pins [list [dict get $klt_power_pins _089_/Y]] -activity 0.497 -duty 0.488
set_power_activity -pins [list [dict get $klt_power_pins _090_/A]] -activity 0.453 -duty 0.513
set_power_activity -pins [list [dict get $klt_power_pins _090_/Y]] -activity 0.453 -duty 0.487
set_power_activity -pins [list [dict get $klt_power_pins _091_/A]] -activity 0.514 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _091_/Y]] -activity 0.514 -duty 0.511
set_power_activity -pins [list [dict get $klt_power_pins _092_/A]] -activity 0.506 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _092_/Y]] -activity 0.506 -duty 0.491
set_power_activity -pins [list [dict get $klt_power_pins _093_/A]] -activity 0.494 -duty 0.486
set_power_activity -pins [list [dict get $klt_power_pins _093_/Y]] -activity 0.494 -duty 0.514
set_power_activity -pins [list [dict get $klt_power_pins _094_/A]] -activity 0.503 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _094_/Y]] -activity 0.503 -duty 0.491
set_power_activity -pins [list [dict get $klt_power_pins _095_/A]] -activity 0.531 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _095_/Y]] -activity 0.531 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _096_/A]] -activity 0.484 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _096_/Y]] -activity 0.484 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _097_/A]] -activity 0.511 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _097_/Y]] -activity 0.511 -duty 0.519
set_power_activity -pins [list [dict get $klt_power_pins _098_/A]] -activity 0.499 -duty 0.474
set_power_activity -pins [list [dict get $klt_power_pins _098_/Y]] -activity 0.499 -duty 0.526
set_power_activity -pins [list [dict get $klt_power_pins _099_/A]] -activity 0.523 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _099_/Y]] -activity 0.523 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _100_/A]] -activity 0.474 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _100_/B]] -activity 0.525 -duty 0.493
set_power_activity -pins [list [dict get $klt_power_pins _100_/Y]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _101_/A]] -activity 0.474 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _101_/B]] -activity 0.525 -duty 0.507
set_power_activity -pins [list [dict get $klt_power_pins _101_/Y]] -activity 0.375 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _102_/A]] -activity 0.531 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _102_/B]] -activity 0.484 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _102_/Y]] -activity 0.383 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _103_/A]] -activity 0.383 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _103_/Y]] -activity 0.383 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _104_/A]] -activity 0.531 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _104_/B]] -activity 0.484 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _104_/Y]] -activity 0.398 -duty 0.736
set_power_activity -pins [list [dict get $klt_power_pins _105_/A]] -activity 0.383 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _105_/B]] -activity 0.398 -duty 0.736
set_power_activity -pins [list [dict get $klt_power_pins _105_/Y]] -activity 0.525 -duty 0.511
set_power_activity -pins [list [dict get $klt_power_pins _106_/A]] -activity 0.504 -duty 0.478
set_power_activity -pins [list [dict get $klt_power_pins _106_/B]] -activity 0.508 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _106_/Y]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _107_/A]] -activity 0.504 -duty 0.522
set_power_activity -pins [list [dict get $klt_power_pins _107_/B]] -activity 0.508 -duty 0.499
set_power_activity -pins [list [dict get $klt_power_pins _107_/Y]] -activity 0.38 -duty 0.748
set_power_activity -pins [list [dict get $klt_power_pins _108_/A]] -activity 0.514 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _108_/B]] -activity 0.506 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _108_/Y]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _109_/A]] -activity 0.497 -duty 0.512
set_power_activity -pins [list [dict get $klt_power_pins _109_/B]] -activity 0.453 -duty 0.513
set_power_activity -pins [list [dict get $klt_power_pins _109_/Y]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _110_/A]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _110_/Y]] -activity 0.361 -duty 0.255
set_power_activity -pins [list [dict get $klt_power_pins _111_/A]] -activity 0.499 -duty 0.474
set_power_activity -pins [list [dict get $klt_power_pins _111_/B]] -activity 0.523 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _111_/Y]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _112_/A]] -activity 0.494 -duty 0.486
set_power_activity -pins [list [dict get $klt_power_pins _112_/B]] -activity 0.503 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _112_/Y]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _113_/A]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _113_/Y]] -activity 0.365 -duty 0.262
set_power_activity -pins [list [dict get $klt_power_pins _114_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _114_/B]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _114_/Y]] -activity 0.362 -duty 0.759
set_power_activity -pins [list [dict get $klt_power_pins _115_/A]] -activity 0.485 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _115_/B]] -activity 0.487 -duty 0.527
set_power_activity -pins [list [dict get $klt_power_pins _115_/Y]] -activity 0.35 -duty 0.235
set_power_activity -pins [list [dict get $klt_power_pins _116_/A]] -activity 0.485 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _116_/B]] -activity 0.487 -duty 0.473
set_power_activity -pins [list [dict get $klt_power_pins _116_/Y]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _117_/A]] -activity 0.362 -duty 0.759
set_power_activity -pins [list [dict get $klt_power_pins _117_/B]] -activity 0.35 -duty 0.765
set_power_activity -pins [list [dict get $klt_power_pins _117_/Y]] -activity 0.49 -duty 0.476
set_power_activity -pins [list [dict get $klt_power_pins _118_/A]] -activity 0.49 -duty 0.476
set_power_activity -pins [list [dict get $klt_power_pins _118_/Y]] -activity 0.49 -duty 0.524
set_power_activity -pins [list [dict get $klt_power_pins _119_/A]] -activity 0.511 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _119_/B]] -activity 0.49 -duty 0.524
set_power_activity -pins [list [dict get $klt_power_pins _119_/Y]] -activity 0.371 -duty 0.757
set_power_activity -pins [list [dict get $klt_power_pins _120_/A]] -activity 0.511 -duty 0.519
set_power_activity -pins [list [dict get $klt_power_pins _120_/B]] -activity 0.35 -duty 0.235
set_power_activity -pins [list [dict get $klt_power_pins _120_/C]] -activity 0.362 -duty 0.759
set_power_activity -pins [list [dict get $klt_power_pins _120_/Y]] -activity 0.503 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _121_/A]] -activity 0.503 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _121_/Y]] -activity 0.503 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _122_/A]] -activity 0.494 -duty 0.514
set_power_activity -pins [list [dict get $klt_power_pins _122_/B]] -activity 0.503 -duty 0.491
set_power_activity -pins [list [dict get $klt_power_pins _122_/Y]] -activity 0.392 -duty 0.733
set_power_activity -pins [list [dict get $klt_power_pins _123_/A]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _123_/B]] -activity 0.392 -duty 0.733
set_power_activity -pins [list [dict get $klt_power_pins _123_/Y]] -activity 0.487 -duty 0.529
set_power_activity -pins [list [dict get $klt_power_pins _124_/A]] -activity 0.487 -duty 0.529
set_power_activity -pins [list [dict get $klt_power_pins _124_/Y]] -activity 0.487 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _125_/A]] -activity 0.503 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _125_/B]] -activity 0.487 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _125_/Y]] -activity 0.323 -duty 0.791
set_power_activity -pins [list [dict get $klt_power_pins _126_/A1]] -activity 0.503 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _126_/A2]] -activity 0.392 -duty 0.733
set_power_activity -pins [list [dict get $klt_power_pins _126_/B1]] -activity 0.365 -duty 0.262
set_power_activity -pins [list [dict get $klt_power_pins _126_/Y]] -activity 0.48 -duty 0.529
set_power_activity -pins [list [dict get $klt_power_pins _127_/A]] -activity 0.365 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _127_/B]] -activity 0.323 -duty 0.791
set_power_activity -pins [list [dict get $klt_power_pins _127_/Y]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _128_/A]] -activity 0.499 -duty 0.526
set_power_activity -pins [list [dict get $klt_power_pins _128_/B]] -activity 0.523 -duty 0.484
set_power_activity -pins [list [dict get $klt_power_pins _128_/Y]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _129_/A]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _129_/B]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _129_/Y]] -activity 0.522 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _130_/A]] -activity 0.48 -duty 0.529
set_power_activity -pins [list [dict get $klt_power_pins _130_/B]] -activity 0.522 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _130_/Y]] -activity 0.372 -duty 0.232
set_power_activity -pins [list [dict get $klt_power_pins _131_/A]] -activity 0.48 -duty 0.529
set_power_activity -pins [list [dict get $klt_power_pins _131_/B]] -activity 0.522 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _131_/C]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _131_/Y]] -activity 0.512 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _132_/A]] -activity 0.512 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _132_/Y]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _133_/A]] -activity 0.497 -duty 0.488
set_power_activity -pins [list [dict get $klt_power_pins _133_/B]] -activity 0.453 -duty 0.487
set_power_activity -pins [list [dict get $klt_power_pins _133_/Y]] -activity 0.335 -duty 0.77
set_power_activity -pins [list [dict get $klt_power_pins _134_/A]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _134_/B]] -activity 0.335 -duty 0.77
set_power_activity -pins [list [dict get $klt_power_pins _134_/Y]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _135_/A]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _135_/Y]] -activity 0.49 -duty 0.515
set_power_activity -pins [list [dict get $klt_power_pins _136_/A]] -activity 0.512 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _136_/B]] -activity 0.49 -duty 0.515
set_power_activity -pins [list [dict get $klt_power_pins _136_/Y]] -activity 0.386 -duty 0.751
set_power_activity -pins [list [dict get $klt_power_pins _137_/A1]] -activity 0.512 -duty 0.479
set_power_activity -pins [list [dict get $klt_power_pins _137_/A2]] -activity 0.335 -duty 0.77
set_power_activity -pins [list [dict get $klt_power_pins _137_/B1]] -activity 0.361 -duty 0.255
set_power_activity -pins [list [dict get $klt_power_pins _137_/Y]] -activity 0.507 -duty 0.496
set_power_activity -pins [list [dict get $klt_power_pins _138_/A]] -activity 0.361 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _138_/B]] -activity 0.386 -duty 0.751
set_power_activity -pins [list [dict get $klt_power_pins _138_/Y]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _139_/A]] -activity 0.514 -duty 0.511
set_power_activity -pins [list [dict get $klt_power_pins _139_/B]] -activity 0.506 -duty 0.491
set_power_activity -pins [list [dict get $klt_power_pins _139_/Y]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _140_/A]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _140_/B]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _140_/Y]] -activity 0.526 -duty 0.508
set_power_activity -pins [list [dict get $klt_power_pins _141_/A]] -activity 0.507 -duty 0.496
set_power_activity -pins [list [dict get $klt_power_pins _141_/B]] -activity 0.526 -duty 0.508
set_power_activity -pins [list [dict get $klt_power_pins _141_/Y]] -activity 0.408 -duty 0.257
set_power_activity -pins [list [dict get $klt_power_pins _142_/A1]] -activity 0.514 -duty 0.489
set_power_activity -pins [list [dict get $klt_power_pins _142_/A2]] -activity 0.506 -duty 0.509
set_power_activity -pins [list [dict get $klt_power_pins _142_/B1]] -activity 0.408 -duty 0.257
set_power_activity -pins [list [dict get $klt_power_pins _142_/Y]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _143_/A]] -activity 0.507 -duty 0.496
set_power_activity -pins [list [dict get $klt_power_pins _143_/B]] -activity 0.526 -duty 0.508
set_power_activity -pins [list [dict get $klt_power_pins _143_/C]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _143_/Y]] -activity 0.528 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _144_/A]] -activity 0.38 -duty 0.748
set_power_activity -pins [list [dict get $klt_power_pins _144_/B]] -activity 0.528 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _144_/Y]] -activity 0.49 -duty 0.611
set_power_activity -pins [list [dict get $klt_power_pins _145_/A]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _145_/B]] -activity 0.49 -duty 0.611
set_power_activity -pins [list [dict get $klt_power_pins _145_/Y]] -activity 0.52 -duty 0.502
set_power_activity -pins [list [dict get $klt_power_pins _146_/A1]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _146_/A2]] -activity 0.49 -duty 0.611
set_power_activity -pins [list [dict get $klt_power_pins _146_/B1]] -activity 0.525 -duty 0.511
set_power_activity -pins [list [dict get $klt_power_pins _146_/Y]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _147_/A]] -activity 0.383 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _147_/B]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _147_/Y]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _148_/A]] -activity 0.383 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _148_/B]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _148_/C]] -activity 0.375 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _148_/Y]] -activity 0.469 -duty 0.623
set_power_activity -pins [list [dict get $klt_power_pins _149_/A]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _149_/B]] -activity 0.469 -duty 0.623
set_power_activity -pins [list [dict get $klt_power_pins _149_/Y]] -activity 0.501 -duty 0.501
set_power_activity -pins [list [dict get $klt_power_pins _150_/A]] -activity 0.41 -duty 0.734
set_power_activity -pins [list [dict get $klt_power_pins _150_/B]] -activity 0.375 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _150_/Y]] -activity 0.495 -duty 0.523
set_power_activity -pins [list [dict get $klt_power_pins _151_/A]] -activity 0.495 -duty 0.523
set_power_activity -pins [list [dict get $klt_power_pins _151_/Y]] -activity 0.495 -duty 0.477
set_power_activity -pins [list [dict get $klt_power_pins _152_/A]] -activity 0.383 -duty 0.247
set_power_activity -pins [list [dict get $klt_power_pins _152_/B]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _152_/C]] -activity 0.495 -duty 0.523
set_power_activity -pins [list [dict get $klt_power_pins _152_/Y]] -activity 0.389 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _153_/A]] -activity 0.522 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _153_/B]] -activity 0.495 -duty 0.477
set_power_activity -pins [list [dict get $klt_power_pins _153_/Y]] -activity 0.366 -duty 0.758
set_power_activity -pins [list [dict get $klt_power_pins _154_/A]] -activity 0.389 -duty 0.738
set_power_activity -pins [list [dict get $klt_power_pins _154_/B]] -activity 0.366 -duty 0.758
set_power_activity -pins [list [dict get $klt_power_pins _154_/Y]] -activity 0.503 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _155_/A1]] -activity 0.383 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _155_/A2]] -activity 0.398 -duty 0.736
set_power_activity -pins [list [dict get $klt_power_pins _155_/B1]] -activity 0.52 -duty 0.502
set_power_activity -pins [list [dict get $klt_power_pins _155_/Y]] -activity 0.392 -duty 0.259
set_power_activity -pins [list [dict get $klt_power_pins _156_/A]] -activity 0.395 -duty 0.25
set_power_activity -pins [list [dict get $klt_power_pins _156_/B]] -activity 0.392 -duty 0.259
set_power_activity -pins [list [dict get $klt_power_pins _156_/Y]] -activity 0.511 -duty 0.491
set_power_activity -pins [list [dict get $klt_power_pins _157_/A]] -activity 0.37 -duty 0.769
set_power_activity -pins [list [dict get $klt_power_pins _157_/B]] -activity 0.38 -duty 0.748
set_power_activity -pins [list [dict get $klt_power_pins _157_/Y]] -activity 0.502 -duty 0.483
set_power_activity -pins [list [dict get $klt_power_pins _158_/A]] -activity 0.502 -duty 0.483
set_power_activity -pins [list [dict get $klt_power_pins _158_/Y]] -activity 0.502 -duty 0.517
set_power_activity -pins [list [dict get $klt_power_pins _159_/A]] -activity 0.528 -duty 0.51
set_power_activity -pins [list [dict get $klt_power_pins _159_/B]] -activity 0.502 -duty 0.483
set_power_activity -pins [list [dict get $klt_power_pins _159_/Y]] -activity 0.37 -duty 0.761
set_power_activity -pins [list [dict get $klt_power_pins _160_/A]] -activity 0.528 -duty 0.49
set_power_activity -pins [list [dict get $klt_power_pins _160_/B]] -activity 0.502 -duty 0.517
set_power_activity -pins [list [dict get $klt_power_pins _160_/Y]] -activity 0.378 -duty 0.754
set_power_activity -pins [list [dict get $klt_power_pins _161_/A]] -activity 0.37 -duty 0.761
set_power_activity -pins [list [dict get $klt_power_pins _161_/B]] -activity 0.378 -duty 0.754
set_power_activity -pins [list [dict get $klt_power_pins _161_/Y]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _162_/A1]] -activity 0.392 -duty 0.747
set_power_activity -pins [list [dict get $klt_power_pins _162_/A2]] -activity 0.396 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _162_/B1]] -activity 0.507 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _162_/Y]] -activity 0.387 -duty 0.261
set_power_activity -pins [list [dict get $klt_power_pins _163_/A]] -activity 0.408 -duty 0.257
set_power_activity -pins [list [dict get $klt_power_pins _163_/B]] -activity 0.387 -duty 0.261
set_power_activity -pins [list [dict get $klt_power_pins _163_/Y]] -activity 0.505 -duty 0.482
set_power_activity -pins [list [dict get $klt_power_pins _164_/A]] -activity 0.512 -duty 0.521
set_power_activity -pins [list [dict get $klt_power_pins _164_/B]] -activity 0.49 -duty 0.485
set_power_activity -pins [list [dict get $klt_power_pins _164_/Y]] -activity 0.384 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _165_/A]] -activity 0.386 -duty 0.751
set_power_activity -pins [list [dict get $klt_power_pins _165_/B]] -activity 0.384 -duty 0.745
set_power_activity -pins [list [dict get $klt_power_pins _165_/Y]] -activity 0.512 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _166_/A]] -activity 0.512 -duty 0.504
set_power_activity -pins [list [dict get $klt_power_pins _166_/Y]] -activity 0.512 -duty 0.496
set_power_activity -pins [list [dict get $klt_power_pins _167_/A1]] -activity 0.394 -duty 0.753
set_power_activity -pins [list [dict get $klt_power_pins _167_/A2]] -activity 0.394 -duty 0.743
set_power_activity -pins [list [dict get $klt_power_pins _167_/B1]] -activity 0.48 -duty 0.471
set_power_activity -pins [list [dict get $klt_power_pins _167_/Y]] -activity 0.392 -duty 0.265
set_power_activity -pins [list [dict get $klt_power_pins _168_/A]] -activity 0.372 -duty 0.232
set_power_activity -pins [list [dict get $klt_power_pins _168_/B]] -activity 0.392 -duty 0.265
set_power_activity -pins [list [dict get $klt_power_pins _168_/Y]] -activity 0.524 -duty 0.503
set_power_activity -pins [list [dict get $klt_power_pins _169_/A]] -activity 0.503 -duty 0.516
set_power_activity -pins [list [dict get $klt_power_pins _169_/B]] -activity 0.487 -duty 0.529
set_power_activity -pins [list [dict get $klt_power_pins _169_/Y]] -activity 0.383 -duty 0.746
set_power_activity -pins [list [dict get $klt_power_pins _170_/A]] -activity 0.323 -duty 0.791
set_power_activity -pins [list [dict get $klt_power_pins _170_/B]] -activity 0.383 -duty 0.746
set_power_activity -pins [list [dict get $klt_power_pins _170_/Y]] -activity 0.484 -duty 0.463
set_power_activity -pins [list [dict get $klt_power_pins _171_/A]] -activity 0.484 -duty 0.463
set_power_activity -pins [list [dict get $klt_power_pins _171_/Y]] -activity 0.484 -duty 0.537
set_power_activity -pins [list [dict get $klt_power_pins _172_/A]] -activity 0.511 -duty 0.519
set_power_activity -pins [list [dict get $klt_power_pins _172_/B]] -activity 0.49 -duty 0.476
set_power_activity -pins [list [dict get $klt_power_pins _172_/Y]] -activity 0.356 -duty 0.762
set_power_activity -pins [list [dict get $klt_power_pins _173_/A]] -activity 0.371 -duty 0.757
set_power_activity -pins [list [dict get $klt_power_pins _173_/B]] -activity 0.356 -duty 0.762
set_power_activity -pins [list [dict get $klt_power_pins _173_/Y]] -activity 0.463 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _174_/A]] -activity 0.463 -duty 0.481
set_power_activity -pins [list [dict get $klt_power_pins _174_/Y]] -activity 0.463 -duty 0.519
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
