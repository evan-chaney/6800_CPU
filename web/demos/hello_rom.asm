* HELLO - a ROM program: replaces the boot ROM, prints a greeting, counts on the display.
* Loaded at $E000 with a reset vector, so "Load & run" resets the board into it.
SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002

        ORG     $E000
START   LDS     #$7F00
        LDX     #MSG
PRINT   LDAA    0,X
        BEQ     COUNT
WTX     LDAB    SSTAT
        BITB    #$02            TX empty?
        BEQ     WTX
        STAA    SDATA
        INX
        BRA     PRINT
COUNT   CLRA
LOOP    STAA    DISP
        LDX     #$0400
WAIT    DEX
        BNE     WAIT
        INCA
        BRA     LOOP

MSG     FCC     "HELLO FROM THE 74HCT 6800"
        FCB     $0D,$0A,0

        ORG     $FFFE
        FDB     START
