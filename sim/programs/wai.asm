* wai.asm - WAI woken by IRQ, by NMI with I set, and a masked IRQ that must not wake it.
* SIM: --irq 8:9 --irq 14:16 --nmi 18
COUNT   EQU     $40
NCOUNT  EQU     $41
        ORG     $E000
START   LDS     #$7F00          ; 1
        CLR     COUNT           ; 2
        CLR     NCOUNT          ; 3
        CLI                     ; 4
        LDAA    #$5A            ; 5
        LDAB    #$A5            ; 6
        WAI                     ; 7  IRQ after 8: wakes it (the wait skips ahead)
        INCA                    ; back from the IRQ handler
        SEI
        WAI                     ; masked IRQ (14:16) must not wake it; the NMI (18) does
        INCB
        LDAA    COUNT
        LDAB    NCOUNT
        WAI                     ; nothing left: the run ends here

IRQH    INC     COUNT
        RTI
NMIH    INC     NCOUNT
        RTI
SWIH    RTI

        ORG     $FFF8
        FDB     IRQH,SWIH,NMIH,START
