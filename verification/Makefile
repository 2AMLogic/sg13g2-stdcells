# cocotb + Icarus. Usage: make -C verification
# RTL_DIR overrides the DUT dir (default ../rtl); it selects an alternative
# behavioral add8.v. A synthesized netlist is not run through this Makefile: it
# needs the PDK's cell models, which klt functional-verification resolves from
# a request pdk block (flow/README.md, post-route verification; T1 item 7).
SIM ?= icarus
TOPLEVEL_LANG = verilog
RTL_DIR ?= ../rtl
VERILOG_SOURCES = $(abspath $(RTL_DIR)/add8.v)
COCOTB_TOPLEVEL = add8
COCOTB_TEST_MODULES = test_add8
include $(shell cocotb-config --makefiles)/Makefile.sim
