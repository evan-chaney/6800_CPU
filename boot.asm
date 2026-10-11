***********************************************************************
* BOOT.ASM - boot ROM for the discrete-logic 6800
*
*   AT28C64B at $E000-$FFFF.  RAM $0000-$7FFF.  I/O at $8000.
*   1. POST: each stage writes its number to the hex display first.
*      A failure shows $En (n = stage) on the display, sends a one-line
*      message on the serial port (best effort) and stops.
*   2. Monitor over the serial port (ESP32 bridge), display shows $FF.
*
*   Build:  python3 build_rom.py      (generates posttab.inc, then assembles)
*
*   ESP32 bridge protocol (bytes the bridge must understand):
*     $05 ENQ  -> reply $06 ACK          (POST stage 9, link check)
*     $07 BEL  -> pull IRQ~ low           (POST stage A, IRQ test)
*     $11 DC1  -> release IRQ~
*   Everything else is plain ASCII terminal traffic.
***********************************************************************

* ---- hardware --------------------------------------------------------
SDATA   EQU     $8000           serial data (read = RX, write = TX)
SSTAT   EQU     $8001           bit0 = RX byte ready, bit1 = TX empty
DISP    EQU     $8002           2-digit hex display
RAMEND  EQU     $8000           first address past RAM (-D RAMEND=... to shorten)

* ---- workspace (top of RAM, above the stack) -------------------------
STACK   EQU     $7F7F           monitor / POST stack ($7F00-$7F7F)
USTACK  EQU     $7EFF           initial SP for programs started with G
IRQV    EQU     $7F80           RAM vectors - user programs may change them
SWIV    EQU     $7F82
NMIV    EQU     $7F84
SAVSP   EQU     $7F86           SP saved by SWI/NMI break (0 = none yet)
GOADR   EQU     $7F88           S9 start address
PTR     EQU     $7F8A
MASK    EQU     $7F8C
TMP     EQU     $7F8E
CKSUM   EQU     $7F8F
COUNT   EQU     $7F90
SEROK   EQU     $7F91           1 = ESP32 answered ENQ
IRQFLG  EQU     $7F92
PAT     EQU     $7F93
STAGE   EQU     $7F94
ARES    EQU     $7F95
BRES    EQU     $7F96
CCRES   EQU     $7F97
ADDR    EQU     $7F98
ECHO    EQU     $7F9A
ERRCNT  EQU     $7F9B
TMP2    EQU     $7F9C
STUB    EQU     $7FA0           8-byte scratch routine for table tests
REGS    EQU     $7FA8           copy of the break frame: CC B A XH XL PCH PCL

CR      EQU     $0D
LF      EQU     $0A
ENQ     EQU     $05
ACK     EQU     $06
BEL     EQU     $07
DC1     EQU     $11

        ORG     $E000

***********************************************************************
* STAGE 1 - registers and immediate ops, no RAM used
***********************************************************************
RESET   SEI
        LDAA    #$01
        STAA    DISP
        LDAA    #$55
        CMPA    #$55
        LBNE    FAIL1
        LDAA    #$AA
        CMPA    #$AA
        LBNE    FAIL1
        TAB
        CBA
        LBNE    FAIL1
        CMPB    #$AA
        LBNE    FAIL1
        CLRA
        LBNE    FAIL1
        ADDA    #$7F
        ADDA    #$01            $80, V set
        LBVC    FAIL1
        LBPL    FAIL1
        SUBA    #$81            $FF, borrow
        LBCC    FAIL1
        COMA
        LBNE    FAIL1
        LDX     #$1234
        CPX     #$1234
        LBNE    FAIL1
        INX
        CPX     #$1235
        LBNE    FAIL1
        LDX     #$00FF
        INX                     carry into high byte
        CPX     #$0100
        LBNE    FAIL1
        DEX
        CPX     #$00FF
        LBNE    FAIL1
        LDX     #$0001
        DEX
        LBNE    FAIL1           16-bit Z
        LDX     #$0100
        DEX                     $00FF: Z must be clear
        LBEQ    FAIL1
        LDS     #$4321
        TSX
        CPX     #$4322
        LBNE    FAIL1
        LDX     #$1000
        TXS
        TSX
        CPX     #$1000
        LBNE    FAIL1
        JMP     STG2

