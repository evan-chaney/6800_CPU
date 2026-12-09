#!/usr/bin/env python3
"""
Microcode generator for the discrete-logic 6800 (6 x AT28C64B, 48-bit control word).

ROM address = (block << 5) | step.   block = IR (or $00 reset / $02 interrupt).
Every instruction is written symbolically as a list of steps; this script
encodes them, checks timing/contention rules, and writes one image per ROM.

Sources of truth
  * Bit positions:     "6800 CTRL Signal Registry" Google Sheet (SIGNALS below).
  * Code tables:       board as reviewed 2026-10-03 (SRC_0 -> A1 fix applied).
  * Board details are switches in CFG. Since 2026-12-05 they follow the schematic
    (sim/DISCREPANCIES.md); LEGACY_CFG reproduces the images from before.

Usage:  python3 ucode_gen.py [outdir]
"""
import os, sys
from m6800 import OPCODES, INH, IMM, IMM16, DIR, IDX, EXT, REL

# =========================================================================
# CONFIG - hardware assumptions that are NOT yet confirmed on the board
# =========================================================================
CFG = {
    # U29 rewired so CCR_SEL=2 -> N holds / Z=bus, SEL=3 -> N holds / Z&=bus.
    # Needed for 16-bit Z on INX, DEX, CPX, LDX, LDS, STX, STS.
    'Z16_OPTION_A': True,
    # INT_TAKING re-timed so the ROM address only changes on a step boundary.
    'INT_RETIMED': True,
    # IR is held clear while RESET_LATCH is set, so block $00 can start with
    # the normal fetch prologue.
    'RESET_HOLDS_IR': True,
    # Second input of U59B (shift V = DATA_7 xor this):
    #   'ALU_C'  - U9 pin 7, the new carry
    #   'CCR_C'  - the stored C flag (as built: U59B pin 4 = CCR_C; saves 2 steps on each ROR)
    'SHIFT_V_C': 'CCR_C',
    # The switches below describe the board as drawn (sim/DISCREPANCIES.md D-01..D-05, D-14).
    # Each workaround was proven on the microstep simulator in sim/ before it was enabled.
    # LEGACY_CFG lists the values the images had before 2026-12-05.
    # U9A shift carry tap: 'SWAPPED' (as built: mode 01 taps Q0, mode 10 taps Q7, D-03), so
    # LSR/ASR take C from the adder; 'SHIFTED_OUT' = the bit leaving the '299.
    'SHIFT_C_TAP': 'SWAPPED',
    # MAR -> bus buffers U60/U61: 'MUX' (as built: they read the MAR source mux, D-01), so no
    # step reads the MAR back; 'REG' = they read the MAR register.
    'MAR_READBACK': 'MUX',
    # PC load byte select (U84C/D): True (as built: BYTE_SEL = 1 loads PC.L, D-14), so every
    # bus->PC step flips BYTE_SEL in encode().
    'PC_LOAD_BYTE_SWAP': True,
    # DAA carry (U31B): False (as built: C = adder carry only, D-05), so DAA forms C from
    # 3 x correction; True = C = old C OR carry.
    'DAA_C_OR': False,
    # Interrupt sample vs I flag (D-09): U18B samples INT_PENDING at the mid-step edge of the
    # UEND step, racing REG_CCR_3A when that step also loads I. True: CLI, SEI and TAP load I
    # one step earlier, so the sample sees the settled flag (+1 step each).
    'I_LOAD_BEFORE_UEND': True,
}
LEGACY_CFG = dict(SHIFT_V_C='ALU_C', SHIFT_C_TAP='SHIFTED_OUT', MAR_READBACK='REG',
                  PC_LOAD_BYTE_SWAP=False, DAA_C_OR=True, I_LOAD_BEFORE_UEND=False)

# =========================================================================
# CONTROL WORD - (logical name, ROM, bit, active_low, registry name)
# =========================================================================
SIGNALS = [
    ('DST_0',      0, 0, False, 'CTRL_BUS_DST_0'),     # -> '139 A1
    ('DST_1',      0, 1, False, 'CTRL_BUS_DST_1'),     # -> bank select
    ('DST_2',      0, 2, False, 'CTRL_BUS_DST_2'),     # -> '139 A0
    ('DST_EN',     0, 3, True,  'CTRL_BUS_DST_EN_BAR'),
    ('BYTE_SEL',   0, 4, False, 'CTRL_BYTE_SEL'),      # 1 = high byte
    ('SRC_0',      1, 0, False, 'CTRL_BUS_SRC_0'),
    ('SRC_1',      1, 1, False, 'CTRL_BUS_SRC_1'),
    ('SRC_2',      1, 2, False, 'CTRL_BUS_SRC_2'),
    ('SRC_3',      1, 3, False, 'CTRL_BUS_SRC_3'),
    ('MEM_WE',     1, 4, True,  'CTRL_MEM_WE_BAR'),
    ('MAR_LD',     1, 5, False, 'CTRL_MAR_LD'),
    ('MAR_SEL_0',  1, 6, False, 'CTRL_MAR_DMUX_SEL_0'),
    ('MAR_SEL_1',  1, 7, False, 'CTRL_MAR_DMUX_SEL_1'),
    ('ALU_OP_0',   2, 0, False, 'CTRL_ALU_OP_SEL_0'),
    ('ALU_OP_1',   2, 1, False, 'CTRL_ALU_OP_SEL_1'),
    ('ALU_OP_2',   2, 2, False, 'CTRL_ALU_OP_SEL_2'),  # invert B (subtract)
    ('ALU_CIN',    2, 3, False, 'CTRL_ALU_CIN'),       # use CCR_C as carry-in
    ('B_SEL_0',    2, 4, False, 'CTRL_ALU_B_SEL_0'),
    ('B_SEL_1',    2, 5, False, 'CTRL_ALU_B_SEL_1'),
    ('B_SEL_2',    2, 6, False, 'CTRL_ALU_B_SEL_2'),
    ('TEMP_LD',    2, 7, True,  'CTRL_TEMP_LD_BAR'),
    ('NZ_LD',      3, 0, False, 'CTRL_CCR_NZ_LD'),
    ('V_LD',       3, 1, False, 'CTRL_CCR_V_LD'),
    ('C_LD',       3, 2, False, 'CTRL_CCR_C_LD'),
    ('CCR_SEL_0',  3, 3, False, 'CTRL_CCR_SEL_0'),
    ('CCR_SEL_1',  3, 4, False, 'CTRL_CCR_SEL_1'),
    ('H_LD',       3, 5, False, 'CTRL_CCR_H_LD'),
    ('I_LD',       3, 6, False, 'CTRL_CCR_I_LD'),
    ('UEND',       3, 7, True,  'CTRL_UEND_BAR'),
    ('SH_MODE_0',  4, 0, False, 'CTRL_SHIFT_MODE_0'),  # '299 S0
    ('SH_MODE_1',  4, 1, False, 'CTRL_SHIFT_MODE_1'),  # '299 S1
    ('SH_SRC_0',   4, 2, False, 'CTRL_SHIFT_SRC_0'),
    ('SH_SRC_1',   4, 3, False, 'CTRL_SHIFT_SRC_1'),
    ('RES_LD',     4, 5, False, 'CTRL_ALU_RESULT_LD'),
    ('BR_COND',    4, 6, False, 'CTRL_BR_COND'),
    ('VEC_B0',     4, 7, False, 'CTRL_VEC_B0'),
    ('PC_INC',     5, 0, False, 'CTRL_PC_INC'),
    ('SP_INC',     5, 1, False, 'CTRL_SP_INC'),
    ('SP_DEC',     5, 2, False, 'CTRL_SP_DEC'),
    ('X_INC',      5, 3, False, 'CTRL_X_INC'),
    ('X_DEC',      5, 4, False, 'CTRL_X_DEC'),
    ('HALT_WAI',   5, 5, False, 'CTRL_HALT_WAI'),
    ('IR_LD',      5, 6, False, 'CTRL_BUS_DST_IR'),
    ('NMI_CLR',    5, 7, True,  'CTRL_NMI_CLR_BAR'),   # option A: clears NMI_PENDING while CLOCK low
]
SIG = {s[0]: s for s in SIGNALS}
NROMS = 6

