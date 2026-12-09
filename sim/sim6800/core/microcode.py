"""Microcode ROMs and control-word decoding.

Sources of truth:
* The burned bytes: the six ROM images ``6800_microcode_bootrom/u6800/out/ucode_rom0..5.bin``
  (or any other set of six 8 KiB images, for trying microcode variants).
* Bit names, positions and polarity: ``ucode_gen.SIGNALS`` (imported, never copied).

Everything else here is the *schematic's* decoding of those bits (sim/SURVEY.md section 2),
not the generator's code tables. Sheet ``/microcode``: ROM_0..ROM_5 (AT28C64B), address =
``(IR | INT_TAKING << 1) << 5 | step`` (/microcode/microcode_sequencer U56/U67, U57C).
"""
import importlib
import os
import sys

from .. import paths

NROMS = 6
ROM_SIZE = 0x2000


def load_signals(ucode_dir=paths.UCODE_DIR):
    """Import ``ucode_gen`` and return its SIGNALS table as {name: (rom, bit, active_low)}.

    ``ucode_gen`` has no import side effects (its ``main()`` is guarded)."""
    if ucode_dir not in sys.path:
        sys.path.insert(0, ucode_dir)
    ug = importlib.import_module('ucode_gen')
    return {name: (rom, bit, bool(al)) for name, rom, bit, al, _reg in ug.SIGNALS}


# ---- schematic decode tables (SURVEY.md section 2) ------------------------------------
# Bus source: U26 group enables + U52/U53 '139 halves; code = SRC_3..SRC_0.
SRC_NAMES = {0: 'A', 1: 'PC', 2: 'B', 3: 'SP', 4: 'X', 5: 'ALU', 6: 'MEM', 7: 'SHIFT',
             8: 'MAR', 9: 'VEC', 10: 'CCR'}          # 11..15 drive nothing
# Bus destination: U54 '139; key = (DST_1, DST_0, DST_2). Pins for (1,0,0) and (1,1,0) are
# unconnected; (1,1,1) is the CTRL_BUS_DST_CCR label with no load attached.
DST_NAMES = {(0, 0, 0): 'A', (0, 0, 1): 'B', (0, 1, 0): 'PC', (0, 1, 1): 'SP', (1, 0, 1): 'X'}
MAR_SEL_NAMES = ('SP', 'PC', 'ALU', 'DATA')           # reg_MAR U6,U16,U17,U43-U47 S1:S0
ALU_OP_NAMES = ('SUM', 'AND', 'OR', 'XOR')            # /ALU U36,U39,U41,U42 S1:S0
B_SEL_NAMES = {0: 'TEMP', 1: 'TEMP', 2: '00', 3: '01', 4: 'FF', 5: 'SEXT', 6: 'DAA', 7: 'DAA'}
SH_MODE_NAMES = ('HOLD', 'LEFT', 'RIGHT', 'LOAD')      # U7 '299 S1:S0 (LEFT = toward Q7)

# Bits the schematic connects to nothing but the expansion header J14.
EXPANSION_BITS = {(0, 5): 'EXPANSION_0', (0, 6): 'EXPANSION_1', (0, 7): 'EXPANSION_2',
                  (4, 4): 'EXPANSION_3'}
# D-06: SIGNALS names ROM4 D7 'VEC_B0'; on the board it is CTRL_EXPANSION_4 (J14 pin 2 only).
SCHEMATIC_ALIASES = {'VEC_B0': 'EXPANSION_4'}


