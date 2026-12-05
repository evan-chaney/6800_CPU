"""Session API for the web front end (web/), run under Pyodide in a Web Worker.

Everything here is plain Python on top of the core; every public method takes and returns
JSON-friendly values (``state()`` returns a JSON string) so the JavaScript side stays thin.

The interactive model:
* The machine starts from a snapshot taken at the monitor prompt (built by web/build.py), or
  from a board reset (the boot ROM then runs its POST first).
* Typed characters go to the ESP32 stub's RX queue; the bridge protocol is on.
* NMI is an edge (button press); IRQ is a level (held while the button is down).
* WAI with nothing pending just stops the clock until NMI or an unmasked IRQ.
* Programs: one with bytes at $E000-$FFFF becomes the program ROM (rest $FF) and the board is
  reset; a RAM program is loaded into a fresh monitor and started with "G addr", as typed.
"""
import json
import os
import tempfile
import time

from . import paths
from .core.display import render_digit
from .core.errors import BusError, SimError
from .core.machine import Machine
from .core.microcode import Microcode, MAR_SEL_NAMES
from .core.run import Halted, Runner, Stimuli
from .harness.disasm import disasm
from .loaders.asm import assemble

CONTROL_BYTES = {5: 'ENQ', 6: 'ACK', 7: 'BEL', 0x11: 'DC1'}


