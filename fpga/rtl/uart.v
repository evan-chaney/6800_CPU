// uart.v - 8N1 UART receiver and transmitter.
`default_nettype none

module uart_rx #(parameter integer CLK_HZ = 50_000_000, parameter integer BAUD = 115200) (
    input  wire       clk,
    input  wire       rx,
    output reg  [7:0] data,
    output reg        valid          // one-cycle pulse per received byte
);
    localparam integer DIV = CLK_HZ / BAUD;
    reg [1:0] sync = 2'b11;
    reg [15:0] cnt = 0;
    reg [3:0] bitn = 0;
    reg busy = 0;
    reg [7:0] sh = 0;
    always @(posedge clk) begin
        sync <= {sync[0], rx};
        valid <= 1'b0;
        if (!busy) begin
            if (!sync[1]) begin               // start bit: sample in the middle of each bit
                busy <= 1'b1;
                cnt <= DIV / 2;
                bitn <= 0;
            end
        end else if (cnt != 0) begin
            cnt <= cnt - 1'b1;
        end else begin
            cnt <= DIV - 1;
            if (bitn == 0) begin
                if (sync[1]) busy <= 1'b0;    // false start
                bitn <= 1;
            end else if (bitn <= 8) begin
                sh <= {sync[1], sh[7:1]};
                bitn <= bitn + 1'b1;
            end else begin                    // stop bit
                busy <= 1'b0;
                if (sync[1]) begin
                    data <= sh;
                    valid <= 1'b1;
                end
            end
        end
    end
    initial begin data = 0; valid = 0; end
endmodule

module uart_tx #(parameter integer CLK_HZ = 50_000_000, parameter integer BAUD = 115200) (
    input  wire       clk,
    input  wire [7:0] data,
    input  wire       start,          // one-cycle pulse; ignored while busy
    output reg        busy,
    output reg        tx
);
    // start bit, 8 data bits (LSB first), stop bit: each DIV cycles; busy until the stop bit
    // has been on the line for its whole bit time
    localparam integer DIV = CLK_HZ / BAUD;
    reg [15:0] cnt = 0;
    reg [3:0] bitn = 0;
    reg [8:0] sh = 9'h1FF;
    always @(posedge clk) begin
        if (!busy) begin
            tx <= 1'b1;
            if (start) begin
                tx <= 1'b0;                          // start bit
                sh <= {1'b1, data};                  // data bits, then the stop bit
                bitn <= 9;
                cnt <= DIV - 1;
                busy <= 1'b1;
            end
        end else if (cnt != 0) begin
            cnt <= cnt - 1'b1;
        end else if (bitn != 0) begin
            tx <= sh[0];
            sh <= {1'b1, sh[8:1]};
            bitn <= bitn - 1'b1;
            cnt <= DIV - 1;
        end else begin
            busy <= 1'b0;                            // stop bit done
        end
    end
    initial begin tx = 1'b1; busy = 1'b0; end
endmodule

`default_nettype wire
