#!/bin/bash
# usage: synth.sh <top>
T=$1
yowasp-yosys -q -l log/$T.synth.log -p "
read_verilog rtl/$T.v
synth -top $T -flatten
dfflibmap -liberty pdk/sky130_fd_sc_hd__tt_025C_1v80.lib
abc -liberty pdk/sky130_fd_sc_hd__tt_025C_1v80.lib -dont_use sky130_fd_sc_hd__lpflow_* -dont_use sky130_fd_sc_hd__probe* -dont_use sky130_fd_sc_hd__clkdly* -dont_use sky130_fd_sc_hd__dlygate*
opt_clean -purge
hilomap -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO
splitnets
opt_clean -purge
tee -o log/$T.stat.txt stat -liberty pdk/sky130_fd_sc_hd__tt_025C_1v80.lib
write_verilog -noattr -noexpr -nohex -nodec net/$T.v
"
