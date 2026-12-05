* DEMO 2 - 16-bit Fibonacci, printed in decimal on the serial terminal.
* The display shows the low byte in hex.  Returns to the monitor after 46368.
SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002
DELAY   EQU     $4000

        ORG     $0100
START   LDX     #$0000
        STX     PREV
        LDX     #$0001
        STX     CUR
LOOP    JSR     PRDEC
        LDAA    CUR+1
        STAA    DISP
        LDX     #DELAY
WAIT    DEX
        BNE     WAIT
        LDAA    PREV+1          NEXT = PREV + CUR
        ADDA    CUR+1
        STAA    NEXT+1
        LDAA    PREV
        ADCA    CUR
        BCS     DONE            past 65535: stop
        STAA    NEXT
        LDX     CUR
        STX     PREV
        LDX     NEXT
        STX     CUR
        BRA     LOOP
DONE    RTS

* print CUR in decimal by repeated subtraction, no leading zeros
PRDEC   LDX     CUR
        STX     VAL
        CLR     SEEN
        LDX     #POW
PD1     LDAB    #'0'
PD2     LDAA    VAL+1
        SUBA    1,X
        STAA    VAL+1
        LDAA    VAL
        SBCA    0,X
        STAA    VAL
        BCS     PD3
        INCB
        BRA     PD2
PD3     LDAA    VAL+1           went negative: add it back
        ADDA    1,X
        STAA    VAL+1
        LDAA    VAL
        ADCA    0,X
        STAA    VAL
        CMPB    #'0'
        BNE     PD4
        TST     SEEN
        BEQ     PD5
PD4     TBA
        JSR     PUTC
        INC     SEEN
PD5     INX
        INX
        CPX     #POWEND
        BNE     PD1
        LDAA    #$0D
        JSR     PUTC
        LDAA    #$0A
        JSR     PUTC
        RTS

PUTC    PSHB
PC1     LDAB    SSTAT
        BITB    #$02            TX empty?
        BEQ     PC1
        STAA    SDATA
        PULB
        RTS

POW     FDB     10000,1000,100,10,1
POWEND
PREV    RMB     2
CUR     RMB     2
NEXT    RMB     2
VAL     RMB     2
SEEN    RMB     1
        END     START
