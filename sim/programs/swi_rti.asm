* swi_rti.asm - SWI pushes the machine state and vectors through $FFFA; RTI restores it.
        ORG     $E000
START   LDS     #$7F00
        LDAA    #$12
        LDAB    #$34
        LDX     #$5678
        CLI
        SEC
        SWI
        INCA                    ; runs after RTI
        WAI

HANDLER LDAA    #$99            ; I is set in here
        LDAB    #$88
        LDX     #$7777
        RTI

        ORG     $FFFA
        FDB     HANDLER
        FDB     START           ; NMI
        FDB     START           ; reset
