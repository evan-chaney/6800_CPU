* alu_flags.asm - flag edge cases of the 8-bit ALU ops. TPA after each group exposes the CCR.
        ORG     $E000
START   LDS     #$7F00
        LDAA    #$7F
        ADDA    #$01            ; $80: N V, H
        TPA
        LDAA    #$FF
        ADDA    #$01            ; $00: Z C H
        TPA
        LDAA    #$80
        ADDA    #$80            ; $00: Z V C
        TPA
        SEC
        LDAA    #$0F
        ADCA    #$00            ; $10: H from carry-in
        TPA
        CLC
        LDAB    #$FE
        ADCB    #$01            ; $FF: N
        TPA
        LDAA    #$00
        SUBA    #$01            ; $FF: N C (borrow)
        TPA
        LDAA    #$80
        SUBA    #$01            ; $7F: V
        TPA
        SEC
        LDAA    #$10
        SBCA    #$0F            ; $00: Z
        TPA
        SEC
        LDAB    #$00
        SBCB    #$00            ; $FF: N C
        TPA
        LDAA    #$40
        CMPA    #$41            ; N C
        TPA
        CMPA    #$40            ; Z
        TPA
        LDAA    #$F0
        ANDA    #$0F            ; Z, V cleared
        TPA
        LDAA    #$80
        ORAA    #$01            ; N
        TPA
        EORA    #$81            ; Z
        TPA
        LDAB    #$81
        BITB    #$80            ; N, B unchanged
        TPA
        LDAA    #$80
        NEGA                    ; $80: N V C
        TPA
        CLRA
        NEGA                    ; $00: Z, C clear
        TPA
        LDAB    #$01
        NEGB                    ; $FF: N C
        TPA
        LDAA    #$55
        COMA                    ; $AA: N C
        TPA
        LDAA    #$7F
        INCA                    ; $80: N V
        TPA
        LDAA    #$FF
        INCA                    ; $00: Z (C unchanged)
        TPA
        LDAA    #$80
        DECA                    ; $7F: V
        TPA
        LDAB    #$01
        DECB                    ; Z
        TPA
        LDAA    #$80
        TSTA                    ; N, V C cleared
        TPA
        CLRB                    ; Z
        TPA
        LDAA    #$33
        STAA    $50
        NEG     $50             ; memory forms
        COM     $50
        INC     $50
        DEC     $50
        TST     $50
        CLR     $50
        LDX     #$0050
        INC     0,X
        NEG     0,X
        TST     0,X
        WAI

        ORG     $FFFE
        FDB     START