FAIL1   LDAA    #$E1
        STAA    DISP
        BRA     *

***********************************************************************
* STAGE 2 - RAM.  No stack or subroutines (RAM is not trusted yet).
***********************************************************************
STG2    LDAA    #$02
        STAA    DISP
* data lines: walking 1 and walking 0 at $0000
        LDAA    #$01
WALK1   STAA    $0000
        LDAB    $0000
        CBA
        LBNE    FAIL2
        COMA
        STAA    $0000
        LDAB    $0000
        CBA
        LBNE    FAIL2
        COMA
        ASLA
        BNE     WALK1
        BRA     ADDRT
FAIL2   LDAA    #$E2
        STAA    DISP
        BRA     *

* write $A5 at $0000, then $5A at each single-bit address; $0000 must survive
ADDRT   LDAA    #$A5
        STAA    $0000
        LDAA    #$5A
        STAA    $0001
        STAA    $0002
        STAA    $0004
        STAA    $0008
        STAA    $0010
        STAA    $0020
        STAA    $0040
        STAA    $0080
        STAA    $0100
        STAA    $0200
        STAA    $0400
        STAA    $0800
        STAA    $1000
        STAA    $2000
        STAA    $4000
        LDAA    $0000
        CMPA    #$A5
        LBNE    FAIL2
* march: up w0 / up r0,w1 / down r1,w0 / up r0
        LDX     #$0000
        CLRA
M1      STAA    0,X
        INX
        CPX     #RAMEND
        BNE     M1
        LDX     #$0000
        LDAB    #$FF
M2      LDAA    0,X
        LBNE    FAIL2
        STAB    0,X
        INX
        CPX     #RAMEND
        BNE     M2
        LDX     #RAMEND
        CLRB
M3      DEX
        LDAA    0,X
        CMPA    #$FF
        LBNE    FAIL2
        STAB    0,X
        CPX     #$0000
        BNE     M3
        LDX     #$0000
M4      LDAA    0,X
        LBNE    FAIL2
        INX
        CPX     #RAMEND
        BNE     M4

***********************************************************************
* RAM is good: set up the stack, workspace and RAM vectors
***********************************************************************
        LDS     #STACK
        LDX     #BREAK
        STX     SWIV
        STX     NMIV
        LDX     #IRQDEF
        STX     IRQV
        CLRA
        STAA    SEROK
        STAA    SAVSP
        STAA    SAVSP+1
        STAA    GOADR
        STAA    GOADR+1

***********************************************************************
* STAGE 3 - stack: PSH/PUL, TSX/TXS, INS/DES
***********************************************************************
        LDAA    #$03
        JSR     SETSTG          (also the first JSR/RTS)
        LDAA    #$55
        PSHA
        LDAA    #$AA
        PSHA
        TSX
        CPX     #STACK-1
        LBNE    FAIL
        LDAA    0,X
        CMPA    #$AA
        LBNE    FAIL
        LDAA    1,X
        CMPA    #$55
        LBNE    FAIL
        PULB
        CMPB    #$AA
        LBNE    FAIL
        PULA
        CMPA    #$55
        LBNE    FAIL
        DES
        DES
        TSX
        CPX     #STACK-1
        LBNE    FAIL
        INS
        INS
        TSX
        CPX     #STACK+1
        LBNE    FAIL

***********************************************************************
* STAGE 4 - every conditional branch against all 16 NZVC patterns
*   stub:  Bcc +3 / JMP BRNT / JMP BRTK
***********************************************************************
        LDAA    #$04
        JSR     SETSTG
        LDAA    #$03
        STAA    STUB+1
        LDAA    #$7E
        STAA    STUB+2
        STAA    STUB+5
        LDX     #BRNT
        STX     STUB+3
        LDX     #BRTK
        STX     STUB+6
        LDX     #BRTAB
