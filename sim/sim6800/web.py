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
import copy
import json
import os
import re
import tempfile
import time
from array import array
from bisect import bisect_left

from . import paths
from .core.display import render_digit
from .core.errors import BusError, SimError
from .core.machine import Machine
from .core.memory import region
from .core.microcode import Microcode, MAR_SEL_NAMES
from .core.run import Halted, Runner, SerialScript, Stimuli, UndocumentedOpcode, documented
from .harness.disasm import disasm
from .harness.lockstep import monitor_load_script
from .loaders.asm import assemble

CONTROL_BYTES = {5: 'ENQ', 6: 'ACK', 7: 'BEL', 0x11: 'DC1'}


DATA_DIRECTIVES = ('FCB', 'FDB', 'FCC', 'RMB', 'FILL')


# History for stepping back (see Session._note and Session._rewind): a snapshot every
# SNAP_EVERY instructions while running (at least SNAP_MIN after the last one when stepping by
# hand), the newest MAX_SNAPS of them, and the start of every instruction.
SNAP_EVERY = 500
SNAP_MIN = 32
MAX_SNAPS = 64
MAX_BOUNDS = 200_000
MAX_INPUTS = 100_000
TERMINAL_TAIL = 20_000        # bytes of serial output the page rebuilds its terminal from