class ControlWord:
    """One decoded 48-bit control word. ``sig[name]`` is True when the function is asserted
    (active-low bits already inverted). The field attributes follow the schematic. Everything
    is decoded once, when the word is first used (``Microcode.word`` caches it)."""

    __slots__ = ('raw', 'sig', 'extra', 'src_code', 'src', 'dst', 'dst_raw', 'byte_hi',
                 'mar_sel', 'alu_op', 'inv', 'b_sel', 'ccr_sel', 'sh_mode', 'sh_src',
                 '_active', '_fields')

    def __init__(self, raw, signals):
        self.raw = bytes(raw)
        sig = self.sig = {}
        for name, (rom, bit, al) in signals.items():
            sig[name] = bool((self.raw[rom] >> bit) & 1) ^ al
        self.extra = [n for (rom, bit), n in EXPANSION_BITS.items() if (self.raw[rom] >> bit) & 1]
        # Bus source: U26 group enables + U52/U53 '139 halves (code = SRC_3..SRC_0).
        self.src_code = sig['SRC_3'] << 3 | sig['SRC_2'] << 2 | sig['SRC_1'] << 1 | sig['SRC_0']
        self.src = SRC_NAMES.get(self.src_code)
        # Bus destination: U54 '139; 'A', 'B', 'PC', 'SP', 'X', or None (disabled,
        # unconnected or the CCR label).
        self.dst_raw = ((int(sig['DST_1']), int(sig['DST_0']), int(sig['DST_2']))
                        if sig['DST_EN'] else None)
        self.dst = DST_NAMES.get(self.dst_raw) if self.dst_raw else None
        # CTRL_BYTE_SEL: 1 = high byte for every byte user except the PC load (D-14).
        self.byte_hi = sig['BYTE_SEL']
        self.mar_sel = sig['MAR_SEL_1'] << 1 | sig['MAR_SEL_0']
        self.alu_op = sig['ALU_OP_1'] << 1 | sig['ALU_OP_0']
        self.inv = sig['ALU_OP_2']                     # CTRL_ALU_OP_SEL_2: invert B
        self.b_sel = sig['B_SEL_2'] << 2 | sig['B_SEL_1'] << 1 | sig['B_SEL_0']
        self.ccr_sel = sig['CCR_SEL_1'] << 1 | sig['CCR_SEL_0']
        self.sh_mode = sig['SH_MODE_1'] << 1 | sig['SH_MODE_0']
        self.sh_src = sig['SH_SRC_1'] << 1 | sig['SH_SRC_0']
        self._active = None
        self._fields = None

    def __getitem__(self, name):
        return self.sig[name]

    def active(self):
        """Names of asserted signals, with schematic names where they differ."""
        if self._active is None:
            self._active = [SCHEMATIC_ALIASES.get(n, n) for n, v in self.sig.items() if v] \
                + self.extra
        return list(self._active)

    def fields(self):
        """Plain dict of the decoded fields (for step records)."""
        if self._fields is None:
            self._fields = {
                'src': self.src, 'dst': self.dst, 'byte': 'H' if self.byte_hi else 'L',
                'mar_ld': self.sig['MAR_LD'], 'mar_sel': MAR_SEL_NAMES[self.mar_sel],
                'alu': ALU_OP_NAMES[self.alu_op], 'inv': self.inv, 'cin': self.sig['ALU_CIN'],
                'b': B_SEL_NAMES[self.b_sel], 'ccr_sel': self.ccr_sel,
                'shift': SH_MODE_NAMES[self.sh_mode], 'sh_src': self.sh_src,
            }
        return dict(self._fields)


class Microcode:
    """The six ROMs, addressed as the sequencer addresses them."""

    def __init__(self, images, signals=None):
        if len(images) != NROMS or any(len(i) != ROM_SIZE for i in images):
            raise ValueError('need six 8 KiB ROM images')
        self.images = [bytes(i) for i in images]
        self.signals = signals or load_signals()
        self._cache = {}
        # Every bit the schematic uses must be named in SIGNALS.
        needed = {'SRC_0', 'SRC_1', 'SRC_2', 'SRC_3', 'DST_0', 'DST_1', 'DST_2', 'DST_EN',
                  'BYTE_SEL', 'MEM_WE', 'MAR_LD', 'MAR_SEL_0', 'MAR_SEL_1', 'ALU_OP_0',
                  'ALU_OP_1', 'ALU_OP_2', 'ALU_CIN', 'B_SEL_0', 'B_SEL_1', 'B_SEL_2',
                  'TEMP_LD', 'NZ_LD', 'V_LD', 'C_LD', 'CCR_SEL_0', 'CCR_SEL_1', 'H_LD',
                  'I_LD', 'UEND', 'SH_MODE_0', 'SH_MODE_1', 'SH_SRC_0', 'SH_SRC_1',
                  'RES_LD', 'BR_COND', 'PC_INC', 'SP_INC', 'SP_DEC', 'X_INC', 'X_DEC',
                  'HALT_WAI', 'IR_LD', 'NMI_CLR'}
        missing = needed - set(self.signals)
        if missing:
            raise ValueError(f'ucode_gen.SIGNALS lacks {sorted(missing)}')

    @classmethod
    def from_dir(cls, path=paths.UCODE_OUT):
        imgs = []
        for i in range(NROMS):
            with open(os.path.join(path, f'ucode_rom{i}.bin'), 'rb') as f:
                imgs.append(f.read())
        return cls(imgs)

    def word(self, addr):
        """ControlWord at sequencer address ``addr`` (13 bits)."""
        w = self._cache.get(addr)
        if w is None:
            w = ControlWord([img[addr] for img in self.images], self.signals)
            self._cache[addr] = w
        return w

    @staticmethod
    def address(ir, int_taking, step):
        """ROM address: A4..A0 = step, A5 = IR0, A6 = IR1 OR INT_TAKING (U57C), A7..A12 =
        IR2..IR7."""
        return (((ir | (int_taking << 1)) & 0xFF) << 5) | (step & 31)
