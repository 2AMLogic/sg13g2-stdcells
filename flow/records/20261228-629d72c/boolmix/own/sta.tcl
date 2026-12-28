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
