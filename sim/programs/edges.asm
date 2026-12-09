* edges.asm - corner cases of the microcode workarounds: carries between address bytes,
* page-crossing branches and subroutine calls, exhaustive DAA and shift loops.
        ORG     $E000
START   LDS     #$7F00
* ---- 16-bit accesses whose two bytes straddle a page -------------------------------------
        LDX     #$A55A
        STX     $FF             ; DIR: $00FF and $0100
        LDX     #0
        LDX     $FF
        CPX     $FF
        STX     $12FF           ; EXT: $12FF / $1300
        LDX     $12FF
        CPX     $12FF
        LDS     $12FF
        STS     $13FF
        LDS     #$7F00
        LDX     #$10F0
        STX     $0F,X           ; IDX: X.L+off carries ($10FF / $1100)
        LDX     #$11FE
        STX     1,X             ; IDX: +1 carries ($11FF / $1200)
        LDX     #$11FE
        LDX     1,X             ; X overwritten by its own operand
        LDX     #$11FE
        CPX     1,X
        STS     1,X
        LDS     1,X
        LDS     #$7F00
        LDX     #$12FE
        LDAA    #$FF
        STAA    $13FF
* ---- JSR/JMP indexed with a carry into the high byte ---------------------------------------
        LDX     #SUBX-$10
        JSR     $10,X
        LDX     #JTGT-$F0
        JMP     $F0,X
        NOP
JTGT    JSR     FAR             ; BSRs across pages, forward and backward
* ---- exhaustive DAA: A = 0..255 with each of C, H clear/set --------------------------------
        CLRA
DLOOP   STAA    $40
        LDAB    #$C0            ; flags: none
        BSR     DONE1
        LDAB    #$C1            ; C
        BSR     DONE1
        LDAB    #$E0            ; H
        BSR     DONE1
        LDAB    #$E1            ; H C
        BSR     DONE1
        LDAA    $40
        INCA
        BNE     DLOOP
* ---- exhaustive shifts: every value, C clear and set ----------------------------------------
        CLRA
SLOOP   STAA    $41
        CLC
        BSR     SHIFTS
        SEC
        BSR     SHIFTS
        LDAA    $41
        INCA
        BNE     SLOOP
        JMP     BACKT
        WAI

DONE1   PSHB                    ; TAP the flags in B, DAA the value at $40
        PULA
        TAP
        LDAA    $40
        DAA
        TPA
        RTS

SHIFTS  TPA                     ; keep the incoming C in $42
        STAA    $42
        LDAA    $41
        LSRA
        TPA
        TAP
        LDAA    $41
        ASRA
        LDAA    $42
        TAP
        LDAA    $41
        RORA
        LDAA    $42
        TAP
        LDAA    $41
        ROLA
        ASLA
        LDAB    $41
        LSRB
        ASRB
        RORB
        ROLB
        ASLB
        RTS

SUBX    INCA
        RTS

        ORG     $E1F0
BACKD   NOP
        WAI                     ; end
        NOP
        NOP
        ORG     $E200
BACKT   BRA     BACKD           ; backward across $E200 -> $E1F0
        ORG     $E2F0
FARBK   RTS
        ORG     $E2F8
FAR     NOP
        BSR     NEAR            ; forward, crosses $E2FF
        RTS
        ORG     $E30A
NEAR    BSR     FARBK           ; backward, crosses $E300
        RTS

        ORG     $FFFE
        FDB     START
