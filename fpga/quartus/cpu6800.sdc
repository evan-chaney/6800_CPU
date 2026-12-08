create_clock -name clk -period 20.000 [get_ports clk]
derive_clock_uncertainty
# buttons, jumpers and the serial input are synchronised in the design
set_false_path -from [get_ports {key_* step_mode_n ext_* fast_n uart_rx}]
set_false_path -to [get_ports {disp[*] halt_out led[*] uart_tx}]
