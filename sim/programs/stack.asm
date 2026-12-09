* stack.asm - push/pull, SP transfers, JSR/RTS (EXT and IDX), BSR.
        ORG     $E000
START   LDS     #$7F00
        LDAA    #$A1
        LDAB    #$B2
        PSHA
        PSHB
        INS
        DES
        PULA                    ; A = $B2
        PULB                    ; B = $A1
        TSX                     ; X = SP + 1
        DEX
        TXS
        LDS     #$7F00
        JSR     SUB1            ; EXT
        LDX     #SUB2
        JSR     0,X             ; IDX
        BSR     SUB3
        WAI

SUB1    LDAA    #$11
        RTS
SUB2    LDAB    #$22
        RTS
SUB3    INCA
        RTS

        ORG     $FFFE
        FDB     START
