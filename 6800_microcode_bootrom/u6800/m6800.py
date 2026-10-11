"""Motorola 6800 opcode table (197 opcodes). Shared by the microcode generator,
the assembler and the simulators."""
INH, IMM, IMM16, DIR, IDX, EXT, REL = 'INH', 'IMM', 'IMM16', 'DIR', 'IDX', 'EXT', 'REL'
SIZE = {INH: 1, IMM: 2, IMM16: 3, DIR: 2, IDX: 2, EXT: 3, REL: 2}
OPCODES = {}          # opcode -> (mnemonic, mode)

def _add(op, mn, mode):
    assert op not in OPCODES, hex(op)
    OPCODES[op] = (mn, mode)

for op, mn in {0x01: 'NOP', 0x06: 'TAP', 0x07: 'TPA', 0x08: 'INX', 0x09: 'DEX', 0x0A: 'CLV',
               0x0B: 'SEV', 0x0C: 'CLC', 0x0D: 'SEC', 0x0E: 'CLI', 0x0F: 'SEI', 0x10: 'SBA',
               0x11: 'CBA', 0x16: 'TAB', 0x17: 'TBA', 0x19: 'DAA', 0x1B: 'ABA', 0x30: 'TSX',
               0x31: 'INS', 0x32: 'PULA', 0x33: 'PULB', 0x34: 'DES', 0x35: 'TXS', 0x36: 'PSHA',
               0x37: 'PSHB', 0x39: 'RTS', 0x3B: 'RTI', 0x3E: 'WAI', 0x3F: 'SWI'}.items():
    _add(op, mn, INH)
for op, mn in {0x20: 'BRA', 0x22: 'BHI', 0x23: 'BLS', 0x24: 'BCC', 0x25: 'BCS', 0x26: 'BNE',
               0x27: 'BEQ', 0x28: 'BVC', 0x29: 'BVS', 0x2A: 'BPL', 0x2B: 'BMI', 0x2C: 'BGE',
               0x2D: 'BLT', 0x2E: 'BGT', 0x2F: 'BLE', 0x8D: 'BSR'}.items():
    _add(op, mn, REL)
RMW = {0x0: 'NEG', 0x3: 'COM', 0x4: 'LSR', 0x6: 'ROR', 0x7: 'ASR', 0x8: 'ASL', 0x9: 'ROL',
       0xA: 'DEC', 0xC: 'INC', 0xD: 'TST', 0xF: 'CLR'}
for lo, mn in RMW.items():
    _add(0x40 | lo, mn + 'A', INH); _add(0x50 | lo, mn + 'B', INH)
    _add(0x60 | lo, mn, IDX);       _add(0x70 | lo, mn, EXT)
_add(0x6E, 'JMP', IDX); _add(0x7E, 'JMP', EXT)
ALU8 = {0x0: 'SUB', 0x1: 'CMP', 0x2: 'SBC', 0x4: 'AND', 0x5: 'BIT', 0x6: 'LDA', 0x7: 'STA',
        0x8: 'EOR', 0x9: 'ADC', 0xA: 'ORA', 0xB: 'ADD'}
for base, acc in ((0x80, 'A'), (0xC0, 'B')):
    for i, mode in enumerate((IMM, DIR, IDX, EXT)):
        for lo, mn in ALU8.items():
            if mn == 'STA' and mode == IMM:
                continue
            _add(base + i * 16 + lo, mn + acc, mode)
for mn, ops in {'CPX': (0x8C, 0x9C, 0xAC, 0xBC), 'LDS': (0x8E, 0x9E, 0xAE, 0xBE),
                'LDX': (0xCE, 0xDE, 0xEE, 0xFE)}.items():
    for op, mode in zip(ops, (IMM16, DIR, IDX, EXT)):
        _add(op, mn, mode)
for mn, ops in {'STS': (0x9F, 0xAF, 0xBF), 'STX': (0xDF, 0xEF, 0xFF)}.items():
    for op, mode in zip(ops, (DIR, IDX, EXT)):
        _add(op, mn, mode)
_add(0xAD, 'JSR', IDX); _add(0xBD, 'JSR', EXT)
assert len(OPCODES) == 197, len(OPCODES)

# mnemonic -> {mode: opcode}
BY_MNEMONIC = {}
for _op, (_mn, _mode) in OPCODES.items():
    BY_MNEMONIC.setdefault(_mn, {})[_mode] = _op
