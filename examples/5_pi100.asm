* DEMO 5 - pi to 100 decimal places (Bellard's formula), printed on the serial port
* Load with L, run with G 0100.  The digits appear on the terminal as they are
* produced; the display shows the pass counter while computing, then slides the last
* two digits as they are printed.  Takes a few minutes on the real board.
*
* Reference: examples/bellard.py.  The maths is the same, but the long division is
* done one byte of the answer at a time instead of shifting the whole answer left
* once per bit, which is what makes 100 digits practical on a 6800.
*
* pi = sum over n of  (-1)^n / 2^(10n) * (  -2^5 /(4n+1)  - 1/(4n+3)  + 2^8 /(10n+1)
*        - 2^6 /(10n+3) - 2^2 /(10n+5) - 2^2 /(10n+7) + 1/(10n+9) ) / 2^6
* Every term is floor(2^(P+E)/d), kept as a fixed-point number with P fraction bits.
*
* Memory layout is big-endian (high byte first).  TOTAL and TERMBITS are TBYTES long:
* one integer byte, then P/8 fraction bytes.  TERMBITS must follow TOTAL directly so
* one index register can reach both.

SDATA   EQU     $8000
SSTAT   EQU     $8001
DISP    EQU     $8002

* ---- settings ------------------------------------------------------------
DIGITS  EQU     100             decimal places to print
GUARD   EQU     2               extra bits.  P must come out a multiple of 8
PBITS   EQU     (DIGITS*4)-(DIGITS/2)+GUARD     fraction bits (352)
TBYTES  EQU     (PBITS/8)+1     bytes in TOTAL and TERMBITS (45)

        ORG     $0100

START   CLRA
        STAA    N_ODD
        STAA    PASS
* TOTAL = 0
        LDX     #TOTAL
CLRT    CLR     0,X
        INX
        CPX     #TOTAL+TBYTES
        BNE     CLRT
* LIM = P + base, with base = 0
        LDAA    #HI(PBITS)
        STAA    LIM
        LDAA    #LO(PBITS)
        STAA    LIM+1
* d4 = 4n+1 and d10 = 10n+1, with n = 0
        CLRA
        STAA    D4
        STAA    D10
        INCA
        STAA    D4+1
        STAA    D10+1

* ---- one pass of the formula (n = 0, 1, 2 ...) ------------------------------
* Stop when P + base + 2 < 0: every later term is zero.
PASSLP  LDAB    LIM+1
        ADDB    #2
        LDAA    LIM
        ADCA    #0
        LBMI    DIGITS_OUT
        LDAA    PASS
        STAA    DISP
        LDX     #ROWS
        STX     ROWP
        LDAA    #7
        STAA    ROWCNT

* d = d4 or d10, plus the row's offset
ROWLP   LDX     ROWP
        LDAA    0,X
        BNE     USE10
        LDAA    D4
        LDAB    D4+1
        BRA     ADDDD
USE10   LDAA    D10
        LDAB    D10+1
ADDDD   ADDB    1,X
        ADCA    #0
        STAA    DDIV
        STAB    DDIV+1
* count = LIM + E, where E is a signed byte.  Negative: the term is 0, skip the row.
        LDAB    2,X
        CLRA
        TSTB
        BPL     EPOS
        COMA
EPOS    ADDB    LIM+1
        ADCA    LIM
        BMI     ROWNXT
        STAA    CNT
        STAB    CNT+1
        LDAA    3,X
        STAA    SG
        JSR     TERM
        JSR     ACCUM
ROWNXT  LDX     ROWP
        INX
        INX
        INX
        INX
        STX     ROWP
        DEC     ROWCNT
        LBNE    ROWLP

* next pass: d4 += 4, d10 += 10, base -= 10, n_odd toggles
        LDAB    D4+1
        ADDB    #4
        STAB    D4+1
        LDAA    D4
        ADCA    #0
        STAA    D4
        LDAB    D10+1
        ADDB    #10
        STAB    D10+1
        LDAA    D10
        ADCA    #0
        STAA    D10
        LDAB    LIM+1
        SUBB    #10
        STAB    LIM+1
        LDAA    LIM
        SBCA    #0
        STAA    LIM
        LDAA    N_ODD
        EORA    #1
        STAA    N_ODD
        INC     PASS
        JMP     PASSLP

* ---- print TOTAL as decimal -----------------------------------------------------
* Integer part is the first byte.  Each decimal digit is the carry out of
* multiplying the fraction by 10 (as x*8 + x*2), one byte at a time from the right.
DIGITS_OUT
        LDAA    TOTAL
        ADDA    #$30
        JSR     PUTC
        LDAA    #'.'
        JSR     PUTC
        LDAA    #DIGITS
        STAA    DCNT
        CLR     DPAIR

DIGLP   CLR     CIN
        LDX     #TOTAL+TBYTES-1
DG1     LDAB    0,X
        CLRA
        ASLB
        ROLA                    x2
        STAB    TL
        STAA    TH
        ASLB
        ROLA
        ASLB
        ROLA                    x8
        ADDB    TL
        ADCA    TH              x10
        ADDB    CIN
        ADCA    #0              plus the carry from the byte to the right
        STAB    0,X
        STAA    CIN
        DEX
        CPX     #TOTAL          stop before the integer byte
        BNE     DG1
        LDAA    CIN             the digit, 0-9
        STAA    DTMP
        LDAA    DPAIR
        ASLA
        ASLA
        ASLA
        ASLA
        ORAA    DTMP
        STAA    DPAIR
        STAA    DISP
        LDAA    DTMP
        ADDA    #$30
        JSR     PUTC
        DEC     DCNT
        BNE     DIGLP
        LDAA    #$0D
        JSR     PUTC
        LDAA    #$0A
        JSR     PUTC
        RTS

* ---- TERM: TERMBITS = floor(2^count / DDIV) ---------------------------------
* In: DDIV (16 bit), CNT (16 bit, 0 or more).  Out: TERMBITS.  Clobbers A, B, X.
* Binary long division of 1 followed by count zeros.  The remainder is 16 bits
* (DDIV is a few hundred at most).  Quotient bits are collected in QACC, 8 at a time,
* and stored a whole byte at once, so the wide TERMBITS is never shifted.
TERM    LDX     #TERMBITS
TCLR    CLR     0,X
        INX
        CPX     #TERMBITS+TBYTES
        BNE     TCLR
        JSR     LOCATE
        LDAA    DDIV
        BNE     TLONG
        LDAB    DDIV+1
        CMPB    #1
        BNE     TLONG
* d = 1: the answer is just a single bit at position count
        LDAA    #1
        LDAB    BREM
        BEQ     TONE
TSH     ASLA
        DECB
        BNE     TSH
TONE    STAA    0,X
        RTS

TLONG   LDAA    CNT
        ORAA    CNT+1
        BEQ     TDONE           count = 0: 1/d = 0
        CLR     R
        LDAA    #1
        STAA    R+1
        LDAA    BREM
        BEQ     TFULL
        STAA    CNT8
        JSR     CHUNK           the leading partial byte
TFULL   LDAA    NFULL
        STAA    NCH
TF1     TST     NCH
        BEQ     TDONE
        INX                     next byte towards the least significant end
        LDAA    #8
        STAA    CNT8
        JSR     CHUNK
        DEC     NCH
        BRA     TF1
TDONE   RTS

* CNT8 steps of: r = 2r; if r >= d then r -= d and quotient bit = 1.
* The subtract tells us at once: no borrow = bit is 1.  ROL shifts in the borrow
* (the inverted bit), so QACC starts at $FF and is complemented at the end.
CHUNK   LDAA    #$FF
        STAA    QACC
CH1     ASL     R+1
        ROL     R
        LDAB    R+1
        LDAA    R
        SUBB    DDIV+1
        SBCA    DDIV
        BCS     CH2             r < d
        STAB    R+1
        STAA    R
CH2     ROL     QACC            carry still holds the borrow
        DEC     CNT8
        BNE     CH1
        COM     QACC
        LDAA    QACC
        STAA    0,X
        RTS

* LOCATE: from CNT work out NFULL = count / 8, BREM = count mod 8, and point X at
* the TERMBITS byte that holds bit "count" (byte NFULL counted from the right).
LOCATE  LDAA    CNT+1
        ANDA    #7
        STAA    BREM
        LDAA    CNT
        LDAB    CNT+1
        LSRA
        RORB
        LSRA
        RORB
        LSRA
        RORB
        STAB    NFULL
        STAB    NCH
        LDX     #TERMBITS+TBYTES-1
LC1     TST     NCH
        BEQ     LC2
        DEX
        DEC     NCH
        BRA     LC1
LC2     RTS

* ---- ACCUM: TOTAL += or -= TERMBITS ----------------------------------------------
* Subtract when the row's sign equals N_ODD (row sign 0 = minus, 1 = plus).
ACCUM   LDAA    SG
        CMPA    N_ODD
        BEQ     SUBT
        LDX     #TOTAL+TBYTES-1
        LDAB    #TBYTES
        STAB    TC
        CLC
AD1     LDAA    0,X
        ADCA    TBYTES,X
        STAA    0,X
        DEX
        DEC     TC
        BNE     AD1
        RTS
SUBT    LDX     #TOTAL+TBYTES-1
        LDAB    #TBYTES
        STAB    TC
        CLC
SB1     LDAA    0,X
        SBCA    TBYTES,X
        STAA    0,X
        DEX
        DEC     TC
        BNE     SB1
        RTS

* ---- serial out: character in A ---------------------------------------------------
PUTC    PSHB
PC1     LDAB    SSTAT
        BITB    #$02            TX empty?
        BEQ     PC1
        STAA    SDATA
        PULB
        RTS

* One row per term: which d (0 = 4n+1, 1 = 10n+1), added to d, E as a signed byte,
* and the sign (0 = minus, 1 = plus).
ROWS    FCB     0,0,$FF,0       -2^5 / (4n+1)    E = base-1
        FCB     0,2,$FA,0       -1   / (4n+3)    E = base-6
        FCB     1,0,2,1         +2^8 / (10n+1)   E = base+2
        FCB     1,2,0,0         -2^6 / (10n+3)   E = base
        FCB     1,4,$FC,0       -2^2 / (10n+5)   E = base-4
        FCB     1,6,$FC,0       -2^2 / (10n+7)   E = base-4
        FCB     1,8,$FA,1       +1   / (10n+9)   E = base-6

* ---- variables ---------------------------------------------------------------------
LIM     RMB     2               P + base (signed)
D4      RMB     2
D10     RMB     2
DDIV    RMB     2               the divisor of the current term
CNT     RMB     2               P + E of the current term
R       RMB     2               long-division remainder
N_ODD   RMB     1
SG      RMB     1
PASS    RMB     1
ROWP    RMB     2
ROWCNT  RMB     1
BREM    RMB     1
NFULL   RMB     1
NCH     RMB     1
CNT8    RMB     1
QACC    RMB     1
TC      RMB     1
TL      RMB     1
TH      RMB     1
CIN     RMB     1
DCNT    RMB     1
DPAIR   RMB     1
DTMP    RMB     1
TOTAL   RMB     TBYTES
TERMBITS RMB    TBYTES
        END     START