# ---- code tables -------------------------------------------------------
# CTRL_BUS_SRC, value = SRC3..SRC0 (registry bit order, SRC_0 -> A1).
SRC_CODES = {'A': 0, 'PC': 1, 'B': 2, 'SP': 3, 'X': 4, 'ALU': 5, 'MEM': 6, 'SHIFT': 7,
             'MAR': 8, 'VEC': 9, 'CCR': 10, None: 15}         # 11-15 drive nothing
# CTRL_BUS_DST: (DST_1 bank, '139 A1 = DST_0, '139 A0 = DST_2)
DST_CODES = {'A': (0, 0, 0), 'B': (0, 0, 1), 'PC': (0, 1, 0), 'SP': (0, 1, 1), 'X': (1, 0, 1)}   # (DST_1, DST_0, DST_2), from ctrl_bus_mux.kicad_sch; (1,1,1) = CCR, unconnected
MAR_CODES = {'SP': 0, 'PC': 1, 'ALU': 2, 'DATA': 3}           # SEL1:SEL0
ALU_CODES = {'ADD': 0, 'AND': 1, 'OR': 2, 'XOR': 3}           # OP1:OP0
B_CODES = {'TEMP': (0, 0, 0), '00': (0, 1, 0), '01': (0, 1, 1),   # (B_SEL_2, B_SEL_1, B_SEL_0)
           'FF': (1, 0, 0), 'SEXT': (1, 0, 1), 'DAA': (1, 1, 0)}
CCR_CODES = {'ALU': 0, 'BUS': 1, 'CLR': 2, 'SET': 3, 'ZBYTE': 2, 'ZACC': 3}
SH_MODES = {'HOLD': 0, 'LEFT': 1, 'RIGHT': 2, 'LOAD': 3}       # '299 S1:S0; LEFT = 6800 left
SH_SRC = {('LEFT', 'C'): 0, ('RIGHT', 'C'): 1, ('RIGHT', 'Q7'): 2,  # U8 select
          ('LEFT', '0'): 3, ('RIGHT', '0'): 3}
BYTE_USERS_SRC = {'PC', 'SP', 'X', 'MAR', 'VEC'}
BYTE_USERS_DST = {'PC', 'SP', 'X'}

# =========================================================================
# STEP DSL
# =========================================================================
FIELDS = {'src', 'byte', 'dst', 'ir', 'temp', 'mar', 'we', 'alu', 'inv', 'cin', 'b', 'res',
          'sel', 'ld', 'shift', 'fill', 'cnt', 'br', 'vecb0', 'halt', 'nmiclr', 'end', 'note'}

def st(**kw):
    bad = set(kw) - FIELDS
    assert not bad, bad
    for k in ('ld', 'cnt'):
        if k in kw:
            kw[k] = set(kw[k])
    return kw

def mg(a, b):
    """merge two steps; any conflicting field is an error"""
    out = dict(a)
    for k, v in b.items():
        if k in ('ld', 'cnt'):
            out[k] = set(out.get(k, set())) | set(v)
        elif k == 'note':
            out[k] = (out.get(k, '') + '; ' + v).strip('; ')
        elif k in out and out[k] != v:
            raise ValueError(f'merge conflict on {k}: {out[k]} vs {v}')
        else:
            out[k] = v
    return out

def zsel():
    return 'ZACC' if CFG['Z16_OPTION_A'] else None

# =========================================================================
# ENCODER / DECODER
# =========================================================================
def encode(s):
    v = {n: 0 for n in SIG}
    code = SRC_CODES[s.get('src')]
    for i in range(4):
        v[f'SRC_{i}'] = (code >> i) & 1
    if s.get('byte'):
        v['BYTE_SEL'] = 1 if s['byte'] == 'H' else 0
    if s.get('dst'):
        bank, a1, a0 = DST_CODES[s['dst']]
        v.update(DST_EN=1, DST_1=bank, DST_0=a1, DST_2=a0)
    v['IR_LD'] = int(bool(s.get('ir')))
    v['TEMP_LD'] = int(bool(s.get('temp')))
    if s.get('mar'):
        c = MAR_CODES[s['mar']]
        v.update(MAR_LD=1, MAR_SEL_0=c & 1, MAR_SEL_1=c >> 1)
    v['MEM_WE'] = int(bool(s.get('we')))
    if s.get('alu'):
        c = ALU_CODES[s['alu']]
        v.update(ALU_OP_0=c & 1, ALU_OP_1=c >> 1)
    v['ALU_OP_2'] = int(bool(s.get('inv')))
    v['ALU_CIN'] = int(bool(s.get('cin')))
    b2, b1, b0 = B_CODES[s.get('b', 'TEMP')]
    v.update(B_SEL_2=b2, B_SEL_1=b1, B_SEL_0=b0)
    v['RES_LD'] = int(bool(s.get('res')))
    if s.get('sel'):
        c = CCR_CODES[s['sel']]
        v.update(CCR_SEL_0=c & 1, CCR_SEL_1=c >> 1)
    for f in s.get('ld', ()):
        v[f + '_LD'] = 1
    m = s.get('shift', 'HOLD')
    v.update(SH_MODE_0=SH_MODES[m] & 1, SH_MODE_1=SH_MODES[m] >> 1)
    sc = SH_SRC.get((m, s.get('fill')), 3)
    v.update(SH_SRC_0=sc & 1, SH_SRC_1=sc >> 1)
    for c in s.get('cnt', ()):
        v[c] = 1
    v['BR_COND'] = int(bool(s.get('br')))
    v['VEC_B0'] = int(bool(s.get('vecb0')))
    v['HALT_WAI'] = int(bool(s.get('halt')))
    v['NMI_CLR'] = int(bool(s.get('nmiclr')))
    v['UEND'] = int(bool(s.get('end')))
    if CFG['PC_LOAD_BYTE_SWAP'] and s.get('dst') == 'PC':
        v['BYTE_SEL'] ^= 1           # D-14: U84C/D load PC.L when BYTE_SEL = 1
    word = [0] * NROMS
    for n, (_, rom, bit, al, _) in SIG.items():
        if v[n] ^ al:
            word[rom] |= 1 << bit
    return word

