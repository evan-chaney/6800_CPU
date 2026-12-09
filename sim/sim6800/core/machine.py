"""The board, one microstep at a time.

Each microstep is one CLOCK period, modeled in three parts (SURVEY.md sections 4-5, D-07):

1. **Phase A** (CLOCK high). The bus is driven from the state at the start of the step; the
   ALU, B-mux, flag sources and MAR mux are evaluated from it.
2. **Mid-step edge** (CLOCK falling = CLOCK_N rising). Latches from phase A:
   A, B (REG_A1/REG_B1, NOR(CLOCK, DST)), TEMP (U74B), IR (U58B; held clear by U77D while
   RESET_LATCH or INT_TAKING), R (U34B), MAR (U_REG_MAR_1/2 '377, byte enables U92),
   CCR (REG_CCR_1..3, U32/U58C/D), EA_CARRY (U18A, every step: D-02), HALT (UCLOCK1B),
   RX_READY clear (U73A), the display latch (U96), and on a UEND step LATCH_CLEAR (U74A):
   INT_TAKING_RAW (U18B) and RESET_LATCH (U69B).
3. **Phase B** (CLOCK low). The bus is re-evaluated with the new registers (MEM now reads at
   the new MAR, ALU drives the new R). NMI_CLR acts here (U71A/U72A, asynchronous).
   **Step boundary** (CLOCK rising) commits from phase B: RAM write (U110), TX (U49/U73B),
   PC load/count ('161 synchronous, D-14 byte order, BR_BLOCK), SP/X ('193 transparent load:
   value = phase-B bus; count), the '299 shifter, the step counter (U56/U67, UEND = sync
   clear) and INT_TAKING (U111A).

Bus checks: more than one driver is contention; nothing driving the bus while something
latches it is a floating-bus error; the MAR readback through its own mux while the mux selects
ALU or DATA is a combinational loop (D-01). All three raise ``BusError`` unless the machine is
``lenient``, in which case they become warnings on the step record (floating reads $FF, the
pull-ups R6-R13; a loop reads $FF too, since the hardware value is undefined).
"""
from . import alu as A
from .errors import BusError, HaltedError, SimError
from .memory import Memory
from .microcode import Microcode, SRC_NAMES
from .records import StepRecord

CCR_ORDER = ('h', 'i', 'n', 'z', 'v', 'c')


class LiteRecord:
    """What Machine.step returns in fast mode: enough for the instruction-level driver."""
    __slots__ = ('addr', 'block', 'step', 'mem', 'issues', 'uend', 'partial', 'halted')

    def __init__(self, addr, block, step, mem, issues, uend, partial, halted):
        self.addr, self.block, self.step, self.mem = addr, block, step, mem
        self.issues, self.uend, self.partial, self.halted = issues, uend, partial, halted


