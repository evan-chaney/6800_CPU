* transfers.asm - inherent register ops and flag instructions.
        ORG     $E000
START   LDS     #$7F00
        NOP
        LDAA    #$80
        TAB                     ; N
        TPA
        LDAB    #$00
        TBA                     ; Z
        TPA
        LDAA    #$10
        LDAB    #$20
        ABA                     ; $30
        SBA                     ; $10
        CBA                     ; N C
        TPA
        CLC
        SEC
        CLV
        SEV
        TPA
        CLI
        SEI
        LDAA    #$2B            ; H N V C (I clear)
        TAP
        TPA
        LDAA    #$C0
        TAP                     ; all clear
        TPA
        WAI

        ORG     $FFFE
        FDB     START