BR1     LDAA    0,X
        LBEQ    BRDONE
        STAA    STUB
        LDAA    1,X
        STAA    MASK
        LDAA    2,X
        STAA    MASK+1
        STX     PTR
        LDAA    #15
        STAA    PAT
BR2     LDAA    PAT
        ORAA    #$D0            I stays set
        TAP
        JMP     STUB
BRTK    LDAB    #1
        BRA     BR3
BRNT    LDAB    #0
BR3     ASL     MASK+1
        ROL     MASK
        LDAA    #0              (CLRA would clear C)
        ROLA                    expected: 1 = taken
        CBA
        LBNE    FAIL
        DEC     PAT
        BPL     BR2
        LDX     PTR
        INX
        INX
        INX
        BRA     BR1
BRDONE

***********************************************************************
* STAGE 5 - ALU known answers (table generated from the reference model)
*   entry: op, imm, A, B, CC, A', B', CC', CC mask
*   stub:  op imm / JMP ALTAIL
***********************************************************************
        LDAA    #$05
        JSR     SETSTG
        LDAA    #$7E
        STAA    STUB+2
        LDX     #ALTAIL
        STX     STUB+3
        LDX     #ALUTAB
AL1     LDAA    0,X
        LBEQ    ALDONE
        STAA    STUB
        LDAA    1,X
        STAA    STUB+1
        STX     PTR
        LDAB    3,X
        LDAA    2,X
        PSHA
        LDAA    4,X
        TAP
        PULA                    PULA leaves the flags alone
        JMP     STUB
ALTAIL  PSHA
        TPA
        STAA    CCRES
        PULA
        STAA    ARES
        STAB    BRES
        LDX     PTR
        CMPA    5,X
        LBNE    FAIL
        CMPB    6,X
        LBNE    FAIL
        LDAA    CCRES
        EORA    7,X
        ANDA    8,X
        LBNE    FAIL
        LDAB    #9
AL2     INX
        DECB
        BNE     AL2
        BRA     AL1
ALDONE

***********************************************************************
* STAGE 6 - memory addressing modes, EA carry, RMW on memory, 16-bit
***********************************************************************
        LDAA    #$06
        JSR     SETSTG
        LDX     #$01F0
        LDAA    #$A5
        STAA    $FF,X           $02EF: offset carries into the high byte
        LDAB    $02EF
        CBA
        LBNE    FAIL
        LDAA    #$3C
        STAA    $40             direct page
        LDAB    $0040           extended, same byte
        CMPB    #$3C
        LBNE    FAIL
        LDX     #$0040
        INC     0,X
        LDAA    $40
        CMPA    #$3D
        LBNE    FAIL
        ASL     $0040           extended RMW
        LDAA    <$40
        CMPA    #$7A
        LBNE    FAIL
        LSR     0,X
        LDAA    $40
        CMPA    #$3D
        LBNE    FAIL
        NEG     0,X
        LDAA    $40
        CMPA    #$C3
        LBNE    FAIL
        LDX     #$BEEF
        STX     $00FF           16-bit store across the page edge
        LDX     #0
        LDX     $00FF
        CPX     #$BEEF
        LBNE    FAIL
        LDAA    $0100
        CMPA    #$EF
        LBNE    FAIL
        LDS     #$1234
        STS     $50
        LDS     #STACK
        LDX     $50
        CPX     #$1234
        LBNE    FAIL
        LDX     #PGX1           page-crossing branches (see PGX1 near $FDF8)
        JMP     0,X
PGXRET

***********************************************************************
* STAGE 7 - JSR ext/idx, BSR, RTS and their stacked return addresses
***********************************************************************
        LDAA    #$07
        JSR     SETSTG
        CLRB
        JSR     SUBX
RET1    CPX     #RET1
        LBNE    FAIL
        LDX     #SUBX
        JSR     0,X
RET2    CPX     #RET2
        LBNE    FAIL
        BSR     SUBX
RET3    CPX     #RET3
        LBNE    FAIL
        CMPB    #3
        LBNE    FAIL
        BRA     STG8
SUBX    INCB
        TSX
        LDX     0,X             X = return address
        RTS