_INV = lambda d: {val: k for k, val in d.items() if k is not None}

def decode(word):
    """physical 6-byte word -> dict of logical controls (used by the simulator)"""
    v = {n: ((word[r] >> b) & 1) ^ al for n, (_, r, b, al, _) in SIG.items()}
    d = dict(v)
    code = sum(v[f'SRC_{i}'] << i for i in range(4))
    d['src'] = {c: k for k, c in SRC_CODES.items() if k}.get(code)
    d['dst'] = None
    if v['DST_EN']:
        d['dst'] = {t: k for k, t in DST_CODES.items()}.get((v['DST_1'], v['DST_0'], v['DST_2']))
    d['mar'] = _INV(MAR_CODES)[v['MAR_SEL_0'] | v['MAR_SEL_1'] << 1] if v['MAR_LD'] else None
    d['alu'] = _INV(ALU_CODES)[v['ALU_OP_0'] | v['ALU_OP_1'] << 1]
    d['b'] = {t: k for k, t in B_CODES.items()}.get((v['B_SEL_2'], v['B_SEL_1'], v['B_SEL_0']), 'DAA')
    d['sel'] = v['CCR_SEL_0'] | v['CCR_SEL_1'] << 1
    d['shift'] = _INV(SH_MODES)[v['SH_MODE_0'] | v['SH_MODE_1'] << 1]
    d['shsrc'] = v['SH_SRC_0'] | v['SH_SRC_1'] << 1
    return d

# =========================================================================
# STEP VALIDATION (timing / contention rules)
# =========================================================================
def check_step(s, where):
    E = lambda msg: errors.append(f'{where}: {msg}  {fmt(s)}')
    src = s.get('src'); ld = s.get('ld', set()); sel = s.get('sel')
    shifting = s.get('shift') in ('LEFT', 'RIGHT')
    needs_byte = (src in BYTE_USERS_SRC or s.get('dst') in BYTE_USERS_DST
                  or s.get('mar') in ('ALU', 'DATA'))
    if needs_byte and not s.get('byte'):
        E('BYTE_SEL needed but not given')
    if s.get('byte') and not needs_byte:
        E('BYTE_SEL given but nothing uses it')
    alu_used = s.get('res') or s.get('mar') == 'ALU' or (
        (ld & {'C', 'V', 'H'}) and sel == 'ALU' and not shifting)
    if alu_used and not s.get('alu'):
        E('ALU result used but no ALU op')
    if s.get('alu') and not alu_used:
        E('ALU op given but result unused')
    bus_read = (s.get('dst') or s.get('ir') or s.get('temp') or s.get('mar') == 'DATA'
                or s.get('we') or s.get('alu') or s.get('shift') == 'LOAD'
                or ('NZ' in ld and sel in ('ALU', 'ZBYTE', 'ZACC')) or (ld and sel == 'BUS'))
    if bus_read and src is None:
        E('bus is read but nothing drives it')
    if src == 'MEM' and s.get('we'):
        E('MEM read and write in one step')
    if s.get('we') and s.get('mar'):
        E('MEM write with MAR load (address changes mid-write)')
    if src == 'MEM' and s.get('mar') and (s.get('mar') != 'DATA' or s.get('dst') or s.get('ir')
                                          or s.get('temp') or s.get('res') or ld):
        E('MEM read with MAR load: only MAR may consume the bus')
    if s.get('dst') and s.get('dst') == src:
        E('source = destination')
    if ld and not sel:
        E('CCR load without CCR select')
    if sel and not ld:
        E('CCR select without a load')
    if sel in ('ZBYTE', 'ZACC') and ld != {'NZ'}:
        E('ZBYTE/ZACC only with NZ load')
    if sel in ('ZBYTE', 'ZACC') and not CFG['Z16_OPTION_A']:
        E('ZBYTE/ZACC requires Option A')
    if sel in ('CLR', 'SET') and 'NZ' in ld:
        E('NZ forced by CLR/SET (6800 never does this; Option A repurposes these)')
    cnt = s.get('cnt', set())
    if {'SP_INC', 'SP_DEC'} <= cnt or {'X_INC', 'X_DEC'} <= cnt:
        E('count up and down together')
    if (s.get('dst') == 'X' and cnt & {'X_INC', 'X_DEC'}) or \
       (s.get('dst') == 'SP' and cnt & {'SP_INC', 'SP_DEC'}) or \
       (s.get('dst') == 'PC' and 'PC_INC' in cnt):
        E('register loaded and counted in one step')
    if s.get('temp') and s.get('alu') and s.get('b', 'TEMP') == 'TEMP':
        E('TEMP loaded while the ALU reads it')
    if s.get('shift') == 'LOAD' and src == 'SHIFT':
        E('shifter loads from itself')
    if s.get('fill') and not shifting:
        E('fill without a shift')
    if shifting and (s['shift'], s.get('fill', '0')) not in SH_SRC:
        E('fill not available for this direction')
    if s.get('br') and s.get('dst') != 'PC':
        E('BR_COND only gates PC loads')
    if s.get('vecb0') and not (src == 'VEC' and s.get('byte') == 'L'):
        E('VEC_B0 only meaningful on VEC low byte')
    if CFG['PC_LOAD_BYTE_SWAP'] and s.get('dst') == 'PC' and (
            src in BYTE_USERS_SRC or s.get('mar') in ('ALU', 'DATA')):
        E('PC load flips BYTE_SEL: no other BYTE_SEL user allowed in the step')
    if CFG['MAR_READBACK'] == 'MUX' and src == 'MAR':
        E('MAR readback taps the MAR mux (D-01): never read the MAR')

