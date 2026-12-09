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


class Halted(Exception):
    """Waiting in WAI with nothing left that could wake the CPU."""


class Runner:
    """Runs a Machine record by record (see module doc)."""

    def __init__(self, machine, stimuli=None, bridge=True):
        self.m = machine
        self.stim = stimuli or Stimuli()
        self.bridge = bridge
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
        self._sequence(recs, k, final=True)
        self.k = k
        return recs, kind