***********************************************************************
* STAGE 8 - SWI / RTI through the RAM vector
***********************************************************************
STG8    LDAA    #$08
        JSR     SETSTG
        LDX     #PSWI
        STX     SWIV
        LDAB    #$34
        LDX     #$5678
        LDAA    #$D5
        TAP
        LDAA    #$12            CC now $D1 (I, C)
        SWI
SWIRET  PSHA
        TPA
        CMPA    #$D1
        LBNE    FAIL
        PULA
        CMPA    #$13            handler incremented the stacked A
        LBNE    FAIL
        CMPB    #$34
        LBNE    FAIL
        CPX     #$5678
        LBNE    FAIL
        LDX     #BREAK
        STX     SWIV
        BRA     STG9
PSWI    TPA
        BITA    #$10            I must be set inside the handler
        LBEQ    FAIL
        TSX
        LDAA    0,X
        CMPA    #$D1            stacked CC
        LBNE    FAIL
        LDX     5,X
        CPX     #SWIRET         stacked PC
        LBNE    FAIL
        TSX
        INC     2,X
        RTI

***********************************************************************
* STAGE 9 - serial link to the ESP32 (not fatal: no ESP32 = no monitor I/O)
***********************************************************************
STG9    LDAA    #$09
        JSR     SETSTG
        LDAA    #ENQ
        JSR     OUTCHT
        BCS     S9NO
        JSR     INCHT
        BCS     S9NO
        CMPA    #ACK
        BNE     S9NO
        LDAA    #1
        STAA    SEROK
S9NO

***********************************************************************
* STAGE A - IRQ via the ESP32 (only if the link works)
***********************************************************************
        LDAA    #$0A
        JSR     SETSTG
        TST     SEROK
        BEQ     POSTOK
        CLR     IRQFLG
        LDX     #PIRQ
        STX     IRQV
        LDAA    #BEL
        JSR     OUTCH
        CLI
        LDX     #0
SA1     TST     IRQFLG
        BNE     SA2
        DEX
        BNE     SA1
        SEI
        LDX     #IRQDEF
        STX     IRQV
        LDX     #MIRQ
        JSR     PSTR
        LDAA    #$EA
        STAA    DISP            leave EA showing, monitor still runs
        BRA     MONINI
SA2     SEI
        LDX     #IRQDEF
        STX     IRQV
        BRA     POSTOK
PIRQ    INC     IRQFLG
        LDAA    #DC1
        JSR     OUTCH           ESP32 releases IRQ~
        TSX
        LDAA    0,X
        ORAA    #$10            return with I set
        STAA    0,X
        RTI

POSTOK  LDAA    #$FF
        STAA    DISP
MONINI  TST     SEROK
        BNE     MON0
        BRA     *               no serial link: nothing more to do
MON0    LDX     #BANNER
        JSR     PSTR

***********************************************************************
* MONITOR
*   L          load S-records (S1 data, S9 end/start address); the display
*              shows each record's high address byte, EE on a bad record,
*              FF when the S9 record arrives
*   G aaaa     call aaaa (RTS returns here); G<CR> uses the S9 address
*   M aaaa     examine/deposit: hh = store, space = next, CR = done
*   D aaaa     dump 128 bytes
*   R          registers saved by the last SWI/NMI break
*   C          continue after a break (RTI; edit REGS at $7FA8 with M first)
*   ?          help
***********************************************************************
MON     LDS     #STACK
        LDAA    #1
        STAA    ECHO
        LDX     #PROMPT
        JSR     PSTR
MONK    JSR     INCH
        CMPA    #LF
        BEQ     MONK            ignore LF (CR LF line ends)
        TST     ECHO
        BEQ     MONK1
        JSR     OUTCH
MONK1   CMPA    #'?'
        BEQ     CHELP
        ANDA    #$DF            upper case
        CMPA    #'L'
        LBEQ    CLOAD
        CMPA    #'G'
        BEQ     CGO
        CMPA    #'M'
        BEQ     CMEM
        CMPA    #'D'
        LBEQ    CDUMP
        CMPA    #'R'
        LBEQ    CREGS
        CMPA    #'C'
        LBEQ    CCONT
        CMPA    #CR&$DF
        BEQ     MON
        LDAA    #'?'
        JSR     OUTCH
        BRA     MON
