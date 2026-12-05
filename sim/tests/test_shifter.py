from sim6800.core import alu as A


def test_left_shift_fill():
    assert A.shifter_next(1, 0x81, 0, 0, 1) == 0x03     # ROL: C in
    assert A.shifter_next(1, 0x81, 0, 3, 1) == 0x02     # ASL: 0 in


def test_right_shift_fill():
    assert A.shifter_next(2, 0x81, 0, 1, 1) == 0xC0     # ROR: C in
    assert A.shifter_next(2, 0x81, 0, 2, 0) == 0xC0     # ASR: Q7 in
    assert A.shifter_next(2, 0x81, 0, 3, 1) == 0x40     # LSR: 0 in


def test_load_and_hold():
    assert A.shifter_next(3, 0x00, 0x5A, 0, 0) == 0x5A
    assert A.shifter_next(0, 0x33, 0x5A, 0, 0) == 0x33


def test_carry_tap_swapped():                         # D-03
    dummy = A.alu(0, 0, 0, 0, 0)
    assert A.shifter_flags(1, 0x01, 0, dummy, 0, 0)[0] == 1   # LEFT taps Q0
    assert A.shifter_flags(2, 0x80, 0, dummy, 0, 0)[0] == 1   # RIGHT taps Q7


def test_shift_v_uses_stored_c():                     # D-04
    dummy = A.alu(0, 0, 0, 0, 0)
    assert A.shifter_flags(2, 0, 0x80, dummy, 0, 0)[1] == 1
    assert A.shifter_flags(2, 0, 0x80, dummy, 0, 1)[1] == 0
