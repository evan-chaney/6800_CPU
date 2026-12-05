* swi_nmi.asm - an NMI arriving with SWI: SWI's own entry completes first (the vector logic
* gives SWI priority, U71C/D), then the NMI is taken before the SWI handler's first instruction.
* SIM: --nmi 4
NCOUNT  EQU     $41
        ORG     $E000
START   LDS     #$7F00          ; 1
        CLR     NCOUNT          ; 2
        LDAA    #1              ; 3
        SWI                     ; 4  NMI edge after this instruction
        LDAB    NCOUNT
        WAI

SWIH    INCA
        RTI
NMIH    INC     NCOUNT
        RTI
IRQH    RTI

        ORG     $FFF8
        FDB     IRQH,SWIH,NMIH,START
