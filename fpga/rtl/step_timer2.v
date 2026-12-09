// step_timer2.v - step_timer.v with two microstep lengths, chosen per microstep by sel_b
// (latched at the start of each microstep, so a change never splits a step).
`default_nettype none
/* verilator lint_off WIDTHTRUNC */
/* verilator lint_off WIDTHEXPAND */
module step_timer2 #(
    parameter integer CLKS_A = 50,
    parameter integer CLKS_B = 8
) (
    input  wire clk,
    input  wire rst,
    input  wire sel_b,
    input  wire run,
    input  wire step,
    input  wire halt,
    input  wire int_pending,
    output reg  mid_en,
    output reg  end_en,
    output reg  phase_b
);
    localparam integer W = $clog2((CLKS_A > CLKS_B ? CLKS_A : CLKS_B) + 1);
    reg [W-1:0] t, last, midm1;
    reg active;
    always @(posedge clk) begin
        mid_en <= 1'b0;
        end_en <= 1'b0;
        if (rst) begin
            last <= CLKS_A - 1;
            midm1 <= CLKS_A / 2 - 1;
            t <= CLKS_A / 2;          // first step after reset: phase B and boundary only
            active <= 1'b1;
            phase_b <= 1'b1;
        end else if (!active) begin
            if (run || step) begin
                active <= 1'b1;
                t <= 0;
                last <= sel_b ? CLKS_B - 1 : CLKS_A - 1;
                midm1 <= sel_b ? CLKS_B / 2 - 1 : CLKS_A / 2 - 1;
            end
        end else if (t == last) begin
            if (halt && !int_pending) begin
                // clock stopped by HALT
            end else if (!end_en) begin
                end_en <= 1'b1;
                phase_b <= 1'b0;
                active <= run;
                t <= 0;
                last <= sel_b ? CLKS_B - 1 : CLKS_A - 1;
                midm1 <= sel_b ? CLKS_B / 2 - 1 : CLKS_A / 2 - 1;
            end
        end else begin
            t <= t + 1'b1;
            if (t == midm1) begin
                mid_en <= 1'b1;
                phase_b <= 1'b1;
            end
        end
    end
    initial begin
        t = CLKS_A / 2; last = CLKS_A - 1; midm1 = CLKS_A / 2 - 1; active = 1'b1;
        phase_b = 1'b1; mid_en = 1'b0; end_en = 1'b0;
    end
endmodule
`default_nettype wire
