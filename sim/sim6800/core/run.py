"""Instruction-level driver for the microstep machine: interrupt stimuli, the ESP32 bridge,
and the grouping of microsteps into the same records as the reference emulator.

Timing convention (shared with tools/emu6800/board6800.c):

* A stimulus "at k" (IRQ on, IRQ off, NMI edge) is applied *after instruction k*: that is
  where the reference samples interrupts before instruction k+1. The board samples at the
  mid-step edge of the UEND step of instruction k (U18B, LATCH_CLEAR), so here the stimulus
  is applied just before that step runs. k = 0 is the reset.
* A record is [interrupt entry] + one instruction. The entry is either the block $02 sequence
  (INT_TAKING set at the previous UEND) or the rest of a WAI that was halted, which runs the
  vector fetch. A WAI record ends when the clock stops (HALT).
* Bridge (boot.asm protocol): TX $05 queues $06 on RX at once; TX $07 / $11 sent during
  instruction k pull / release IRQ at k+1.
* While halted in WAI with nothing pending, the next scheduled stimulus is applied at once;
  with none left the run is over (``Halted``).
"""
from .errors import HaltedError, SimError


class UndocumentedOpcode(SimError):
    """An opcode outside the 197 documented 6800 opcodes was executed (a test failure)."""


_DOCUMENTED = None


def documented(op):
    """True for the 197 documented 6800 opcodes (m6800.OPCODES, shared with the assembler
    and the microcode generator)."""
    global _DOCUMENTED
    if _DOCUMENTED is None:
        import importlib
        import sys
        from .. import paths
        if paths.UCODE_DIR not in sys.path:
            sys.path.insert(0, paths.UCODE_DIR)
        _DOCUMENTED = frozenset(importlib.import_module('m6800').OPCODES)
    return op in _DOCUMENTED


class Stimuli:
    """Schedule of interrupt stimuli, keyed by instruction number."""

    def __init__(self, irq=(), nmi=()):
        self.events = []                  # (k, kind) with kind 'irq_on' | 'irq_off' | 'nmi'
        for spec in irq:
            a, _, b = str(spec).partition(':')
            self.add(int(a, 0), 'irq_on')
            if b:
                self.add(int(b, 0), 'irq_off')
        for k in nmi:
            self.add(int(k, 0) if isinstance(k, str) else k, 'nmi')

    def add(self, k, kind):
        self.events.append((k, kind))

    def take(self, k):
        """Remove and return the stimuli scheduled at k (each fires once)."""
        due = [kind for kk, kind in self.events if kk == k]
        self.events = [(kk, kind) for kk, kind in self.events if kk != k]
        return due

    def next_after(self, k):
        later = [kk for kk, _ in self.events if kk > k]
        return min(later) if later else None


BRIDGE_BYTES = (0x05, 0x07, 0x11)
TAIL_MAX = 256                  # output bytes kept for matching a wait


class SerialScript:
    """Typed input that waits for output, like a person at the terminal (the same rule as
    ``board6800 --script``): after each instruction, if the RX queue is empty and the serial
    output so far ends with the next step's ``wait`` text, its ``send`` text is queued.
    Bridge control bytes (ENQ, BEL, DC1) are not part of the output when the bridge is on.

    Text form: one step per line, ``wait<TAB>send``, with escapes \\r \\n \\t \\\\ \\xHH.
    """

    def __init__(self, steps=()):
        self.steps = [(bytes(w), bytes(t)) for w, t in steps]
        for w, _ in self.steps:
            if len(w) > TAIL_MAX:
                raise ValueError(f'script: wait text of {len(w)} bytes is longer than the '
                                 f'{TAIL_MAX} bytes of output that are kept for matching')
        self.tail = b''

    @staticmethod
    def _unescape(s):
        out, i = bytearray(), 0
        while i < len(s):
            c = s[i]
            if c == '\\' and i + 1 < len(s):
                n = s[i + 1]
                if n == 'x':
                    h = s[i + 2:i + 4]
                    if len(h) != 2 or any(ch not in '0123456789abcdefABCDEF' for ch in h):
                        raise ValueError(f'script: \\x needs two hex digits, got {s[i:i + 4]!r}')
                    out.append(int(h, 16))
                    i += 4
                    continue
                out += {'r': b'\r', 'n': b'\n', 't': b'\t', '\\': b'\\'}.get(n, n.encode())
                i += 2
                continue
            out += c.encode('latin-1')
            i += 1
        return bytes(out)

    @staticmethod
    def _escape(b):
        out = []
        for c in b:
            ch = chr(c)
            if ch == '\\':
                out.append('\\\\')
            elif ch in '\r\n\t':
                out.append({'\r': '\\r', '\n': '\\n', '\t': '\\t'}[ch])
            elif 32 <= c < 127:
                out.append(ch)
            else:
                out.append(f'\\x{c:02X}')
        return ''.join(out)

    @classmethod
    def from_text(cls, text):
        steps = []
        for line in text.splitlines():
            if not line:
                continue
            wait, _, send = line.partition('\t')
            steps.append((cls._unescape(wait), cls._unescape(send)))
        return cls(steps)

    def to_text(self):
        return ''.join(f'{self._escape(w)}\t{self._escape(t)}\n' for w, t in self.steps)

    def output(self, data, bridge=True):
        for b in data:
            if not (bridge and b in BRIDGE_BYTES):
                self.tail = (self.tail + bytes([b]))[-TAIL_MAX:]

    def seed(self, data, bridge=True):
        """Start matching from output that is already there (e.g. a prompt on screen)."""
        self.output(data[-TAIL_MAX:], bridge)

    def poll(self, mem):
        if self.steps and not mem.rx_queue and self.tail.endswith(self.steps[0][0]):
            mem.rx_add(self.steps.pop(0)[1])

    @property
    def done(self):
        return not self.steps


