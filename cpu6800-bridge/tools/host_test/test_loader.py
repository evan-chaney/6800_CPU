#!/usr/bin/env python3
"""
Host test: the bridge's real C code (ctrl.c + loader_sm.c, via ctypes) driving the
real boot ROM on the Python 6800 simulator.  Checks POST link check (ENQ/ACK),
the IRQ test (BEL/DC1), a full S-record upload with autorun, recovery from a
corrupted line, and the failure path when no monitor prompt appears.
"""
import argparse, ctypes, os, sys

ap = argparse.ArgumentParser()
ap.add_argument('--u6800', default=os.path.join(os.path.dirname(__file__), '../../../6800_microcode_bootrom/u6800'))
ap.add_argument('--micro', action='store_true', help='use the microcode simulator (slower)')
args = ap.parse_args()
U = os.path.abspath(args.u6800)
sys.path.insert(0, U)
os.chdir(U)                       # simulator loads out/*.bin relative paths
from ref6800 import CPU6800
from usim import MicroCPU

lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'libbridge_logic.so'))

SEND = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t)

class Event(ctypes.Structure):
    _fields_ = [('kind', ctypes.c_int), ('line', ctypes.c_int), ('of', ctypes.c_int),
                ('retries_total', ctypes.c_int), ('start_addr', ctypes.c_uint16),
                ('message', ctypes.c_char_p)]
EVENT = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(Event))

class SM(ctypes.Structure):
    _fields_ = [('send', SEND), ('event', EVENT), ('ctx', ctypes.c_void_p),
                ('line_timeout_ms', ctypes.c_uint32), ('sync_timeout_ms', ctypes.c_uint32),
                ('autorun', ctypes.c_bool),
                ('text', ctypes.c_char_p), ('n_lines', ctypes.c_size_t),
                ('line_off', ctypes.POINTER(ctypes.c_size_t)), ('max_lines', ctypes.c_size_t),
                ('s9', ctypes.c_char * 81),
                ('state', ctypes.c_int), ('cur', ctypes.c_size_t),
                ('tries', ctypes.c_int), ('retries_total', ctypes.c_int), ('sync_tries', ctypes.c_int),
                ('now', ctypes.c_uint32), ('deadline', ctypes.c_uint32),
                ('tail', ctypes.c_char * 8), ('start_digits', ctypes.c_int),
                ('start_addr', ctypes.c_uint16), ('got_start', ctypes.c_bool)]

lib.loader_sm_prepare.restype = ctypes.c_char_p
lib.loader_sm_busy.restype = ctypes.c_bool
lib.ctrl_classify.restype = ctypes.c_int
CTRL_PASS, CTRL_SEND_ACK, CTRL_IRQ_ON, CTRL_IRQ_OFF = range(4)
KIND = {0: 'progress', 1: 'retry', 2: 'done', 3: 'failed'}


class Bridge:
    """Python stand-in for bus_link: the hardware handshake is a byte queue,
    everything protocol-related is the C code under test."""
    def __init__(self):
        self.to_cpu, self.term, self.irq, self.events = [], bytearray(), 0, []
        self.corrupt_next = None          # (substring, count) to garble once
        self._send = SEND(self._on_send)
        self._event = EVENT(self._on_event)
        self.sm = SM()
        self.sm.send, self.sm.event = self._send, self._event
        self.sm.line_timeout_ms, self.sm.sync_timeout_ms = 2000, 1500
        self.offs = (ctypes.c_size_t * 4096)()

    def _on_send(self, ctx, data, n):
        b = bytes(data[:n])
        if self.corrupt_next and self.corrupt_next[0] in b:
            b = b.replace(b'S1', b'S1', 1)
            i = len(b) - 3                     # flip a data nibble, keep it hex
            b = b[:i] + (b'0' if b[i:i+1] != b'0' else b'1') + b[i+1:]
            self.corrupt_next = None
        self.to_cpu += list(b)

    def _on_event(self, ctx, ev):
        e = ev.contents
        self.events.append((KIND[e.kind], e.line, e.of, e.retries_total, e.start_addr,
                            e.message.decode() if e.message else None))

    def from_cpu(self, b):                     # what bus_link does per received byte
        a = lib.ctrl_classify(b)
        if a == CTRL_SEND_ACK: self.to_cpu.insert(0, 0x06)
        elif a == CTRL_IRQ_ON: self.irq = 1
        elif a == CTRL_IRQ_OFF: self.irq = 0
        else:
            self.term.append(b)
            if lib.loader_sm_busy(ctypes.byref(self.sm)):
                lib.loader_sm_rx(ctypes.byref(self.sm), b)

    def upload(self, text, autorun, now):
        self._text = ctypes.create_string_buffer(text)
        self.sm.autorun = autorun
        err = lib.loader_sm_prepare(ctypes.byref(self.sm), self._text, len(text), self.offs, 4096)
        if err: return err.decode()
        lib.loader_sm_start(ctypes.byref(self.sm), now)


