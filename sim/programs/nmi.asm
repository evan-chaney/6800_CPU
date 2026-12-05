* nmi.asm - NMI with I set, NMI nested inside an IRQ handler, two NMIs in a row.
* SIM: --nmi 4 --irq 10:12 --nmi 12 --nmi 25 --nmi 27
COUNT   EQU     $40
NCOUNT  EQU     $41
        ORG     $E000
START   LDS     #$7F00          ; 1
        CLR     COUNT           ; 2
        CLR     NCOUNT          ; 3  (I set after reset)
        NOP                     ; 4  NMI after this: taken despite I
        NOP
        NOP
        CLI
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        LDAA    COUNT
        LDAB    NCOUNT
        WAI

IRQH    INC     COUNT
        NOP                     ; the NMI at 12 lands in here
        NOP
        RTI

NMIH    INC     NCOUNT
        RTI

SWIH    RTI

        ORG     $FFF8
        FDB     IRQH,SWIH,NMIH,START