def fmt(s):
    p = []
    if s.get('src'):
        p.append(s['src'] + ('.' + s['byte'] if s.get('byte') and s['src'] in BYTE_USERS_SRC else '') + '->bus')
    if s.get('dst'):
        p.append('bus->' + s['dst'] + ('.' + s['byte'] if s['dst'] in BYTE_USERS_DST else ''))
    if s.get('ir'): p.append('bus->IR')
    if s.get('temp'): p.append('bus->TEMP')
    if s.get('we'): p.append('bus->[MAR]')
    if s.get('mar'):
        m = s['mar']
        p.append(f"MAR<-{m}" + (('.' + s['byte']) if m in ('ALU', 'DATA') else ''))
    if s.get('alu'):
        op = s['alu']
        if op == 'ADD' and s.get('inv'): op = 'SUB'
        p.append(f"ALU {op} B={s.get('b', 'TEMP')}" + (' +C' if s.get('cin') else ''))
    if s.get('res'): p.append('R<-ALU')
    if s.get('ld'): p.append(f"CCR[{','.join(sorted(s['ld']))}]<-{s['sel']}")
    if s.get('shift', 'HOLD') != 'HOLD':
        p.append('SH ' + s['shift'] + (' fill ' + s['fill'] if s.get('fill') else ''))
    for c in sorted(s.get('cnt', ())): p.append(c)
    if s.get('br'): p.append('BR_COND')
    if s.get('vecb0'): p.append('VEC_B0')
    if s.get('halt'): p.append('HALT')
    if s.get('nmiclr'): p.append('NMI_CLR')
    if s.get('end'): p.append('END')
    return ', '.join(p) or 'idle'

# =========================================================================
# MICROCODE BUILDING BLOCKS
# =========================================================================
FETCH = [st(mar='PC', cnt={'PC_INC'}, note='fetch'),
         st(src='MEM', ir=True, note='fetch')]

def next_byte():                      # MAR <- PC, PC++
    return st(mar='PC', cnt={'PC_INC'})

def ea(mode):
    """steps that leave MAR = effective address (PC advanced past operand)"""
    if mode == DIR:
        return [next_byte(),
                st(src='MEM', mar='DATA', byte='L'),
                st(src='A', alu='AND', b='00', mar='ALU', byte='H', note='MAR.H<-0')]
    if mode == EXT:
        return [next_byte(),
                st(src='MEM', temp=True),
                next_byte(),
                st(src='MEM', mar='DATA', byte='L'),
                st(src='VEC', byte='H', alu='AND', b='TEMP', mar='ALU', note='MAR.H<-$FF&TEMP')]
    if mode == IDX:
        return [next_byte(),
                st(src='MEM', temp=True),
                st(src='X', byte='L', alu='ADD', b='TEMP', mar='ALU'),
                st(src='X', byte='H', alu='ADD', b='00', mar='ALU', note='+EA_CARRY')]
    if mode == IMM:
        return [next_byte()]
    raise ValueError(mode)

def mar_inc():                        # MAR <- MAR + 1
    return [st(src='MAR', byte='L', alu='ADD', b='01', mar='ALU'),
            st(src='MAR', byte='H', alu='ADD', b='00', mar='ALU', note='+EA_CARRY')]

def first(steps, extra):
    return [mg(steps[0], extra)] + steps[1:]

VCLR = dict(sel='CLR', ld={'V'})

# ---- 8-bit accumulator / memory ops ---------------------------------------
ARITH = {   # alu, inv, cin, flags-from-ALU, write back
    'ADD': ('ADD', 0, 0, {'C', 'V', 'H'}, 1), 'ADC': ('ADD', 0, 1, {'C', 'V', 'H'}, 1),
    'SUB': ('ADD', 1, 0, {'C', 'V'}, 1),      'SBC': ('ADD', 1, 1, {'C', 'V'}, 1),
    'CMP': ('ADD', 1, 0, {'C', 'V'}, 0),
    'AND': ('AND', 0, 0, None, 1), 'BIT': ('AND', 0, 0, None, 0),
    'ORA': ('OR', 0, 0, None, 1),  'EOR': ('XOR', 0, 0, None, 1),
}

def alu8(op, acc, mode):
    if op == 'LDA':
        return first(ea(mode), VCLR) + [st(src='MEM', dst=acc, sel='ALU', ld={'NZ'}, end=True)]
    if op == 'STA':
        return first(ea(mode), VCLR) + [st(src=acc, we=True, sel='ALU', ld={'NZ'}, end=True)]
    alu, inv, cin, fl, wb = ARITH[op]
    comp = st(src=acc, alu=alu, inv=inv, cin=cin, b='TEMP', res=True)
    comp.update(dict(sel='ALU', ld=fl) if fl else VCLR)
    last = st(src='ALU', sel='ALU', ld={'NZ'}, end=True)
    if wb:
        last['dst'] = acc
    return ea(mode) + [st(src='MEM', temp=True), comp, last]

