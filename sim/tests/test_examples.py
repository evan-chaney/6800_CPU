"""The programs in examples/ (RAM programs started with the monitor's G command), in lockstep
with the reference, and what they put on the display and the serial port."""
import os

import pytest

from conftest import needs_reference
from sim6800 import paths
from sim6800.harness.lockstep import Lockstep, go_start, load_program

EX = os.path.join(paths.REPO, 'examples')


def run(name, defines=None, n=20000, nmi=()):
    ls = Lockstep(load_program(os.path.join(EX, name), defines), reset='ideal',
                  rom=paths.BOOT_BIN, start=go_start(0x100), max_instr=n, nmi=list(nmi))
    res = ls.run()
    assert res.ok, res.report
    return ls.m


@needs_reference
def test_count_shows_bcd_00_to_99_and_wraps():
    m = run('1_count.asm', {'DELAY': 1}, n=3000)
    h = m.mem.display.history
    assert h[:101] == [int(str(i % 100), 16) for i in range(101)]


@needs_reference
def test_fibonacci_prints_decimal_and_shows_low_byte():
    m = run('2_fibonacci.asm', {'DELAY': 1}, n=200000)
    fib = [1, 1]
    while fib[-1] + fib[-2] <= 0xFFFF:
        fib.append(fib[-1] + fib[-2])
    text = bytes(m.mem.tx_log).decode()
    assert text.split('\r\n')[:len(fib)] == [str(f) for f in fib]
    lows = []
    for f in fib:                                  # the display drops consecutive repeats
        if not lows or lows[-1] != f & 0xFF:
            lows.append(f & 0xFF)
    assert m.mem.display.history[:len(lows)] == lows
    assert m.pc != 0x100                           # returned (RTS) to the monitor


@needs_reference
def test_button_counts_ten_nmis_in_bcd():
    m = run('3_button.asm', n=25000, nmi=range(2000, 22000, 2000))
    assert m.mem.display.history == [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
                                     0x09, 0x10]
    text = bytes(m.mem.tx_log).decode()
    assert text.count('INTERRUPT!') == 10 and 'DONE' in text


def test_s19_files_match_the_sources():
    from sim6800.loaders.asm import assemble
    for name in ('1_count', '2_fibonacci', '3_button'):
        want = open(os.path.join(EX, name + '.s19')).read()
        assert assemble(os.path.join(EX, name + '.asm')).srec() == want, name
