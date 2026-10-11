#!/usr/bin/env python3
"""WAI / NMI / SWI interaction tests on the microcode (HALT wake fix + NMI-clear option A)."""
from usim import MicroCPU
from equiv import load_roms

IRQH, SWIH, NMIH, CODE = 0x1000, 0x2000, 0x3000, 0x0400

def machine():
    mem = bytearray(65536)
    for v, a in ((0xFFF8, IRQH), (0xFFFA, SWIH), (0xFFFC, NMIH)):
        mem[v], mem[v + 1] = a >> 8, a & 0xFF
    for h in (IRQH, SWIH, NMIH):
        mem[h:h + 16] = bytes([0x01] * 16)          # NOPs
    cpu = MicroCPU(load_roms(), lambda a: mem[a], lambda a, v: mem.__setitem__(a, v))
    cpu.sp, cpu.a, cpu.b, cpu.x = 0x7F00, 0x11, 0x22, 0x3344
    return cpu, mem

def ticks(cpu, n):
    for _ in range(n):
        cpu.tick()

def frame(mem, sp):          # registers stacked below sp (SP after stacking = sp - 7)
    f = mem[sp - 6:sp + 1]
    return dict(cc=f[0], b=f[1], a=f[2], x=f[3] << 8 | f[4], pc=f[5] << 8 | f[6])

def boundary(cpu):            # run to the end of the current sequence
    while cpu.step != 0 or cpu.halted:
        cpu.tick()

results = []
def check(name, cond, info=''):
    results.append((name, cond)); print(('PASS ' if cond else 'FAIL ') + name, info)

# 1. WAI, I clear, IRQ arrives later -> wakes, IRQ vector, one frame, no re-entry
cpu, mem = machine(); mem[CODE] = 0x3E; cpu.cc = 0xC0; cpu.start_at(CODE)
ticks(cpu, 40)
check('WAI halts with no request', cpu.halted)
cpu.irq_line = 1; boundary(cpu)
f = frame(mem, 0x7F00)
check('IRQ wake -> IRQ vector', cpu.pc == IRQH and cpu.sp == 0x7EF9, f'pc={cpu.pc:04X} sp={cpu.sp:04X}')
check('stacked PC = after WAI', f['pc'] == CODE + 1 and f['a'] == 0x11 and f['x'] == 0x3344)
check('I set in handler', cpu.cc & 0x10 != 0)
cpu.run_instruction()
check('no second IRQ entry', cpu.pc == IRQH + 1 and cpu.sp == 0x7EF9)

# 2. WAI, I set, IRQ asserted -> stays halted
cpu, mem = machine(); mem[CODE] = 0x3E; cpu.cc = 0xD0; cpu.start_at(CODE)
cpu.irq_line = 1; ticks(cpu, 500)
check('masked IRQ does not wake WAI', cpu.halted)
cpu.nmi(); boundary(cpu)
check('...but NMI does', cpu.pc == NMIH)

# 3. WAI, NMI -> NMI vector exactly once
cpu, mem = machine(); mem[CODE] = 0x3E; cpu.cc = 0xD0; cpu.start_at(CODE)
ticks(cpu, 40); cpu.nmi(); boundary(cpu)
check('NMI wake -> NMI vector', cpu.pc == NMIH and cpu.sp == 0x7EF9, f'pc={cpu.pc:04X} sp={cpu.sp:04X}')
check('NMI_PENDING cleared', cpu.nmi_pending == 0)
cpu.run_instruction(); cpu.run_instruction()
check('NMI handler not re-entered', cpu.pc == NMIH + 2 and cpu.sp == 0x7EF9, f'pc={cpu.pc:04X} sp={cpu.sp:04X}')

# 4. NMI arrives while WAI is still stacking -> never halts, NMI once
cpu, mem = machine(); mem[CODE] = 0x3E; cpu.cc = 0xD0; cpu.start_at(CODE)
ticks(cpu, 6); cpu.nmi()
halted_seen = False
while cpu.step != 0 or cpu.halted:
    halted_seen |= cpu.halted; cpu.tick()
check('NMI during stacking: no halt', not halted_seen and cpu.pc == NMIH and cpu.sp == 0x7EF9)
cpu.run_instruction()
check('...and not re-entered', cpu.pc == NMIH + 1 and cpu.sp == 0x7EF9)

# 5. SWI with NMI pending -> SWI vector, then NMI taken (handler PC = SWI handler entry)
cpu, mem = machine(); mem[CODE] = 0x3F; cpu.cc = 0xC0; cpu.start_at(CODE)
ticks(cpu, 4); cpu.nmi()
cpu.run_sequence()
check('SWI takes SWI vector even with NMI pending', cpu.pc == SWIH and cpu.int_taking == 1)
cpu.run_sequence()
f = frame(mem, 0x7EF9)
check('NMI taken after SWI, stacked PC = SWI handler', cpu.pc == NMIH and f['pc'] == SWIH and cpu.sp == 0x7EF2)

# 6. ordinary NMI between instructions -> taken once
cpu, mem = machine(); mem[CODE:CODE + 3] = bytes([0x01, 0x01, 0x01]); cpu.cc = 0xD0; cpu.start_at(CODE)
cpu.nmi(); cpu.run_instruction()
check('NMI entry', cpu.pc == NMIH and cpu.sp == 0x7EF9)
cpu.run_instruction()
check('NMI not re-entered', cpu.pc == NMIH + 1)

print(f'{sum(c for _, c in results)}/{len(results)} pass')
