// ucode_rom.v - the six microcode ROMs, as an index ROM plus a word table (block RAM).
//
// 8192 x 8 index (ucode_index.hex) -> 256 x 48 distinct control words (ucode_words.hex), both
// generated from 6800_microcode_bootrom/u6800/out/ucode_rom0..5.bin by fpga/tools/gen_mem.py,
// which checks that the pair expands to the six images byte for byte. Two registered reads:
// the word for `uaddr` appears two cycles after uaddr changes.
`default_nettype none

module ucode_rom #(
    parameter INDEX_HEX = "ucode_index.hex",
    parameter WORDS_HEX = "ucode_words.hex"
) (
    input  wire        clk,
    input  wire [12:0] uaddr,
    output reg  [47:0] cw
);
    reg [7:0]  index [0:8191];
    reg [47:0] words [0:255];
    reg [7:0]  idx;
    initial begin
        $readmemh(INDEX_HEX, index);
        $readmemh(WORDS_HEX, words);
    end
    always @(posedge clk) begin
        idx <= index[uaddr];
        cw <= words[idx];
    end
endmodule

`default_nettype wire
