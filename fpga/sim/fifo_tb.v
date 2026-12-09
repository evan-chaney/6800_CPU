// Self-checking testbench for rx_fifo: ACK and UART byte in the same cycle, full FIFO, reset.
`timescale 1ns/1ps
module fifo_tb;
    reg clk = 0, rst = 1, push_ack = 0, rx_valid = 0, pop = 0;
    reg [7:0] rx_byte = 0;
    wire empty;
    wire [7:0] head, last;
    rx_fifo dut (.clk(clk), .rst(rst), .push_ack(push_ack), .rx_valid(rx_valid),
                 .rx_byte(rx_byte), .pop(pop), .empty(empty), .head(head), .last(last));
    always #5 clk = ~clk;
    integer errors = 0;
    task fail(input [255:0] msg); begin errors = errors + 1; $display("FAIL: %0s", msg); end endtask

    task tick; begin @(posedge clk); #1; end endtask
    task uart(input [7:0] b); begin rx_byte = b; rx_valid = 1; tick; rx_valid = 0; end endtask
    task ack; begin push_ack = 1; tick; push_ack = 0; end endtask
    // CPU read: pop strobe, then the byte it saw is `last` (head is valid a cycle after)
    task read(output [7:0] b); begin
        tick; tick;                       // let head settle
        b = head; pop = 1; tick; pop = 0; tick;
    end endtask

    reg [7:0] v;
    integer i;
    initial begin
        tick; tick; rst = 0; tick;
        if (!empty) fail("empty after reset");

        // 1. ACK and a UART byte in the same cycle: both are kept, ACK first
        push_ack = 1; rx_byte = 8'h41; rx_valid = 1; tick; push_ack = 0; rx_valid = 0;
        tick; tick;
        read(v); if (v !== 8'h06) fail("ACK first");
        read(v); if (v !== 8'h41) fail("UART byte kept");
        if (!empty) fail("empty after two reads");

        // 2. plain UART byte and plain ACK
        uart(8'h42); ack;
        read(v); if (v !== 8'h42) fail("plain UART byte");
        read(v); if (v !== 8'h06) fail("plain ACK");

        // 3. a full FIFO drops further bytes of both kinds, and the earlier ones survive
        for (i = 0; i < 1023; i = i + 1) begin uart(i[7:0]); tick; end
        uart(8'hEE); ack;
        read(v); if (v !== 8'h00) fail("oldest byte after overflow");
        for (i = 1; i < 1023; i = i + 1) read(v);
        if (!empty) fail("empty after draining (overflow bytes must not appear)");

        // 3b. a read in the first cycle the FIFO is non-empty gets the new byte, not a stale one
        uart(8'h77);
        while (empty) tick;
        v = head; pop = 1; tick; pop = 0; tick; tick;
        if (v !== 8'h77) fail("head stale on the first non-empty cycle");
        if (last !== 8'h77) fail("last follows the read");

        // 3c. ACK + a held byte + another ACK and a new UART byte one cycle later (impossible at
        // UART rates): the held byte keeps its place and the newcomer is dropped
        push_ack = 1; rx_byte = 8'h61; rx_valid = 1; tick;       // ACK stored, 'a' held
        rx_byte = 8'h62; tick;                                    // ACK stored, 'b' dropped
        push_ack = 0; rx_valid = 0; tick; tick; tick;
        read(v); if (v !== 8'h06) fail("first ACK");
        read(v); if (v !== 8'h06) fail("second ACK");
        read(v); if (v !== 8'h61) fail("held byte not overwritten");
        if (!empty) fail("dropped byte must not appear");

        // 4. RESET discards what is queued
        uart(8'h55); uart(8'h56); tick;
        rst = 1; tick; tick; rst = 0; tick;
        if (!empty) fail("FIFO empty after reset");

        if (errors == 0) $display("PASS");
        else $display("%0d FAILURES", errors);
        $finish;
    end
endmodule
