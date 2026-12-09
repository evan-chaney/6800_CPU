* Smoke test for board6800 (built with 6800_microcode_bootrom/u6800/asm6800.py -S smoke.s19)
        ORG  $E000
START   LDAA #$12
        STAA $8002          display latch
        LDX  #$1234
        STX  $0010
        LDAB $0010
        ABA
HALT    BRA  HALT
        ORG  $FFFE
        FDB  START
