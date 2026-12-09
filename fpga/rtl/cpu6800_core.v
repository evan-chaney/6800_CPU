// cpu6800_core.v - the discrete 6800 board's CPU, one microstep at a time.
//
// A re-implementation of the 74HCT board as drawn (KiCad schematics), following the Python
// model in sim/sim6800/core/machine.py block for block; the comments name the schematic
// parts. The microcode is the board's, so its as-drawn behaviour is kept (MAR readback via
// the mux, D-01; PC load byte select, D-14; interrupt sample in the UEND step, D-09).
//
// Timing. The board has one CLOCK; registers latch on its falling edge (mid-step) or its
// rising edge (step boundary). Here everything runs on one fast clock `clk`; the step timer
// (step_timer.v) gives one-cycle enables:
//   mid_en   mid-step edge: A, B, TEMP, IR, R, MAR, CCR, EA_CARRY, HALT, LATCH_CLEAR latches
//   end_en   step boundary: PC, SP, X, the '299, the step counter, INT_TAKING
//   phase_b  high in the second half of the step (CLOCK low): NMI_CLR acts, SP/X follow the bus
// The data bus is a multiplexer (the board's tri-state buffers); undriven = $FF (pull-ups).
// The bus is combinational from the registers, so it shows phase-A values before mid_en and
// phase-B values after it, as on the board.
//
// Memory and I/O are outside: `addr` is the MAR (the address bus); the system supplies
// `mem_rdata`/`mem_drive` for the current address and acts on the strobes:
//   mem_rd_mid  a MEM-sourced step's mid edge (RX_READY clear on the data register)
//   mem_we_mid  a write step's mid edge (display latch U96: address and bus at that edge)
//   mem_we_end  a write step's boundary (RAM, TX: address = new MAR, data = phase-B bus)
`default_nettype none

module cpu6800_core (
    input  wire        clk,
    input  wire        rst,          // RESET_BAR low (synchronous here)
    input  wire        mid_en,
    input  wire        end_en,
    input  wire        phase_b,
    input  wire [47:0] cw,           // control word {ROM5..ROM0} at uaddr
    output wire [12:0] uaddr,        // microcode ROM address
    output wire [15:0] addr,         // address bus = MAR outputs
    input  wire [7:0]  mem_rdata,
    input  wire        mem_drive,    // memory/I-O drives the bus for this address
    output wire [7:0]  bus,          // data bus (undriven reads $FF)
    output wire        bus_driven,
    output wire        mem_rd_mid,
    output wire        mem_we_mid,
    output wire        mem_we_end,
    input  wire        irq,          // IRQ asserted (level)
    input  wire        nmi_edge,     // one-cycle pulse: falling edge on NMI
    output reg         halt,         // HALT: WAI stopped the clock
    output wire        int_pending,
    output wire        fault         // MAR readback through its own mux (D-01 loop)
);
`include "ucode_signals.vh"

    // ---- registers -------------------------------------------------------------------------
    reg [7:0]  a, b, temp, r, q, ir;
    reg [15:0] pc, sp, x, mar;
    reg        fh, fi, fn, fz, fv, fc;          // CCR (REG_CCR_1..3)
    reg [4:0]  step;                            // U56/U67
    reg        ea_carry;                        // U18A
    reg        int_taking_raw, int_taking;      // U18B, U111A
    reg        reset_latch;                     // U69B
    reg        nmi_pending;                     // U69A

    // ---- control word -----------------------------------------------------------------------
    // cw is an argument (not read inside) so continuous assignments re-evaluate when it changes
    function automatic sig(input [47:0] w, input integer pos, input integer al);
        sig = w[pos] ^ al[0];
    endfunction
    wire DST_EN = sig(cw, SIG_DST_EN, AL_DST_EN);
    wire [2:0] dst_code = {sig(cw, SIG_DST_1, AL_DST_1), sig(cw, SIG_DST_0, AL_DST_0), sig(cw, SIG_DST_2, AL_DST_2)};
    wire BYTE_HI = sig(cw, SIG_BYTE_SEL, AL_BYTE_SEL);
    wire [3:0] src = {sig(cw, SIG_SRC_3, AL_SRC_3), sig(cw, SIG_SRC_2, AL_SRC_2),
                      sig(cw, SIG_SRC_1, AL_SRC_1), sig(cw, SIG_SRC_0, AL_SRC_0)};
    wire MEM_WE = sig(cw, SIG_MEM_WE, AL_MEM_WE);
    wire MAR_LD = sig(cw, SIG_MAR_LD, AL_MAR_LD);
    wire [1:0] mar_sel = {sig(cw, SIG_MAR_SEL_1, AL_MAR_SEL_1), sig(cw, SIG_MAR_SEL_0, AL_MAR_SEL_0)};
    wire [1:0] alu_op = {sig(cw, SIG_ALU_OP_1, AL_ALU_OP_1), sig(cw, SIG_ALU_OP_0, AL_ALU_OP_0)};
    wire INV = sig(cw, SIG_ALU_OP_2, AL_ALU_OP_2);
    wire ALU_CIN = sig(cw, SIG_ALU_CIN, AL_ALU_CIN);
    wire [2:0] b_sel = {sig(cw, SIG_B_SEL_2, AL_B_SEL_2), sig(cw, SIG_B_SEL_1, AL_B_SEL_1),
                        sig(cw, SIG_B_SEL_0, AL_B_SEL_0)};
    wire TEMP_LD = sig(cw, SIG_TEMP_LD, AL_TEMP_LD);
    wire NZ_LD = sig(cw, SIG_NZ_LD, AL_NZ_LD);
    wire V_LD = sig(cw, SIG_V_LD, AL_V_LD);
    wire C_LD = sig(cw, SIG_C_LD, AL_C_LD);
    wire [1:0] ccr_sel = {sig(cw, SIG_CCR_SEL_1, AL_CCR_SEL_1), sig(cw, SIG_CCR_SEL_0, AL_CCR_SEL_0)};
    wire H_LD = sig(cw, SIG_H_LD, AL_H_LD);
    wire I_LD = sig(cw, SIG_I_LD, AL_I_LD);
    wire UEND = sig(cw, SIG_UEND, AL_UEND);
    wire [1:0] sh_mode = {sig(cw, SIG_SH_MODE_1, AL_SH_MODE_1), sig(cw, SIG_SH_MODE_0, AL_SH_MODE_0)};
    wire [1:0] sh_src = {sig(cw, SIG_SH_SRC_1, AL_SH_SRC_1), sig(cw, SIG_SH_SRC_0, AL_SH_SRC_0)};
    wire RES_LD = sig(cw, SIG_RES_LD, AL_RES_LD);
    wire BR_COND = sig(cw, SIG_BR_COND, AL_BR_COND);
    wire PC_INC = sig(cw, SIG_PC_INC, AL_PC_INC);
    wire SP_INC = sig(cw, SIG_SP_INC, AL_SP_INC);
    wire SP_DEC = sig(cw, SIG_SP_DEC, AL_SP_DEC);
    wire X_INC = sig(cw, SIG_X_INC, AL_X_INC);
    wire X_DEC = sig(cw, SIG_X_DEC, AL_X_DEC);
    wire HALT_WAI = sig(cw, SIG_HALT_WAI, AL_HALT_WAI);
    wire IR_LD = sig(cw, SIG_IR_LD, AL_IR_LD);
    wire NMI_CLR = sig(cw, SIG_NMI_CLR, AL_NMI_CLR);

    // bus destination: U54 '139, key (DST_1, DST_0, DST_2); 100, 110 unconnected, 111 no load
    wire dst_a  = DST_EN && dst_code == 3'b000;
    wire dst_b  = DST_EN && dst_code == 3'b001;
    wire dst_pc = DST_EN && dst_code == 3'b010;
    wire dst_sp = DST_EN && dst_code == 3'b011;
    wire dst_x  = DST_EN && dst_code == 3'b101;

    // ---- sequencer address (U57C: A6 = IR1 | INT_TAKING) -----------------------------------
    assign uaddr = {ir[7:2], ir[1] | int_taking, ir[0], step};
    assign addr = mar;

    // ---- interrupts ---------------------------------------------------------------------------
    assign int_pending = nmi_pending | (irq & ~fi);              // U71B, U72B
    wire swi = (ir == 8'h3F);                                    // U75
    wire vec_sel1 = reset_latch | (nmi_pending & ~swi);          // U71C/D, U72D
    wire vec_sel0 = reset_latch | swi;
    wire [7:0] vec = BYTE_HI ? 8'hFF : {5'b11111, vec_sel1, vec_sel0, 1'b0};   // U76, U78

    // ---- data bus (U26, U52/U53 decoders; buffers per source) ---------------------------------
    wire [15:0] mar_mux16 = (mar_sel == 2'd0) ? sp : pc;          // MAR source mux, SP/PC
    reg  [7:0] bus_v;
    reg        drv;
    assign fault = (src == 4'd8) && mar_sel[1];
    always @* begin
        drv = 1'b1;
        case (src)
            4'd0:  bus_v = a;
            4'd1:  bus_v = BYTE_HI ? pc[15:8] : pc[7:0];
            4'd2:  bus_v = b;
            4'd3:  bus_v = BYTE_HI ? sp[15:8] : sp[7:0];
            4'd4:  bus_v = BYTE_HI ? x[15:8] : x[7:0];
            4'd5:  bus_v = r;
            4'd6:  begin bus_v = mem_rdata; drv = mem_drive; end
            4'd7:  bus_v = q;
            4'd8:  bus_v = mar_sel[1] ? 8'hFF : (BYTE_HI ? mar_mux16[15:8] : mar_mux16[7:0]);
            4'd9:  bus_v = vec;
            4'd10: bus_v = {2'b11, fh, fi, fn, fz, fv, fc};
            default: begin bus_v = 8'hFF; drv = 1'b0; end
        endcase
    end
    assign bus = drv ? bus_v : 8'hFF;
    assign bus_driven = drv;

    // ---- ALU (/ALU) ---------------------------------------------------------------------------
    // DAA correction from the bus (U77, U83, U89)
    wire lo_gt9 = bus[3] & (bus[1] | bus[2]);
    wire hi_gt9 = bus[7] & (bus[5] | bus[6]);
    wire hi_eq9 = bus[7] & ~bus[6] & ~bus[5] & bus[4];
    wire [7:0] daa = {1'b0, (fc | hi_gt9 | (hi_eq9 & lo_gt9)), (fc | hi_gt9 | (hi_eq9 & lo_gt9)),
                      1'b0, 1'b0, (lo_gt9 | fh), (lo_gt9 | fh), 1'b0};
    // B-mux U85-U88
    reg [7:0] b_raw;
    always @* begin
        case (b_sel)
            3'd0, 3'd1: b_raw = temp;
            3'd2:       b_raw = 8'h00;
            3'd3:       b_raw = 8'h01;
            3'd4:       b_raw = 8'hFF;
            3'd5:       b_raw = bus[7] ? 8'hFF : 8'h00;              // SEXT taps DATA_7
            default:    b_raw = daa;
        endcase
    end
    wire [7:0] b_add = b_raw ^ {8{INV}};                         // U23, U35: adder only (D-08)
    wire ea_hi = MAR_LD & (mar_sel == 2'd2) & BYTE_HI;           // U68A-C
    wire cin = ((ALU_CIN & fc) | (ea_hi & ea_carry)) ^ INV;       // U58A, U68D, U57D, U59A
    wire [8:0] sum9 = {1'b0, bus} + {1'b0, b_add} + {8'd0, cin};
    wire [7:0] sum = sum9[7:0];
    wire carry_raw = sum9[8];
    wire [4:0] half5 = {1'b0, bus[3:0]} + {1'b0, b_add[3:0]} + {4'd0, cin};
    wire alu_h = half5[4];
    wire ovf = (bus[7] ^ sum[7]) & (b_add[7] ^ sum[7]);          // U59C/D, U91A
    reg [7:0] res;
    always @* begin
        case (alu_op)
            2'd0: res = sum;
            2'd1: res = bus & b_raw;
            2'd2: res = bus | b_raw;
            default: res = bus ^ b_raw;
        endcase
    end
    // flag sources, U9A/U9B by the '299 mode (D-03: tap swapped; D-04: V uses stored C)
    wire shifting = (sh_mode == 2'd1) | (sh_mode == 2'd2);
    wire alu_c = (sh_mode == 2'd1) ? q[0] : (sh_mode == 2'd2) ? q[7] : (carry_raw ^ INV);
    wire alu_v = shifting ? (bus[7] ^ fc) : ovf;
    wire alu_z = (bus == 8'h00);                                 // U65, U66, U11A: the bus

    // ---- strobes ------------------------------------------------------------------------------
    assign mem_rd_mid = mid_en & (src == 4'd6);
    assign mem_we_mid = mid_en & MEM_WE;
    assign mem_we_end = end_en & MEM_WE;

    // ---- branch condition (U100 '151 with S = IR3..1, XOR IR0) -------------------------------
    reg br_mux;
    always @* begin
        case (ir[3:1])
            3'd0: br_mux = 1'b0;
            3'd1: br_mux = fc | fz;
            3'd2: br_mux = fc;
            3'd3: br_mux = fz;
            3'd4: br_mux = fv;
            3'd5: br_mux = fn;
            3'd6: br_mux = fn ^ fv;
            default: br_mux = fz | (fn ^ fv);
        endcase
    end
    wire br_block = BR_COND & (br_mux ^ ir[0]);

    // '299 next state (U7, U8 serial fill)
    reg [7:0] q_next;
    always @* begin
        case (sh_mode)
            2'd0: q_next = q;
            2'd3: q_next = bus;
            2'd1: q_next = {q[6:0], (sh_src == 2'd0) ? fc : 1'b0};
            default: q_next = {(sh_src == 2'd1) ? fc : (sh_src == 2'd2) ? q[7] : 1'b0, q[7:1]};
        endcase
    end

    // PC '161s: LOAD_HI = DST_PC & !BYTE_SEL, LOAD_LO = DST_PC & BYTE_SEL (D-14), BR_BLOCK
    wire pc_load = dst_pc & ~br_block;
    wire pc_tc_lo = PC_INC & (pc[7:0] == 8'hFF);
    wire [7:0] pc_lo_next = (pc_load & BYTE_HI) ? bus : (PC_INC ? pc[7:0] + 8'd1 : pc[7:0]);
    wire [7:0] pc_hi_next = (pc_load & ~BYTE_HI) ? bus : (pc_tc_lo ? pc[15:8] + 8'd1 : pc[15:8]);

    // ---- sequential ---------------------------------------------------------------------------
    wire int_pending_now = int_pending;
    always @(posedge clk) begin
        if (rst) begin
            // RESET_BAR: PC, step counter, HALT, U18, U111A, U69A cleared; RESET_LATCH set
            pc <= 16'h0000;
            step <= 5'd0;
            halt <= 1'b0;
            ea_carry <= 1'b0;
            int_taking_raw <= 1'b0;
            int_taking <= 1'b0;
            nmi_pending <= 1'b0;
            reset_latch <= 1'b1;
            ir <= 8'h00;
        end else begin
            // NMI_PENDING: edge sets; NMI_CLR clears asynchronously while CLOCK is low, so an
            // edge during that half step is lost (D-17)
            if (phase_b & NMI_CLR)
                nmi_pending <= 1'b0;
            else if (nmi_edge)
                nmi_pending <= 1'b1;

            if (mid_en) begin
                if (dst_a) a <= bus;
                if (dst_b) b <= bus;
                if (TEMP_LD) temp <= bus;
                if (IR_LD && !(reset_latch || int_taking)) ir <= bus;
                if (RES_LD) r <= res;
                if (MAR_LD) begin
                    if (!mar_sel[1]) mar <= mar_mux16;
                    else if (BYTE_HI) mar[15:8] <= (mar_sel == 2'd2) ? res : bus;
                    else mar[7:0] <= (mar_sel == 2'd2) ? res : bus;
                end
                // CCR muxes U29/U31/U33
                if (NZ_LD) begin
                    case (ccr_sel)
                        2'd0: begin fn <= bus[7]; fz <= alu_z; end
                        2'd1: begin fn <= bus[3]; fz <= bus[2]; end
                        2'd2: fz <= alu_z;
                        default: fz <= alu_z & fz;
                    endcase
                end
                if (V_LD) fv <= (ccr_sel == 2'd0) ? alu_v : (ccr_sel == 2'd1) ? bus[1] : ccr_sel[0];
                if (C_LD) fc <= (ccr_sel == 2'd0) ? alu_c : (ccr_sel == 2'd1) ? bus[0] : ccr_sel[0];
                if (H_LD) fh <= (ccr_sel == 2'd0) ? alu_h : (ccr_sel == 2'd1) ? bus[5] : ccr_sel[0];
                if (I_LD) fi <= (ccr_sel == 2'd0) ? 1'b0 : (ccr_sel == 2'd1) ? bus[4] : ccr_sel[0];
                ea_carry <= carry_raw;
                halt <= HALT_WAI & ~int_pending_now;                // UCLOCK1B
                if (UEND) begin                                     // LATCH_CLEAR (U74A)
                    int_taking_raw <= int_pending_now & ~int_taking & ~reset_latch;
                    reset_latch <= 1'b0;
                end
            end

            if (end_en) begin
                halt <= 1'b0;
                pc <= {pc_hi_next, pc_lo_next};
                // SP/X '193: transparent load while CLOCK is low -> the phase-B bus
                if (dst_sp) begin
                    if (BYTE_HI) sp[15:8] <= bus; else sp[7:0] <= bus;
                end else if (SP_INC & ~SP_DEC) sp <= sp + 16'd1;
                else if (SP_DEC & ~SP_INC) sp <= sp - 16'd1;
                if (dst_x) begin
                    if (BYTE_HI) x[15:8] <= bus; else x[7:0] <= bus;
                end else if (X_INC & ~X_DEC) x <= x + 16'd1;
                else if (X_DEC & ~X_INC) x <= x - 16'd1;
                q <= q_next;
                step <= UEND ? 5'd0 : step + 5'd1;
                int_taking <= int_taking_raw;
                if (int_taking_raw | reset_latch) ir <= 8'h00;       // U77D -> '273 ~MR
            end
        end
    end

    // registers that reset does not touch start at 0 in simulation (the board's are unknown)
    initial begin
        a = 0; b = 0; temp = 0; r = 0; q = 0; ir = 0; pc = 0; sp = 0; x = 0; mar = 0;
        fh = 0; fi = 0; fn = 0; fz = 0; fv = 0; fc = 0; step = 0; ea_carry = 0;
        int_taking_raw = 0; int_taking = 0; reset_latch = 0; nmi_pending = 0; halt = 0;
    end
endmodule

`default_nettype wire
