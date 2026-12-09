* shifts.asm - shifts and rotates, carry in/out, V = N xor C.
        ORG     $E000
START   LDS     #$7F00
        CLC
        LDAA    #$81
        ASLA                    ; $02, C=1, V=1
        TPA
        LDAA    #$40
        ASLA                    ; $80, N V
        TPA
        LDAA    #$81
        ASRA                    ; $C0, C=1
        TPA
        LDAA    #$01
        ASRA                    ; $00, Z C
        TPA
        LDAA    #$81
        LSRA                    ; $40, C=1, V=1
        TPA
        LDAB    #$02
        LSRB                    ; $01, C=0
        TPA
        SEC
        LDAA    #$80
        ROLA                    ; $01, C=1
        TPA
        CLC
        LDAA    #$40
        ROLA                    ; $80, N V
        TPA
        SEC
        LDAA    #$01
        RORA                    ; $80, C=1, N
        TPA
        CLC
        LDAB    #$02
        RORB                    ; $01
        TPA
        SEC
        LDAB    #$01
        ROLB
        ASLB
        ASRB
        LSRB
        RORB
        LDAA    #$C3
        STAA    $60
        ASL     $60
        ASR     $60
        LSR     $60
        ROL     $60
        ROR     $60
        LDX     #$0060
        ASL     0,X
        ROR     0,X
        LDAA    #$A5
        STAA    $1300
        LSR     $1300
        ROL     $1300
        WAI

        ORG     $FFFE
        FDB     START
