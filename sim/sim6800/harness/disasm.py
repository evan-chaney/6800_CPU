"""One-instruction 6800 disassembler over the shared opcode table (m6800.OPCODES)."""
import importlib
import sys

from .. import paths


def _m6800():
    if paths.UCODE_DIR not in sys.path:
        sys.path.insert(0, paths.UCODE_DIR)
    return importlib.import_module('m6800')


def opcode_info(op):
    """(mnemonic, mode) or None for an undocumented opcode."""
    return _m6800().OPCODES.get(op)


def disasm(read, pc):
    """Return (text, length). ``read(addr)`` gives a byte."""
    m = _m6800()
    op = read(pc)
    info = m.OPCODES.get(op)
    if info is None:
        return f'FCB ${op:02X}  ; undocumented', 1
    mn, mode = info
    n = m.SIZE[mode]
    b1 = read((pc + 1) & 0xFFFF)
    b2 = read((pc + 2) & 0xFFFF)
    if mode == 'INH':
        return mn, 1
    if mode == 'IMM':
        return f'{mn} #${b1:02X}', n
    if mode == 'IMM16':
        return f'{mn} #${b1:02X}{b2:02X}', n
    if mode == 'DIR':
        return f'{mn} ${b1:02X}', n
    if mode == 'IDX':
        return f'{mn} ${b1:02X},X', n
    if mode == 'EXT':
        return f'{mn} ${b1:02X}{b2:02X}', n
    off = b1 - 256 if b1 & 0x80 else b1
    return f'{mn} ${(pc + 2 + off) & 0xFFFF:04X}', n