def rmw(op, tgt):
    """tgt = 'A', 'B', IDX or EXT"""
    mem = tgt in (IDX, EXT)
    pre = ea(tgt) if mem else []
    src = 'MEM' if mem else tgt
    def wb(s2, extra=None):
        d = st(src=s2, sel='ALU', ld={'NZ'}, end=True)
        d.update({'we': True} if mem else {'dst': tgt})
        return mg(d, extra) if extra else d
    if op == 'INC':
        return pre + [st(src=src, alu='ADD', b='01', res=True, sel='ALU', ld={'V'}), wb('ALU')]
    if op == 'DEC':
        return pre + [st(src=src, alu='ADD', inv=1, b='01', res=True, sel='ALU', ld={'V'}), wb('ALU')]
    if op == 'CLR':
        return pre + [st(src=src, alu='AND', b='00', res=True, sel='CLR', ld={'V', 'C'}), wb('ALU')]
    if op == 'COM':
        body = [st(src=src, alu='XOR', b='FF', res=True, sel='CLR', ld={'V'}), wb('ALU')]
        if mem:
            return first(pre, dict(sel='SET', ld={'C'})) + body
        return [st(sel='SET', ld={'C'})] + body
    if op == 'NEG':        # R <- 0, TEMP <- m, then R <- 0 - TEMP
        return pre + [st(src=src, temp=True, alu='AND', b='00', res=True),
                      st(src='ALU', alu='ADD', inv=1, b='TEMP', res=True, sel='ALU', ld={'C', 'V'}),
                      wb('ALU')]
    if op == 'TST':
        if mem:
            return first(pre, dict(sel='CLR', ld={'V', 'C'})) + \
                   [st(src='MEM', sel='ALU', ld={'NZ'}, end=True)]
        return [st(src=src, sel='ALU', ld={'NZ'}), st(sel='CLR', ld={'V', 'C'}, end=True)]
    if op in ('ASL', 'ROL'):   # m + m (+C) on the adder: C=b7, V=b7^b6=N^C, exact 6800 flags
        return pre + [st(src=src, temp=True),
                      st(src=src, alu='ADD', b='TEMP', cin=(op == 'ROL'), res=True,
                         sel='ALU', ld={'C', 'V'}),
                      wb('ALU')]
    # Shifts on the '299.  V = DATA_7 xor ALU_C (U59B, ALU_C = U9 pin 7), and while the
    # '299 is shifting ALU_C is the bit falling out of it.  So C and V are loaded in the
    # shift step itself, mid-step, before the shift happens at the step boundary, with R
    # (whose bit 7 equals the result's bit 7) driving the bus.
    if CFG['SHIFT_V_C'] == 'CCR_C':
        # V = DATA_7 xor stored C: load C in the shift step, V in the write-back step
        # (the '299 must be in a shift mode there so U9 picks U59B; the extra shift is harmless)
        if op in ('LSR', 'ASR') and CFG['SHIFT_C_TAP'] == 'SWAPPED':
            # U9A taps the bit that stays (D-03): C from the adder (m&1 + $FF) in HOLD mode
            fill = '0' if op == 'LSR' else 'Q7'
            return pre + [st(src=src, shift='LOAD', alu='AND', b='01', res=True, note='R<-m&1'),
                          st(shift='RIGHT', fill=fill),
                          st(src='ALU', alu='ADD', b='FF', sel='ALU', ld={'C'},
                             note='C<-m&1 (adder)'),
                          wb('SHIFT', dict(shift='RIGHT', fill=fill, ld={'V'},
                                           note='V = N xor new C'))]
        if op in ('LSR', 'ASR'):
            fill = '0' if op == 'LSR' else 'Q7'
            return pre + [st(src=src, shift='LOAD'),
                          st(shift='RIGHT', fill=fill, sel='ALU', ld={'C'}),
                          wb('SHIFT', dict(shift='RIGHT', fill=fill, ld={'V'}))]
        if op == 'ROR':        # fill must be the OLD C, so new C comes from the adder afterwards
            return pre + [st(src=src, shift='LOAD', alu='AND', b='01', res=True, note='R<-m&1'),
                          st(shift='RIGHT', fill='C'),
                          st(src='ALU', alu='ADD', b='FF', sel='ALU', ld={'C'}, note='C<-(m&1)'),
                          wb('SHIFT', dict(shift='RIGHT', fill='C', ld={'V'}))]
    if op in ('LSR', 'ASR'):   # R bit 7 = 0 (LSR) or m7 (ASR)
        fill = '0' if op == 'LSR' else 'Q7'
        return pre + [st(src=src, shift='LOAD', alu='AND', b='00' if op == 'LSR' else 'FF', res=True,
                         note='R bit7 = result bit7'),
                      st(src='ALU', shift='RIGHT', fill=fill, sel='ALU', ld={'C', 'V'}),
                      wb('SHIFT')]
    if op == 'ROR':
        # The fill must be the OLD C, so C cannot load in the shift step.  New C comes from
        # the adder (m&1 + $FF), then V = newC xor N is formed with the '299 in LEFT mode,
        # where ALU_C = Q7 = result bit 7 = N, and R bit 7 = new C on the bus.
        return pre + [st(src=src, shift='LOAD', alu='AND', b='01', res=True, note='R<-m&1'),
                      st(shift='RIGHT', fill='C', note='fill = old C'),
                      st(src='ALU', alu='ADD', b='FF', res=True, sel='ALU', ld={'C'},
                         note='C<-m&1, R<-$00 (odd) / $FF (even)'),
                      st(src='ALU', alu='XOR', b='FF', res=True, note='R bit7 = new C'),
                      {**wb('SHIFT'), 'end': False},
                      st(src='ALU', shift='LEFT', sel='ALU', ld={'V'}, end=True,
                         note='V = new C xor N (shifter already written back)')]
    raise ValueError(op)

# ---- branches / jumps / subroutines ---------------------------------------
def rel_target():
    """offset fetched, MAR <- PC + sext(offset). Works whether SEXT taps DATA_7 or TEMP_7."""
    return [next_byte(),
            st(src='MEM', temp=True, note='TEMP<-offset'),
            st(src='MEM', alu='AND', b='SEXT', res=True),
            st(src='ALU', alu='OR', b='SEXT', res=True, note='R<-sign byte'),
            st(src='PC', byte='L', alu='ADD', b='TEMP', mar='ALU'),
            st(src='ALU', temp=True),
            st(src='PC', byte='H', alu='ADD', b='TEMP', mar='ALU', note='+EA_CARRY')]

def rel_head():
    """MAR_READBACK = 'MUX': MAR at the offset, PC past it. Leaves TEMP = offset,
    R = PC.H + sign. (EA_CARRY is clocked every step, D-02, so the high add must directly
    follow the low add: see rel_tail.)"""
    return [next_byte(),
            st(src='MEM', alu='AND', b='SEXT', res=True),
            st(src='ALU', alu='OR', b='SEXT', res=True, note='R<-sign byte'),
            st(src='ALU', temp=True, note='TEMP<-sign'),
            st(src='PC', byte='H', alu='ADD', b='TEMP', res=True, note='R<-PC.H+sign'),
            st(src='MEM', temp=True, note='TEMP<-offset (MAR unchanged)')]

def rel_tail(br):
    return [st(src='PC', byte='L', alu='ADD', b='TEMP', mar='ALU',
               note='carry of PC.L+off -> EA_CARRY (MAR.L dummy)'),
            st(src='ALU', byte='H', alu='ADD', b='00', mar='ALU', res=True,
               note='R<-R+EA (MAR.H dummy, makes EA_HI)'),
            st(src='ALU', dst='PC', byte='H', br=br),
            st(src='PC', byte='L', alu='ADD', b='TEMP', res=True),
            st(src='ALU', dst='PC', byte='L', br=br, end=True)]

def idx_target_hi():
    """MAR_READBACK = 'MUX': ea(IDX) with R = target hi; TEMP = offset."""
    return [next_byte(),
            st(src='MEM', temp=True),
            st(src='X', byte='L', alu='ADD', b='TEMP', mar='ALU', note='carry'),
            st(src='X', byte='H', alu='ADD', b='00', mar='ALU', res=True, note='R<-X.H+EA')]

def mar_to_pc(br=False):
    return [st(src='MAR', byte='H', dst='PC', br=br),
            st(src='MAR', byte='L', dst='PC', br=br, end=True)]

def push(src, byte=None):
    w = st(src=src, we=True)
    if byte:
        w['byte'] = byte
    return [st(mar='SP', cnt={'SP_DEC'}), w]

def pull_into(dst, byte=None, last=False):
    r = st(src='MEM')
    if dst == 'CCR':
        r.update(sel='BUS', ld={'NZ', 'V', 'C', 'H', 'I'})
    else:
        r['dst'] = dst
    if byte:
        r['byte'] = byte
    return r

def push_all():
    s = []
    for src, byte in (('PC', 'L'), ('PC', 'H'), ('X', 'L'), ('X', 'H'), ('A', None), ('B', None), ('CCR', None)):
        s += push(src, byte)
    return s

