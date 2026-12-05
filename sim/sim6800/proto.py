"""Microcode workaround prototypes, applied to a private copy of ``ucode_gen``.

The repo's ``ucode_gen.py`` and ROM images are not modified. This module loads ``ucode_gen.py``
as a separate module object, replaces some of its building blocks, and writes ROM images to a
directory of your choice, so the simulator can run them (``--ucode DIR`` or
``SIM6800_UCODE=DIR``) before anything is burned.

    python3 -m sim6800.proto -o DIR [--fix NAME ...] [--listing]

Each fix follows a verdict in sim/DISCREPANCIES.md ("Fix-path verdicts"). All are on by default.

  D04   SHIFT_V_C = 'CCR_C' (the board's U59B takes the stored C; config change only)
  D03   LSR/ASR take C from the adder (m AND 1, then + $FF in HOLD mode). Needs D04.
  D05   DAA: C = (3 x correction) carry, i.e. correction >= $60 (keeps a previous carry)
  D01   no step reads the MAR back (vectors, branches/BSR, JMP/JSR IDX), plus D-14: every
        bus->PC load flips BYTE_SEL. Fixes D-02 as well (branch high byte carry).
  D01W  16-bit LDX/LDS/STX/STS/CPX in DIR/EXT/IDX without reading the MAR back
"""
import argparse
import importlib.util
import os
import sys

from . import paths

ALL_FIXES = ('D04', 'D03', 'D05', 'D01', 'D01W')
REQUIRES = {'D03': {'D04'}}


