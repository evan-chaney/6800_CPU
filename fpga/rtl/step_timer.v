// step_timer.v - the board's CLOCK, as enables on a fast clock.
/* verilator lint_off WIDTHTRUNC */
//
// One microstep = CLKS clock cycles. mid_en (the board's CLOCK falling edge) comes at cycle
// MID-1, end_en (CLOCK rising, the step boundary) at cycle CLKS-1; phase_b is high from MID to
// the end. The microcode ROM is synchronous (2 cycles after the step counter changes), so
// MID must be at least 4.
//
// * After reset the first step has no mid edge (the board's clock restarts low, so its first
//   event is a CLOCK rising edge): the timer starts at MID.
// * HALT (WAI): the boundary waits, with phase_b high, until an interrupt is pending
//   (UCLOCK1B clears at the next UNGATED_CLOCK falling edge; the rising edge follows).
// * run = 0: stop before the next microstep until `step` (one-cycle pulse) asks for one.
`default_nettype none

module step_timer #(
    parameter integer CLKS = 50,
    parameter integer MID = 25
) (
    input  wire clk,
    input  wire rst,
    input  wire run,
    input  wire step,
    input  wire halt,
    input  wire int_pending,
    output reg  mid_en,
    output reg  end_en,
    output reg  phase_b
);
    localparam integer W = $clog2(CLKS + 1);
    reg [W-1:0] t;
    reg active;                       // inside a microstep
    wire [W-1:0] LAST = CLKS - 1;
    wire [W-1:0] MIDM1 = MID - 1;

    always @(posedge clk) begin
        mid_en <= 1'b0;
        end_en <= 1'b0;
        if (rst) begin
            t <= MID;                 // first step after reset: phase B and boundary only
            active <= 1'b1;
            phase_b <= 1'b1;
        end else if (!active) begin
            if (run || step) begin
                active <= 1'b1;
                t <= 0;
            end
        end else if (t == LAST) begin
            if (halt && !int_pending) begin
                // clock stopped by HALT: hold here
            end else if (!end_en) begin
                end_en <= 1'b1;
                phase_b <= 1'b0;
                active <= run;        // single-step: stop after this microstep
                t <= 0;
            end
        end else begin
            t <= t + 1'b1;
            if (t == MIDM1) begin
                mid_en <= 1'b1;
                phase_b <= 1'b1;
            end
        end
    end
    initial begin t = MID; active = 1'b1; phase_b = 1'b1; mid_en = 0; end_en = 0; end
endmodule

`default_nettype wire
