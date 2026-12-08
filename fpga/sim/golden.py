"""Golden microstep trace from the Python model (sim/sim6800), for the RTL lockstep test.

The Python machine runs a program (board reset, interrupt stimuli and the ESP32 bridge as in
the lockstep harness) and records, for every microstep:
* what was applied before it: the IRQ level, NMI edges, bytes added to the RX queue;
* what it did: whether it was halted (WAI) or a partial step, and the state after it.
The RTL replays the stimuli with its own memory model and must match every record.
"""
import os
import sys

FPGA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(FPGA)
sys.path.insert(0, os.path.join(REPO, 'sim'))

from sim6800.core.errors import HaltedError  # noqa: E402
from sim6800.core.machine import Machine  # noqa: E402
from sim6800.core.memory import Memory  # noqa: E402
from sim6800.core.run import Halted, Runner, Stimuli  # noqa: E402
from sim6800.harness.lockstep import load_program, parse_sim_args  # noqa: E402

STATE = ('a', 'b', 'x', 'sp', 'pc', 'temp', 'r', 'mar', 'q', 'ir', 'step_ctr', 'ea_carry',
         'int_taking', 'int_taking_raw', 'reset_latch', 'nmi_pending', 'halt')


def state(m):
    d = {k: int(getattr(m, k)) for k in STATE}
    d['cc'] = m.ccr_byte
    return d


class Recorder(Machine):
    """A Machine that logs stimuli and per-step results."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.log = []                 # one dict per microstep
        self._pending = {'nmi': 0, 'rx': b''}
        mem = self.mem
        orig_rx_add = mem.rx_add

        def rx_add(data):
            self._pending['rx'] += bytes(data)
            orig_rx_add(data)
        mem.rx_add = rx_add

    def nmi(self, phase=None):
        self._pending['nmi'] += 1
        super().nmi(phase)

    def step(self):
        stim = {'irq': self.irq_line, 'nmi': self._pending['nmi'], 'rx': self._pending['rx']}
        self._pending = {'nmi': 0, 'rx': b''}
        rec = super().step()
        writes = [(a, v) for k, a, v in rec.mem if k == 'w']
        self.log.append({'stim': stim, 'halted': rec.halted, 'partial': rec.partial,
                         'uend': rec.uend, 'state': state(self), 'writes': writes,
                         'block': rec.block, 'stepno': rec.step})
        return rec


def program_memory(prog):
    mem = Memory()
    for a, b in prog.mem.items():
        mem.load(a, [b])
    return mem


def golden(path, max_records=3000, rom=None):
    """Run ``path`` (an .asm program) from a board reset. Returns (log, program)."""
    prog = load_program(path)
    opts = parse_sim_args(getattr(prog, 'sim_args', []))
    m = Recorder(memory=program_memory(prog))
    m.reset()
    m.trace_hook = None
    m.run_sequence()                                     # the reset sequence
    r = Runner(m, Stimuli(opts['irq'], opts['nmi']), bridge=opts['bridge'])
    for _ in range(max_records):
        try:
            r.record()
        except (Halted, HaltedError):
            break
    return m.log, prog
