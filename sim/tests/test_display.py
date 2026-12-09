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


def test_board_shows_the_hex_font():
    """Rev 02 PLD (D-15 fixed): through the board's GAL -> resistor -> SA56-11 wiring, every
    nibble lights exactly the segments of the PLD's TABLE, and DP (pin 12) stays dark."""
    pins, field, table = pld_table()
    d = Display()
    for nib, val in table.items():
        want = {name[1] for bit, name in enumerate(reversed(field)) if (val >> bit) & 1}
        assert d.digit(nib) == want, hex(nib)
    assert pins == {'d0': 2, 'd1': 3, 'd2': 4, 'd3': 5, 'sa': 19, 'sb': 18, 'sc': 17,
                    'sd': 16, 'se': 15, 'sf': 14, 'sg': 13}


def test_jedec_checksums():
    """Fuse checksum (*C) and transmission checksum (after ETX) are valid as stored."""
    from sim6800 import paths
    raw = open(paths.HEXSEG_JED, 'rb').read()
    etx = raw.index(b'\x03')
    assert int(raw[etx + 1:etx + 5], 16) == sum(raw[raw.index(b'\x02'):etx + 1]) & 0xFFFF
    fuses = __import__('sim6800.core.display', fromlist=['parse_jedec']).parse_jedec()
    by = bytearray((len(fuses) + 7) // 8)
    for i, b in enumerate(fuses):
        by[i // 8] |= b << (i % 8)
    assert int(re.search(rb'\*C([0-9A-F]{4})', raw).group(1), 16) == sum(by) & 0xFFFF


def test_render():
    from sim6800.core.display import render
    d = Display()
    d.write(0x42)
    d.write(0x42)
    d.write(0x08)
    assert render(d) == [' _    _ ', '| |  |_|', '|_|  |_| ']
    assert d.history == [0x42, 0x08]


def test_latch_and_j13():
    d = Display()
    assert d.j13 is None and d.digits() == {'LED1': None, 'LED2': None}
    d.write(0x3A)
    assert d.j13 == 0x3A
    assert d.digits()['LED1'] == d.digit(0xA) and d.digits()['LED2'] == d.digit(0x3)
