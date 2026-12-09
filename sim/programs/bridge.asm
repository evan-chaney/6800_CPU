* bridge.asm - IRQ through the ESP32 bridge: send BEL, the handler sends DC1.
SDATA   EQU     $8000
SSTAT   EQU     $8001
COUNT   EQU     $40
        ORG     $E000
START   LDS     #$7F00
        CLR     COUNT
        LDAA    #$05            ; ENQ: the bridge answers ACK
        STAA    SDATA
WACK    LDAA    SSTAT
        ANDA    #1
        BEQ     WACK
        LDAB    SDATA           ; B = $06
        CLI
        LDAA    #$07            ; BEL: IRQ low one instruction later
        STAA    SDATA
WAIT    TST     COUNT
        BEQ     WAIT
        LDAA    COUNT
        WAI

IRQH    INC     COUNT
        LDAA    #$11            ; DC1: release IRQ
        STAA    SDATA
        NOP                     ; IRQ still low during this one
        RTI                     ; RTI restores I clear: the line must be high by then

SWIH    RTI
NMIH    RTI

        ORG     $FFF8
        FDB     IRQH,SWIH,NMIH,START
