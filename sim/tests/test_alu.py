from sim6800.core import alu as A


def test_add_flags():
    r = A.alu(0x7F, 0x01, 0, 0, 0)
    assert r.result == 0x80 and r.carry_raw == 0 and r.ovf == 1 and r.half == 1
    r = A.alu(0xFF, 0x01, 0, 0, 0)
    assert r.result == 0x00 and r.carry_raw == 1 and r.ovf == 0


def test_subtract_is_add_inverted_with_carry_in():
    # A - B: B inverted, carry-in 1 (cin_term 0 XOR OP_SEL_2); C flag = carry XOR 1 = borrow
    r = A.alu(0x10, 0x20, 0, 1, 0)
    assert r.result == 0xF0
    c, v = A.shifter_flags(0, 0, 0x10, r, 1, 0)
    assert c == 1 and v == 0
    r = A.alu(0x80, 0x01, 0, 1, 0)
    assert r.result == 0x7F and r.ovf == 1


def test_logic_ops_use_uninverted_b():           # D-08
    assert A.alu(0xF0, 0x3C, 1, 1, 0).result == 0x30
    assert A.alu(0xF0, 0x3C, 2, 1, 0).result == 0xFC
    assert A.alu(0xF0, 0x3C, 3, 1, 0).result == 0xCC


def test_b_mux_constants_and_sext():
    assert [A.b_mux(s, 0x80, 0x5A, 0, 0) for s in range(6)] == [0x5A, 0x5A, 0, 1, 0xFF, 0xFF]
    assert A.b_mux(5, 0x7F, 0, 0, 0) == 0


def test_daa_correction_from_bus():
    assert A.daa_correction(0x0A, 0, 0) == 0x06
    assert A.daa_correction(0xA0, 0, 0) == 0x60
    assert A.daa_correction(0x9A, 0, 0) == 0x66      # HI_EQ9 & LO_GT9
    assert A.daa_correction(0x12, 1, 0) == 0x06
    assert A.daa_correction(0x12, 0, 1) == 0x60
    assert A.daa_correction(0x99, 0, 0) == 0x00


def test_daa_carry_comes_from_adder_only():       # D-05
    # $90 + $90 = $20 with C = 1; DAA adds $60 -> $80 with no carry out
    corr = A.daa_correction(0x20, 0, 1)
    r = A.alu(0x20, corr, 0, 0, 0)
    c, _ = A.shifter_flags(0, 0, 0x20, r, 0, 1)
    assert r.result == 0x80 and c == 0


def test_branch_conditions():
    # BEQ $27: taken when Z=1 -> not-taken = Z ^ 1
    assert A.branch_not_taken(0x27, 0, 1, 0, 0) == 0
    assert A.branch_not_taken(0x27, 0, 0, 0, 0) == 1
    assert A.branch_not_taken(0x20, 0, 0, 0, 0) == 0     # BRA always
    assert A.branch_not_taken(0x21, 0, 0, 0, 0) == 1     # BRN never
    assert A.branch_not_taken(0x2D, 1, 0, 0, 0) == 0     # BLT, N^V = 1
