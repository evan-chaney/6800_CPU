// boardtest.v - check the dev board's pinout before loading the CPU.
//
// * LED on pin 1 blinks from the clock on pin 24, pin 2 from pin 25, pin 3 from pin 90,
//   pin 7 from pin 91: the ones that blink (about 1-2 Hz) have an oscillator.
// * LED on pin 11 lights while any of the keys on pins 73, 80, 88, 89 is pressed.
// * Serial (CH340, 115200 8N1, using the clock on pin 24 as 50 MHz): prints
//   "6800 board test  keys 73:1 80:1 88:1 89:1" about once a second and whenever a key
//   changes (1 = released, 0 = pressed), and echoes every character typed.
`default_nettype none
module boardtest (
    input  wire       clk24,
    input  wire       clk25,
    input  wire       clk90,
    input  wire       clk91,
    input  wire       uart_rx,
    output wire       uart_tx,
    input  wire       key73,
    input  wire       key80,
    input  wire       key88,
    input  wire       key89,
    output wire [4:0] led
);
    reg [25:0] c24 = 0, c25 = 0, c90 = 0, c91 = 0;
    always @(posedge clk24) c24 <= c24 + 1'b1;
    always @(posedge clk25) c25 <= c25 + 1'b1;
    always @(posedge clk90) c90 <= c90 + 1'b1;
    always @(posedge clk91) c91 <= c91 + 1'b1;

    reg [3:0] k1 = 4'hF, keys = 4'hF, last = 4'hF;
    always @(posedge clk24) begin k1 <= {key89, key88, key80, key73}; keys <= k1; end
    // the board's LEDs light when the pin is LOW: the key LED pin is high until a key is pressed
    assign led = {&keys, c91[25], c90[25], c25[25], c24[25]};

    // the message, with the key states filled in
    localparam integer L = 41;            // printable characters
    localparam integer N = L + 2;         // plus CR LF
    function [7:0] ch(input integer i, input [3:0] k);
        reg [8*L-1:0] t;
        begin
            t = "6800 board test  keys 73:? 80:? 88:? 89:?";
            if (i < L) ch = t[8*(L-1-i) +: 8];
            else ch = (i == L) ? 8'h0D : 8'h0A;
            if (i == 25) ch = k[0] ? "1" : "0";
            if (i == 30) ch = k[1] ? "1" : "0";
            if (i == 35) ch = k[2] ? "1" : "0";
            if (i == 40) ch = k[3] ? "1" : "0";
        end
    endfunction

    wire [7:0] rx_byte;
    wire rx_valid, tx_busy;
    uart_rx urx (.clk(clk24), .rx(uart_rx), .data(rx_byte), .valid(rx_valid));
    reg [7:0] tx_data = 0;
    reg tx_start = 0;
    uart_tx utx (.clk(clk24), .data(tx_data), .start(tx_start), .busy(tx_busy), .tx(uart_tx));

    reg [5:0] idx = 0;
    reg printing = 0;
    reg [7:0] echo = 0;
    reg echo_pending = 0;
    always @(posedge clk24) begin
        tx_start <= 1'b0;
        if (!printing && (c24 == 0 || keys != last)) begin
            printing <= 1'b1;
            idx <= 0;
            last <= keys;
        end
        if (!tx_busy && !tx_start) begin
            if (printing) begin
                tx_data <= ch(idx, keys);
                tx_start <= 1'b1;
                if (idx == N - 1) printing <= 1'b0;   // up to and including LF
                idx <= idx + 1'b1;
            end else if (echo_pending) begin
                tx_data <= echo;
                tx_start <= 1'b1;
                echo_pending <= 1'b0;
            end
        end
        // last, so a byte that arrives in the very cycle the previous echo starts is kept
        if (rx_valid) begin echo <= rx_byte; echo_pending <= 1'b1; end
    end
endmodule
`default_nettype wire
