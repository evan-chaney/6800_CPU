* branches.asm - every conditional branch, taken and not taken, forward and backward,
* plus a page crossing. The reference CCR is set with TAP before each pair.
        ORG     $E000
START   LDS     #$7F00
        BRA     L1              ; taken, forward
        NOP
L1      LDAA    #$00            ; all flags clear
        TAP
        BEQ     *+3             ; not taken
        BNE     L2              ; taken
        NOP
L2      BCS     *+3
        BCC     L3
        NOP
L3      BVS     *+3
        BVC     L4
        NOP
L4      BMI     *+3
        BPL     L5
        NOP
L5      BLS     *+3             ; C|Z = 0
        BHI     L6
        NOP
L6      BLT     *+3             ; N^V = 0
        BGE     L7
        NOP
L7      BLE     *+3             ; Z|(N^V) = 0
        BGT     L8
        NOP
L8      LDAA    #$0F            ; N Z V C set
        TAP
        BNE     *+3
        BEQ     L9
        NOP
L9      BCC     *+3
        BCS     L10
        NOP
L10     BVC     *+3
        BVS     L11
        NOP
L11     BPL     *+3
        BMI     L12
        NOP
L12     BHI     *+3
        BLS     L13
        NOP
L13     LDAA    #$02            ; V only: N^V = 1
        TAP
        BGE     *+3
        BLT     L14
        NOP
L14     BGT     *+3
        BLE     L15
        NOP
L15     LDAA    #$0A            ; N V: N^V = 0, Z = 0
        TAP
        BLT     *+3
        BGT     L16
        NOP
L16     LDAB    #3
BACK    DECB
        BNE     BACK            ; backward, taken twice
        JMP     PAGE
        ORG     $E0F8
PAGE    NOP
        BRA     OVER            ; crosses $E0FF -> $E100
        NOP
        ORG     $E104
OVER    NOP
        WAI

        ORG     $FFFE
        FDB     START