CHELP   LDX     #HELP
        JSR     PSTR
        BRA     MON

CGO     JSR     INCHX
        CMPA    #CR
        BEQ     CGO1
        CMPA    #' '
        BEQ     CGO
        JSR     GADRA
        BCS     CERR
        BRA     CGO2
CGO1    LDX     GOADR
CGO2    JSR     CRLF
        LDS     #USTACK         user stack is separate so R/C after a break work
        JSR     0,X
        JMP     MON

CERR    LDAA    #'?'
        JSR     OUTCH
        LBRA    MON

CMEM    JSR     GETADR
        BCS     CERR
ME1     STX     ADDR
        JSR     CRLF
        JSR     OUTADR
        JSR     SPACE
        LDX     ADDR
        LDAA    0,X
        JSR     OUTHEX
        JSR     SPACE
        JSR     INCHX
        CMPA    #' '
        BEQ     ME2
        JSR     GBYTEA
        LBCS    MON
        LDX     ADDR
        STAA    0,X
ME2     LDX     ADDR
        INX
        BRA     ME1

CDUMP   JSR     GETADR
        BCS     CERR
        LDAA    #8
        STAA    COUNT
DU1     STX     ADDR
        JSR     CRLF
        JSR     OUTADR
        LDAB    #16
DU2     JSR     SPACE
        LDAA    0,X
        JSR     OUTHEX
        INX
        DECB
        BNE     DU2
        DEC     COUNT
        BNE     DU1
        JMP     MON

CREGS   JSR     SHOWRG
        JMP     MON

CCONT   LDX     SAVSP           (M on $7FA8-$7FAE edits the registers first)
        LBEQ    CERR
        LDAA    REGS+0
        STAA    1,X
        LDAA    REGS+1
        STAA    2,X
        LDAA    REGS+2
        STAA    3,X
        LDAA    REGS+3
        STAA    4,X
        LDAA    REGS+4
        STAA    5,X
        LDAA    REGS+5
        STAA    6,X
        LDAA    REGS+6
        STAA    7,X
        TXS                     SP = SAVSP - 1
        INS                     SP = SAVSP
        RTI

* ---- S-record loader ---------------------------------------------------
CLOAD   CLR     ECHO
        CLR     ERRCNT
LD0     JSR     INCH
        CMPA    #'S'
        BNE     LD0
        JSR     INCH
        CMPA    #'1'
        BEQ     LD1
        CMPA    #'9'
        BEQ     LD9
        BRA     LD0             S0/S5 etc are skipped
LD1     CLR     CKSUM
        JSR     GETBC
        BCS     LDBAD
        SUBA    #3
        STAA    COUNT
        JSR     GETBC
        BCS     LDBAD
        STAA    ADDR
        STAA    DISP            load progress: display shows the record's high address byte
        JSR     GETBC
        BCS     LDBAD
        STAA    ADDR+1
        LDX     ADDR
LDL     TST     COUNT
        BEQ     LDCK
        JSR     GETBC
        BCS     LDBAD
        STAA    0,X
        CMPA    0,X             read back (catches ROM / missing RAM)
        BNE     LDBAD
        INX
        DEC     COUNT
        BRA     LDL
LDCK    JSR     GETBC
        BCS     LDBAD
        LDAA    CKSUM
        CMPA    #$FF
        BNE     LDBAD
        LDAA    #'.'
        JSR     OUTCH
        BRA     LD0
LDBAD   INC     ERRCNT
        LDAA    #$EE            bad record: display EE until the next good one
        STAA    DISP
        LDAA    #'?'
        JSR     OUTCH
        BRA     LD0
LD9     CLR     CKSUM
        JSR     GETBC
        JSR     GETBC
        STAA    GOADR
        JSR     GETBC
        STAA    GOADR+1
        JSR     GETBC
        LDAA    #$FF            load finished
        STAA    DISP
        LDX     #MLOADED
        JSR     PSTR
        LDAA    ERRCNT
        JSR     OUTHEX
        LDX     #MSTART
        JSR     PSTR
        LDAA    GOADR
        JSR     OUTHEX
        LDAA    GOADR+1
        JSR     OUTHEX
        JMP     MON