class Session:
    def __init__(self):
        self.uc = Microcode.from_dir()
        self.m = Machine(self.uc)
        self.m.fast = True
        self.m.mem.load_rom_image(open(paths.BOOT_BIN, 'rb').read())
        self.runner = Runner(self.m, Stimuli(), bridge=True)
        self.snapshot_data = None
        self.program = None             # last assembled user program
        self._boot_lines = None         # boot ROM source map (built on first use)
        self.tx_sent = 0                # bytes of tx_log already handed to the terminal
        self.status = 'stopped'
        self.message = ''
        self.instructions = 0
        self.last_trace = []            # StepRecord dicts of the last single-stepped instruction
        self.last_micro = None          # StepRecord dict of the last single microstep
        self.breakpoints = set()
        self.mem_addr = 0x0100          # memory view
        self._rate = (time.time(), 0)

    # ---- start states --------------------------------------------------------------------
    def load_snapshot(self, text):
        self.snapshot_data = json.loads(text)
        self.monitor()

    def monitor(self):
        """Fresh machine at the monitor prompt (from the snapshot)."""
        self.m.restore(self.snapshot_data)
        self.m.mem.load_rom_image(open(paths.BOOT_BIN, 'rb').read())
        self._fresh('at the monitor prompt (POST skipped)')
        # show the boot output (link check bytes, banner, prompt) in the terminal
        self.tx_sent = max(0, len(self.m.mem.tx_log) - 400)

    def reset(self):
        """RESET button: the reset microcode runs, then whatever is in the program ROM."""
        self.m.reset()
        self._fresh('reset')

    def _fresh(self, msg):
        self.runner = Runner(self.m, Stimuli(), bridge=True)
        self.m.irq_line = 0
        self.tx_sent = len(self.m.mem.tx_log)
        self.instructions = 0
        self.last_trace, self.last_micro = [], None
        self.status, self.message = 'stopped', msg

    # ---- programs ------------------------------------------------------------------------
    def assemble(self, source):
        """Assemble source text. Returns JSON: ok, error, start, ranges, rom (bool)."""
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'program.asm')
        with open(path, 'w') as f:
            f.write(source)
        try:
            prog = assemble(path)
        except Exception as e:                       # AsmError and friends
            return json.dumps({'ok': False, 'error': str(e).replace(path, 'line')})
        self.program = prog
        addrs = sorted(prog.mem)
        ranges, lo = [], None
        for i, a in enumerate(addrs):
            if lo is None:
                lo = a
            if i + 1 == len(addrs) or addrs[i + 1] != a + 1:
                ranges.append([lo, a])
                lo = None
        rom = any(a >= 0xE000 for a in addrs)
        start = prog.symbols.get('START', addrs[0] if addrs else 0)
        return json.dumps({'ok': True, 'ranges': ranges, 'rom': rom, 'start': start,
                           'bytes': len(addrs), 'symbols': len(prog.symbols)})

    def load_and_run(self):
        """Load the last assembled program as described in the module doc."""
        prog = self.program
        if prog is None:
            return 'nothing assembled'
        if any(a >= 0xE000 for a in prog.mem):
            img = bytearray([0xFF]) * 0x2000
            for a, b in prog.mem.items():
                if a >= 0xE000:
                    img[a - 0xE000] = b
            self.m.mem.load_rom_image(bytes(img))
            for a, b in prog.mem.items():
                if a < 0x8000:
                    self.m.mem.load(a, [b])
            self.m.reset()
            self._fresh('program ROM loaded, reset')
            return 'program ROM loaded; board reset'
        self.monitor()
        for a, b in prog.mem.items():
            self.m.mem.load(a, [b])
        start = prog.symbols.get('START', min(prog.mem))
        self.m.mem.rx_add(f'G{start:04X}\r'.encode())
        self.message = f'loaded into RAM, monitor told G{start:04X}'
        return self.message

    # ---- running -------------------------------------------------------------------------
    def run(self, max_steps, max_ms):
        """Run whole instructions until about max_steps microsteps or max_ms have passed, a
        breakpoint, a WAI with nothing to wake it, or a fault. Returns the state JSON."""
        m = self.m
        start, t0 = m.steps, time.time()
        self.status = 'running'
        try:
            while m.steps - start < max_steps and (time.time() - t0) * 1000 < max_ms:
                if m.halt and not m.int_pending:
                    self.status = 'wai'
                    break
                self.runner.record()
                self.instructions += 1
                if self.breakpoints and m.pc in self.breakpoints and not m.int_taking:
                    self.status, self.message = 'stopped', f'breakpoint at ${m.pc:04X}'
                    break
        except Halted:
            self.status = 'wai'
        except BusError as e:
            self.status, self.message = 'fault', f'bus fault: {e}'
        except SimError as e:
            self.status, self.message = 'fault', str(e)
        return self.state()

    def pause(self):
        if self.status in ('running', 'wai'):
            self.status = 'stopped'
        return self.state()

    def step(self):
        """One instruction (record), with its microstep trace."""
        m = self.m
        m.fast = False
        recs = []
        m.trace_hook = recs.append
        try:
            if m.halt and not m.int_pending:
                self.status, self.message = 'wai', 'WAI: clock stopped (press NMI or IRQ)'
            else:
                self.runner.record()
                self.instructions += 1
                self.status, self.message = 'stopped', ''
        except Halted:
            self.status = 'wai'
        except SimError as e:
            self.status, self.message = 'fault', str(e)
        finally:
            m.trace_hook = None
            m.fast = True
        self.last_trace = [self._rec(r) for r in recs]
        self.last_micro = self.last_trace[-1] if self.last_trace else None
        return self.state()

    def microstep(self):
        """One microstep (CLOCK period)."""
        m = self.m
        m.fast = False
        try:
            if m.halt and not m.int_pending:
                self.status, self.message = 'wai', 'WAI: clock stopped (press NMI or IRQ)'
                return self.state()
            # stimuli and the bridge are applied by the runner at instruction level; here
            # only the bridge needs handling, for any byte this microstep transmits
            if m.uc.word(m.rom_addr).sig['UEND'] and not m.halt:
                self.runner._apply(self.runner.k + 1)
            rec = m.step()
            self.runner._bridge(rec, self.runner.k)
            if rec.uend:
                self.runner.k += 1
                self.instructions += 1
            self.last_micro = self._rec(rec)
            self.last_trace = (self.last_trace if self.last_trace and
                               not self.last_trace[-1]['uend'] else []) + [self.last_micro]
            self.status, self.message = 'stopped', ''
        except SimError as e:
            self.status, self.message = 'fault', str(e)
        finally:
            m.fast = True
        return self.state()

    # ---- inputs (these return nothing: state() hands out new serial output, so the caller
    # fetches state when it wants it) ---------------------------------------------------
    def nmi(self):
        self.m.nmi()
        return None

    def irq(self, level):
        self.m.irq_line = 1 if level else 0
        return None

    def send(self, text):
        self.m.mem.rx_add(text.encode('latin-1', 'replace'))
        return None

    def set_memory(self, addr):
        self.mem_addr = int(addr) & 0xFFFF
        return None

    def set_breakpoints(self, addrs):
        self.breakpoints = set(int(a) for a in addrs)
        return None

    # ---- views ---------------------------------------------------------------------------
    @staticmethod
    def _rec(r):
        d = r.to_dict()
        d['text'] = r.format()
        return d

    def _source(self, addr):
        if self.program and addr in self.program.lines:
            f, ln, text, _ = self.program.lines[addr]
            return f'{ln}: {text}'
        if addr >= 0xE000:
            if self._boot_lines is None:
                try:
                    self._boot_lines = assemble(os.path.join(paths.UCODE_DIR,
                                                             'boot.asm')).lines
                except Exception:              # noqa: BLE001
                    self._boot_lines = {}
            e = self._boot_lines.get(addr)
            if e and self.m.mem.rom[addr - 0xE000:addr - 0xE000 + len(e[3])] == bytes(e[3]):
                return f'boot.asm {e[1]}: {e[2]}'
        return ''

    def disassembly(self, count=14):
        m = self.m
        rd = m.mem.peek_or_ff
        lines, pc = [], m.pc
        # a few lines before PC, found by walking forward from a known instruction start
        back = []
        if self.program:
            back = [a for a in sorted(self.program.lines) if a < pc][-4:]
        a = back[0] if back else pc
        for _ in range(count):
            text, n = disasm(rd, a)
            lines.append({'addr': a, 'bytes': ' '.join(f'{rd(a + i):02X}' for i in range(n)),
                          'text': text, 'src': self._source(a), 'pc': a == pc,
                          'bp': a in self.breakpoints})
            a = (a + n) & 0xFFFF
        return lines

    def memory(self, addr, n=128):
        rd = self.m.mem.peek_or_ff
        return [rd((addr + i) & 0xFFFF) for i in range(n)]

    def next_micro(self):
        m = self.m
        addr = m.rom_addr
        cw = self.uc.word(addr)
        f = cw.fields()
        return {'addr': addr, 'block': addr >> 5, 'step': addr & 31, 'raw': cw.raw.hex().upper(),
                'signals': cw.active(), 'fields': f, 'mar_sel': MAR_SEL_NAMES[cw.mar_sel]}

    def state(self):
        m = self.m
        mem = m.mem
        new_tx = bytes(mem.tx_log[self.tx_sent:])
        self.tx_sent = len(mem.tx_log)
        now = time.time()
        t_prev, s_prev = self._rate
        rate = (m.steps - s_prev) / (now - t_prev) if now > t_prev else 0
        self._rate = (now, m.steps)
        d = mem.display.digits()
        out = {
            'status': self.status, 'message': self.message,
            'regs': {'pc': m.pc, 'a': m.a, 'b': m.b, 'x': m.x, 'sp': m.sp, 'cc': m.ccr_byte,
                     'temp': m.temp, 'r': m.r, 'mar': m.mar, 'q': m.q, 'ir': m.ir,
                     'step': m.step_ctr, 'ea_carry': m.ea_carry},
            'flags': dict(m.ccr),
            'lines': {'halt': m.halt, 'irq': m.irq_line, 'nmi_pending': m.nmi_pending,
                      'int_taking': m.int_taking, 'reset_latch': m.reset_latch,
                      'rx_ready': mem.rx_ready, 'tx_empty': mem.tx_empty},
            'display': {'latch': mem.display.latch,
                        'led1': sorted(d['LED1']) if d['LED1'] is not None else None,
                        'led2': sorted(d['LED2']) if d['LED2'] is not None else None,
                        'history': mem.display.history[-16:]},
            'tx': [CONTROL_BYTES.get(b, b) for b in new_tx],
            'counts': {'instructions': self.instructions, 'microsteps': m.steps,
                       'rate': rate},
            'disasm': self.disassembly(),
            'next': self.next_micro(),
            'trace': self.last_trace[-40:],
            'micro': self.last_micro,
        }
        out['memory'] = {'addr': self.mem_addr, 'bytes': self.memory(self.mem_addr)}
        return json.dumps(out)


def boot_snapshot(max_instructions=1_000_000):
    """Run the boot ROM from a board reset to the monitor prompt (fast mode) and return the
    snapshot dict. Used by web/build.py."""
    m = Machine(Microcode.from_dir())
    m.fast = True
    m.mem.load_rom_image(open(paths.BOOT_BIN, 'rb').read())
    m.reset()
    r = Runner(m, Stimuli(), bridge=True)
    n = 0
    while n < max_instructions:
        r.record()
        n += 1
        if bytes(m.mem.tx_log).endswith(b'\r\n>'):
            break
    else:
        raise RuntimeError('monitor prompt not reached')
    for _ in range(200):               # into the input-polling loop
        r.record()
    if r.stim.events or m.irq_line:
        raise RuntimeError('bridge activity pending at the snapshot')
    snap = m.snapshot()
    snap['meta'] = {'instructions': n + 200, 'microsteps': m.steps}
    return snap