class Session:
    def __init__(self):
        self.uc = Microcode.from_dir()
        self.m = Machine(self.uc)
        self.m.fast = True
        self.m.mem.load_rom_image(open(paths.BOOT_BIN, 'rb').read())
        self.runner = Runner(self.m, Stimuli(), bridge=True, strict_opcodes=True)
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
        self.micro_breaks = set()       # ROM addresses (block << 5 | step), from the (block, step) the page sends
        self.mem_addr = 0x0100          # memory view
        self.follow = ''                # '', 'pc' or 'sp': keep the memory view on that register
        self.edits = 0                  # pokes and register edits so far (the page marks changes)
        self._ipc = 0
        self._ghost = None              # serial output shown beyond the board's log: (start, bytes)
        self._clear_history()

    # ---- start states --------------------------------------------------------------------
    def load_snapshot(self, text):
        self.snapshot_data = json.loads(text)
        self.monitor()

    def monitor(self):
        """Fresh machine at the monitor prompt (from the snapshot)."""
        if self.snapshot_data is None:
            raise RuntimeError('no boot snapshot loaded: call load_snapshot() first')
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
        self.runner = Runner(self.m, Stimuli(), bridge=True, strict_opcodes=True)
        self.m.irq_line = 0
        self.tx_sent = len(self.m.mem.tx_log)
        self.instructions = 0
        self.last_trace, self.last_micro = [], None
        self._ipc = 0                   # PC of the instruction the microstep runner is in
        self.last_load_ok = False       # did the last load_and_run/load_via_monitor load?
        self._clear_history()
        self._ghost = None
        self.status, self.message = 'stopped', msg

    # ---- programs ------------------------------------------------------------------------
    def assemble(self, source):
        """Assemble source text. Returns JSON: ok, error, start, ranges, rom (bool)."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'program.asm')
            with open(path, 'w') as f:
                f.write(source)
            try:
                prog = assemble(path)
            except Exception as e:                   # AsmError and friends
                msg = str(e).replace(path, 'line')
                bad = re.match(r'line:(\d+):', msg)      # the assembler names the line it stopped at
                return json.dumps({'ok': False, 'error': msg,
                                   'error_line': int(bad.group(1)) if bad else None})
        addrs = sorted(prog.mem)
        if not addrs:
            return json.dumps({'ok': False, 'error': 'the source produces no bytes'})
        bad = [a for a in addrs if region(a) not in ('ram', 'rom')]
        if bad:
            return json.dumps({'ok': False, 'error': f'data at ${bad[0]:04X} is not RAM or ROM '
                               f'(the board has nothing in $8000-$DFFF)'})
        self.program = prog
        self._src_file = os.path.basename(path)     # the editor's file (INCLUDEd ones differ)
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
        self.last_load_ok = False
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
            # A reset keeps MAR (as the hardware does), so a new program must not start with the
            # last program's address on the bus: its first fetch would read wherever that pointed
            # (a store to the display at $8002 made the next run fault on a floating bus).
            self.m.mar = 0
            self._fresh('program ROM loaded, reset')
            self.last_load_ok = True
            return 'program ROM loaded; board reset'
        self.monitor()
        for a, b in prog.mem.items():
            self.m.mem.load(a, [b])
        start = prog.symbols.get('START', min(prog.mem, default=0))
        self.m.mem.rx_add(f'G{start:04X}\r'.encode())
        self.message = f'loaded into RAM, monitor told G{start:04X}'
        self.last_load_ok = True
        return self.message

    def load_via_monitor(self):
        """Load the last assembled RAM program the way the real board does: a fresh monitor,
        the L command and the S-records typed in, then G."""
        prog = self.program
        self.last_load_ok = False
        if prog is None:
            return 'nothing assembled'
        if any(a >= 0x8000 for a in prog.mem):
            return 'only RAM programs ($0000-$7FFF) can be loaded with L'
        self.monitor()
        self._script(monitor_load_script(prog))
        self.message = 'monitor: L, S-records typed in, then G'
        self.last_load_ok = True
        return self.message

    def type_lines(self, text):
        """Type each line (plus CR) when the monitor shows its '>' prompt."""
        lines = [ln for ln in text.splitlines() if ln.strip()]
        self._script(SerialScript([(b'>', ln.encode('latin-1', 'replace') + b'\r')
                                   for ln in lines]))
        return f'{len(lines)} line(s) queued; each is typed at the next > prompt'

    def _script(self, sc):
        self._clear_history()           # a script is not replayed: history starts again here
        sc.seed(bytes(self.m.mem.tx_log), self.runner.bridge)
        self.runner.script = sc
        sc.poll(self.m.mem)

    # ---- running -------------------------------------------------------------------------
    def run(self, max_steps, max_ms, heavy=True):
        """Run whole instructions until about max_steps microsteps or max_ms have passed, a
        breakpoint, a WAI with nothing to wake it, or a fault. Returns the state JSON: the light
        state while it is still running and ``heavy`` is false (see state()), else the full one."""
        m = self.m
        start, t0 = m.steps, time.time()
        self.status = 'running'
        self.last_trace, self.last_micro = [], None     # a stale single-step trace is not shown
        if self.micro_breaks:
            self._run_micro(max_steps, max_ms)
            return self.state(heavy or self.status != 'running')
        try:
            while m.steps - start < max_steps and (time.time() - t0) * 1000 < max_ms:
                if m.halt and not m.int_pending:
                    self.status = 'wai'
                    break
                self._note(True)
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
        return self.state(heavy or self.status != 'running')

    def _run_micro(self, max_steps, max_ms):
        """run() one microstep at a time, stopping before a microstep breakpoint."""
        m = self.m
        start, t0 = m.steps, time.time()
        first = True
        while m.steps - start < max_steps and (time.time() - t0) * 1000 < max_ms:
            if m.halt and not m.int_pending:
                self.status = 'wai'
                break
            if not first and m.rom_addr in self.micro_breaks:
                a = m.rom_addr
                self.status, self.message = 'stopped', \
                    f'microstep breakpoint: block ${a >> 5:02X} step {a & 31}'
                break
            first = False
            self._note(m.step_ctr == 0)
            rec = self._micro_one(record=False)
            if rec is None:
                break
            if rec.uend and self.breakpoints and m.pc in self.breakpoints \
                    and not m.int_taking:
                self.status, self.message = 'stopped', f'breakpoint at ${m.pc:04X}'
                break

    def _micro_one(self, record):
        """One microstep with the runner's bookkeeping (stimuli, bridge, script). Returns the
        StepRecord (or a LiteRecord), or None after a fault."""
        m, r = self.m, self.runner
        m.fast = not record
        try:
            if m.uc.word(m.rom_addr).sig['UEND'] and not m.halt:
                r._apply(r.k + 1)
            if m.step_ctr == 0 and not m.int_taking:
                self._ipc = m.pc                      # where this instruction starts
            in_reset = m.reset_latch
            entering = m.int_taking or m.halt     # interrupt entry / WAI wake: part of the next record
            rec = m.step()
            r._bridge(rec, r.k)
            if rec.uend:
                if not in_reset and not documented(m.last_ir):     # as Runner.record does
                    raise UndocumentedOpcode(
                        f'undocumented opcode ${m.last_ir:02X} at ${self._ipc:04X}')
                if not entering:            # Runner.record counts entry + handler's first one
                    r.k += 1
                    self.instructions += 1
                if r.script is not None:
                    r.script.poll(m.mem)
            return rec
        except SimError as e:
            self.status, self.message = 'fault', str(e)
            return None
        finally:
            m.fast = True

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
                self._note(True, force=True)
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
        if m.halt and not m.int_pending:
            self.status, self.message = 'wai', 'WAI: clock stopped (press NMI or IRQ)'
            return self.state()
        self._note(m.step_ctr == 0, force=True)
        rec = self._micro_one(record=True)
        if rec is not None:
            self.last_micro = self._rec(rec)
            self.last_trace = (self.last_trace if self.last_trace and
                               not self.last_trace[-1]['uend'] else []) + [self.last_micro]
            self.status, self.message = 'stopped', ''
        return self.state()

    # ---- inputs (these return nothing: state() hands out new serial output, so the caller
    # fetches state when it wants it) ---------------------------------------------------
    def nmi(self):
        self._log_input('nmi', None)
        self.m.nmi()
        return None

    def irq(self, level):
        self._log_input('irq', 1 if level else 0)
        self.m.irq_line = 1 if level else 0
        return None

    def send(self, text):
        data = text.encode('latin-1', 'replace')
        self._log_input('send', data)
        self.m.mem.rx_add(data)
        return None

    def set_memory(self, addr):
        self.mem_addr = int(addr) & 0xFFFF
        self.follow = ''
        return None

    def set_follow(self, mode):
        self.follow = mode if mode in ('pc', 'sp') else ''
        return None

    # ---- edits: a byte of RAM, a register. Only while stopped (the page greys the controls
    # while the board runs). They are inputs like the rest, logged so a rewind replays them. -----
    def poke(self, addr, value):
        """Write a byte into RAM. Returns '' or the reason it was refused."""
        addr, value = int(addr) & 0xFFFF, int(value) & 0xFF
        if self.status == 'running':
            return self._refuse('pause the board to edit memory')
        if region(addr) != 'ram':
            return self._refuse(f'${addr:04X} is not RAM')
        self._log_input('poke', (addr, value))
        self._do_poke(addr, value)
        self.edits += 1                 # (a replay by a rewind is not a new edit)
        self.message = ''
        return ''

    def _refuse(self, why):
        self.message = why
        return why

    def _do_poke(self, addr, value):
        mem = self.m.mem
        mem.ram[addr] = value
        mem.ram_init[addr] = 1

    REGS = ('pc', 'a', 'b', 'x', 'sp', 'cc')

    def set_reg(self, name, value):
        """Set PC, A, B, X, SP or CC. Only at an instruction boundary (between instructions the
        registers hold the programmer's view). Returns '' or the reason it was refused."""
        name = str(name).lower()
        if name not in self.REGS:
            return self._refuse(f'{name} cannot be edited')
        m = self.m
        if self.status == 'running':
            return self._refuse('pause the board to edit registers')
        if m.step_ctr != 0 or m.int_taking:
            return self._refuse('in the middle of an instruction: Step to its end first')
        self._log_input('reg', (name, int(value)))
        self._do_reg(name, int(value))
        self.edits += 1
        self.message = ''
        return ''

    def _do_reg(self, name, value):
        m = self.m
        if name == 'cc':
            m.ccr_byte = value & 0xFF
        elif name in ('a', 'b'):
            setattr(m, name, value & 0xFF)
        else:
            setattr(m, name, value & 0xFFFF)

    def set_micro_breaks(self, pairs):
        """Microstep breakpoints as (block, step) pairs: block 0-255, step 0-31."""
        self.micro_breaks = {(int(b) << 5) | int(st) for b, st in pairs
                             if 0 <= int(b) <= 0xFF and 0 <= int(st) <= 31}
        return None

    def send_line(self, text):
        """A line typed in the terminal: the text and a CR."""
        return self.send(text + '\r')

    def set_breakpoints(self, addrs):
        self.breakpoints = set(int(a) for a in addrs)
        return None

    # ---- history: stepping back ------------------------------------------------------------
    # Rewinding restores the newest snapshot at or before the target and runs forward from it,
    # silently, to the target, applying the inputs (typed bytes, NMI, IRQ) at the microstep they
    # were first given. The simulator is deterministic, so this reaches the same state. A rewind
    # that cannot get there leaves everything as it was.
    # Not rewound: what the terminal already shows (see _shown_log and state()).
    def _clear_history(self):
        self._snaps = []                # (steps, snapshot, inputs applied), oldest first
        self._bounds = array('Q')       # microstep count << 16 | pc, at each instruction start
        self._inputs = []               # (steps, 'send' | 'nmi' | 'irq', argument), in order
        self._input_base = 0            # inputs dropped from the front of _inputs so far
        self._since = 0                 # instructions since the last snapshot
        self._replaying = False

    def _log_input(self, op, arg):
        if self._replaying or not self._snaps:
            return                      # before the first snapshot: it will contain the input
        self._inputs.append((self.m.steps, op, arg))
        while len(self._inputs) > MAX_INPUTS:       # shed the oldest history, not all of it
            if len(self._snaps) <= 1:
                self._clear_history()
                return
            del self._snaps[0]
            self._prune_history()

    def _prune_history(self):
        """Drop what the oldest snapshot no longer reaches: inputs and instruction starts before
        it. Snapshots count inputs from the start of the session, so nothing is renumbered."""
        del self._snaps[:-MAX_SNAPS]
        steps, _snap, applied = self._snaps[0]
        drop = applied - self._input_base
        if drop > 0:
            del self._inputs[:drop]
            self._input_base += drop
        del self._bounds[:bisect_left(self._bounds, steps << 16)]

    def _note(self, boundary, force=False):
        """Called before each instruction (``boundary``) and before a hand-clicked microstep:
        remembers where instructions start and takes a snapshot now and then."""
        if self._replaying:
            return
        m = self.m
        if not self._snaps:
            self._take_snapshot()
        if not boundary:
            return
        if not len(self._bounds) or self._bounds[-1] >> 16 != m.steps:
            self._bounds.append((m.steps << 16) | m.pc)
            if len(self._bounds) > MAX_BOUNDS:
                del self._bounds[:MAX_BOUNDS // 2]
            self._since += 1
        if self._since >= (SNAP_MIN if force else SNAP_EVERY) and self._snaps[-1][0] != m.steps:
            self._take_snapshot()

    def _capture(self):
        m, r = self.m, self.runner
        return {'m': m.snapshot(), 'k': r.k, 'stim': copy.deepcopy(r.stim),
                'script': copy.deepcopy(r.script), 'instructions': self.instructions,
                'ipc': self._ipc}

    def _take_snapshot(self):
        self._snaps.append((self.m.steps, self._capture(), self._input_base + len(self._inputs)))
        self._since = 0
        self._prune_history()

    def _restore(self, snap):
        m, r = self.m, self.runner
        m.restore(snap['m'])
        m.last_bus = (None, None, None)
        r.k = snap['k']
        r.stim = copy.deepcopy(snap['stim'])
        r.script = copy.deepcopy(snap['script'])
        self.instructions, self._ipc = snap['instructions'], snap['ipc']

    def _apply_input(self, entry):
        _steps, op, arg = entry
        if op == 'nmi':
            self.m.nmi()
        elif op == 'irq':
            self.m.irq_line = arg
        elif op == 'poke':
            self._do_poke(*arg)
        elif op == 'reg':
            self._do_reg(*arg)
        else:
            self.m.mem.rx_add(arg)

    def history_info(self):
        """can_back: there is an earlier state to go to; depth: instructions before this one
        that stepping back can reach."""
        if not self._snaps or self._snaps[0][0] >= self.m.steps:
            return {'can_back': False, 'depth': 0}
        b = self._bounds
        depth = bisect_left(b, self.m.steps << 16) - bisect_left(b, self._snaps[0][0] << 16)
        return {'can_back': True, 'depth': max(0, depth)}

    def _boundary_before(self, steps):
        """Index into _bounds of the last instruction start before ``steps`` that history
        reaches, or -1."""
        if not self._snaps:
            return -1
        i = bisect_left(self._bounds, steps << 16) - 1
        return i if i >= 0 and self._bounds[i] >> 16 >= self._snaps[0][0] else -1

    def _rewind(self, target, record_from, what):
        """Go back to microstep count ``target``. The microsteps from ``record_from`` on are run
        with tracing, so the page shows the step that led here, as after Step. Returns False,
        with everything as it was, if the replay does not reach the target."""
        m = self.m
        base = [s for s in self._snaps if s[0] <= target][-1]
        now, shown = self._capture(), self._shown_log()
        self._restore(base[1])
        j = base[2] - self._input_base  # inputs the snapshot already contains
        recs, new_snaps, snapped = [], [], False
        self._replaying = True
        try:
            while True:
                while j < len(self._inputs) and self._inputs[j][0] <= m.steps:
                    self._apply_input(self._inputs[j])
                    j += 1
                if not snapped and m.steps >= record_from:
                    snapped = True
                    if base[0] != m.steps:      # the next step back starts from here
                        new_snaps.append((m.steps, self._capture(), self._input_base + j))
                if m.steps >= target:
                    break
                if m.halt and not m.int_pending:
                    break                       # stopped in WAI with nothing left to wake it
                rec = self._micro_one(record=m.steps >= record_from)
                if rec is None:
                    break
                if m.steps > record_from:
                    recs.append(rec)
        finally:
            self._replaying = False
        if m.steps != target:
            self._restore(now)
            self.message = f'{what}: could not get there'
            return False
        # there: the future is undone
        self._snaps = [s for s in self._snaps if s[0] <= target] + new_snaps
        del self._bounds[bisect_left(self._bounds, (target + 1) << 16):]
        while self._inputs and self._inputs[-1][0] > target:
            self._inputs.pop()
        self._since = 0
        log_len = len(m.mem.tx_log)
        if len(shown) > log_len:        # the terminal shows more than the board has printed now
            self._ghost = (log_len, shown[log_len:])
        self.last_trace = [self._rec(r) for r in recs]
        self.last_micro = self.last_trace[-1] if self.last_trace else None
        self.status, self.message = 'stopped', f'{what}: ${m.pc:04X}'
        return True

    def _shown_log(self):
        """The serial output the terminal has been given, as bytes."""
        log = self.m.mem.tx_log
        if self._ghost:
            start, rest = self._ghost
            return bytes(log[:start]) + rest
        return bytes(log[:self.tx_sent])

    def _go_to_instruction(self, i, what):
        """Rewind to the instruction start _bounds[i]; the instruction before it is traced."""
        target = self._bounds[i] >> 16
        prev = self._bounds[i - 1] >> 16 if i > 0 else -1
        self._rewind(target, prev if prev >= self._snaps[0][0] else target, what)

    def _stop_for_back(self):
        """A back command stops a run first (the page has already stopped its loop)."""
        if self.status in ('running', 'wai'):
            self.status = 'stopped'
        self.message = ''

    def step_back(self):
        """Back to the start of the previous instruction (or of this one, if it is half done)."""
        self._stop_for_back()
        i = self._boundary_before(self.m.steps)
        if i < 0:
            self.message = 'nothing earlier in the history'
        else:
            self._go_to_instruction(i, 'step back')
        return self.state()

    def run_back(self):
        """Back to the last instruction start before this point that has a breakpoint. Looks
        only at the instruction starts the history reaches (the oldest snapshot on)."""
        self._stop_for_back()
        i = self._boundary_before(self.m.steps)
        lo = bisect_left(self._bounds, self._snaps[0][0] << 16) if self._snaps else 0
        while i >= lo and (self._bounds[i] & 0xFFFF) not in self.breakpoints:
            i -= 1
        if i < lo:
            self.message = 'no earlier breakpoint in the history'
        else:
            self._go_to_instruction(i, 'back to breakpoint')
        return self.state()

    def micro_back(self):
        """Back one microstep."""
        self._stop_for_back()
        m = self.m
        if not self._snaps or self._snaps[0][0] >= m.steps:
            self.message = 'nothing earlier in the history'
            return self.state()
        self._rewind(m.steps - 1, max(m.steps - 2, self._snaps[0][0]), 'microstep back')
        return self.state()

    # ---- views ---------------------------------------------------------------------------
    @staticmethod
    def _rec(r):
        d = r.to_dict()
        d['text'] = r.format()
        return d

    def source_line(self):
        """Line number, in the last assembled source, of the instruction at PC; None when PC is
        not in that program (boot ROM, another program) or the bytes there are no longer its."""
        e = self.program.lines.get(self.m.pc) if self.program else None
        if not e or e[0] != getattr(self, '_src_file', None):
            return None                 # not in the editor text (e.g. an INCLUDEd file)
        peek = self.m.mem.peek_or_ff
        if any(peek((self.m.pc + i) & 0xFFFF) != b for i, b in enumerate(e[3])):
            return None
        return e[1]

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
        rd = lambda x: m.mem.peek_or_ff(x & 0xFFFF)     # PC near $FFFF: never index past ROM
        lines, pc = [], m.pc
        # a few lines before PC, found by walking forward from a known instruction start
        back = []
        prog = self.program
        if prog and pc in prog.mem:          # only when PC is inside the user's program
            near = [a for a in sorted(prog.lines) if a < pc and pc - a <= 32]
            # data directives can misalign the walk: start after the last one
            data = [a for a in near if self._is_data(prog.lines[a])]
            back = [a for a in near if not data or a > data[-1]][-4:]
        a = back[0] if back else pc
        for _ in range(count):
            text, n = disasm(rd, a)
            lines.append({'addr': a, 'bytes': ' '.join(f'{rd(a + i):02X}' for i in range(n)),
                          'text': text, 'src': self._source(a), 'pc': a == pc,
                          'bp': a in self.breakpoints})
            a = (a + n) & 0xFFFF
        return lines

    @staticmethod
    def _is_data(line):
        parts = str(line[2]).split(';')[0].split()
        return any(p.upper() in DATA_DIRECTIVES for p in parts[:2])   # [label] directive

    def _view_addr(self):
        """Where the memory view starts: fixed, or three rows above PC/SP when following."""
        if self.follow:
            self.mem_addr = ((getattr(self.m, self.follow) & 0xFFF0) - 0x30) & 0xFFFF
        return self.mem_addr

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

    def state(self, heavy=True):
        """The page's view of the machine as JSON. ``heavy=False`` leaves out the views that
        cost the most to build and that nobody can read while the machine runs (disassembly,
        next microstep, trace, datapath, memory dump); the page keeps the previous ones."""
        m = self.m
        mem = m.mem
        # tx_sent is a high-water mark: after stepping back the terminal keeps what it has, and
        # the same bytes are not sent again when the program runs forward over them. If the
        # board prints something else there (new input after a rewind), the terminal is rebuilt.
        tx_reset = False
        if self._ghost:
            start, rest = self._ghost
            seen = bytes(mem.tx_log[start:start + len(rest)])
            if seen != rest[:len(seen)]:
                tx_reset, self._ghost = True, None
            elif len(seen) == len(rest):
                self._ghost = None
        if tx_reset:
            new_tx = bytes(mem.tx_log[-TERMINAL_TAIL:])
            self.tx_sent = len(mem.tx_log)
        else:
            new_tx = bytes(mem.tx_log[self.tx_sent:])
            self.tx_sent = max(self.tx_sent, len(mem.tx_log))
        d = mem.display.digits()
        out = {
            'status': self.status, 'message': self.message, 'src_line': self.source_line(),
            'edits': self.edits,
            'regs': {'pc': m.pc, 'a': m.a, 'b': m.b, 'x': m.x, 'sp': m.sp, 'cc': m.ccr_byte,
                     'temp': m.temp, 'r': m.r, 'mar': m.mar, 'q': m.q, 'ir': m.ir,
                     'step': m.step_ctr, 'ea_carry': m.ea_carry},
            'flags': dict(m.ccr),
            # address bus = MAR outputs (ADDRESS_0..15); data bus as in the last microstep
            'buses': {'address': m.mar, 'data_a': m.last_bus[0], 'data_b': m.last_bus[1],
                      'driver': m.last_bus[2]},
            'lines': {'halt': m.halt, 'irq': m.irq_line, 'nmi_pending': m.nmi_pending,
                      'int_taking': m.int_taking, 'reset_latch': m.reset_latch,
                      'rx_ready': mem.rx_ready, 'tx_empty': mem.tx_empty},
            'display': {'latch': mem.display.latch,
                        'led1': sorted(d['LED1']) if d['LED1'] is not None else None,
                        'led2': sorted(d['LED2']) if d['LED2'] is not None else None,
                        'history': mem.display.history[-16:]},
            'tx': [CONTROL_BYTES.get(b, b) for b in new_tx],
            'tx_reset': tx_reset,
            'counts': {'instructions': self.instructions, 'microsteps': m.steps},
            'heavy': heavy,
            'history': self.history_info(),
        }
        if heavy:
            out.update({
                'disasm': self.disassembly(),
                'next': self.next_micro(),
                'trace': self.last_trace[-40:],
                'micro': self.last_micro,
                'datapath': datapath(self.last_micro, None) if self.last_micro and
                self.status != 'running' else datapath(None, self.next_micro()),
                'memory': {'addr': self._view_addr(), 'bytes': self.memory(self._view_addr())},
            })
        return json.dumps(out)


SRC_BLOCK = {'A': 'A', 'B': 'B', 'PC': 'PC', 'SP': 'SP', 'X': 'X', 'ALU': 'R', 'MEM': 'MEM',
             'SHIFT': 'SHIFT', 'MAR': 'MAR', 'VEC': 'VEC', 'CCR': 'CCR'}


def datapath(rec=None, cw_info=None):
    """What a microstep does to the datapath, for the block diagram: which block drives the
    bus, which latch from it, which count, plus short notes. ``rec`` is a StepRecord dict (an
    executed step, with bus values); without one, ``cw_info`` (next_micro()) gives the plan."""
    src = rec if rec is not None else cw_info
    if src is None:
        return None
    f, sig = src['fields'], set(src['signals'])
    blocks = {}

    def mark(name, state, note=''):
        b = blocks.setdefault(name, {'state': [], 'note': []})
        if state not in b['state']:
            b['state'].append(state)
        if note:
            b['note'].append(note)

    driver = rec['driver'] if rec is not None else f['src']
    if driver:
        mark(SRC_BLOCK[driver], 'drive', ('byte ' + f['byte']) if driver in
             ('PC', 'SP', 'X', 'MAR', 'VEC') else '')
    if f['dst']:
        mark(f['dst'], 'load', ('byte ' + f['byte']) if f['dst'] in ('PC', 'SP', 'X') else '')
    if 'IR_LD' in sig:
        mark('IR', 'load')
    if 'TEMP_LD' in sig:
        mark('TEMP', 'load')
    if 'RES_LD' in sig:
        mark('R', 'load', 'ALU result')
    if f['mar_ld']:
        mark('MAR', 'load', '← ' + f['mar_sel'] + (' byte ' + f['byte']
                                                   if f['mar_sel'] in ('ALU', 'DATA') else ''))
    loads = [n[:-3] for n in ('NZ_LD', 'V_LD', 'C_LD', 'H_LD', 'I_LD') if n in sig]
    if loads:
        mark('CCR', 'load', ','.join(loads) + ' ← ' + ('ALU', 'BUS', 'CLR/Z', 'SET/Z&')[
            src['fields']['ccr_sel']])
    if 'MEM_WE' in sig:
        mark('MEM', 'load', 'write')
    if f['shift'] == 'LOAD':
        mark('SHIFT', 'load')
    elif f['shift'] in ('LEFT', 'RIGHT'):
        mark('SHIFT', 'count', 'shift ' + f['shift'].lower())
    for n, blk, d in (('PC_INC', 'PC', '+1'), ('SP_INC', 'SP', '+1'), ('SP_DEC', 'SP', '−1'),
                      ('X_INC', 'X', '+1'), ('X_DEC', 'X', '−1')):
        if n in sig:
            mark(blk, 'count', d)
    alu_used = 'RES_LD' in sig or f['mar_sel'] == 'ALU' and f['mar_ld'] or \
        (src['fields']['ccr_sel'] == 0 and set(loads) & {'V', 'C', 'H'})
    if alu_used:
        op = f['alu'] + (' −' if f['inv'] and f['alu'] == 'SUM' else '') + \
            (' +C' if f['cin'] else '')
        mark('ALU', 'active', f'{op}, B={f["b"]}')
    mem = []
    if rec is not None:
        for kind, a, v in rec['mem']:
            if kind in ('r', 'w'):          # numbers stay numbers: the page formats them
                mem.append({'op': 'read' if kind == 'r' else 'write', 'addr': a, 'val': v})
            elif kind in ('tx', 'disp', 'rx'):
                mem.append({'op': kind, 'val': v})
    for note in mem:
        blocks.setdefault('MEM', {'state': [], 'note': []})['note'].append(note)
    for flag in ('HALT_WAI', 'NMI_CLR', 'BR_COND', 'UEND'):
        if flag in sig:
            mark('SEQ', 'active', flag)
    return {
        'executed': rec is not None,
        'where': f"block ${src['block']:02X} step {src['step']}",
        'bus_a': rec['bus_a'] if rec is not None else None,
        'bus_b': rec['bus_b'] if rec is not None else None,
        # note: strings, and {'op', 'addr'?, 'val'} dicts for memory accesses
        'blocks': {k: {'state': v['state'], 'note': v['note']}
                   for k, v in blocks.items()},
    }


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
