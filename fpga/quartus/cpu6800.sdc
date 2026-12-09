create_clock -name clk -period 20.000 [get_ports clk]
# Timing note: the design runs on clock enables (CLKS_FAST = 8 or CLKS_SLOW = 50 clocks per
# microstep; the datapath is sampled at the mid-step and end-of-step enables, at least 4 clocks
# apart), so the long control-word -> bus -> ALU -> flags paths have several clock periods in
# practice. Quartus does not know that and times them against one 20 ns period: a small negative
# slack on those paths is a false alarm, not a bug. Only real single-cycle paths (the UART, the
# synchronisers and the FIFO) need to meet 20 ns. No multicycle exceptions are declared because a
# wrong one would hide a real failure and cannot be checked without the tool.
derive_clock_uncertainty
# buttons, jumpers and the serial input are synchronised in the design
set_false_path -from [get_ports {key_* step_mode_n ext_* fast_n uart_rx}]
set_false_path -to [get_ports {disp[*] halt_out led[*] uart_tx}]
