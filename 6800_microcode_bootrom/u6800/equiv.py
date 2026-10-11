#!/usr/bin/env python3
"""Random equivalence test: microcode ROM images (usim) vs instruction-level reference (ref6800)."""
import os, sys, random
import ucode_gen
from m6800 import OPCODES
from ref6800 import CPU6800
from usim import MicroCPU, SimError

def load_roms(d='out'):
    return [open(f'{d}/ucode_rom{i}.bin', 'rb').read() for i in range(6)]

def run(n=200, seed=1, skip=('WAI',), verbose=False):
    roms = load_roms()
    rnd = random.Random(seed)
    fails = {}
    for op, (mn, mode) in sorted(OPCODES.items()):
        if mn in skip: continue
        for t in range(n):
            mem0 = bytearray(rnd.getrandbits(8) for _ in range(65536)) if t == 0 or t % 16 == 0 else mem0
            m1, m2 = bytearray(mem0), bytearray(mem0)
            pc = rnd.randrange(0x10000)
            m1[pc] = m2[pc] = op
            st = dict(a=rnd.getrandbits(8), b=rnd.getrandbits(8), x=rnd.getrandbits(16),
                      sp=rnd.getrandbits(16), cc=0xC0 | rnd.getrandbits(6))
            ref = CPU6800(lambda a: m1[a], lambda a, v: m1.__setitem__(a, v))
            for k, v in st.items(): setattr(ref, k, v)
            ref.pc = pc
            u = MicroCPU(roms, lambda a: m2[a], lambda a, v: m2.__setitem__(a, v))
            for k, v in st.items(): setattr(u, k, v)
            u.start_at(pc)
            try:
                ref.step(); u.run_instruction()
            except SimError as e:
                fails.setdefault(op, []).append(f'SimError {e}'); break
            r1 = dict(a=ref.a, b=ref.b, x=ref.x, sp=ref.sp, pc=ref.pc, cc=ref.cc | 0xC0)
            r2 = u.regs()
            if mn == 'DAA':
                r1['cc'] &= ~0x02; r2['cc'] &= ~0x02
            if r1 != r2 or m1 != m2:
                diff = {k: (f'{r1[k]:X}', f'{r2[k]:X}') for k in r1 if r1[k] != r2[k]}
                md = [f'{a:04X}:{m1[a]:02X}/{m2[a]:02X}' for a in range(65536) if m1[a] != m2[a]][:4]
                fails.setdefault(op, []).append(f'state {st} pc={pc:04X} ref/usim {diff} mem {md}')
                if len(fails[op]) >= 3: break
    return fails

if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    f = run(n)
    tested = len([o for o in OPCODES if OPCODES[o][0] != 'WAI'])
    print(f'{tested} opcodes x {n} random cases: {tested - len(f)} pass, {len(f)} fail')
    for op, msgs in sorted(f.items()):
        print(f'${op:02X} {OPCODES[op][0]} {OPCODES[op][1]}')
        for m in msgs[:2]: print('    ' + m)
