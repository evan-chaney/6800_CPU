"""Combinational ALU blocks: B-mux, DAA correction, adder/logic unit, flag sources.

All functions are pure; the machine calls them once per bus phase.
"""
from collections import namedtuple

AluOut = namedtuple('AluOut', 'result sum carry_raw half ovf b_raw b_adder cin')


def daa_correction(bus, h, c):
    """DAA correction constant from the bus value and the H/C flags.

    Sheet /ALU/ALU_shift_rotate/DAA_Corrections (U77, U83, U89):
      LO_GT9 = D3 & (D1 | D2); HI_GT9 = D7 & (D5 | D6); HI_EQ9 = D7 & !D6 & !D5 & D4
      LO_CORR = LO_GT9 | H;   HI_CORR = C | HI_GT9 | (HI_EQ9 & LO_GT9)
    The inputs are the *data bus* (whatever drives it), not register A (SURVEY.md section 4).
    """
    d = [(bus >> i) & 1 for i in range(8)]
    lo_gt9 = d[3] & (d[1] | d[2])
    hi_gt9 = d[7] & (d[5] | d[6])
    hi_eq9 = d[7] & (1 - d[6]) & (1 - d[5]) & d[4]
    lo = lo_gt9 | h
    hi = c | hi_gt9 | (hi_eq9 & lo_gt9)
    return (0x06 if lo else 0) | (0x60 if hi else 0)


def b_mux(b_sel, bus, temp, h, c):
    """B operand before the OP_SEL_2 inversion.

    /ALU/ALU_shift_rotate U85-U88 ('153; S1 = B_SEL_2, S0 = B_SEL_1, B_SEL_0 within a pair):
      000/001 TEMP (REG_TEMP_1), 010 $00, 011 $01, 100 $FF,
      101 SEXT = $FF if DATA_7 else $00 (U90D taps ALU_N = DATA_7), 110/111 DAA correction.
    """
    if b_sel <= 1:
        return temp
    if b_sel == 2:
        return 0x00
    if b_sel == 3:
        return 0x01
    if b_sel == 4:
        return 0xFF
    if b_sel == 5:
        return 0xFF if bus & 0x80 else 0x00
    return daa_correction(bus, h, c)


def alu(bus, b_raw, op, inv, cin_term):
    """Adder and logic unit (/ALU).

    * Adder: two 74HCT283 (U_ALU_1 low nibble, U_ALU_2 high). A = data bus,
      B = B-mux XOR OP_SEL_2 (U23, U35).
    * Carry-in C_IN0 = cin_term XOR OP_SEL_2 (U59A); cin_term = (ALU_CIN & CCR_C) |
      (EA_HI & EA_CARRY) is formed by the caller (U58A, U68D, U57D).
    * Logic ops AND/OR/XOR (U19, U21, U38/U40) use the UN-inverted B (D-08).
    * Result mux U36/U39/U41/U42: 0 = SUM, 1 = AND, 2 = OR, 3 = XOR.
    * half = raw carry out of bit 3 (ALU_H); ovf = (A7^S7)&(B'7^S7) (U59C/D, U91A);
      carry_raw = adder carry-out (CARRY_OUT, U_ALU_2 C4), before the U101C XOR.
    """
    b_add = b_raw ^ (0xFF if inv else 0)
    cin = int(bool(cin_term)) ^ int(bool(inv))
    total = bus + b_add + cin
    s = total & 0xFF
    carry = total >> 8
    half = ((bus & 0xF) + (b_add & 0xF) + cin) >> 4
    ovf = (((bus ^ s) & (b_add ^ s)) >> 7) & 1
    if op == 0:
        res = s
    elif op == 1:
        res = bus & b_raw
    elif op == 2:
        res = bus | b_raw
    else:
        res = bus ^ b_raw
    return AluOut(res, s, carry, half, ovf, b_raw, b_add, cin)


def shifter_flags(mode, q, bus, a, inv, ccr_c):
    """ALU_C (U9A) and ALU_V (U9B), selected by the '299 mode (S1:S0).

    /ALU/ALU_shift_rotate:
      mode 0 HOLD / 3 LOAD: ALU_C = adder carry XOR OP_SEL_2 (U101C), ALU_V = adder overflow
      mode 1 (toward Q7, 6800 left):  ALU_C = Q0 (U7 pin 8)   <- D-03
      mode 2 (toward Q0, 6800 right): ALU_C = Q7 (U7 pin 17)  <- D-03
      modes 1/2: ALU_V = DATA_7 XOR stored CCR_C (U59B)       <- D-04
    """
    if mode in (0, 3):
        return a.carry_raw ^ int(bool(inv)), a.ovf
    v = ((bus >> 7) & 1) ^ int(bool(ccr_c))
    if mode == 1:
        return q & 1, v
    return (q >> 7) & 1, v


def shifter_next(mode, q, bus, sh_src, ccr_c):
    """'299 state after CLOCK rising (U7, CP = CLOCK, MR tied high).

    mode 1: shift toward Q7, Q0 <- DS0 (U8A: SRC 0 -> CCR_C, else 0)
    mode 2: shift toward Q0, Q7 <- DS7 (U8B: SRC 1 -> CCR_C, SRC 2 -> Q7, else 0)
    mode 3: parallel load from the bus.
    """
    if mode == 0:
        return q
    if mode == 3:
        return bus
    if mode == 1:
        ds0 = int(bool(ccr_c)) if sh_src == 0 else 0
        return ((q << 1) & 0xFE) | ds0
    if sh_src == 1:
        ds7 = int(bool(ccr_c))
    elif sh_src == 2:
        ds7 = (q >> 7) & 1
    else:
        ds7 = 0
    return (q >> 1) | (ds7 << 7)


def branch_not_taken(ir, n, z, v, c):
    """BRANCH_NOT_TAKEN (/registers/reg_PC): U100 '151 with S2..S0 = IR3..IR1,
    I0 = 0, I1 = C|Z, I2 = C, I3 = Z, I4 = V, I5 = N, I6 = N^V, I7 = Z|(N^V); then XOR IR0
    (U101B)."""
    sel = (ir >> 1) & 7
    vals = (0, c | z, c, z, v, n, n ^ v, z | (n ^ v))
    return vals[sel] ^ (ir & 1)