* byte + running checksum
GETBC   JSR     GETBYT
        BCS     GBC9
        PSHA
        ADDA    CKSUM
        STAA    CKSUM
        PULA
        CLC
GBC9    RTS

***********************************************************************
* BREAK - default SWI and NMI handler: save SP, show registers, monitor
***********************************************************************
BREAK   STS     SAVSP
        TSX                     X -> frame (CC at 0,X)
        LDAA    0,X
        STAA    REGS+0
        LDAA    1,X
        STAA    REGS+1
        LDAA    2,X
        STAA    REGS+2
        LDAA    3,X
        STAA    REGS+3
        LDAA    4,X
        STAA    REGS+4
        LDAA    5,X
        STAA    REGS+5
        LDAA    6,X
        STAA    REGS+6
        LDS     #STACK
        LDX     #MBRK
        JSR     PSTR
        JSR     SHOWRG
        JMP     MON

* frame at SAVSP+1: CC B A XH XL PCH PCL
SHOWRG  LDX     SAVSP
        BNE     SR1
        LDX     #MNOBRK
        JMP     PSTR
SR1     LDX     #MREGS
        JSR     PSTR
        LDX     #REGS
        LDAA    0,X             CC
        JSR     OUTHSP
        LDAA    1,X             B
        JSR     OUTHSP
        LDAA    2,X             A
        JSR     OUTHSP
        LDAA    3,X             X
        JSR     OUTHEX
        LDAA    4,X
        JSR     OUTHSP
        LDAA    5,X             PC
        JSR     OUTHEX
        LDAA    6,X
        JSR     OUTHSP
        LDX     SAVSP           SP before the break = SAVSP + 7
        LDAB    #7
SR2     INX
        DECB
        BNE     SR2
        STX     TMP2
        LDAA    TMP2
        JSR     OUTHEX
        LDAA    TMP2+1
        JMP     OUTHEX

***********************************************************************
* POST support
***********************************************************************
SETSTG  STAA    DISP
        STAA    STAGE
        RTS

* failure in stage 3+ : display En, report on serial (best effort), stop
FAIL    LDAA    STAGE
        ORAA    #$E0
        STAA    DISP
        LDX     #MFAIL
FA1     LDAA    0,X
        BEQ     FA2
        JSR     OUTCHT
        INX
        BRA     FA1
FA2     LDAA    STAGE
        ORAA    #$E0
        STAA    TMP
        LSRA
        LSRA
        LSRA
        LSRA
        JSR     HEXASC
        JSR     OUTCHT
        LDAA    TMP
        JSR     HEXASC
        JSR     OUTCHT
        BRA     *

***********************************************************************
* serial I/O
***********************************************************************
OUTCH   PSHB
OC1     LDAB    SSTAT
        BITB    #$02
        BEQ     OC1
        STAA    SDATA
        PULB
        RTS

* OUTCH with timeout: C=1 if the transmitter never became ready
OUTCHT  STX     TMP2
        LDX     #0
OT1     PSHA
        LDAA    SSTAT
        BITA    #$02
        PULA
        BNE     OT2
        DEX
        BNE     OT1
        LDX     TMP2
        SEC
        RTS
OT2     STAA    SDATA
        LDX     TMP2
        CLC
        RTS

INCH    LDAA    SSTAT
        BITA    #$01
        BEQ     INCH
        LDAA    SDATA
        RTS

* INCH with timeout (about 65536 polls): C=1 on timeout
INCHT   LDX     #0
IT1     LDAA    SSTAT
        BITA    #$01
        BNE     IT2
        DEX
        BNE     IT1
        SEC
        RTS
IT2     LDAA    SDATA
        CLC
        RTS

INCHX   BSR     INCH            input, echoed when ECHO <> 0
        TST     ECHO
        BEQ     IX9
        JSR     OUTCH
IX9     RTS

