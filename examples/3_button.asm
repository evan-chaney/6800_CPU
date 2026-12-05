* DEMO 3 - WAI and NMI: count 10 button presses.
* The CPU halts in WAI until NMI is pressed.  Then returns to the monitor.
SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002
NMIV    EQU     $7F84           monitor's RAM vector for NMI

        ORG     $0100
START   LDX     NMIV            save the monitor's break handler
        STX     OLDV
        CLR     TALLY
        LDX     #HANDLR
        STX     NMIV
        LDX     #MGO
        JSR     PUTS
        CLRA
        STAA    DISP
LOOP    WAI                     halt until interrupted
        LDAA    TALLY
        STAA    DISP
        LDX     #MHIT
        JSR     PUTS
        LDAA    TALLY
        CMPA    #$10            BCD ten
        BCS     LOOP
        LDX     OLDV            put the monitor's handler back
        STX     NMIV
        LDX     #MEND
        JSR     PUTS
        RTS

HANDLR  LDAA    TALLY           A is restored by RTI
        ADDA    #$01
        DAA
        STAA    TALLY
        RTI

PUTS    LDAA    0,X
        BEQ     PS9
        JSR     PUTC
        INX
        BRA     PUTS
PS9     RTS

PUTC    PSHB
PC1     LDAB    SSTAT
        BITB    #$02            TX empty?
        BEQ     PC1
        STAA    SDATA
        PULB
        RTS

MGO     FCC     "PRESS NMI 10 TIMES"
        FCB     $0D,$0A,0
MHIT    FCC     "INTERRUPT!"
        FCB     $0D,$0A,0
MEND    FCC     "DONE"
        FCB     $0D,$0A,0
OLDV    RMB     2
TALLY   RMB     1
        END     START
