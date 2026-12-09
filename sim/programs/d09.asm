* d09.asm - CLI with an IRQ already pending (D-09). The reference takes the IRQ right after
* CLI; the board samples in CLI's last microstep, racing the I flop on the same edge.
* SIM: --irq 3:6
COUNT   EQU     $40
        ORG     $E000
START   LDS     #$7F00          ; 1
        CLR     COUNT           ; 2
        NOP                     ; 3  IRQ low after this, masked (I set since reset)
        CLI                     ; 4
        NOP                     ; 5
        NOP
        NOP
        LDAA    COUNT
        WAI

IRQH    INC     COUNT
        RTI
SWIH    RTI
NMIH    RTI

        ORG     $FFF8
        FDB     IRQH,SWIH,NMIH,START
