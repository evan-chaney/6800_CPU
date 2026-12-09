"""Control-word decoding (bit names from ucode_gen.SIGNALS, fields from the schematic)."""
from sim6800.core.microcode import Microcode


def test_fetch_prologue(microcode):
    w0 = microcode.word(Microcode.address(0x86, 0, 0))
    assert w0.src is None and w0.src_code == 15
    assert w0.sig['MAR_LD'] and w0.mar_sel == 1 and w0.sig['PC_INC']
    assert not w0.sig['UEND'] and w0.dst is None
    w1 = microcode.word(Microcode.address(0x86, 0, 1))
    assert w1.src == 'MEM' and w1.sig['IR_LD']


def test_every_block_but_interrupt_entry_starts_with_fetch(microcode):
    ref = [microcode.word(s).raw for s in (0, 1)]
    for blk in range(256):
        if blk == 0x02:
            continue
        got = [microcode.word((blk << 5) | s).raw for s in (0, 1)]
        assert got == ref, f'block ${blk:02X}'


def test_address_folds_int_taking_into_a6():
    assert Microcode.address(0x00, 1, 3) == (0x02 << 5) | 3
    assert Microcode.address(0x3F, 0, 31) == (0x3F << 5) | 31
    assert Microcode.address(0x3D, 1, 0) == 0x3F << 5


def test_active_names_use_schematic_alias(microcode):
    for addr in range(0x2000):
        w = microcode.word(addr)
        assert 'VEC_B0' not in w.active()
