"""Lockstep comparison: the microcode simulator against the reference emulator, one
instruction at a time.

After each instruction the harness compares PC, A, B, X, SP, CCR (minus the flags Motorola
leaves undefined for that opcode) and the list of memory writes. The first difference stops
the run and produces a report with the disassembly, the source line, expected vs actual state
and the full microstep trace of the instruction.
"""
import os
import tempfile
from dataclasses import dataclass, field

from ..core.errors import BusError, HaltedError, SimError
from ..core.machine import Machine
from ..core.memory import region
from ..core.run import Halted, Runner, SerialScript, Stimuli
from ..loaders.asm import Program, assemble, read_symbols
from ..loaders.srec import load_srec_file
from ..ref.emu import run_reference
from .disasm import disasm, opcode_info

# Flags Motorola documents as undefined, per opcode: {opcode: (CCR mask of bits to ignore,
# citation)}. CCR bits: H=$20 I=$10 N=$08 Z=$04 V=$02 C=$01.
UNDEFINED_FLAGS = {
    0x19: (0x02, 'DAA: "V: Not defined." Motorola M6800 Programming Reference Manual '
                 '(M68PRM(D), 1976), Appendix A, DAA'),
}

# Motorola's DAA table (M6800 Programming Reference Manual, Appendix A): the only inputs it
# defines are the outcomes of a BCD addition. Rows: (C, upper digits, H, lower digits).
DAA_TABLE = [(0, range(0, 10), 0, range(0, 10)), (0, range(0, 9), 0, range(10, 16)),
             (0, range(0, 10), 1, range(0, 4)), (0, range(10, 16), 0, range(0, 10)),
             (0, range(9, 16), 0, range(10, 16)), (0, range(10, 16), 1, range(0, 4)),
             (1, range(0, 3), 0, range(0, 10)), (1, range(0, 3), 0, range(10, 16)),
             (1, range(0, 4), 1, range(0, 4))]
DAA_UNDOC_CITE = ('DAA input outside Motorola\'s table (M6800 Programming Reference Manual, '
                  'Appendix A): result undocumented, A and N Z C not compared')


def daa_documented(a, cc):
    c, h = cc & 1, (cc >> 5) & 1
    return any(c == tc and (a >> 4) in hi and h == th and (a & 15) in lo
               for tc, hi, th, lo in DAA_TABLE)


CMP_REGS = ('pc', 'a', 'b', 'x', 'sp', 'cc')
WIDTH = {'pc': 4, 'x': 4, 'sp': 4, 'a': 2, 'b': 2, 'cc': 2}


@dataclass
class Result:
    status: str                      # 'match', 'diverge', 'bus_error', 'undocumented', 'error'
    instructions: int = 0            # instructions compared and matched
    microsteps: int = 0
    stop: str = ''                   # reference stop reason
    report: str = ''
    opcodes: dict = field(default_factory=dict)    # opcode -> times executed (matched)
    failed_opcode: object = None
    warnings: list = field(default_factory=list)
    divergences: list = field(default_factory=list)  # one per failing instruction
    failed: dict = field(default_factory=dict)       # opcode -> times it failed
    undocumented_inputs: int = 0     # DAA runs with inputs outside Motorola's table (masked)

    @property
    def ok(self):
        return self.status == 'match'


# The monitor's G command: LDS #USTACK; JSR 0,X (boot.asm), returning to MON's JMP.
USTACK = 0x7EFF


def go_start(pc, boot_program=None):
    """Start state equivalent to typing G <pc> at the monitor prompt (POST skipped)."""
    from .. import paths
    prog = boot_program or assemble(os.path.join(paths.UCODE_DIR, 'boot.asm'))
    lds = [a for a, (_f, _l, text, _b) in prog.lines.items()
           if text.split()[:2] == ['LDS', '#USTACK']]
    if not lds:
        raise ValueError('go_start: no "LDS #USTACK" line in the boot program')
    jsrs = sorted(a for a, (_f, _l, text, _b) in prog.lines.items()
                  if a > max(lds) and 'JSR' in text.split()[:2])     # [label] JSR
    if not jsrs:
        raise ValueError('go_start: no JSR after "LDS #USTACK" in the boot program')
    jsr = jsrs[0]
    return {'pc': pc, 'sp': USTACK, 'push': [jsr + 2]}


