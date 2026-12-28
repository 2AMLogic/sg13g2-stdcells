read_liberty sg13g2_stdcells_tt_1p20v_25c.lib
read_lef 0_sg13g2_tech.lef
read_lef 1_sg13g2_stdcells.lef
read_verilog boolmix.v
link_design boolmix
set_cmd_units -time ns -capacitance pF
create_clock -name clk -period 10.0
set_input_delay 2.0 -clock clk [all_inputs]
set_output_delay 2.0 -clock clk [all_outputs]
set_input_transition 0.1 [all_inputs]
set_load 0.006 [all_outputs]
report_checks -path_delay max -group_path_count 1 -endpoint_path_count 1 -format json -digits 9
set_power_activity -pins [get_pins {_46_/A}] -activity 0.525 -duty 0.493
set_power_activity -pins [get_pins {_46_/Y}] -activity 0.525 -duty 0.507
set_power_activity -pins [get_pins {_47_/A}] -activity 0.531 -duty 0.51
set_power_activity -pins [get_pins {_47_/Y}] -activity 0.531 -duty 0.49
set_power_activity -pins [get_pins {_48_/A}] -activity 0.484 -duty 0.473
set_power_activity -pins [get_pins {_48_/Y}] -activity 0.484 -duty 0.527
set_power_activity -pins [get_pins {_49_/A}] -activity 0.474 -duty 0.516
set_power_activity -pins [get_pins {_49_/Y}] -activity 0.474 -duty 0.484
set_power_activity -pins [get_pins {_50_/A}] -activity 0.514 -duty 0.489
set_power_activity -pins [get_pins {_50_/Y}] -activity 0.514 -duty 0.511
set_power_activity -pins [get_pins {_51_/A}] -activity 0.504 -duty 0.478
set_power_activity -pins [get_pins {_51_/Y}] -activity 0.504 -duty 0.522
set_power_activity -pins [get_pins {_52_/A}] -activity 0.497 -duty 0.512
set_power_activity -pins [get_pins {_52_/Y}] -activity 0.497 -duty 0.488
set_power_activity -pins [get_pins {_53_/A}] -activity 0.494 -duty 0.486
set_power_activity -pins [get_pins {_53_/Y}] -activity 0.494 -duty 0.514
set_power_activity -pins [get_pins {_54_/A}] -activity 0.485 -duty 0.479
set_power_activity -pins [get_pins {_54_/Y}] -activity 0.485 -duty 0.521
set_power_activity -pins [get_pins {_55_/A}] -activity 0.514 -duty 0.511
set_power_activity -pins [get_pins {_55_/B}] -activity 0.504 -duty 0.522
set_power_activity -pins [get_pins {_55_/Y}] -activity 0.404 -duty 0.727
set_power_activity -pins [get_pins {_56_/A}] -activity 0.514 -duty 0.489
set_power_activity -pins [get_pins {_56_/B}] -activity 0.504 -duty 0.478
set_power_activity -pins [get_pins {_56_/Y}] -activity 0.362 -duty 0.76
set_power_activity -pins [get_pins {_57_/A}] -activity 0.497 -duty 0.488
set_power_activity -pins [get_pins {_57_/B}] -activity 0.362 -duty 0.76
set_power_activity -pins [get_pins {_57_/Y}] -activity 0.459 -duty 0.629
set_power_activity -pins [get_pins {_58_/A}] -activity 0.404 -duty 0.727
set_power_activity -pins [get_pins {_58_/B}] -activity 0.459 -duty 0.629
set_power_activity -pins [get_pins {_58_/Y}] -activity 0.505 -duty 0.51
set_power_activity -pins [get_pins {_59_/A}] -activity 0.505 -duty 0.51
set_power_activity -pins [get_pins {_59_/Y}] -activity 0.505 -duty 0.49
set_power_activity -pins [get_pins {_60_/A}] -activity 0.525 -duty 0.493
set_power_activity -pins [get_pins {_60_/B}] -activity 0.505 -duty 0.49
set_power_activity -pins [get_pins {_60_/Y}] -activity 0.389 -duty 0.752
set_power_activity -pins [get_pins {_61_/A}] -activity 0.404 -duty 0.727
set_power_activity -pins [get_pins {_61_/B}] -activity 0.362 -duty 0.76
set_power_activity -pins [get_pins {_61_/Y}] -activity 0.472 -duty 0.513
set_power_activity -pins [get_pins {_62_/A}] -activity 0.472 -duty 0.513
set_power_activity -pins [get_pins {_62_/Y}] -activity 0.472 -duty 0.487
set_power_activity -pins [get_pins {_63_/A}] -activity 0.531 -duty 0.49
set_power_activity -pins [get_pins {_63_/B}] -activity 0.474 -duty 0.484
set_power_activity -pins [get_pins {_63_/Y}] -activity 0.387 -duty 0.754
set_power_activity -pins [get_pins {_64_/A}] -activity 0.531 -duty 0.51
set_power_activity -pins [get_pins {_64_/B}] -activity 0.474 -duty 0.516
set_power_activity -pins [get_pins {_64_/Y}] -activity 0.39 -duty 0.728
set_power_activity -pins [get_pins {_65_/A}] -activity 0.531 -duty 0.49
set_power_activity -pins [get_pins {_65_/B}] -activity 0.474 -duty 0.516
set_power_activity -pins [get_pins {_65_/Y}] -activity 0.384 -duty 0.756
set_power_activity -pins [get_pins {_66_/A}] -activity 0.531 -duty 0.51
set_power_activity -pins [get_pins {_66_/B}] -activity 0.474 -duty 0.484
set_power_activity -pins [get_pins {_66_/Y}] -activity 0.377 -duty 0.762
set_power_activity -pins [get_pins {_67_/A}] -activity 0.384 -duty 0.756
set_power_activity -pins [get_pins {_67_/B}] -activity 0.377 -duty 0.762
set_power_activity -pins [get_pins {_67_/Y}] -activity 0.533 -duty 0.482
set_power_activity -pins [get_pins {_68_/A}] -activity 0.387 -duty 0.754
set_power_activity -pins [get_pins {_68_/B}] -activity 0.39 -duty 0.728
set_power_activity -pins [get_pins {_68_/Y}] -activity 0.533 -duty 0.518
set_power_activity -pins [get_pins {_69_/A}] -activity 0.472 -duty 0.487
set_power_activity -pins [get_pins {_69_/B}] -activity 0.533 -duty 0.518
set_power_activity -pins [get_pins {_69_/Y}] -activity 0.371 -duty 0.749
set_power_activity -pins [get_pins {_70_/A}] -activity 0.472 -duty 0.513
set_power_activity -pins [get_pins {_70_/B}] -activity 0.533 -duty 0.482
set_power_activity -pins [get_pins {_70_/Y}] -activity 0.386 -duty 0.754
set_power_activity -pins [get_pins {_71_/A}] -activity 0.371 -duty 0.749
set_power_activity -pins [get_pins {_71_/B}] -activity 0.386 -duty 0.754
set_power_activity -pins [get_pins {_71_/Y}] -activity 0.479 -duty 0.497
set_power_activity -pins [get_pins {_72_/A}] -activity 0.479 -duty 0.497
set_power_activity -pins [get_pins {_72_/Y}] -activity 0.479 -duty 0.503
set_power_activity -pins [get_pins {_73_/A}] -activity 0.484 -duty 0.527
set_power_activity -pins [get_pins {_73_/B}] -activity 0.479 -duty 0.497
set_power_activity -pins [get_pins {_73_/Y}] -activity 0.386 -duty 0.74
set_power_activity -pins [get_pins {_74_/A}] -activity 0.386 -duty 0.74
set_power_activity -pins [get_pins {_74_/Y}] -activity 0.386 -duty 0.26
set_power_activity -pins [get_pins {_75_/A}] -activity 0.531 -duty 0.51
set_power_activity -pins [get_pins {_75_/B}] -activity 0.386 -duty 0.74
set_power_activity -pins [get_pins {_75_/Y}] -activity 0.505 -duty 0.619
set_power_activity -pins [get_pins {_76_/A}] -activity 0.531 -duty 0.49
set_power_activity -pins [get_pins {_76_/B}] -activity 0.386 -duty 0.26
set_power_activity -pins [get_pins {_76_/Y}] -activity 0.232 -duty 0.869
set_power_activity -pins [get_pins {_77_/A}] -activity 0.505 -duty 0.619
set_power_activity -pins [get_pins {_77_/B}] -activity 0.232 -duty 0.869
set_power_activity -pins [get_pins {_77_/Y}] -activity 0.515 -duty 0.512
set_power_activity -pins [get_pins {_78_/A}] -activity 0.525 -duty 0.507
set_power_activity -pins [get_pins {_78_/B}] -activity 0.515 -duty 0.512
set_power_activity -pins [get_pins {_78_/Y}] -activity 0.376 -duty 0.754
set_power_activity -pins [get_pins {_79_/A}] -activity 0.389 -duty 0.752
set_power_activity -pins [get_pins {_79_/B}] -activity 0.376 -duty 0.754
set_power_activity -pins [get_pins {_79_/Y}] -activity 0.503 -duty 0.494
set_power_activity -pins [get_pins {_80_/A}] -activity 0.494 -duty 0.486
set_power_activity -pins [get_pins {_80_/B}] -activity 0.485 -duty 0.479
set_power_activity -pins [get_pins {_80_/Y}] -activity 0.349 -duty 0.762
set_power_activity -pins [get_pins {_81_/A}] -activity 0.494 -duty 0.514
set_power_activity -pins [get_pins {_81_/B}] -activity 0.485 -duty 0.521
set_power_activity -pins [get_pins {_81_/Y}] -activity 0.396 -duty 0.727
set_power_activity -pins [get_pins {_82_/A}] -activity 0.499 -duty 0.474
set_power_activity -pins [get_pins {_82_/B}] -activity 0.396 -duty 0.727
set_power_activity -pins [get_pins {_82_/Y}] -activity 0.451 -duty 0.658
set_power_activity -pins [get_pins {_83_/A}] -activity 0.349 -duty 0.762
set_power_activity -pins [get_pins {_83_/B}] -activity 0.451 -duty 0.658
set_power_activity -pins [get_pins {_83_/Y}] -activity 0.489 -duty 0.473
set_power_activity -pins [get_pins {_84_/A}] -activity 0.505 -duty 0.49
set_power_activity -pins [get_pins {_84_/B}] -activity 0.489 -duty 0.473
set_power_activity -pins [get_pins {_84_/Y}] -activity 0.359 -duty 0.767
set_power_activity -pins [get_pins {_85_/A}] -activity 0.359 -duty 0.767
set_power_activity -pins [get_pins {_85_/Y}] -activity 0.359 -duty 0.233
set_power_activity -pins [get_pins {_86_/A}] -activity 0.479 -duty 0.497
set_power_activity -pins [get_pins {_86_/B}] -activity 0.359 -duty 0.767
set_power_activity -pins [get_pins {_86_/Y}] -activity 0.463 -duty 0.613
set_power_activity -pins [get_pins {_87_/A}] -activity 0.479 -duty 0.503
set_power_activity -pins [get_pins {_87_/B}] -activity 0.359 -duty 0.233
set_power_activity -pins [get_pins {_87_/Y}] -activity 0.205 -duty 0.877
set_power_activity -pins [get_pins {_88_/A}] -activity 0.463 -duty 0.613
set_power_activity -pins [get_pins {_88_/B}] -activity 0.205 -duty 0.877
set_power_activity -pins [get_pins {_88_/Y}] -activity 0.464 -duty 0.51
set_power_activity -pins [get_pins {_89_/A}] -activity 0.484 -duty 0.473
set_power_activity -pins [get_pins {_89_/B}] -activity 0.479 -duty 0.497
set_power_activity -pins [get_pins {_89_/Y}] -activity 0.333 -duty 0.763
set_power_activity -pins [get_pins {_90_/A}] -activity 0.484 -duty 0.527
set_power_activity -pins [get_pins {_90_/B}] -activity 0.474 -duty 0.516
set_power_activity -pins [get_pins {_90_/Y}] -activity 0.376 -duty 0.724
set_power_activity -pins [get_pins {_91_/A}] -activity 0.333 -duty 0.763
set_power_activity -pins [get_pins {_91_/B}] -activity 0.376 -duty 0.724
set_power_activity -pins [get_pins {_91_/Y}] -activity 0.473 -duty 0.513
set_power_activity -pins [get_pins {_92_/A}] -activity 0.525 -duty 0.507
set_power_activity -pins [get_pins {_92_/B}] -activity 0.473 -duty 0.513
set_power_activity -pins [get_pins {_92_/Y}] -activity 0.401 -duty 0.739
set_power_activity -pins [get_pins {_93_/A}] -activity 0.525 -duty 0.493
set_power_activity -pins [get_pins {_93_/B}] -activity 0.489 -duty 0.473
set_power_activity -pins [get_pins {_93_/Y}] -activity 0.343 -duty 0.762
set_power_activity -pins [get_pins {_94_/A}] -activity 0.401 -duty 0.739
set_power_activity -pins [get_pins {_94_/B}] -activity 0.343 -duty 0.762
set_power_activity -pins [get_pins {_94_/Y}] -activity 0.504 -duty 0.499
report_activity_annotation
puts "===POWER==="
report_power -format json -digits 9
