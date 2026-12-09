// boardtest echo: a second RX pulse forced into the exact cycle the first echo is launched (the
// cycle where the old code dropped the new byte).
`timescale 1ns/1ps
module boardtest_tb;
    localparam integer BIT = 434;                 // 50 MHz / 115200 clocks per bit
    reg clk = 0, rxd = 1;
    wire txd;
    always #10 clk = ~clk;
    boardtest dut (.clk24(clk), .clk25(1'b0), .clk90(1'b0), .clk91(1'b0), .uart_rx(rxd),
                   .uart_tx(txd), .key73(1'b1), .key80(1'b1), .key88(1'b1), .key89(1'b1),
                   .led());

    // software receiver on txd
    reg [7:0] got [0:255];
    integer ngot = 0;
    reg [7:0] sh;
    integer k;
    initial forever begin
        @(negedge txd);
        repeat (BIT + BIT / 2) @(posedge clk);
        for (k = 0; k < 8; k = k + 1) begin sh[k] = txd; repeat (BIT) @(posedge clk); end
        got[ngot % 256] = sh; ngot = ngot + 1;
    end

    task send(input [7:0] b, input integer stop_cycles);   // start, 8 data, stop (stop_cycles)
        integer i;
        begin
            rxd = 0; repeat (BIT) @(posedge clk);
            for (i = 0; i < 8; i = i + 1) begin rxd = b[i]; repeat (BIT) @(posedge clk); end
            rxd = 1; repeat (stop_cycles) @(posedge clk);
        end
    endtask

    integer errors = 0, base, n;
    initial begin
        repeat (300000) @(posedge clk);            // let the banner finish (about 4 ms)
        base = ngot;
        n = 0;
        fork
            send("A", BIT * 2);                    // the echo of A is launched mid stop bit
            begin : watch
                // force a second RX pulse in the very cycle the echo transmitter is started
                while (n < BIT * 20) begin
                    @(negedge clk);
                    if (dut.echo_pending && !dut.tx_busy && !dut.tx_start && !dut.printing) begin
                        force dut.rx_valid = 1'b1;
                        force dut.rx_byte = "B";
                        @(negedge clk);
                        release dut.rx_valid;
                        release dut.rx_byte;
                        n = 1000000;
                    end else n = n + 1;
                end
            end
        join
        if (n != 1000000) begin errors = errors + 1; $display("FAIL: never saw the launch cycle"); end
        repeat (BIT * 30) @(posedge clk);
        if (ngot - base != 2 || got[base % 256] !== "A" || got[(base + 1) % 256] !== "B") begin
            errors = errors + 1;
            $display("FAIL: echoed %0d byte(s): %0h %0h", ngot - base, got[base % 256],
                     got[(base + 1) % 256]);
        end
        if (errors == 0) $display("PASS"); else $display("%0d FAILURES", errors);
        $finish;
    end
endmodule