def vector_fetch(nmi_clr=False):
    """VEC is read only in the first two steps.  NMI_CLR (interrupt entry and WAI only,
    never SWI or reset) sits in the step that latches VEC.L into MAR: the vector choice is
    captured at that step's mid-step edge and the clear follows during CLOCK low.  The low
    vector byte address is then MAR.L + 1 (vectors are even, no carry), not VEC again.
    With MAR_READBACK = 'MUX' that +1 is computed into R from VEC.L in the same step."""
    if CFG['MAR_READBACK'] == 'MUX':
        return [st(src='VEC', byte='H', mar='DATA', sel='SET', ld={'I'}),
                st(src='VEC', byte='L', mar='DATA', nmiclr=nmi_clr, alu='ADD', b='01',
                   res=True, note='R<-VEC.L+1 (VEC may change after NMI_CLR)'),
                st(src='MEM', dst='PC', byte='H'),
                st(src='ALU', mar='DATA', byte='L', note='MAR.L<-R'),
                st(src='MEM', dst='PC', byte='L', end=True)]
    return [st(src='VEC', byte='H', mar='DATA', sel='SET', ld={'I'}),
            st(src='VEC', byte='L', mar='DATA', nmiclr=nmi_clr),
            st(src='MEM', dst='PC', byte='H'),
            st(src='MAR', byte='L', alu='ADD', b='01', mar='ALU', note='MAR.L+1'),
            st(src='MEM', dst='PC', byte='L', end=True)]

def jsr_tail():
    """target hi in TEMP, lo in R; push PC then load it"""
    return [st(mar='SP', cnt={'SP_DEC'}),
            st(src='PC', byte='L', we=True),
            st(mar='SP', cnt={'SP_DEC'}, src='ALU', dst='PC', byte='L'),
            st(src='PC', byte='H', we=True),
            st(src='VEC', byte='H', alu='AND', b='TEMP', res=True),
            st(src='ALU', dst='PC', byte='H', end=True)]

# ---- 16-bit ----------------------------------------------------------------
def z16_lo(step):
    if CFG['Z16_OPTION_A']:
        return mg(step, dict(sel='ZACC', ld={'NZ'}))
    return step       # without Option A, Z reflects the high byte only

def addr16(mode):
    """MAR_READBACK = 'MUX': steps leaving MAR = EA, and the steps that later make
    MAR = EA + 1. DIR: '299 = EA lo. EXT: '299 = EA lo, R = EA hi. The '299 loads from the
    phase-B bus, so it can't share the MEM->MAR.L step (the bus then reads the new address)."""
    if mode == DIR:
        return ([next_byte(),
                 st(src='MEM', shift='LOAD', note='Q<-EA lo'),
                 st(src='SHIFT', mar='DATA', byte='L'),
                 st(src='A', alu='AND', b='00', mar='ALU', byte='H', note='MAR.H<-0')],
                [st(src='SHIFT', alu='ADD', b='01', mar='ALU', byte='L'),
                 st(src='VEC', byte='H', alu='ADD', b='01', mar='ALU',
                    note='MAR.H <- $FF+1+EA = EA')])
    if mode == EXT:
        return ([next_byte(),
                 st(src='MEM', temp=True),
                 next_byte(),
                 st(src='MEM', shift='LOAD', note='Q<-EA lo'),
                 st(src='SHIFT', mar='DATA', byte='L'),
                 st(src='VEC', byte='H', alu='AND', b='TEMP', mar='ALU', res=True,
                    note='MAR.H, R <- EA hi')],
                [st(src='SHIFT', alu='ADD', b='01', mar='ALU', byte='L'),
                 st(src='ALU', byte='H', alu='ADD', b='00', mar='ALU', note='MAR.H <- R+EA')])
    raise ValueError(mode)

def idx_again(dec=True):
    """MAR <- X + offset again (TEMP = offset) after an X_INC; X_DEC restores X."""
    return [st(src='X', byte='L', alu='ADD', b='TEMP', mar='ALU'),
            st(src='X', byte='H', alu='ADD', b='00', mar='ALU',
               cnt={'X_DEC'} if dec else set(), note='+EA_CARRY')]

def ld16(reg, mode):
    hi = st(src='MEM', dst=reg, byte='H', sel='ALU', ld={'NZ'})
    lo = z16_lo(st(src='MEM', dst=reg, byte='L', end=True))
    if mode == IMM16:
        return [mg(next_byte(), VCLR), hi, next_byte(), lo]
    if CFG['MAR_READBACK'] == 'MUX':
        if mode == IDX and reg == 'X':      # X is overwritten: park the high byte in the '299
            return first(ea(IDX), VCLR) + [
                st(src='MEM', shift='LOAD', sel='ALU', ld={'NZ'}, cnt={'X_INC'}, note='Q<-hi'),
                *idx_again(dec=False),
                {**z16_lo(st(src='MEM', dst='X', byte='L')), 'end': False},
                st(src='SHIFT', dst='X', byte='H', end=True)]
        if mode == IDX:
            return first(ea(IDX), VCLR) + [mg(hi, dict(cnt={'X_INC'}))] + idx_again() + [lo]
        a, inc = addr16(mode)
        return first(a, VCLR) + [hi] + inc + [lo]
    return first(ea(mode), VCLR) + [hi] + mar_inc() + [lo]

def st16(reg, mode):
    hi = st(src=reg, byte='H', we=True, sel='ALU', ld={'NZ'})
    lo = z16_lo(st(src=reg, byte='L', we=True, end=True))
    if CFG['MAR_READBACK'] == 'MUX':
        if mode == IDX and reg == 'X':      # X is on the bus while RAM latches: count apart
            return first(ea(IDX), VCLR) + [hi, st(cnt={'X_INC'})] + idx_again() + [lo]
        if mode == IDX:
            return first(ea(IDX), VCLR) + [mg(hi, dict(cnt={'X_INC'}))] + idx_again() + [lo]
        a, inc = addr16(mode)
        return first(a, VCLR) + [hi] + inc + [lo]
    return first(ea(mode), VCLR) + [hi] + mar_inc() + [lo]

def cpx(mode):
    hi = [st(src='MEM', temp=True),
          st(src='X', byte='H', alu='ADD', inv=1, b='TEMP', res=True, sel='ALU', ld={'V'}),
          st(src='ALU', sel='ALU', ld={'NZ'})]
    lo = [st(src='MEM', temp=True),
          st(src='X', byte='L', alu='ADD', inv=1, b='TEMP', res=True),
          z16_lo(st(src='ALU', end=True))]
    if mode == IMM16:
        return [next_byte()] + hi + [next_byte()] + lo
    if CFG['MAR_READBACK'] == 'MUX':
        if mode == IDX:     # TEMP must keep the offset: high operand via the '299
            return ea(IDX) + [st(src='MEM', shift='LOAD', cnt={'X_INC'}, note='Q<-hi')] + \
                idx_again() + [st(src='SHIFT', temp=True)] + hi[1:] + lo
        a, inc = addr16(mode)
        return a + hi[:1] + inc + hi[1:] + lo
    return ea(mode) + hi + mar_inc() + lo

