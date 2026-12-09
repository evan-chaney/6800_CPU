"""Hexseg GAL evaluated from the JEDEC file, checked against the PLD source table."""
import os
import re

from sim6800 import paths
from sim6800.core.display import Display, GAL_PIN_TO_LED_PIN, LED_PIN_TO_SEGMENT


def pld_table():
    text = open(os.path.join(os.path.dirname(paths.HEXSEG_JED), 'hexseg.PLD')).read()
    pins = {m.group(2): int(m.group(1)) for m in re.finditer(r'PIN\s+(\d+)\s*=\s*!?(\w+)', text)}
    field = re.search(r'FIELD\s+seg\s*=\s*\[([^\]]+)\]', text).group(1).replace(' ', '').split(',')
    table = {int(a, 16): int(b, 16)
             for a, b in re.findall(r"'h'([0-9A-F])\s*=>\s*'h'([0-9A-F]+)", text)}
    return pins, field, table


def test_gal_matches_pld_table():
    pins, field, table = pld_table()
    d = Display()
    for nib, val in table.items():
        out = d.gal.outputs({2 + i: (nib >> i) & 1 for i in range(4)})
        for bit, name in enumerate(reversed(field)):
            want_on = (val >> bit) & 1
            assert out[pins[name]] == (0 if want_on else 1), (nib, name)   # active low


def test_board_wiring_reproduced():                     # D-15: PLD pins != board wiring
    pins, field, table = pld_table()
    d = Display()
    by_pin = {p: n for n, p in pins.items()}
    for nib, val in table.items():
        lit_pld = {by_pin[p] for p in range(12, 19)
                   if (val >> list(reversed(field)).index(by_pin[p])) & 1}
        expect = {LED_PIN_TO_SEGMENT[GAL_PIN_TO_LED_PIN[pins[s]]] for s in lit_pld}
        assert d.digit(nib) == expect
    assert d.digit(1) == {'f', 'g'}                     # '1' (b, c) lights f and g on the board


def test_latch_and_j13():
    d = Display()
    assert d.j13 is None and d.digits() == {'LED1': None, 'LED2': None}
    d.write(0x3A)
    assert d.j13 == 0x3A
    assert d.digits()['LED1'] == d.digit(0xA) and d.digits()['LED2'] == d.digit(0x3)