def load_generator(name='ucode_gen_proto'):
    """A fresh, private module object for ucode_gen.py (patches never leak into the real one)."""
    if paths.UCODE_DIR not in sys.path:
        sys.path.insert(0, paths.UCODE_DIR)       # for its "from m6800 import ..."
    spec = importlib.util.spec_from_file_location(name, os.path.join(paths.UCODE_DIR,
                                                                     'ucode_gen.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def apply_fixes(ug, fixes):
    fixes = set(fixes)
    for f, req in REQUIRES.items():
        if f in fixes and not req <= fixes:
            raise ValueError(f'{f} needs {sorted(req)}')
    st, mg, first, next_byte = ug.st, ug.mg, ug.first, ug.next_byte
    IDX, EXT, DIR, IMM16 = ug.IDX, ug.EXT, ug.DIR, ug.IMM16

    # ---- D-04: config ---------------------------------------------------------------------
    if 'D04' in fixes:
        ug.CFG['SHIFT_V_C'] = 'CCR_C'

    # ---- D-03: LSR/ASR carry from the adder ----------------------------------------------
    if 'D03' in fixes:
        orig_rmw = ug.rmw

        def rmw(op, tgt):
            if op not in ('LSR', 'ASR'):
                return orig_rmw(op, tgt)
            mem = tgt in (IDX, EXT)
            pre = ug.ea(tgt) if mem else []
            src = 'MEM' if mem else tgt
            fill = '0' if op == 'LSR' else 'Q7'
            wb = st(src='SHIFT', sel='ALU', ld={'NZ', 'V'}, shift='RIGHT', fill=fill, end=True)
            wb.update({'we': True} if mem else {'dst': tgt})
            return pre + [
                st(src=src, shift='LOAD', alu='AND', b='01', res=True, note='R<-m&1'),
                st(shift='RIGHT', fill=fill),
                st(src='ALU', alu='ADD', b='FF', sel='ALU', ld={'C'}, note='C<-m&1 (adder)'),
                mg(wb, dict(note='V = N xor new C (U59B, stored C)'))]
        ug.rmw = rmw

    # ---- D-05: DAA carry -----------------------------------------------------------------
    if 'D05' in fixes:
        orig_body = ug.body_for

        def body_for(op):
            if ug.OPCODES[op][0] != 'DAA':
                return orig_body(op)
            return [st(src='A', temp=True, alu='ADD', b='DAA', res=True,
                       note='TEMP<-A, R<-A+corr'),
                    st(src='ALU', dst='A', sel='ALU', ld={'NZ'}, alu='ADD', inv=1, b='TEMP',
                       res=True, note='A<-R (N,Z); R<-R-TEMP = corr'),
                    st(src='ALU', temp=True, note='TEMP<-corr'),
                    st(src='ALU', alu='ADD', b='TEMP', res=True, note='R<-2*corr'),
                    st(src='ALU', alu='ADD', b='TEMP', sel='ALU', ld={'C'}, end=True,
                       note='C <- carry(3*corr) = corr>=$60')]
        ug.body_for = body_for

    # ---- D-01 (PC side) + D-14 -----------------------------------------------------------
    if 'D01' in fixes:
        byte_sel = ug.SIG['BYTE_SEL']
        orig_encode = ug.encode

        def encode(s):
            w = orig_encode(s)
            if s.get('dst') == 'PC':
                # D-14: U84C/D load PC.L when BYTE_SEL = 1. Only safe if nothing else in the
                # step uses BYTE_SEL.
                assert s.get('src') not in ug.BYTE_USERS_SRC, s
                assert s.get('mar') not in ('ALU', 'DATA'), s
                w[byte_sel[1]] ^= 1 << byte_sel[2]
            return w
        ug.encode = encode

        def vector_fetch(nmi_clr=False):
            return [st(src='VEC', byte='H', mar='DATA', sel='SET', ld={'I'}),
                    st(src='VEC', byte='L', mar='DATA', nmiclr=nmi_clr, alu='ADD', b='01',
                       res=True, note='R<-VEC.L+1 (VEC may change after NMI_CLR)'),
                    st(src='MEM', dst='PC', byte='H'),
                    st(src='ALU', mar='DATA', byte='L', note='MAR.L<-R'),
                    st(src='MEM', dst='PC', byte='L', end=True)]
        ug.vector_fetch = vector_fetch

        def rel_head():
            """MAR at the offset, PC past it. Leaves TEMP = offset, R = PC.H + sign."""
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

        def jmp_idx_target():
            """ea(IDX) without the MAR: R = target hi, then the caller needs target lo."""
            return [next_byte(),
                    st(src='MEM', temp=True),
                    st(src='X', byte='L', alu='ADD', b='TEMP', mar='ALU', note='carry'),
                    st(src='X', byte='H', alu='ADD', b='00', mar='ALU', res=True,
                       note='R<-X.H+EA')]

        orig_body2 = ug.body_for

        def body_for(op):
            mn, mode = ug.OPCODES[op]
            if mode == ug.REL:
                head = rel_head()
                if mn == 'BSR':
                    return head + ug.push('PC', 'L') + ug.push('PC', 'H') + rel_tail(False)
                return head + rel_tail(True)
            if mn == 'JMP' and mode == IDX:
                return jmp_idx_target() + [
                    st(src='ALU', dst='PC', byte='H'),
                    st(src='X', byte='L', alu='ADD', b='TEMP', res=True),
                    st(src='ALU', dst='PC', byte='L', end=True)]
            if mn == 'JSR' and mode == IDX:
                return jmp_idx_target() + [
                    st(src='ALU', shift='LOAD', note='Q<-target hi'),
                    st(src='X', byte='L', alu='ADD', b='TEMP', res=True, note='R<-target lo'),
                    st(src='SHIFT', temp=True, note='TEMP<-target hi')] + ug.jsr_tail()
            return orig_body2(op)
        ug.body_for = body_for

    # ---- D-01: 16-bit loads, stores, CPX -------------------------------------------------
    if 'D01W' in fixes:
        def addr16(mode):
            """Steps leaving MAR = EA, plus the steps that later make MAR = EA + 1.
            DIR: '299 = EA lo. EXT: '299 = EA lo, R = EA hi."""
            if mode == DIR:
                return ([next_byte(),
                         st(src='MEM', shift='LOAD', note="Q<-EA lo"),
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
                         st(src='ALU', byte='H', alu='ADD', b='00', mar='ALU',
                            note='MAR.H <- R+EA')])
            raise ValueError(mode)

        def idx_again(dec=True):
            """MAR <- X + offset again (TEMP = offset), after an X_INC; X_DEC restores X."""
            return [st(src='X', byte='L', alu='ADD', b='TEMP', mar='ALU'),
                    st(src='X', byte='H', alu='ADD', b='00', mar='ALU',
                       cnt={'X_DEC'} if dec else set(), note='+EA_CARRY')]

        z16 = ug.z16_lo
        VCLR = ug.VCLR

        def ld16(reg, mode):
            hi = st(src='MEM', dst=reg, byte='H', sel='ALU', ld={'NZ'})
            lo = z16(st(src='MEM', dst=reg, byte='L', end=True))
            if mode == IMM16:
                return [mg(next_byte(), VCLR), hi, next_byte(), lo]
            if mode == IDX:
                if reg == 'X':      # X is overwritten: park the high byte in the '299
                    return first(ug.ea(IDX), VCLR) + [
                        st(src='MEM', shift='LOAD', sel='ALU', ld={'NZ'}, cnt={'X_INC'},
                           note='Q<-hi'),
                        *idx_again(dec=False),
                        {**z16(st(src='MEM', dst='X', byte='L')), 'end': False},
                        st(src='SHIFT', dst='X', byte='H', end=True)]
                return first(ug.ea(IDX), VCLR) + [mg(hi, dict(cnt={'X_INC'}))] + \
                    idx_again() + [lo]
            a, inc = addr16(mode)
            return first(a, VCLR) + [hi] + inc + [lo]

        def st16(reg, mode):
            hi = st(src=reg, byte='H', we=True, sel='ALU', ld={'NZ'})
            lo = z16(st(src=reg, byte='L', we=True, end=True))
            if mode == IDX:
                if reg == 'X':      # X is on the bus while RAM latches: count in its own step
                    return first(ug.ea(IDX), VCLR) + [hi, st(cnt={'X_INC'})] + \
                        idx_again() + [lo]
                return first(ug.ea(IDX), VCLR) + [mg(hi, dict(cnt={'X_INC'}))] + \
                    idx_again() + [lo]
            a, inc = addr16(mode)
            return first(a, VCLR) + [hi] + inc + [lo]

        def cpx(mode):
            hi_rd = st(src='MEM', temp=True)
            hi = [st(src='X', byte='H', alu='ADD', inv=1, b='TEMP', res=True, sel='ALU',
                     ld={'V'}),
                  st(src='ALU', sel='ALU', ld={'NZ'})]
            lo = [st(src='MEM', temp=True),
                  st(src='X', byte='L', alu='ADD', inv=1, b='TEMP', res=True),
                  z16(st(src='ALU', end=True))]
            if mode == IMM16:
                return [next_byte(), hi_rd] + hi + [next_byte()] + lo
            if mode == IDX:         # TEMP must keep the offset: high operand via the '299
                return ug.ea(IDX) + [st(src='MEM', shift='LOAD', cnt={'X_INC'}, note='Q<-hi')] \
                    + idx_again() + [st(src='SHIFT', temp=True)] + hi + lo
            a, inc = addr16(mode)
            return a + [hi_rd] + inc + hi + lo

        ug.ld16, ug.st16, ug.cpx = ld16, st16, cpx
    return ug


def build_images(fixes=ALL_FIXES):
    """Returns (blocks, images, generator module). Raises if the generator reports errors."""
    ug = apply_fixes(load_generator(), fixes)
    blocks = ug.build()
    if ug.errors:
        raise ValueError('generator errors:\n  ' + '\n  '.join(ug.errors[:40]))
    if {'D01', 'D01W'} <= set(fixes):
        reads = [f'${b:02X} step {i}' for b, steps in blocks.items()
                 for i, s in enumerate(steps) if s.get('src') == 'MAR']
        if reads:
            raise ValueError('MAR still read back: ' + ', '.join(reads))
    return blocks, ug.images(blocks), ug


def write_images(outdir, fixes=ALL_FIXES, listing=False):
    blocks, imgs, ug = build_images(fixes)
    os.makedirs(outdir, exist_ok=True)
    for i, img in enumerate(imgs):
        with open(os.path.join(outdir, f'ucode_rom{i}.bin'), 'wb') as f:
            f.write(img)
    if listing:
        with open(os.path.join(outdir, 'ucode_listing.txt'), 'w') as f:
            f.write(ug.listing(blocks))
    return blocks


def main(argv=None):
    ap = argparse.ArgumentParser(description='Write prototype microcode images (see module doc).')
    ap.add_argument('-o', '--out', required=True)
    ap.add_argument('--fix', action='append', choices=ALL_FIXES,
                    help='apply only these fixes (repeatable; default: all)')
    ap.add_argument('--listing', action='store_true')
    a = ap.parse_args(argv)
    fixes = tuple(a.fix) if a.fix else ALL_FIXES
    blocks = write_images(a.out, fixes, a.listing)
    longest = sorted(((len(s), b) for b, s in blocks.items()), reverse=True)[:5]
    print(f'fixes {", ".join(fixes)} -> {a.out}')
    print('longest blocks: ' + ', '.join(f'${b:02X}={n}' for n, b in longest))


if __name__ == '__main__':
    main()
