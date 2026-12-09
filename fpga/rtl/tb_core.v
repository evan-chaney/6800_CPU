// tb_core.v - simulation wrapper: core + step timer + microcode ROM. Memory and I/O are
// supplied by the cocotb testbench (fpga/sim/test_core.py), from the Python model's Memory.
`default_nettype none
module tb_core #(parameter integer CLKS = 8, parameter integer MID = 4,
                 parameter INDEX_HEX = "ucode_index.hex", parameter WORDS_HEX = "ucode_words.hex") (
    input  wire        clk,
    input  wire        rst,
    input  wire        run,
    input  wire        step,
    input  wire [7:0]  mem_rdata,
    input  wire        mem_drive,
    input  wire        irq,
    input  wire        nmi_edge,
    output wire [15:0] addr,
    output wire [7:0]  bus,
    output wire        mem_rd_mid,
    output wire        mem_we_mid,
    output wire        mem_we_end,
    output wire        mid_en,
    output wire        end_en,
    output wire        halt,
    output wire        fault
);
    wire phase_b, int_pending;
    wire [12:0] uaddr;
    wire [47:0] cw;
    wire bus_driven;
    step_timer #(.CLKS(CLKS), .MID(MID)) timer (
        .clk(clk), .rst(rst), .run(run), .step(step), .halt(halt), .int_pending(int_pending),
        .mid_en(mid_en), .end_en(end_en), .phase_b(phase_b));
    ucode_rom #(.INDEX_HEX(INDEX_HEX), .WORDS_HEX(WORDS_HEX)) rom (.clk(clk), .uaddr(uaddr), .cw(cw));
    cpu6800_core core (
        .clk(clk), .rst(rst), .mid_en(mid_en), .end_en(end_en), .phase_b(phase_b), .cw(cw),
        .uaddr(uaddr), .addr(addr), .mem_rdata(mem_rdata), .mem_drive(mem_drive), .bus(bus),
        .bus_driven(bus_driven), .mem_rd_mid(mem_rd_mid), .mem_we_mid(mem_we_mid),
        .mem_we_end(mem_we_end), .irq(irq), .nmi_edge(nmi_edge), .halt(halt),
        .int_pending(int_pending), .fault(fault));
endmodule
`default_nettype wire