class Halted(Exception):
    """Waiting in WAI with nothing left that could wake the CPU."""


class Runner:
    """Runs a Machine record by record (see module doc)."""

    def __init__(self, machine, stimuli=None, bridge=True, script=None, strict_opcodes=False):
        """strict_opcodes: raise UndocumentedOpcode after an instruction whose opcode is not
        one of the 197 documented ones (the CLI and the web page; the lockstep harness checks
        the reference's opcodes itself)."""
        self.m = machine
        self.strict_opcodes = strict_opcodes
        self.stim = stimuli or Stimuli()
        self.bridge = bridge
        self.script = script
        self.k = 0                        # records completed
        self._apply(0)

    def _apply(self, k):
        for kind in self.stim.take(k):
            if kind == 'irq_on':
                self.m.irq_line = 1
            elif kind == 'irq_off':
                self.m.irq_line = 0
            else:
                self.m.nmi()

    def _bridge(self, rec, k):
        if self.script is not None:
            self.script.output([v for kind, _a, v in rec.mem if kind == 'tx'], self.bridge)
        if not self.bridge:
            return
        for kind, a, v in rec.mem:
            if kind != 'tx':
                continue
            if v == 0x05:
                self.m.mem.rx_add(b'\x06')
            elif v == 0x07:
                self.stim.add(k + 1, 'irq_on')
            elif v == 0x11:
                self.stim.add(k + 1, 'irq_off')

    def _step(self, recs, k):
        rec = self.m.step()
        recs.append(rec)
        self._bridge(rec, k)
        return rec

    def _sequence(self, recs, k, final, limit=64):
        """Run one microcode sequence. If ``final``, stimuli for k go in before its UEND step.
        Returns 'end' (UEND done) or 'halt' (clock stopped in WAI)."""
        m = self.m
        for _ in range(limit):
            if final and m.uc.word(m.rom_addr).sig['UEND'] and not m.halt:
                self._apply(k)
                final = False             # applied once
                applied = True
            else:
                applied = False
            rec = self._step(recs, k)
            if rec.halted:
                if not applied:
                    self._apply(k)
                return 'halt'
            if rec.uend:
                return 'end'
        raise SimError(f'no UEND within {limit} microsteps (block ${recs[-1].block:02X})')

    def record(self):
        """Run one record. Returns (records, kind) where kind is None, 'irq', 'nmi', or
        'wai-irq' / 'wai-nmi' when the record starts by waking from WAI. Raises Halted when
        WAI can no longer be woken."""
        m = self.m
        k = self.k + 1
        recs = []
        kind = None
        if m.halt:
            while not m.int_pending:
                nxt = self.stim.next_after(self.k)
                if nxt is None:
                    raise Halted('WAI with nothing left to wake the CPU')
                self._apply(nxt)
            kind = 'wai-nmi' if m.nmi_pending else 'wai-irq'
            self._sequence(recs, k, final=False)       # rest of WAI: vector fetch
        elif m.int_taking:
            kind = 'nmi' if m.nmi_pending else 'irq'
            self._sequence(recs, k, final=False)       # block $02: push + vector fetch
        reset = m.reset_latch
        pc0 = m.pc
        self._sequence(recs, k, final=True)
        self.k = k
        if self.strict_opcodes and not reset and not documented(m.last_ir):
            raise UndocumentedOpcode(f'undocumented opcode ${m.last_ir:02X} at ${pc0:04X}')
        if self.script is not None:
            self.script.poll(m.mem)
        return recs, kind
