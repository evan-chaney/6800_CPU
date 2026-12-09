// cpu6800_top.v - Quartus top level: cpu6800_fpga with the memory files from ../mem.
`default_nettype none
module cpu6800_top (
    input  wire       clk,
    input  wire       uart_rx,
    output wire       uart_tx,
    input  wire       key_reset_n,
    input  wire       key_nmi_n,
    input  wire       key_irq_n,
    input  wire       key_step_n,
    input  wire       step_mode_n,
    input  wire       ext_nmi_n,
    input  wire       ext_irq_n,
    input  wire       fast_n,
    output wire [7:0] disp,
    output wire       halt_out,
    output wire [4:0] led
);
    cpu6800_fpga #(
        .INDEX_HEX("../mem/ucode_index.hex"),
        .WORDS_HEX("../mem/ucode_words.hex"),
        .BOOT_HEX("../mem/boot_rom.hex")
    ) u (
        .clk(clk), .uart_rx(uart_rx), .uart_tx(uart_tx), .key_reset_n(key_reset_n),
        .key_nmi_n(key_nmi_n), .key_irq_n(key_irq_n), .key_step_n(key_step_n),
        .step_mode_n(step_mode_n), .ext_nmi_n(ext_nmi_n), .ext_irq_n(ext_irq_n),
        .fast_n(fast_n), .disp(disp), .halt_out(halt_out), .led(led));
endmodule
`default_nettype wire
