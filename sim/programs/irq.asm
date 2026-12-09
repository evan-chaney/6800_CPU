* irq.asm - IRQ entry and exit: level-sensitive re-entry, masking, priority over nothing.
* SIM: --irq 6:9 --irq 14:16 --irq 22:23
* Instruction numbers count from 1 after reset. IRQ is applied "after instruction k".
COUNT   EQU     $40
        ORG     $E000
START   LDS     #$7F00          ; 1
        CLR     COUNT           ; 2
        LDAA    #$11            ; 3
        LDAB    #$22            ; 4
        CLI                     ; 5  I clear well before IRQ arrives
        NOP                     ; 6  IRQ low after this: taken before 7
        NOP
        NOP
        NOP
        NOP
        SEI                     ; I set: the next IRQ (14:16) stays masked
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP                     ; IRQ released by now
        CLI
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        NOP
        LDAA    COUNT
        WAI

IRQH    INC     COUNT           ; handler: count entries, check the stacked frame
        LDX     #$1234
        TSX
        LDAB    5,X             ; stacked PC high
        RTI

SWIH    RTI
NMIH    RTI

        ORG     $FFF8
        FDB     IRQH,SWIH,NMIH,START