def inx_dex(cnt):
    if CFG['Z16_OPTION_A']:
        return [st(cnt={cnt}),
                st(src='X', byte='H', sel='ZBYTE', ld={'NZ'}),
                st(src='X', byte='L', sel='ZACC', ld={'NZ'}, end=True)]
    return [st(cnt={cnt}), st(src='X', byte='L', sel='ALU', ld={'NZ'}, end=True)]

# =========================================================================
# THE INSTRUCTION SET
# =========================================================================
UNVERIFIED = {}   # opcode -> reason (generated, but depends on an unconfirmed detail)

def body_for(op):
    mn, mode = OPCODES[op]
    acc = mn[-1] if mn[-1] in 'AB' and len(mn) == 4 else None
    base = mn[:3]
    if base in ('SUB', 'CMP', 'SBC', 'AND', 'BIT', 'LDA', 'STA', 'EOR', 'ADC', 'ORA', 'ADD') and acc:
        return alu8(base, acc, mode)
    if mode == INH and acc and base in ('NEG', 'COM', 'LSR', 'ROR', 'ASR', 'ASL', 'ROL', 'DEC', 'INC', 'TST', 'CLR'):
        return rmw(base, acc)
    if mode in (IDX, EXT) and mn in ('NEG', 'COM', 'LSR', 'ROR', 'ASR', 'ASL', 'ROL', 'DEC', 'INC', 'TST', 'CLR'):
        return rmw(mn, mode)
    if mn == 'JMP':
        if mode == EXT:
            return [next_byte(), st(src='MEM', temp=True),
                    st(mar='PC', src='VEC', byte='H', alu='AND', b='TEMP', res=True),
                    st(src='MEM', dst='PC', byte='L'),
                    st(src='ALU', dst='PC', byte='H', end=True)]
        if CFG['MAR_READBACK'] == 'MUX':
            return idx_target_hi() + [st(src='ALU', dst='PC', byte='H'),
                                      st(src='X', byte='L', alu='ADD', b='TEMP', res=True),
                                      st(src='ALU', dst='PC', byte='L', end=True)]
        return ea(IDX) + mar_to_pc()
    if mn == 'JSR':
        if mode == EXT:
            return [next_byte(), st(src='MEM', temp=True), next_byte(),
                    st(src='MEM', alu='OR', b='00', res=True)] + jsr_tail()
        if CFG['MAR_READBACK'] == 'MUX':
            return idx_target_hi() + [
                st(src='ALU', shift='LOAD', note='Q<-target hi'),
                st(src='X', byte='L', alu='ADD', b='TEMP', res=True, note='R<-target lo'),
                st(src='SHIFT', temp=True, note='TEMP<-target hi')] + jsr_tail()
        return ea(IDX) + [st(src='MAR', byte='H', temp=True),
                          st(src='MAR', byte='L', alu='OR', b='00', res=True)] + jsr_tail()
    if mode == REL and CFG['MAR_READBACK'] == 'MUX':
        if mn == 'BSR':
            return rel_head() + push('PC', 'L') + push('PC', 'H') + rel_tail(False)
        return rel_head() + rel_tail(True)
    if mode == REL:
        if mn == 'BSR':
            t = rel_target()
            return t[:4] + push('PC', 'L') + push('PC', 'H') + t[4:] + mar_to_pc()
        return rel_target() + mar_to_pc(br=True)
    if mn == 'LDX': return ld16('X', mode)
    if mn == 'LDS': return ld16('SP', mode)
    if mn == 'STX': return st16('X', mode)
    if mn == 'STS': return st16('SP', mode)
    if mn == 'CPX': return cpx(mode)
    # ---- inherent ----
    E = lambda **k: [st(end=True, **k)]
    simple = {
        'NOP': E(),
        'CLC': E(sel='CLR', ld={'C'}), 'SEC': E(sel='SET', ld={'C'}),
        'CLV': E(sel='CLR', ld={'V'}), 'SEV': E(sel='SET', ld={'V'}),
        'CLI': E(sel='CLR', ld={'I'}), 'SEI': E(sel='SET', ld={'I'}),
        'TAP': E(src='A', sel='BUS', ld={'NZ', 'V', 'C', 'H', 'I'}),
        'TPA': E(src='CCR', dst='A'),
        'INS': E(cnt={'SP_INC'}), 'DES': E(cnt={'SP_DEC'}),
    }
    if CFG['I_LOAD_BEFORE_UEND']:
        simple['CLI'] = [st(sel='CLR', ld={'I'}), st(end=True)]
        simple['SEI'] = [st(sel='SET', ld={'I'}), st(end=True)]
        simple['TAP'] = [st(src='A', sel='BUS', ld={'NZ', 'V', 'C', 'H', 'I'}), st(end=True)]
    if mn in simple: return simple[mn]
    if mn == 'TAB': return [st(src='A', dst='B', sel='ALU', ld={'NZ'}), st(sel='CLR', ld={'V'}, end=True)]
    if mn == 'TBA': return [st(src='B', dst='A', sel='ALU', ld={'NZ'}), st(sel='CLR', ld={'V'}, end=True)]
    if mn in ('ABA', 'SBA', 'CBA'):
        alu, inv, cin, fl, wb = ARITH[{'ABA': 'ADD', 'SBA': 'SUB', 'CBA': 'CMP'}[mn]]
        last = st(src='ALU', sel='ALU', ld={'NZ'}, end=True)
        if wb: last['dst'] = 'A'
        return [st(src='B', temp=True),
                st(src='A', alu=alu, inv=inv, b='TEMP', res=True, sel='ALU', ld=fl), last]
    if mn == 'DAA' and not CFG['DAA_C_OR']:
        # C = old C OR carry equals "correction >= $60"; 3 x correction carries exactly then.
        return [st(src='A', temp=True, alu='ADD', b='DAA', res=True, note='TEMP<-A, R<-A+corr'),
                st(src='ALU', dst='A', sel='ALU', ld={'NZ'}, alu='ADD', inv=1, b='TEMP',
                   res=True, note='A<-R (N,Z); R<-R-TEMP = corr'),
                st(src='ALU', temp=True, note='TEMP<-corr'),
                st(src='ALU', alu='ADD', b='TEMP', res=True, note='R<-2*corr'),
                st(src='ALU', alu='ADD', b='TEMP', sel='ALU', ld={'C'}, end=True,
                   note='C <- carry(3*corr) = corr>=$60')]
    if mn == 'DAA':
        return [st(src='A', alu='ADD', b='DAA', res=True, sel='ALU', ld={'C'}),
                st(src='ALU', dst='A', sel='ALU', ld={'NZ'}, end=True)]
    if mn == 'INX': return inx_dex('X_INC')
    if mn == 'DEX': return inx_dex('X_DEC')
    if mn == 'TSX': return [st(src='SP', byte='H', dst='X'), st(src='SP', byte='L', dst='X'),
                            st(cnt={'X_INC'}, end=True)]
    if mn == 'TXS': return [st(src='X', byte='H', dst='SP'), st(src='X', byte='L', dst='SP'),
                            st(cnt={'SP_DEC'}, end=True)]
    if mn in ('PSHA', 'PSHB'):
        p = push(mn[-1]); p[-1]['end'] = True; return p
    if mn in ('PULA', 'PULB'):
        return [st(cnt={'SP_INC'}), st(mar='SP'), mg(pull_into(mn[-1]), dict(end=True))]
    if mn == 'RTS':
        return [st(cnt={'SP_INC'}), st(mar='SP', cnt={'SP_INC'}), pull_into('PC', 'H'),
                st(mar='SP'), mg(pull_into('PC', 'L'), dict(end=True))]
    if mn == 'RTI':
        s = [st(cnt={'SP_INC'})]
        order = [('CCR', None), ('B', None), ('A', None), ('X', 'H'), ('X', 'L'), ('PC', 'H'), ('PC', 'L')]
        for i, (d, b) in enumerate(order):
            last = i == len(order) - 1
            s.append(st(mar='SP', cnt=set() if last else {'SP_INC'}))
            s.append(pull_into(d, b))
        s[-1]['end'] = True
        return s
    if mn == 'SWI':
        return push_all() + vector_fetch()
    if mn == 'WAI':
        return push_all() + [st(halt=True)] + vector_fetch(nmi_clr=True)
    raise ValueError(f'no microcode for {mn} {mode}')

