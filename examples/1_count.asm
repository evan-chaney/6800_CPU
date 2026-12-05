* DEMO 1 - decimal counter 00-99 on the hex display (ADDA + DAA)
* Load with L, run with G 0100.  Press NMI to break back to the monitor.
DISP    EQU     $8002
DELAY   EQU     $6000           smaller = faster (use $0001 for single-step)

        ORG     $0100
START   CLRA
LOOP    STAA    DISP
        LDX     #DELAY
WAIT    DEX
        BNE     WAIT
        ADDA    #$01
        DAA                     keep A in packed BCD, 99 wraps to 00
        BRA     LOOP
        END     START