PSTR    LDAA    0,X
        BEQ     PS9
        JSR     OUTCH
        INX
        BRA     PSTR
PS9     RTS

CRLF    LDAA    #CR
        JSR     OUTCH
        LDAA    #LF
        JMP     OUTCH

SPACE   LDAA    #' '
        JMP     OUTCH

OUTHSP  JSR     OUTHEX
        BRA     SPACE

OUTADR  LDAA    ADDR
        JSR     OUTHEX
        LDAA    ADDR+1

OUTHEX  PSHA
        LSRA
        LSRA
        LSRA
        LSRA
        BSR     HEXASC
        JSR     OUTCH
        PULA
        BSR     HEXASC
        JMP     OUTCH

HEXASC  ANDA    #$0F
        ADDA    #'0'
        CMPA    #'9'+1
        BCS     HA9
        ADDA    #7
HA9     RTS

* hex input: C=1 if the character is not a hex digit
GETNIB  JSR     INCHX
GNIBA   SUBA    #'0'
        BCS     GN8
        CMPA    #10
        BCS     GN9
        CMPA    #$31            lower case a-f
        BCS     GN1
        SUBA    #$20
GN1     SUBA    #7
        CMPA    #10
        BCS     GN8
        CMPA    #16
        BCC     GN8
GN9     CLC
        RTS
GN8     SEC
        RTS

GETBYT  JSR     INCHX
GBYTEA  JSR     GNIBA
        BCS     GB9
        ASLA
        ASLA
        ASLA
        ASLA
        STAA    TMP
        JSR     GETNIB
        BCS     GB9
        ORAA    TMP
        CLC
GB9     RTS

* 4 hex digits -> X (skips leading spaces), C=1 on error
GETADR  JSR     INCHX
        CMPA    #' '
        BEQ     GETADR
GADRA   JSR     GBYTEA
        BCS     GA9
        STAA    ADDR
        JSR     GETBYT
        BCS     GA9
        STAA    ADDR+1
        LDX     ADDR
        CLC
GA9     RTS

***********************************************************************
* interrupt entry: jump through the RAM vectors (registers already stacked)
***********************************************************************
IRQENT  LDX     IRQV
        JMP     0,X
SWIENT  LDX     SWIV
        JMP     0,X
NMIENT  LDX     NMIV
        JMP     0,X
IRQDEF  RTI

***********************************************************************
* strings
***********************************************************************
BANNER  FCB     CR,LF
        FCC     "6800 DISCRETE CPU - MONITOR 1.0  (? = help)"
        FCB     0
PROMPT  FCB     CR,LF,'>',0
HELP    FCB     CR,LF
        FCC     "L load S19   G aaaa go   M aaaa mem   D aaaa dump"
        FCB     CR,LF
        FCC     "R regs   C continue"
        FCB     0
MBRK    FCB     CR,LF
        FCC     "BREAK"
        FCB     0
MREGS   FCB     CR,LF
        FCC     "CC B  A  X    PC   SP"
        FCB     CR,LF,0
MNOBRK  FCB     CR,LF
        FCC     "NO BREAK YET"
        FCB     0
MLOADED FCB     CR,LF
        FCC     "LOADED, ERRORS="
        FCB     0
MSTART  FCC     " START="
        FCB     0
MIRQ    FCB     CR,LF
        FCC     "POST: IRQ TEST FAILED"
        FCB     0
MFAIL   FCB     CR,LF
        FCC     "POST FAIL "
        FCB     0

***********************************************************************
* generated tables (branch masks, ALU known answers)
***********************************************************************
        INCLUDE "posttab.inc"

***********************************************************************
* page-crossing branches, placed so both branches cross a page edge
***********************************************************************
        ORG     $FDF8
PGX1    BRA     PGX2            $FDF8 -> $FE0A  forward across $FE00
PGX3    JMP     PGXRET
        ORG     $FE0A
PGX2    BRA     PGX3            $FE0A -> $FDFA  backward across $FE00

***********************************************************************
* vectors
***********************************************************************
        ORG     $FFF8
        FDB     IRQENT
        FDB     SWIENT
        FDB     NMIENT
        FDB     RESET
        END
