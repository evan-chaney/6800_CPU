* index.asm - 16-bit X and SP ops in every mode, INX/DEX, CPX flags.
        ORG     $E000
START   LDS     #$7F00
        LDX     #$1234
        STX     $70             ; DIR
        LDX     #$0000          ; Z
        LDX     $70
        STX     $1400           ; EXT
        LDX     #$8000          ; N
        LDX     $1400
        STX     4,X             ; IDX -> $1238
        LDX     4,X
        INX
        DEX
        LDX     #$FFFF
        INX                     ; $0000: Z
        DEX                     ; $FFFF
        LDX     #$1234
        CPX     #$1234          ; Z
        CPX     #$1235
        CPX     $70             ; DIR
        CPX     $1400           ; EXT
        LDX     #$1400
        CPX     0,X             ; IDX
        LDS     #$6000
        STS     $72
        STS     $1402
        LDS     $72
        LDS     $1402
        LDX     #$1400
        STS     6,X
        LDS     6,X
        WAI

        ORG     $FFFE
        FDB     START
