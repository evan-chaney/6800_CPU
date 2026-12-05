* daa.asm - decimal adjust after BCD additions, with and without carries.
        ORG     $E000
START   LDS     #$7F00
        LDAA    #$15
        ADDA    #$27            ; $3C -> $42
        DAA
        TPA
        LDAA    #$09
        ADDA    #$09            ; $12, H -> $18
        DAA
        TPA
        LDAA    #$50
        ADDA    #$70            ; $C0 -> $20, C
        DAA
        TPA
        LDAA    #$99
        ADDA    #$01            ; $9A -> $00, C
        DAA
        TPA
        LDAA    #$90
        ADDA    #$90            ; $20, C -> $80, C stays set
        DAA
        TPA
        SEC
        LDAA    #$45
        ADCA    #$54            ; $9A -> $00, C
        DAA
        TPA
        LDAA    #$12
        ADDA    #$34            ; $46 no correction
        DAA
        TPA
        WAI

        ORG     $FFFE
        FDB     START
