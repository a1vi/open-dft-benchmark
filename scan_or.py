"""OpenROAD scan insertion. usage: python3 -I scan_or.py <top> <max_chains>
Runs in the work directory. Prints markers parsed by run_all.py."""
import sys, os
import openroad
from openroad import Tech, Design

top, nch = sys.argv[1], int(sys.argv[2])
tech = Tech()
tech.readLiberty("pdk/sky130_fd_sc_hd__tt_025C_1v80.lib")
tech.readLef("pdk/sky130_fd_sc_hd.tlef")
tech.readLef("pdk/sky130_fd_sc_hd_merged.lef")
d = Design(tech)
d.readVerilog(f"net/{top}.v")
d.link(top)

def tcl(s):
    return d.evalTclString(s)

def area():
    blk = d.getBlock()
    tot = 0.0
    n = 0
    seq = 0
    for inst in blk.getInsts():
        m = inst.getMaster()
        a = m.getWidth() * m.getHeight() / (blk.getDbUnitsPerMicron() ** 2)
        tot += a
        n += 1
        if "df" in m.getName():
            seq += 1
    return tot, n, seq

a0, n0, s0 = area()
print(f"MARK pre area={a0:.3f} cells={n0} flops={s0}")
tcl("create_clock -name clk -period 10 [get_ports clk]")
import math
maxlen = math.ceil(s0 / nch)
tcl(f"set_dft_config -max_length {maxlen} -max_chains {nch} -clock_mixing no_mix")
tcl("report_dft_config")
tcl("scan_replace")
a1, n1, s1 = area()
sc = sum(1 for i in d.getBlock().getInsts() if "sdf" in i.getMaster().getName())
print(f"MARK post_replace area={a1:.3f} cells={n1} scan_flops={sc}")
# floorplan + placement are required before stitching (wirelength-driven chain ordering)
tcl("initialize_floorplan -utilization 40 -site unithd")
tcl("place_pins -hor_layers met3 -ver_layers met2")
tcl("global_placement -skip_io")
tcl("report_dft_plan -verbose")
try:
    tcl("execute_dft_plan")
    print("MARK stitch=execute_dft_plan ok")
except Exception as e:
    print("MARK stitch_err", str(e)[:200])
a2, n2, _ = area()
print(f"MARK post_stitch area={a2:.3f} cells={n2}")
d.getBlock().getNets()
# dump chain structure: count nets named scan*, ports scan_*
ports = [b.getName() for b in d.getBlock().getBTerms() if "scan" in b.getName().lower()]
import re as _re
plan=[]
print("MARK maxlen", maxlen)
print("MARK scan_ports", ",".join(ports))
tcl(f"write_verilog net/{top}_scan{nch}.v")
