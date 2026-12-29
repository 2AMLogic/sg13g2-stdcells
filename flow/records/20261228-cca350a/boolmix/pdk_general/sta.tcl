read_liberty sg13g2_stdcell_typ_1p20V_25C.lib
read_lef 0_sg13g2_tech.lef
read_lef 1_sg13g2_stdcell.lef
read_verilog boolmix.v
link_design boolmix
set_cmd_units -time ns -capacitance pF
create_clock -name clk -period 10.0
set_input_delay 2.0 -clock clk [all_inputs]
set_output_delay 2.0 -clock clk [all_outputs]
set_input_transition 0.1 [all_inputs]
set_load 0.006 [all_outputs]
report_checks -path_delay max -group_path_count 1 -endpoint_path_count 1 -format json -digits 9
set_power_activity -pins [get_pins {_16_/A}] -activity 0.474 -duty 0.516
set_power_activity -pins [get_pins {_16_/Y}] -activity 0.474 -duty 0.484
set_power_activity -pins [get_pins {_17_/A}] -activity 0.514 -duty 0.489
set_power_activity -pins [get_pins {_17_/B}] -activity 0.504 -duty 0.478
set_power_activity -pins [get_pins {_17_/Y}] -activity 0.404 -duty 0.273
set_power_activity -pins [get_pins {_18_/A1}] -activity 0.514 -duty 0.489
set_power_activity -pins [get_pins {_18_/A2}] -activity 0.504 -duty 0.478
set_power_activity -pins [get_pins {_18_/B1}] -activity 0.497 -duty 0.512
set_power_activity -pins [get_pins {_18_/Y}] -activity 0.459 -duty 0.371
set_power_activity -pins [get_pins {_19_/A}] -activity 0.404 -duty 0.273
set_power_activity -pins [get_pins {_19_/B}] -activity 0.459 -duty 0.371
set_power_activity -pins [get_pins {_19_/Y}] -activity 0.505 -duty 0.49
set_power_activity -pins [get_pins {_20_/A}] -activity 0.525 -duty 0.493
set_power_activity -pins [get_pins {_20_/B}] -activity 0.505 -duty 0.49
set_power_activity -pins [get_pins {_20_/Y}] -activity 0.389 -duty 0.752
set_power_activity -pins [get_pins {_21_/A}] -activity 0.514 -duty 0.489
set_power_activity -pins [get_pins {_21_/B}] -activity 0.504 -duty 0.478
set_power_activity -pins [get_pins {_21_/X}] -activity 0.472 -duty 0.487
set_power_activity -pins [get_pins {_22_/A}] -activity 0.531 -duty 0.51
set_power_activity -pins [get_pins {_22_/B}] -activity 0.474 -duty 0.516
set_power_activity -pins [get_pins {_22_/X}] -activity 0.533 -duty 0.482
set_power_activity -pins [get_pins {_23_/A}] -activity 0.472 -duty 0.487
set_power_activity -pins [get_pins {_23_/B}] -activity 0.533 -duty 0.482
set_power_activity -pins [get_pins {_23_/Y}] -activity 0.479 -duty 0.503
set_power_activity -pins [get_pins {_24_/A}] -activity 0.484 -duty 0.473
set_power_activity -pins [get_pins {_24_/B}] -activity 0.479 -duty 0.503
set_power_activity -pins [get_pins {_24_/Y}] -activity 0.386 -duty 0.26
set_power_activity -pins [get_pins {_25_/A}] -activity 0.531 -duty 0.51
set_power_activity -pins [get_pins {_25_/B}] -activity 0.386 -duty 0.26
set_power_activity -pins [get_pins {_25_/Y}] -activity 0.515 -duty 0.488
set_power_activity -pins [get_pins {_26_/A1}] -activity 0.525 -duty 0.493
set_power_activity -pins [get_pins {_26_/A2}] -activity 0.515 -duty 0.488
set_power_activity -pins [get_pins {_26_/B1}] -activity 0.389 -duty 0.752
set_power_activity -pins [get_pins {_26_/Y}] -activity 0.503 -duty 0.494
set_power_activity -pins [get_pins {_27_/A}] -activity 0.494 -duty 0.486
set_power_activity -pins [get_pins {_27_/B}] -activity 0.485 -duty 0.479
set_power_activity -pins [get_pins {_27_/Y}] -activity 0.349 -duty 0.762
set_power_activity -pins [get_pins {_28_/A1}] -activity 0.494 -duty 0.486
set_power_activity -pins [get_pins {_28_/A2}] -activity 0.485 -duty 0.479
set_power_activity -pins [get_pins {_28_/B1}] -activity 0.499 -duty 0.474
set_power_activity -pins [get_pins {_28_/Y}] -activity 0.451 -duty 0.658
set_power_activity -pins [get_pins {_29_/A}] -activity 0.349 -duty 0.762
set_power_activity -pins [get_pins {_29_/B}] -activity 0.451 -duty 0.658
set_power_activity -pins [get_pins {_29_/Y}] -activity 0.489 -duty 0.473
set_power_activity -pins [get_pins {_30_/A}] -activity 0.505 -duty 0.49
set_power_activity -pins [get_pins {_30_/B}] -activity 0.489 -duty 0.473
set_power_activity -pins [get_pins {_30_/Y}] -activity 0.359 -duty 0.767
set_power_activity -pins [get_pins {_31_/A}] -activity 0.479 -duty 0.503
set_power_activity -pins [get_pins {_31_/B}] -activity 0.359 -duty 0.767
set_power_activity -pins [get_pins {_31_/X}] -activity 0.464 -duty 0.51
set_power_activity -pins [get_pins {_32_/A0}] -activity 0.474 -duty 0.484
set_power_activity -pins [get_pins {_32_/A1}] -activity 0.479 -duty 0.503
set_power_activity -pins [get_pins {_32_/S}] -activity 0.484 -duty 0.473
set_power_activity -pins [get_pins {_32_/X}] -activity 0.473 -duty 0.487
set_power_activity -pins [get_pins {_33_/A}] -activity 0.525 -duty 0.493
set_power_activity -pins [get_pins {_33_/B}] -activity 0.489 -duty 0.473
set_power_activity -pins [get_pins {_33_/Y}] -activity 0.343 -duty 0.762
set_power_activity -pins [get_pins {_34_/A1}] -activity 0.525 -duty 0.493
set_power_activity -pins [get_pins {_34_/A2}] -activity 0.473 -duty 0.487
set_power_activity -pins [get_pins {_34_/B1}] -activity 0.343 -duty 0.762
set_power_activity -pins [get_pins {_34_/Y}] -activity 0.504 -duty 0.499
report_activity_annotation
puts "===POWER==="
report_power -format json -digits 9
