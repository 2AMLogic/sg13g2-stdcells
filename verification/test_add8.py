"""cocotb functional check of add8: exhaustive over a, b, cin (2^17 cases).

Runs unchanged on rtl/add8.v (zero delay) and on the routed gate-level netlist
with SDF back-annotation. The settle interval between a stimulus and its
sample defaults to 1 ns; an annotated run sets ADD8_SETTLE_NS above the
recorded worst-case path delay, because under real delays a carry-chain glitch
unwinds more slowly than 1 ns.
"""

import os

import cocotb
from cocotb.triggers import Timer

SETTLE_NS = float(os.environ.get("ADD8_SETTLE_NS", "1"))


@cocotb.test()
async def exhaustive(dut):
    for cin in (0, 1):
        for a in range(256):
            for b in range(256):
                dut.a.value = a
                dut.b.value = b
                dut.cin.value = cin
                await Timer(SETTLE_NS, unit="ns")
                exp = a + b + cin
                got = (int(dut.cout.value) << 8) | int(dut.sum.value)
                assert got == exp, f"{a}+{b}+{cin}: got {got}, expected {exp}"