class Machine:
    def __init__(self, rom, br):
        self.ram, self.rom, self.br = bytearray(0x8000), rom, br
    def read(self, a):
        if a < 0x8000: return self.ram[a]
        if a >= 0xE000: return self.rom[a - 0xE000]
        if a == 0x8000: return self.br.to_cpu.pop(0) if self.br.to_cpu else 0
        if a == 0x8001: return (1 if self.br.to_cpu else 0) | 2
        return 0xFF
    def write(self, a, v):
        if a < 0x8000: self.ram[a] = v
        elif a == 0x8000: self.br.from_cpu(v)


def boot(rom_path, micro):
    br = Bridge()
    m = Machine(open(rom_path, 'rb').read(), br)
    if micro:
        roms = [open(f'out/ucode_rom{i}.bin', 'rb').read() for i in range(6)]
        cpu = MicroCPU(roms, m.read, m.write); cpu.reset(); cpu.run_sequence()
    else:
        cpu = CPU6800(m.read, m.write); cpu.reset()
    return br, m, cpu


def run(br, cpu, micro, until, limit=3_000_000):
    """run until until(br) is true; 1 ms of simulated time per 100 instructions"""
    for i in range(limit):
        if micro:
            cpu.irq_line = br.irq
            cpu.run_instruction()
        else:
            if br.irq and not cpu.cc & 0x10: cpu.interrupt(0xFFF8)
            cpu.step()
        if i % 100 == 0:
            run.ms += 1
            lib.loader_sm_tick(ctypes.byref(br.sm), run.ms)
        if until(br): return True
    return False
run.ms = 0

results = []
def check(name, ok, info=''):
    results.append(ok); print(('PASS ' if ok else 'FAIL ') + name, info)

rom = '/tmp/boot_sim_ht.bin'
os.system(f'python3 asm6800.py boot.asm -o {rom} -D RAMEND=0x0800 > /dev/null')
s19 = open('out/test_prog.s19', 'rb').read()

# 1. boot: POST stage 9 (ENQ/ACK) and A (BEL/DC1) through the C classifier
br, m, cpu = boot(rom, args.micro)
ok = run(br, cpu, args.micro, lambda b: b.term.endswith(b'help)'))
check('POST passes, monitor banner', ok and b'IRQ TEST FAILED' not in br.term)
run(br, cpu, args.micro, lambda b: b.term.endswith(b'>'))

# 2. upload with autorun: program prints HI then breaks (SWI)
err = br.upload(s19, True, run.ms)
check('file accepted', err is None, err or '')
ok = run(br, cpu, args.micro, lambda b: b'BREAK' in b.term)
ev = [e[0] for e in br.events]
check('upload done + autorun', ok and 'done' in ev and b'HI' in br.term,
      f"events={ev} start=${br.events[-1][4]:04X}" if br.events else '')
check('loaded bytes match', m.ram[0x100:0x100 + 3] == bytes.fromhex('CE0125'))

# 3. a line corrupted in transit -> '?' -> resent -> success
run(br, cpu, args.micro, lambda b: b.term.endswith(b'>'))
br.events.clear(); br.corrupt_next = (b'S1130110', 1)
br.upload(s19, False, run.ms)
ok = run(br, cpu, args.micro, lambda b: any(e[0] in ('done', 'failed') for e in b.events))
check('corrupted line retried', ok and ('retry' in [e[0] for e in br.events])
      and br.events[-1][0] == 'done', str(br.events[-2:]))

# 4. no prompt: run a program that never returns, then try to upload
br.to_cpu += list(b'G0130\r')         # $0130 is in the MSG data area -> runs garbage/BRA
m.ram[0x130:0x132] = bytes([0x20, 0xFE])   # BRA *
run(br, cpu, args.micro, lambda b: False, limit=2000)
br.events.clear(); br.to_cpu.clear()
br.upload(s19, False, run.ms)
ok = run(br, cpu, args.micro, lambda b: any(e[0] == 'failed' for e in b.events), limit=1_000_000)
check('no prompt -> clear failure', ok, br.events[-1][5] if br.events else '')

# 5. bad files are rejected before anything is sent
for bad, why in ((b'S2140100' + b'00' * 16 + b'EA\r\n', 'S2'), (b'S1130100CE0125\r\n', 'short'),
                 (b'hello', 'no records')):
    check(f'reject file ({why})', br.upload(bad, False, run.ms) is not None)

print(f'{sum(results)}/{len(results)} pass')
sys.exit(0 if all(results) else 1)
