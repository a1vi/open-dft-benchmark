for d in alu8 mac4 fir8 crc32 mult8p cmp32 matchfsm; do
  timeout 900 fault chain --clock clk --reset rst -l ../pdk/sky130_fd_sc_hd__tt_025C_1v80.lib --dff sky130_fd_sc_hd__dfxtp_1 $d.v > $d.chain.log 2>&1
done
