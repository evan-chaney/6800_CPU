* addr_modes.asm - 8-bit loads, stores and ALU ops in every addressing mode.
* Ends with WAI (the reference stops there) so no branch is needed.
DATA    EQU     $0040           ; direct page scratch
XBUF    EQU     $1200           ; extended scratch

        ORG     $E000
START   LDS     #$7F00
        LDAA    #$5A            ; IMM
        STAA    DATA            ; DIR
        LDAB    DATA            ; DIR
        STAB    XBUF            ; EXT
        LDAA    XBUF            ; EXT
        LDX     #XBUF
        STAA    3,X             ; IDX
        LDAB    3,X             ; IDX
        STAB    $FF,X           ; IDX, max offset
        LDAA    $FF,X
        LDAA    #$11
        ADDA    DATA            ; DIR ALU
        ADDB    XBUF            ; EXT ALU
        ADDA    3,X             ; IDX ALU
        SUBA    #$05
        ANDB    DATA
        ORAA    XBUF
        EORB    3,X
        CMPA    DATA
        BITB    #$80
        LDX     #$00F0          ; IDX with carry into the high byte
        STAA    $20,X           ; -> $0110
        LDAB    $20,X
        LDAA    >DATA           ; forced EXT on a direct-page address
        STAA    >$0041
        WAI

        ORG     $FFFE
        FDB     START