class Machine:
    def __init__(self, microcode=None, memory=None, lenient=False):
        self.uc = microcode or Microcode.from_dir()
        self.mem = memory or Memory()
        self.lenient = lenient
        # Registers that reset does not touch start at 0 here; the board's are unknown.
        self.a = self.b = 0
        self.x = self.sp = 0
        self.pc = 0
        self.ccr = dict.fromkeys(CCR_ORDER, 0)
        self.temp = self.r = 0
        self.mar = 0
        self.q = 0                  # '299 contents
        self.ir = 0
        self.last_ir = 0            # last opcode latched (IR is cleared at UEND when an interrupt follows)
        self.step_ctr = 0
        self.ea_carry = 0
        self.int_taking = 0
        self.int_taking_raw = 0
        self.reset_latch = 0
        self.nmi_pending = 0
        self.irq_line = 0           # IRQ input asserted (stub; not driven by the harness)
        self.halt = 0
        self.steps = 0
        self._partial = False
        self.trace_hook = None      # callable(StepRecord) or None
        self._nmi_phase_b = False   # NMI edge due in the next step's CLOCK-low half
        # fast = True: step() returns a slim LiteRecord (no register snapshot, signal names
        # or decoded fields) unless a trace_hook is set. For free-running (the web UI).
        self.fast = False
        self._cons = {}             # ControlWord -> (consumers in phase A, in phase B)
        # data bus of the last microstep: (first half, second half, driver); None = floating
        self.last_bus = (None, None, None)

    # ---- reset ---------------------------------------------------------------------------
    def reset(self):
        """RESET_BAR pulse (SURVEY.md section 5). PC, step counter, UCLOCK1 (HALT), U18,
        U111A, U69A (NMI_PENDING) cleared; U69B RESET_LATCH set; U73A RX_READY cleared;
        U73B TX_EMPTY set. A, B, X, SP, CCR, TEMP, R, MAR and the '299 keep their values.
        The clock toggle restarts low, so the first event is a CLOCK rising edge: block $00
        step 0 only gets its phase-B and boundary actions."""
        self.pc = 0
        self.step_ctr = 0
        self.halt = 0
        self._nmi_phase_b = False       # a pending CLOCK-low NMI edge does not survive reset
        self.ea_carry = 0
        self.int_taking_raw = 0
        self.int_taking = 0
        self.nmi_pending = 0
        self.reset_latch = 1
        self.ir = 0
        self.mem.rx_ready = 1 if self.mem.rx_queue else 0
        self.mem.tx_empty = 1
        self._partial = True
        self.steps = 0

    def reset_ideal(self):
        """Start as if the reset sequence had worked: PC = [$FFFE:$FFFF], I = 1, step 0,
        RESET_LATCH clear. Lets programs run while D-01/D-14 stop the real sequence."""
        self.reset()
        self.reset_latch = 0
        self._partial = False
        self.pc = (self.mem.peek(0xFFFE) << 8) | self.mem.peek(0xFFFF)
        self.ccr['i'] = 1

    def set_state(self, pc=None, a=None, b=None, x=None, sp=None, cc=None):
        """Copy CPU registers (for syncing to the reference after reset)."""
        if pc is not None:
            self.pc = pc & 0xFFFF
        if a is not None:
            self.a = a & 0xFF
        if b is not None:
            self.b = b & 0xFF
        if x is not None:
            self.x = x & 0xFFFF
        if sp is not None:
            self.sp = sp & 0xFFFF
        if cc is not None:
            self.ccr_byte = cc

    # ---- views ---------------------------------------------------------------------------
    @property
    def ccr_byte(self):
        c = self.ccr
        return 0xC0 | c['h'] << 5 | c['i'] << 4 | c['n'] << 3 | c['z'] << 2 | c['v'] << 1 | c['c']

    @ccr_byte.setter
    def ccr_byte(self, v):
        for i, k in enumerate(('c', 'v', 'z', 'n', 'i', 'h')):
            self.ccr[k] = (v >> i) & 1

    def ccr_str(self):
        return ''.join(k.upper() if self.ccr[k] else '.' for k in CCR_ORDER)

    def regs(self):
        return {'pc': self.pc, 'a': self.a, 'b': self.b, 'x': self.x, 'sp': self.sp,
                'cc': self.ccr_byte, 'temp': self.temp, 'r': self.r, 'mar': self.mar,
                'q': self.q, 'ir': self.ir, 'ea_carry': self.ea_carry,
                'int_taking': self.int_taking, 'reset_latch': self.reset_latch}

    @property
    def int_pending(self):
        """U71B: NMI_PENDING | (IRQ & !I) (U72B)."""
        return self.nmi_pending | (self.irq_line & (1 - self.ccr['i']))

    @property
    def rom_addr(self):
        return Microcode.address(self.ir, self.int_taking, self.step_ctr)

    def nmi(self, phase=None):
        """Falling edge on NMI (U70A -> U69A clock): set NMI_PENDING.

        By default the edge falls between microsteps. ``phase='b'`` puts it in the CLOCK-low
        half of the next microstep: if that step asserts NMI_CLR, the flop's asynchronous
        clear (U71A -> U72A) is active at the edge and the NMI is lost."""
        if phase == 'b':
            self._nmi_phase_b = True
        else:
            self.nmi_pending = 1

    # ---- combinational -------------------------------------------------------------------
    def _vec(self, byte_hi):
        """U76/U78 (/interrupts)."""
        if byte_hi:
            return 0xFF
        swi = int(self.ir == 0x3F)
        sel1 = self.reset_latch | (self.nmi_pending & (1 - swi))
        sel0 = self.reset_latch | swi
        return 0xF8 | sel1 << 2 | sel0 << 1

    def _mar_mux_16(self, cw):
        """reg_MAR mux for SEL = SP/PC (16 bit). ALU/DATA handled by the caller."""
        return self.sp if cw.mar_sel == 0 else self.pc

    def _drive(self, cw, issues, consumed, phase):
        """Resolve the data bus. Returns (value or None, driver name or None)."""
        code = cw.src_code
        hi = cw.byte_hi
        drivers = []
        val = None
        if code in SRC_NAMES:
            name = SRC_NAMES[code]
            if name == 'A':
                val = self.a
            elif name == 'B':
                val = self.b
            elif name == 'PC':
                val = (self.pc >> 8) if hi else self.pc & 0xFF
            elif name == 'SP':
                val = (self.sp >> 8) if hi else self.sp & 0xFF
            elif name == 'X':
                val = (self.x >> 8) if hi else self.x & 0xFF
            elif name == 'ALU':
                val = self.r
            elif name == 'MEM':
                val = self.mem.peek(self.mar)
                if val is None:
                    name = None          # chip select decodes nothing: bus floats
            elif name == 'SHIFT':
                val = self.q
            elif name == 'MAR':
                if cw.mar_sel >= 2:
                    self._issue(issues, f'phase {phase}: MAR readback through its own mux '
                                f'(SEL={("ALU", "DATA")[cw.mar_sel - 2]}) is a '
                                f'combinational loop (D-01)')
                    return 0xFF, 'MAR'
                v16 = self._mar_mux_16(cw)
                val = (v16 >> 8) if hi else v16 & 0xFF
            elif name == 'VEC':
                val = self._vec(hi)
            elif name == 'CCR':
                val = self.ccr_byte
            if name is not None:
                drivers.append((name, val))
        if len(drivers) > 1:
            self._issue(issues, f'phase {phase}: bus contention between '
                        + ', '.join(d for d, _ in drivers))
        if not drivers:
            if consumed:
                what = (f'MEM read at ${self.mar:04X}' if code == 6 else 'no source')
                self._issue(issues, f'phase {phase}: floating bus ({what}) latched by '
                            + ', '.join(consumed))
            return None, None
        return drivers[0][1], drivers[0][0]

    def _issue(self, issues, msg):
        if not self.lenient:
            raise BusError(msg)
        issues.append(msg)

    @staticmethod
    def _consumers_a(cw):
        s = cw.sig
        out = []
        if cw.dst in ('A', 'B'):
            out.append(cw.dst)
        if s['IR_LD']:
            out.append('IR')
        if s['TEMP_LD']:
            out.append('TEMP')
        if s['RES_LD']:
            out.append('R')
        if s['MAR_LD'] and cw.mar_sel >= 2:
            out.append('MAR')
        sel = cw.ccr_sel
        # Which CCR inputs come from the bus: N/Z always (DATA_7, ALU_Z); with SEL 1 every
        # flag; with SEL 0, H (adder), V (adder, or DATA_7 xor C while shifting) and C only
        # when the '299 is not shifting (U9A takes C from Q0/Q7 in modes 1/2).
        shifting = cw.sh_mode in (1, 2)
        if s['NZ_LD'] or (sel == 1 and (s['V_LD'] or s['C_LD'] or s['H_LD'] or s['I_LD'])) \
                or (sel == 0 and (s['V_LD'] or s['H_LD'] or (s['C_LD'] and not shifting))):
            out.append('CCR')
        return out

    @staticmethod
    def _consumers_b(cw):
        s = cw.sig
        out = []
        if cw.dst in ('PC', 'SP', 'X'):
            out.append(cw.dst)
        if s['MEM_WE']:
            out.append('MEM')
        if cw.sh_mode == 3:
            out.append('SHIFT')
        return out

    # ---- one microstep -------------------------------------------------------------------
    def step(self):
        """Run one microstep. Returns its StepRecord. Raises HaltedError if the clock is
        stopped (WAI halt with nothing pending), BusError on a bus fault (the error's
        ``record`` describes the faulting step; the machine state is then undefined)."""
        addr = self.rom_addr
        try:
            return self._step()
        except BusError as e:
            if e.record is None:
                cw = self.uc.word(addr)
                e.record = StepRecord(
                    index=self.steps, addr=addr, block=addr >> 5, step=addr & 31,
                    raw=cw.raw.hex().upper(), signals=cw.active(), fields=cw.fields(),
                    bus_a=None, bus_b=None, driver=None, regs=self.regs(),
                    ccr=self.ccr_str(), issues=[e.issue])
            raise

    def _step(self):
        if self.halt:
            if not self.int_pending:
                raise HaltedError('clock stopped by HALT (WAI with no interrupt pending)')
            # The next UNGATED_CLOCK falling edge clears HALT; the following rising edge is
            # the halted step's boundary. Only phase B and the boundary remain.
            self.halt = 0
            self._partial = True
        addr = self.rom_addr
        cw = self.uc.word(addr)
        s = cw.sig
        issues, memlog = [], []
        partial = self._partial
        self._partial = False
        block, stp = addr >> 5, addr & 31
        bus_a = None
        driver = None

        if not partial:
            # ---------------- phase A ----------------
            cc = self._cons.get(cw)
            if cc is None:
                cc = self._cons[cw] = (self._consumers_a(cw), self._consumers_b(cw))
            bus_a, driver = self._drive(cw, issues, cc[0], 'A')
            bus = 0xFF if bus_a is None else bus_a
            c = self.ccr
            ea_hi = int(s['MAR_LD'] and cw.mar_sel == 2 and cw.byte_hi)
            cin_term = (s['ALU_CIN'] and c['c']) or (ea_hi and self.ea_carry)
            b_raw = A.b_mux(cw.b_sel, bus, self.temp, c['h'], c['c'])
            res = A.alu(bus, b_raw, cw.alu_op, cw.inv, cin_term)
            alu_c, alu_v = A.shifter_flags(cw.sh_mode, self.q, bus, res, cw.inv, c['c'])
            alu_z = int(bus == 0)
            if driver == 'MEM':
                memlog.append(('r', self.mar, bus))

            # ---------------- mid-step edge ----------------
            int_pending_old = self.int_pending
            old_mar = self.mar
            if cw.dst == 'A':
                self.a = bus
            elif cw.dst == 'B':
                self.b = bus
            if s['TEMP_LD']:
                self.temp = bus
            if s['IR_LD'] and not (self.reset_latch or self.int_taking):
                self.ir = self.last_ir = bus
            if s['RES_LD']:
                self.r = res.result
            if s['MAR_LD']:
                sel = cw.mar_sel
                if sel < 2:
                    self.mar = self._mar_mux_16(cw)
                else:
                    v = res.result if sel == 2 else bus
                    if cw.byte_hi:
                        self.mar = (self.mar & 0x00FF) | (v << 8)
                    else:
                        self.mar = (self.mar & 0xFF00) | v
            self._ccr_load(cw, bus, alu_z, alu_v, alu_c, res.half)
            self.ea_carry = res.carry_raw
            if driver == 'MEM':
                ev = self.mem.read_side_effects(old_mar)
                if ev:
                    memlog.append(ev)
            if s['MEM_WE']:
                # U96 CP = NOR(CLOCK, DISPLAY_WR) (U15C), DISPLAY_WR = IO_DISPLAY |
                # MEM_WE_BAR-CLOCKED (U95D, U110). CP rises a few gate delays after CLOCK
                # falls, racing the MAR and bus changes at that edge. Modeled with the
                # mid-step address and bus; a changing MAR is flagged.
                ev = self.mem.display_write(old_mar, bus)
                if ev:
                    memlog.append(ev)
                    if s['MAR_LD'] and self.mar != old_mar:
                        issues.append('display write while MAR changes (edge race)')
            self.halt = int(bool(s['HALT_WAI']) and not int_pending_old)
            if s['UEND']:
                self.int_taking_raw = int(int_pending_old and not self.int_taking
                                          and not self.reset_latch)
                self.reset_latch = 0

        # ---------------- phase B ----------------
        if s['NMI_CLR']:
            self.nmi_pending = 0
        if self._nmi_phase_b:
            self._nmi_phase_b = False
            if s['NMI_CLR']:
                issues.append('NMI edge while NMI_CLR holds U69A clear: lost')
            else:
                self.nmi_pending = 1
        if self.halt:
            self.last_bus = (bus_a, None, driver)
            rec = self._record(addr, block, stp, cw, bus_a, None, driver, memlog, issues,
                               partial, halted=True)
            return rec
        cc = self._cons.get(cw)
        if cc is None:
            cc = self._cons[cw] = (self._consumers_a(cw), self._consumers_b(cw))
        bus_b, drv_b = self._drive(cw, issues, cc[1], 'B')
        if driver is None:
            driver = drv_b
        busb = 0xFF if bus_b is None else bus_b

        # ---------------- step boundary (CLOCK rising) ----------------
        if s['MEM_WE']:
            memlog.append(('w', self.mar, busb))
            ev = self.mem.write(self.mar, busb)
            if ev:
                memlog.append(ev)
        self._pc_boundary(cw, busb)
        self.sp = self._193_boundary(self.sp, cw, 'SP', busb, s['SP_INC'], s['SP_DEC'],
                                     issues)
        self.x = self._193_boundary(self.x, cw, 'X', busb, s['X_INC'], s['X_DEC'], issues)
        self.q = A.shifter_next(cw.sh_mode, self.q, busb, cw.sh_src, self.ccr['c'])
        self.step_ctr = 0 if s['UEND'] else (self.step_ctr + 1) & 31
        self.int_taking = self.int_taking_raw
        if self.int_taking or self.reset_latch:
            self.ir = 0                 # U77D -> '273 ~MR (asynchronous clear)
        self.last_bus = (bus_a, bus_b, driver)
        return self._record(addr, block, stp, cw, bus_a, bus_b, driver, memlog, issues,
                            partial)

    def _ccr_load(self, cw, bus, alu_z, alu_v, alu_c, alu_h):
        """/registers/CCR: muxes U29/U31/U33 by CCR_SEL, per-flag loads."""
        s = cw.sig
        if not (s['NZ_LD'] or s['V_LD'] or s['C_LD'] or s['H_LD'] or s['I_LD']):
            return
        sel = cw.ccr_sel
        c = self.ccr
        if sel == 0:
            n, z, v, cc, h, i = (bus >> 7) & 1, alu_z, alu_v, alu_c, alu_h, 0
        elif sel == 1:
            n, z, v, cc, h, i = ((bus >> 3) & 1, (bus >> 2) & 1, (bus >> 1) & 1, bus & 1,
                                 (bus >> 5) & 1, (bus >> 4) & 1)
        elif sel == 2:
            n, z, v, cc, h, i = c['n'], alu_z, 0, 0, 0, 0
        else:
            n, z, v, cc, h, i = c['n'], alu_z & c['z'], 1, 1, 1, 1
        new = dict(c)
        if s['NZ_LD']:
            new['n'], new['z'] = n, z
        if s['V_LD']:
            new['v'] = v
        if s['C_LD']:
            new['c'] = cc
        if s['H_LD']:
            new['h'] = h
        if s['I_LD']:
            new['i'] = i
        self.ccr = new

    def _pc_boundary(self, cw, bus):
        """reg_PC: REG_PC_1..4 '161. LOAD_HI = DST_PC & !BYTE_SEL, LOAD_LO = DST_PC &
        BYTE_SEL (D-14), both blocked by BR_BLOCK = BR_COND & BRANCH_NOT_TAKEN (U84C/D,
        U94C/D, U100, U101B). Count on PC_INC (CET), TC chained per nibble."""
        s = cw.sig
        c = self.ccr
        br_block = s['BR_COND'] and A.branch_not_taken(self.ir, c['n'], c['z'], c['v'], c['c'])
        load = cw.dst == 'PC' and not br_block
        load_hi = load and not cw.byte_hi
        load_lo = load and cw.byte_hi
        lo, hi = self.pc & 0xFF, self.pc >> 8
        inc = s['PC_INC']
        tc_lo = inc and lo == 0xFF
        new_lo = bus if load_lo else ((lo + 1) & 0xFF if inc else lo)
        new_hi = bus if load_hi else ((hi + 1) & 0xFF if tc_lo else hi)
        self.pc = new_hi << 8 | new_lo

    @staticmethod
    def _193_boundary(val, cw, name, bus, inc, dec, issues):
        """reg_SP / reg_X: '193 with ~LOAD = DST+byte OR CLOCK (U109, U80): transparent while
        CLOCK is low, so the register ends up with the phase-B bus. UP/DOWN = NAND(INC/DEC,
        CLOCK_N): counts at CLOCK rising."""
        if cw.dst == name:
            if inc or dec:
                issues.append(f'{name} load and count in the same step (load wins)')
            if cw.byte_hi:
                return (val & 0x00FF) | bus << 8
            return (val & 0xFF00) | bus
        if inc and dec:
            issues.append(f'{name} INC and DEC together')
            return val
        if inc:
            return (val + 1) & 0xFFFF
        if dec:
            return (val - 1) & 0xFFFF
        return val

    def _record(self, addr, block, stp, cw, bus_a, bus_b, driver, memlog, issues, partial,
                halted=False):
        if self.fast and self.trace_hook is None:
            self.steps += 1
            return LiteRecord(addr, block, stp, memlog, issues,
                              bool(cw.sig['UEND']) and not halted, partial, halted)
        rec = StepRecord(
            index=self.steps, addr=addr, block=block, step=stp, raw=cw.raw.hex().upper(),
            signals=cw.active(), fields=cw.fields(), bus_a=bus_a, bus_b=bus_b,
            driver=driver, regs=self.regs(), ccr=self.ccr_str(), mem=memlog, issues=issues,
            uend=bool(cw.sig['UEND']) and not halted, partial=partial, halted=halted)
        self.steps += 1
        if self.trace_hook:
            self.trace_hook(rec)
        return rec

    # ---- snapshots -----------------------------------------------------------------------
    _STATE = ('a', 'b', 'x', 'sp', 'pc', 'temp', 'r', 'mar', 'q', 'ir', 'step_ctr', 'ea_carry',
              'int_taking', 'int_taking_raw', 'reset_latch', 'nmi_pending', 'irq_line', 'halt',
              'steps', '_partial', '_nmi_phase_b', 'last_ir')

    def snapshot(self):
        """JSON-safe dict of the whole machine state (microcode excluded)."""
        import base64
        mem = self.mem
        d = {k: getattr(self, k) for k in self._STATE}
        d['ccr'] = dict(self.ccr)
        d['mem'] = {
            'ram': base64.b64encode(bytes(mem.ram)).decode(),
            'ram_init': base64.b64encode(bytes(mem.ram_init)).decode(),
            'rom': base64.b64encode(bytes(mem.rom)).decode(),
            'rx_queue': list(mem.rx_queue), 'rx_last': mem.rx_last, 'rx_ready': mem.rx_ready,
            'tx_empty': mem.tx_empty, 'tx_log': base64.b64encode(bytes(mem.tx_log)).decode(),
            'display': mem.display.latch, 'display_history': list(mem.display.history),
        }
        return d

    def restore(self, d):
        import base64
        for k in self._STATE:
            # snapshots from before last_ir existed lack it; any other missing field is an error
            setattr(self, k, d.get(k, d['ir']) if k == 'last_ir' else d[k])
        self.ccr = dict(d['ccr'])
        mm, mem = d['mem'], self.mem
        mem.ram[:] = base64.b64decode(mm['ram'])
        mem.ram_init[:] = base64.b64decode(mm['ram_init'])
        mem.rom[:] = base64.b64decode(mm['rom'])
        mem.rx_queue = bytearray(mm['rx_queue'])
        mem.rx_last, mem.rx_ready, mem.tx_empty = mm['rx_last'], mm['rx_ready'], mm['tx_empty']
        mem.tx_log = bytearray(base64.b64decode(mm['tx_log']))
        mem.display.latch = mm['display']
        mem.display.history = list(mm['display_history'])

    # ---- instruction level ---------------------------------------------------------------
    def run_sequence(self, max_steps=64):
        """Run microsteps until a UEND step completes (one instruction, the reset sequence or
        an interrupt entry). Returns the list of StepRecords."""
        recs = []
        for _ in range(max_steps):
            rec = self.step()
            recs.append(rec)
            if rec.uend:
                return recs
        raise SimError(f'no UEND within {max_steps} microsteps (block ${recs[-1].block:02X})')

    def at_instruction_start(self):
        return self.step_ctr == 0 and not self.int_taking
