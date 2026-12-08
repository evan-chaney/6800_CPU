create_clock -name clk24 -period 20.000 [get_ports clk24]
create_clock -name clk25 -period 20.000 [get_ports clk25]
create_clock -name clk90 -period 37.037 [get_ports clk90]
create_clock -name clk91 -period 37.037 [get_ports clk91]
set_clock_groups -asynchronous -group clk24 -group clk25 -group clk90 -group clk91
derive_clock_uncertainty
set_false_path -from [get_ports {key* uart_rx}]
set_false_path -to [get_ports {led[*] uart_tx}]
