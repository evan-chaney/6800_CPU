#!/usr/bin/env python3
"""
system.py - whole-machine simulation: memory map, hex display, ESP32 serial bridge.

  python3 system.py ref   out/boot.bin          instruction-level reference CPU
  python3 system.py micro /tmp/boot_sim.bin     the microcode ROM images (usim)
"""
import sys
from ref6800 import CPU6800
from usim import MicroCPU, SimError

class ESP32:
    """bridge model: ENQ->ACK, BEL->IRQ low, DC1->IRQ released, rest is terminal text"""
    def __init__(self, script=()):
        self.rx, self.out, self.irq, self.script = [], bytearray(), 0, list(script)
    def from_cpu(self, b):
        if b == 0x05: self.rx.append(0x06)
        elif b == 0x07: self.irq = 1
        elif b == 0x11: self.irq = 0
        else: self.out.append(b)
    def poll(self):
        # feed the next scripted chunk once the CPU is waiting at a prompt
        if not self.rx and self.script:
            wait_for, send = self.script[0]
            if self.out.endswith(wait_for.encode()):
                self.script.pop(0)
                self.rx += list(send.encode())

class Machine:
    def __init__(self, rom, esp):
        self.ram = bytearray(0x8000)
        self.rom = bytearray(rom)
        self.esp = esp
        self.disp = []
    def read(self, a):
        if a < 0x8000: return self.ram[a]
        if a >= 0xE000: return self.rom[a - 0xE000]
        if a == 0x8000: return self.esp.rx.pop(0) if self.esp.rx else 0
        if a == 0x8001: return (1 if self.esp.rx else 0) | 2
        return 0xFF
    def write(self, a, v):
        if a < 0x8000: self.ram[a] = v
        elif a == 0x8000: self.esp.from_cpu(v)
        elif a == 0x8002:
            if not self.disp or self.disp[-1] != v: self.disp.append(v)

def run(kind, rom, script, max_instr=3_000_000, nmi_at=None):
    esp = ESP32(script)
    m = Machine(rom, esp)
    if kind == 'ref':
        cpu = CPU6800(m.read, m.write)
        cpu.reset()
    else:
        roms = [open(f'out/ucode_rom{i}.bin', 'rb').read() for i in range(6)]
        cpu = MicroCPU(roms, m.read, m.write)
        cpu.reset()
        cpu.run_sequence()          # reset block
    n = 0
    while n < max_instr:
        n += 1
        esp.poll()
        if nmi_at and esp.out.endswith(nmi_at.encode()) and not getattr(run, 'nmi_done', 0):
            run.nmi_done = 1
            if kind == 'ref': cpu.interrupt(0xFFFC)
            else: cpu.nmi()
        if kind == 'ref':
            if esp.irq and not cpu.cc & 0x10:
                cpu.interrupt(0xFFF8)
            pc = cpu.pc
            cpu.step()
            if cpu.pc == pc: break                      # BRA * : stopped
        else:
            cpu.irq_line = esp.irq
            pc = cpu.pc
            cpu.run_instruction()
            if cpu.pc == pc and cpu.ir == 0x20: break
        if not script_left(esp) and esp.out.endswith(b'\r\n>') and esp.out.count(b'>') > 6:
            break
    return m, esp, n, cpu

def script_left(esp):
    return bool(esp.script or esp.rx)

SCRIPT = [
    ('>', 'L'),
    ('L', open('out/test_prog.s19').read().replace('\n', '\r\n')),
    ('>', 'G0100\r'),
    ('>', 'R'),
    ('>', 'C'),
    ('>', 'M0200'), (' ', '12'), (' ', '34'), (' ', '\r'),
    ('>', 'D0200\r'),
    ('>', 'G\r'),          # S9 address = 0 (no START label) -> not used; re-run via explicit address below
]
SCRIPT[-1] = ('>', 'G0100\r')

if __name__ == '__main__':
    kind, path = sys.argv[1], sys.argv[2]
    rom = open(path, 'rb').read()
    m, esp, n, cpu = run(kind, rom, SCRIPT, nmi_at=None)
    print(f'{kind}: {n} instructions' + (f', {cpu.ucycles} microsteps' if kind == 'micro' else ''))
    print('display sequence:', ' '.join(f'{d:02X}' for d in m.disp))
    print('--- terminal ---')
    print(esp.out.decode(errors='replace').replace('\r', ''))

def post_cycles(rom):
    """microsteps from reset until the monitor banner (POST duration)"""
    esp = ESP32(); m = Machine(rom, esp)
    roms = [open(f'out/ucode_rom{i}.bin', 'rb').read() for i in range(6)]
    cpu = MicroCPU(roms, m.read, m.write); cpu.reset(); cpu.run_sequence()
    marks = {}
    last = None
    while not esp.out.endswith(b'help)'):
        cpu.irq_line = esp.irq
        cpu.run_instruction()
        if m.disp and m.disp[-1] != last:
            last = m.disp[-1]; marks[last] = cpu.ucycles
    return cpu.ucycles, marks
