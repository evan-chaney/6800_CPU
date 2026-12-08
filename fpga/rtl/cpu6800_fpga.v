// cpu6800_fpga.v - the discrete 6800 board as a standalone FPGA computer (EP4CE6E22C8N).
//
// Kept from the board: the CPU (cpu6800_core.v), its microcode (ucode_rom.v, generated from
// the board's ROM images), the boot ROM and monitor, and the memory map:
//   $0000-$1FFF  RAM, 8 KB              (the board has 32 KB; see fpga/README.md)
//   $7C00-$7FFF  RAM, 1 KB              (monitor stack, vectors, workspace at $7F00-$7FFF)
//   $8000-$9FFF  I/O on A1:A0: +0 serial data, +1 status (bit0 RX ready, bit1 TX empty),
//                +2 display latch (write only), +3 nothing
//   $E000-$FFFF  boot ROM (boot.asm assembled with RAMEND=$2000)
//   anything else reads $FF (the board's data-bus pull-ups)
// Replaced: the ESP32 bridge by a UART (the board's CH340) with a 1 KB receive FIFO, plus the
// bridge protocol the boot ROM expects (ENQ -> ACK, BEL/DC1 = IRQ low/high; those bytes are not
// transmitted); the hexseg display by the raw latch on 8 pins (like J13); the clock divider and
// switches by a fixed clock enable, a RUN/STEP jumper and a STEP button. Removed: the I2C
// expanders and the board's status LEDs (the dev board's own LEDs show a few states).
`default_nettype none

module cpu6800_fpga #(
    parameter integer CLK_HZ = 50_000_000,
    parameter integer BAUD = 115200,
    parameter integer CLKS_SLOW = 50,       // clocks per microstep: 1 MHz like the board
    parameter integer CLKS_FAST = 8,        // 6.25 MHz
    parameter integer DEBOUNCE = 500_000,   // 10 ms
    parameter INDEX_HEX = "ucode_index.hex",
    parameter WORDS_HEX = "ucode_words.hex",
    parameter BOOT_HEX = "boot_rom.hex",
    parameter LED_ON = 1'b0                 // the board's LEDs light when the pin is low
) (
    input  wire       clk,                  // 50 MHz oscillator
    input  wire       uart_rx,              // from the CH340
    output wire       uart_tx,              // to the CH340
    input  wire       key_reset_n,          // RESET (SW4)
    input  wire       key_nmi_n,            // NMI (SW7)
    input  wire       key_irq_n,            // IRQ (held = low)
    input  wire       step_mode_n,          // header jumper: low = single-step mode (SW5)
    input  wire       key_step_n,           // press in step mode: one microstep (SW3)
    input  wire       ext_nmi_n,            // header inputs (pulled up)
    input  wire       ext_irq_n,
    input  wire       fast_n,               // header: low = 6.25 MHz microstep instead of 1 MHz
    output reg  [7:0] disp,                 // the $8002 latch (U96 / J13)
    output wire       halt_out,             // high while WAI has stopped the clock
    output wire [4:0] led                   // run mode, WAI, TX, RX, heartbeat
);
    // ---- reset and buttons ------------------------------------------------------------------
    reg [7:0] por = 0;                      // power-on reset
    always @(posedge clk) if (por != 8'hFF) por <= por + 1'b1;
    wire k_reset, k_nmi, k_irq, k_stepmode, k_step;
    debounce #(DEBOUNCE) d0 (clk, ~key_reset_n, k_reset);
    debounce #(DEBOUNCE) d1 (clk, ~key_nmi_n | ~ext_nmi_n, k_nmi);
    debounce #(DEBOUNCE) d2 (clk, ~key_irq_n, k_irq);
    debounce #(DEBOUNCE) d3 (clk, ~step_mode_n, k_stepmode);
    debounce #(DEBOUNCE) d4 (clk, ~key_step_n, k_step);
    wire rst = (por != 8'hFF) | k_reset;
    reg k_nmi_q = 0, k_step_q = 0;
    always @(posedge clk) begin
        k_nmi_q <= k_nmi;
        k_step_q <= k_step;
    end
    wire run = ~k_stepmode;
    wire nmi_edge = k_nmi & ~k_nmi_q;
    wire step_pulse = k_step & ~k_step_q;
    reg [1:0] ext_irq_s = 2'b11;
    always @(posedge clk) ext_irq_s <= {ext_irq_s[0], ext_irq_n};
    reg irq_bridge = 1'b0;
    wire irq = k_irq | ~ext_irq_s[1] | irq_bridge;

    // ---- CPU ----------------------------------------------------------------------------------
    wire mid_en, end_en, phase_b, halt, int_pending, fault, bus_driven;
    wire mem_rd_mid, mem_we_mid, mem_we_end;
    wire [12:0] uaddr;
    wire [47:0] cw;
    wire [15:0] addr;
    wire [7:0] bus;
    reg [7:0] mem_rdata;
    reg mem_drive;
    reg [1:0] fast_s = 2'b11;
    always @(posedge clk) fast_s <= {fast_s[0], fast_n};
    wire fast = ~fast_s[1];
    step_timer2 #(.CLKS_A(CLKS_SLOW), .CLKS_B(CLKS_FAST)) timer (
        .clk(clk), .rst(rst), .sel_b(fast), .run(run), .step(step_pulse), .halt(halt),
        .int_pending(int_pending), .mid_en(mid_en), .end_en(end_en), .phase_b(phase_b));
    ucode_rom #(.INDEX_HEX(INDEX_HEX), .WORDS_HEX(WORDS_HEX)) urom (
        .clk(clk), .uaddr(uaddr), .cw(cw));
    cpu6800_core core (
        .clk(clk), .rst(rst), .mid_en(mid_en), .end_en(end_en), .phase_b(phase_b), .cw(cw),
        .uaddr(uaddr), .addr(addr), .mem_rdata(mem_rdata), .mem_drive(mem_drive), .bus(bus),
        .bus_driven(bus_driven), .mem_rd_mid(mem_rd_mid), .mem_we_mid(mem_we_mid),
        .mem_we_end(mem_we_end), .irq(irq), .nmi_edge(nmi_edge), .halt(halt),
        .int_pending(int_pending), .fault(fault));
    assign halt_out = halt;

    // ---- memory decode -------------------------------------------------------------------------
    wire sel_ram_lo = addr[15:13] == 3'b000;                    // $0000-$1FFF
    wire sel_ram_hi = addr[15:10] == 6'b011111;                 // $7C00-$7FFF
    wire sel_io = addr[15:13] == 3'b100;                        // $8000-$9FFF
    wire sel_rom = addr[15:13] == 3'b111;                       // $E000-$FFFF
    wire io_data = sel_io & (addr[1:0] == 2'd0);
    wire io_status = sel_io & (addr[1:0] == 2'd1);
    wire io_disp = sel_io & (addr[1:0] == 2'd2);

    // block RAM: synchronous reads every cycle (the CPU samples many cycles later)
    reg [7:0] rom [0:8191];
    reg [7:0] ram_lo [0:8191];
    reg [7:0] ram_hi [0:1023];
    initial $readmemh(BOOT_HEX, rom);
    reg [7:0] rom_q, ram_lo_q, ram_hi_q;
    always @(posedge clk) begin
        rom_q <= rom[addr[12:0]];
        ram_lo_q <= ram_lo[addr[12:0]];
        ram_hi_q <= ram_hi[addr[9:0]];
        if (mem_we_end & sel_ram_lo) ram_lo[addr[12:0]] <= bus;
        if (mem_we_end & sel_ram_hi) ram_hi[addr[9:0]] <= bus;
    end

    // ---- serial: UART, receive FIFO, bridge ------------------------------------------------------
    wire [7:0] rx_byte;
    wire rx_valid;
    uart_rx #(.CLK_HZ(CLK_HZ), .BAUD(BAUD)) urx (.clk(clk), .rx(uart_rx), .data(rx_byte),
                                                 .valid(rx_valid));
    reg [7:0] fifo [0:1023];
    reg [9:0] wp = 0, rp = 0;
    reg [7:0] rx_head = 8'h00, rx_last = 8'h00;
    wire fifo_empty = (wp == rp);
    wire tx_bridge_byte = (bus == 8'h05) | (bus == 8'h07) | (bus == 8'h11);
    wire tx_write = mem_we_end & io_data;
    wire push_ack = tx_write & (bus == 8'h05);                  // ENQ -> ACK
    wire pop = mem_rd_mid & io_data & ~fifo_empty;
    always @(posedge clk) begin
        if (push_ack) begin
            fifo[wp] <= 8'h06;
            wp <= wp + 1'b1;
        end else if (rx_valid && (wp + 1'b1) != rp) begin
            fifo[wp] <= rx_byte;
            wp <= wp + 1'b1;
        end
        rx_head <= fifo[rp];
        if (pop) begin
            rx_last <= rx_head;
            rp <= rp + 1'b1;
        end
        if (tx_write & (bus == 8'h07)) irq_bridge <= 1'b1;      // BEL: IRQ low
        if (tx_write & (bus == 8'h11)) irq_bridge <= 1'b0;      // DC1: release
        if (rst) irq_bridge <= 1'b0;
    end
    wire tx_busy;
    uart_tx #(.CLK_HZ(CLK_HZ), .BAUD(BAUD)) utx (.clk(clk), .data(bus),
        .start(tx_write & ~tx_bridge_byte), .busy(tx_busy), .tx(uart_tx));
    wire rx_ready = ~fifo_empty;
    wire tx_empty = ~tx_busy;

    // ---- data returned to the CPU (one cycle after the address, like the RAM) ------------------
    reg [2:0] src_q;
    always @(posedge clk) begin
        src_q <= sel_ram_lo ? 3'd1 : sel_ram_hi ? 3'd2 : sel_rom ? 3'd3 :
                 io_data ? 3'd4 : io_status ? 3'd5 : 3'd0;
    end
    always @* begin
        mem_drive = 1'b1;
        case (src_q)
            3'd1: mem_rdata = ram_lo_q;
            3'd2: mem_rdata = ram_hi_q;
            3'd3: mem_rdata = rom_q;
            3'd4: mem_rdata = fifo_empty ? rx_last : rx_head;
            3'd5: mem_rdata = {6'b0, tx_empty, rx_ready};
            default: begin mem_rdata = 8'hFF; mem_drive = 1'b0; end
        endcase
    end

    // display latch U96: address and bus at the mid-step edge
    always @(posedge clk) if (mem_we_mid & io_disp) disp <= bus;

    // ---- status LEDs ------------------------------------------------------------------------------
    reg [22:0] tx_blink = 0, rx_blink = 0, beat = 0;
    always @(posedge clk) begin
        tx_blink <= (tx_write & ~tx_bridge_byte) ? 23'h7FFFFF : (tx_blink != 0 ? tx_blink - 1'b1 : 0);
        rx_blink <= rx_valid ? 23'h7FFFFF : (rx_blink != 0 ? rx_blink - 1'b1 : 0);
        if (end_en) beat <= beat + 1'b1;
    end
    assign led = {5{~LED_ON}} ^ {beat[19], rx_blink != 0, tx_blink != 0, halt, run};

    initial disp = 8'h00;
endmodule

// debounce: output follows the input once it has been stable for N cycles
module debounce #(parameter integer N = 500_000) (input wire clk, input wire in,
                                                  output reg out);
    reg [1:0] s = 0;
    reg [$clog2(N + 1) - 1:0] cnt = 0;
    always @(posedge clk) begin
        s <= {s[0], in};
        if (s[1] == out) cnt <= 0;
        else if (cnt == N) begin out <= s[1]; cnt <= 0; end
        else cnt <= cnt + 1'b1;
    end
    initial out = 1'b0;
endmodule

`default_nettype wire