def reset_body():
    return vector_fetch()

def interrupt_body():
    return push_all() + vector_fetch(nmi_clr=True)

# =========================================================================
# BUILD
# =========================================================================
errors, warnings = [], []
IDLE_END = st(end=True)

def build():
    errors.clear(); warnings.clear(); UNVERIFIED.clear()
    if CFG['SHIFT_C_TAP'] == 'SWAPPED' and CFG['SHIFT_V_C'] != 'CCR_C':
        errors.append("CFG: SHIFT_C_TAP='SWAPPED' only has a sequence with SHIFT_V_C='CCR_C'; "
                      "with 'ALU_C' LSR/ASR would take C from the swapped tap unchanged")
    blocks = {}
    for op in OPCODES:
        blocks[op] = FETCH + body_for(op)
    blocks[0x00] = FETCH + reset_body()
    blocks[0x02] = (interrupt_body() if CFG['INT_RETIMED'] else FETCH + interrupt_body())
    if not CFG['RESET_HOLDS_IR']:
        warnings.append('RESET_HOLDS_IR is off: reset fetches a random opcode from $0000 and will not work')
    if not CFG['INT_RETIMED']:
        warnings.append('INT_RETIMED is off: IRQ/NMI change the ROM address mid-step and will not work')
    if not CFG['Z16_OPTION_A']:
        warnings.append('Z16_OPTION_A is off: INX/DEX/CPX/LDX/LDS/STX/STS set Z from one byte only')
    for b, steps in blocks.items():
        name = 'RESET' if b == 0 else 'IRQ/NMI' if b == 2 else OPCODES[b][0]
        if len(steps) > 32:
            errors.append(f'${b:02X} {name}: {len(steps)} steps > 32')
        for i, s in enumerate(steps):
            check_step(s, f'${b:02X} {name} step {i}')
            if s.get('end') and i != len(steps) - 1:
                errors.append(f'${b:02X} {name}: END before last step')
        if not steps[-1].get('end'):
            errors.append(f'${b:02X} {name}: last step has no END')
    # every block entered from step 0 by a normal instruction end must start with FETCH
    fw = [encode(s) for s in FETCH]
    for b, steps in blocks.items():
        if b == 0x02 and CFG['INT_RETIMED']:
            continue
        if [encode(s) for s in steps[:2]] != fw:
            errors.append(f'${b:02X}: steps 0-1 differ from fetch prologue')
    # step 0 of block $00 must not end (RESET_LATCH S~/CLR~ both low)
    if blocks[0][0].get('end'):
        errors.append('block $00 step 0 asserts UEND')
    return blocks

def images(blocks):
    roms = [bytearray(8192) for _ in range(NROMS)]
    filler_nop = FETCH + [IDLE_END]
    for blk in range(256):
        steps = blocks.get(blk, filler_nop)
        for step in range(32):
            s = steps[step] if step < len(steps) else IDLE_END
            w = encode(s)
            for r in range(NROMS):
                roms[r][(blk << 5) | step] = w[r]
    return roms

def ihex(data):
    out = []
    for a in range(0, len(data), 16):
        chunk = data[a:a + 16]
        rec = [len(chunk), a >> 8, a & 0xFF, 0] + list(chunk)
        out.append(':' + ''.join(f'{x:02X}' for x in rec) + f'{(-sum(rec)) & 0xFF:02X}')
    out.append(':00000001FF')
    return '\n'.join(out) + '\n'

def listing(blocks):
    L = ['6800 microcode listing', f'config: {CFG}', '',
         'ROM bytes per step shown as ROM0..ROM5', '']
    for b in sorted(blocks):
        steps = blocks[b]
        name = 'RESET (block $00)' if b == 0 else 'IRQ/NMI (block $02)' if b == 2 else \
            f'{OPCODES[b][0]} {OPCODES[b][1]}'
        flag = f'   ** UNVERIFIED: {UNVERIFIED[b]}' if b in UNVERIFIED else ''
        L.append(f'${b:02X}  {name}  ({len(steps)} steps){flag}')
        for i, s in enumerate(steps):
            w = encode(s)
            L.append(f'   {(b << 5) | i:04X} {i:2d}  ' + ' '.join(f'{x:02X}' for x in w) + '  ' + fmt(s))
        L.append('')
    return '\n'.join(L)

def main(outdir='out'):
    os.makedirs(outdir, exist_ok=True)
    blocks = build()
    for w in warnings: print('WARNING:', w)
    if errors:
        print(f'{len(errors)} ERRORS:'); [print('  ' + e) for e in errors[:60]]
        sys.exit(1)
    roms = images(blocks)
    for r in range(NROMS):
        open(f'{outdir}/ucode_rom{r}.bin', 'wb').write(roms[r])
        open(f'{outdir}/ucode_rom{r}.hex', 'w').write(ihex(roms[r]))
    open(f'{outdir}/ucode_listing.txt', 'w').write(listing(blocks))
    lengths = sorted(((len(s), b) for b, s in blocks.items()), reverse=True)
    print(f'{len(OPCODES)} opcodes + RESET + IRQ/NMI generated, 0 errors')
    print('longest:', ', '.join(f"{'RESET' if b == 0 else 'IRQ' if b == 2 else OPCODES[b][0]}={n}" for n, b in lengths[:5]))
    if UNVERIFIED:
        print('unverified:', ', '.join(f'${o:02X} {OPCODES[o][0]}' for o in sorted(UNVERIFIED)))
    return blocks, roms

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'out')