def monitor_start(boot_program=None):
    """Start state at the monitor's banner (MON0, monitor stack), POST skipped."""
    from .. import paths
    prog = boot_program or assemble(os.path.join(paths.UCODE_DIR, 'boot.asm'))
    return {'pc': prog.symbols['MON0'], 'sp': prog.symbols['STACK']}


def monitor_load_script(program, go=True):
    """Steps that load ``program`` with the monitor's L command (S-records typed in) and,
    if ``go``, start it with G at its START label (or first address)."""
    s19 = program.srec().replace('\n', '\r\n').encode()
    steps = [(b'>', b'L'), (b'L', s19)]
    if go:
        start = program.symbols.get('START', min(program.mem))
        steps.append((b'>', f'G{start:04X}\r'.encode()))
    return SerialScript(steps)


def apply_start(m, start):
    """Set SP, push words (high byte at the lower address), set PC."""
    if start.get('sp') is not None:
        m.sp = start['sp']
    for w in start.get('push', ()):
        m.mem.load(m.sp, [w & 0xFF])
        m.mem.load((m.sp - 1) & 0xFFFF, [w >> 8])
        m.sp = (m.sp - 2) & 0xFFFF
    if start.get('pc') is not None:
        m.pc = start['pc']


def parse_sim_args(args):
    """Options a program may carry in '* SIM:' lines: --irq N:M, --nmi N, --no-bridge."""
    out = {'irq': [], 'nmi': [], 'bridge': True}
    it = iter(args)

    def arg(opt, what):
        try:
            return next(it)
        except StopIteration:
            raise ValueError(f'SIM option {opt} needs {what}') from None

    for a in it:
        if a == '--irq':
            v = arg(a, 'N or N:M')
            try:
                first, _, last = v.partition(':')
                int(first, 0)                  # N is required, as in board6800
                if last:
                    int(last, 0)
            except ValueError:
                raise ValueError(f'SIM option --irq: bad value {v!r} (want N or N:M)') from None
            out['irq'].append(v)
        elif a == '--nmi':
            v = arg(a, 'N')
            try:
                out['nmi'].append(int(v, 0))
            except ValueError:
                raise ValueError(f'SIM option --nmi: bad value {v!r} (want N)') from None
        elif a == '--no-bridge':
            out['bridge'] = False
        else:
            raise ValueError(f'unknown SIM option {a!r}')
    return out


SREC_EXTS = ('.s19', '.s28', '.s37', '.srec', '.hex')


def load_program(path, defines=None):
    """.asm -> assembled in-process (Motorola syntax); S-record files (SREC_EXTS) are loaded, with
    .sym/.lst beside it if present. A Fuzix-dialect .s source is refused, not mis-assembled."""
    if path.lower().endswith('.s'):
        raise ValueError(f'{os.path.basename(path)}: .s is the Fuzix as6800 dialect, which this '
                         'tool does not assemble; use a Motorola-syntax .asm or an .s19')
    if path.lower().endswith('.asm'):
        prog = assemble(path, defines)
    elif path.lower().endswith(SREC_EXTS):
        segs, start = load_srec_file(path)
        mem = {}
        for a, d in segs:
            for i, b in enumerate(d):
                mem[(a + i) & 0xFFFF] = b
        base = os.path.splitext(path)[0]
        syms = read_symbols(base + '.sym') if os.path.exists(base + '.sym') else {}
        prog = Program(os.path.basename(path), mem, syms)
    else:
        raise ValueError(f'{os.path.basename(path)}: unsupported file type; use a Motorola-syntax '
                         '.asm or an S-record file (' + '/'.join(SREC_EXTS) + ')')
    bad = sorted(a for a in prog.mem if region(a) not in ('ram', 'rom'))
    if bad:
        raise ValueError(f'{prog.name}: data at ${bad[0]:04X} is not RAM or ROM '
                         f'({len(bad)} byte(s) in $8000-$DFFF)')
    return prog


def _fmt_writes(ws):
    return ' '.join(f'[{a:04X}]={v:02X}' for a, v in ws) or '-'


