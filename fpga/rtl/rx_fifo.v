// Receive FIFO of the serial port: bytes from the UART and the bridge's ACK (answer to ENQ).
//
// Two writers share it. If both arrive in the same cycle the ACK goes in and the UART byte
// waits one cycle in a hold register (a UART byte takes ~10 bit times, so the hold is free
// again long before the next one). Both writers respect the full condition (the byte is
// dropped, as the real '595 would overrun), and RESET empties the FIFO.
module rx_fifo (
    input  wire       clk,
    input  wire       rst,
    input  wire       push_ack,      // one-cycle strobe: store ACK ($06)
    input  wire       rx_valid,      // one-cycle strobe: rx_byte from the UART
    input  wire [7:0] rx_byte,
    input  wire       pop,           // one-cycle strobe: the CPU read the data register
    output wire       empty,
    output reg  [7:0] head = 8'h00,  // oldest byte (valid one cycle after rp changes)
    output reg  [7:0] last = 8'h00   // last byte the CPU popped
);
    reg [7:0] fifo [0:1023];
    reg [9:0] wp = 0, rp = 0;
    reg [7:0] hold;
    reg hold_v = 1'b0;
    assign empty = (wp == rp);
    wire full = (wp + 1'b1) == rp;

    always @(posedge clk) begin
        if (rst) begin
            wp <= 10'd0;
            rp <= 10'd0;
            hold_v <= 1'b0;
        end else begin
            if (push_ack) begin
                if (!full) begin
                    fifo[wp] <= 8'h06;
                    wp <= wp + 1'b1;
                end
                if (rx_valid) begin
                    hold <= rx_byte;
                    hold_v <= 1'b1;
                end
            end else if (hold_v) begin
                if (!full) begin
                    fifo[wp] <= hold;
                    wp <= wp + 1'b1;
                end
                hold_v <= 1'b0;
                if (rx_valid) begin
                    hold <= rx_byte;
                    hold_v <= 1'b1;
                end
            end else if (rx_valid && !full) begin
                fifo[wp] <= rx_byte;
                wp <= wp + 1'b1;
            end
            if (pop) rp <= rp + 1'b1;
        end
        head <= fifo[rp];
        if (pop) last <= head;
    end
endmodule
