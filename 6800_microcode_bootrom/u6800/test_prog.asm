* test program for the monitor L/G commands: prints HI, sums 1..10, SWI, then RTS
SDATA   EQU     $8000
SSTAT   EQU     $8001
        ORG     $0100
START   LDX     #MSG
P1      LDAA    0,X
        BEQ     P3
P2      LDAB    SSTAT
        BITB    #2
        BEQ     P2
        STAA    SDATA
        INX
        BRA     P1
P3      CLRA
        LDAB    #10
P4      ABA
        DECB
        BNE     P4
        LDX     #$BEEF
        SWI                     monitor shows A=37 X=BEEF, C continues
        LDAA    #'!'
        STAA    SDATA
        RTS
MSG     FCC     "HI"
        FCB     13,10,0
        END