def _ccr_str(v):
    return ''.join(n if (v >> b) & 1 else '.' for n, b in zip('HINZVC', (5, 4, 3, 2, 1, 0)))


class Lockstep:
    def __init__(self, program, reset='ideal', lenient=False, rx=None, max_instr=100000,
                 allow_undocumented=False, microcode=None, resync=False, irq=None, nmi=None,
                 bridge=None, rom=None, start=None, script=None):
        """rom: path of an 8 KiB image for $E000 (loaded before the program). start: dict with
        pc, sp, push (16-bit words pushed after setting sp), applied after an ideal reset on
        both sides, e.g. go_start() for the monitor's G command. script: a SerialScript (or
        its text form) typed into the serial port on both sides. resync: after a divergence,
        copy the reference state into the simulator and go on, so every instruction gets a
        verdict (the report still shows the first one)."""
        self.prog = program
        self.reset_mode = reset
        self.lenient = lenient
        self.rx = rx
        self.max_instr = max_instr
        self.allow_undocumented = allow_undocumented
        self.resync = resync
        # interrupt stimuli and bridge: arguments, else the program's '* SIM:' lines
        opts = parse_sim_args(getattr(program, 'sim_args', []))
        self.irq = list(irq) if irq is not None else opts['irq']
        self.nmi = list(nmi) if nmi is not None else opts['nmi']
        self.bridge = bridge if bridge is not None else opts['bridge']
        self.runner = None
        self.m = Machine(microcode, lenient=lenient)
        self.rom = rom
        self.start = start
        if isinstance(script, SerialScript):
            script = script.to_text()
        self.script = script
        if rom:
            with open(rom, 'rb') as f:
                self.m.mem.load_rom_image(f.read())
        for a, b in program.mem.items():
            self.m.mem.load(a, [b])
        if rx:
            self.m.mem.rx_add(rx.encode() if isinstance(rx, str) else rx)

    def _reference(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, 'prog.s19')
            with open(p, 'w') as f:
                f.write(self.prog.srec())
            rx = None
            if self.rx:
                rx = os.path.join(td, 'rx.bin')
                with open(rx, 'wb') as f:
                    f.write(self.rx.encode() if isinstance(self.rx, str) else self.rx)
            sc = None
            if self.script:
                sc = os.path.join(td, 'script.txt')
                with open(sc, 'w') as f:
                    f.write(self.script)
            return run_reference([p], self.max_instr, rx_file=rx, irq=self.irq, nmi=self.nmi,
                                 bridge=self.bridge, rom=self.rom, start=self.start,
                                 script=sc)

    def _src(self, pc):
        s = self.prog.source(pc)
        return f'{s[0]}:{s[1]}  {s[2]}' if s else '(no source)'

    def _header(self, n, pc0):
        text, _ = disasm(self.m.mem.peek_or_ff, pc0)
        return f'instruction #{n} at ${pc0:04X}: {text}\n  source: {self._src(pc0)}'

    def run(self):
        m = self.m
        reset, instrs, stop = self._reference()
        res = Result('match', stop=stop['stop'])
        # ---- reset ----
        if self.reset_mode == 'board':
            m.reset()
            try:
                recs = m.run_sequence()
            except (BusError, SimError) as e:
                res.status = 'bus_error' if isinstance(e, BusError) else 'error'
                res.report = self._fault_report('reset sequence (block $00)', [], e)
                return res
            res.microsteps += len(recs)
            exp = {k: reset[k] for k in CMP_REGS}
            act = self._state()
            # Reset defines only PC and I; the other registers are copied from the reference.
            diffs = [k for k, bad in (('pc', act['pc'] != exp['pc']),
                                      ('cc', not act['cc'] & 0x10)) if bad]
            if diffs:
                res.status = 'diverge'
                res.report = ('DIVERGENCE in the reset sequence\n'
                              + self._state_table(exp, act, diffs, 0) + '\n'
                              + self._trace(recs))
                return res
            m.set_state(a=reset['a'], b=reset['b'], x=reset['x'], sp=reset['sp'],
                        cc=reset['cc'])
        else:
            m.reset_ideal()
            if self.start:
                apply_start(m, self.start)
            m.set_state(pc=reset['pc'], a=reset['a'], b=reset['b'], x=reset['x'],
                        sp=reset['sp'], cc=reset['cc'])
        self.runner = Runner(m, Stimuli(self.irq, self.nmi), bridge=self.bridge,
                             script=SerialScript.from_text(self.script) if self.script else None)
        # ---- instructions ----
        prev_op = None
        for d in instrs:
            n, pc0, op = d['i'], d['pc0'], d['op']
            before, prev_op = prev_op, op
            snap = ((bytes(m.mem.ram), bytes(m.mem.ram_init), m.mem.io_state())
                    if self.resync else None)
            fail = self._one(d, res)
            if fail is None:
                res.instructions += 1
                res.opcodes[op] = res.opcodes.get(op, 0) + 1
                continue
            status, report, summary = fail
            res.divergences.append({'i': n, 'pc0': pc0, 'op': op, 'status': status,
                                    'summary': summary, 'int': d.get('int'), 'prev_op': before,
                                    'source': self.prog.source(pc0)})
            res.failed[op] = res.failed.get(op, 0) + 1
            if res.status == 'match':
                res.status, res.report, res.failed_opcode = status, report, op
            if not self.resync or status == 'undocumented':
                return res
            self._resync(d, snap)
        if stop['stop'] == 'illegal' and res.status == 'match':
            # undocumented opcodes are a test failure (the reference stops on them anyway)
            res.status, res.failed_opcode = 'undocumented', stop['op']
            res.report = (f'UNDOCUMENTED OPCODE ${stop["op"]:02X} at ${stop["pc"]:04X} after '
                          f'{res.instructions} matching instructions: a test-program problem '
                          f'(undocumented opcodes are a failure)')
        if res.status == 'match':
            res.report = (f'MATCH: {res.instructions} instructions, {res.microsteps} '
                          f'microsteps, reference stopped on {res.stop}')
        return res

    def _resync(self, d, snap):
        """Make the simulator's architectural state equal to the reference after ``d``."""
        m = self.m
        m.mem.ram[:] = snap[0]
        m.mem.ram_init[:] = snap[1]
        m.mem.set_io_state(snap[2])
        # Replay the reference's I/O: RX reads pop the queue; TX and display writes land.
        for kind, _a, _v in d['ev']:
            if kind == 'rx' and m.mem.rx_queue:
                m.mem.rx_last = m.mem.rx_queue.pop(0)
                m.mem.rx_ready = 1 if m.mem.rx_queue else 0
        for a, v in d['w']:
            if a < 0x8000:
                m.mem.ram[a] = v
                m.mem.ram_init[a] = 1
            elif not m.mem.display_write(a, v):
                m.mem.write(a, v)          # TX (io_data); other regions ignore the write
        m.set_state(pc=d['pc'], a=d['a'], b=d['b'], x=d['x'], sp=d['sp'], cc=d['cc'])
        m.step_ctr = 0
        m.halt = 0
        self.runner.k = d['i']
        m.int_taking = m.int_taking_raw = 0
        m._partial = False

    def _one(self, d, res):
        """Run one instruction and compare. Returns None or (status, report, summary)."""
        m = self.m
        n, pc0, op = d['i'], d['pc0'], d['op']
        if opcode_info(op) is None and not self.allow_undocumented:
            return ('undocumented',
                    f'UNDOCUMENTED OPCODE ${op:02X}\n{self._header(n, pc0)}\n'
                    'The reference follows its own guess for undocumented opcodes; '
                    'this is a test-program problem, not a comparison.',
                    f'undocumented opcode ${op:02X}')
        if m.pc != pc0:
            return ('diverge', f'DIVERGENCE before {self._header(n, pc0)}\n'
                               f'  simulator is at ${m.pc:04X}', f'simulator at ${m.pc:04X}')
        pre_a, pre_cc = m.a, m.ccr_byte
        recs = []
        m.trace_hook = recs.append
        kind = None
        try:
            _, kind = self.runner.record()
        except Halted as e:
            return 'error', f'ERROR before {self._header(n, pc0)}\n  simulator: {e}', str(e)
        except SimError as e:
            st = 'bus_error' if isinstance(e, BusError) else 'error'
            return st, self._fault_report(self._header(n, pc0), recs, e), str(e)
        finally:
            m.trace_hook = None
        exp_int = d.get('int')
        int_note = None
        if (exp_int is None) != (kind is None):
            sim_int = ('none' if kind is None else
                       f'WAI wake ({kind[4:]})' if kind.startswith('wai-') else kind)
            int_note = f'interrupt entry: reference {exp_int or "none"}, simulator {sim_int}'
        res.microsteps += len(recs)
        for r in recs:
            res.warnings += [f'#{n} ${pc0:04X} step {r.step}: {i}' for i in r.issues]
        exp = {k: d[k] for k in CMP_REGS}
        act = self._state()
        mask, cite = UNDEFINED_FLAGS.get(op, (0, ''))
        skip = set()
        if op == 0x19 and not daa_documented(pre_a, pre_cc):
            mask |= 0x0D
            skip.add('a')
            cite = DAA_UNDOC_CITE
            res.undocumented_inputs += 1
        diffs = [k for k in CMP_REGS if k not in skip
                 and (exp[k] & ~mask if k == 'cc' else exp[k])
                 != (act[k] & ~mask if k == 'cc' else act[k])]
        exp_w = [tuple(w) for w in d['w']]
        act_w = [(a, v) for k, a, v in (x for r in recs for x in r.mem) if k == 'w']
        if not diffs and exp_w == act_w and int_note is None:
            if mask or skip:
                # Undefined/undocumented bits: carry on from the reference's values, so a
                # difference there can't surface as a false divergence later.
                m.ccr_byte = (m.ccr_byte & ~mask) | (exp['cc'] & mask)
                if 'a' in skip:
                    m.a = exp['a']
            return None
        rep = [f'DIVERGENCE after {self._header(n, pc0)}',
               self._state_table(exp, act, diffs, mask)]
        if exp_int:
            rep.insert(1, f'  (record includes a {exp_int.upper()} entry; handler at '
                          f'${d.get("hpc", 0):04X})')
        if int_note:
            rep.append('  ' + int_note + '  <--')
        mark = '  <--' if exp_w != act_w else ''
        rep.append(f'  {"writes":8s} expected {_fmt_writes(exp_w)}\n'
                   f'  {"":8s} actual   {_fmt_writes(act_w)}{mark}')
        if mask:
            rep.append(f'  (CCR mask ${mask:02X}: {cite})')
        rep.append(self._trace(recs))
        parts = [int_note] if int_note else []
        for k in diffs:
            w = WIDTH[k]
            if k == 'cc':
                parts.append(f'CC {_ccr_str(exp[k])} vs {_ccr_str(act[k])}')
            else:
                parts.append(f'{k.upper()} {exp[k]:0{w}X} vs {act[k]:0{w}X}')
        if exp_w != act_w:
            parts.append(f'writes {_fmt_writes(exp_w)} vs {_fmt_writes(act_w)}')
        return 'diverge', '\n'.join(rep), '; '.join(parts)

    def _state(self):
        m = self.m
        return {'pc': m.pc, 'a': m.a, 'b': m.b, 'x': m.x, 'sp': m.sp, 'cc': m.ccr_byte}

    @staticmethod
    def _state_table(exp, act, diffs, mask):
        lines = ['             expected  actual']
        for k in CMP_REGS:
            w = WIDTH[k]
            e, a = exp[k], act[k]
            extra = f'  {_ccr_str(e)} / {_ccr_str(a)}' if k == 'cc' else ''
            lines.append(f'  {k.upper():8s}   {e:0{w}X}{" " * (8 - w)}  {a:0{w}X}{" " * (8 - w)}'
                         f'{extra}{"  <--" if k in diffs else ""}')
        return '\n'.join(lines)

    @staticmethod
    def _trace(recs):
        if not recs:
            return 'microstep trace: (none)'
        return 'microstep trace:\n' + '\n'.join('  ' + r.format() for r in recs)

    def _fault_report(self, where, recs, e):
        out = [f'BUS FAULT in {where}' if isinstance(e, BusError) else f'ERROR in {where}',
               f'  {e}']
        rec = getattr(e, 'record', None)
        trace = list(recs)
        out.append(self._trace(trace))
        if rec is not None:
            out.append('  faulting step (state before it):')
            out.append('  ' + rec.format())
        return '\n'.join(out)
