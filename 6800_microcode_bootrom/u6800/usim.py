#!/usr/bin/env python3
"""
usim.py - microstep simulator of the discrete 6800.

Executes the six ROM images byte-for-byte (decoded with ucode_gen.decode), so an
encoding, table or sequencing error shows up here rather than on the bench.

Timing model (per microstep):
  1. combinational: bus, ALU, B-mux, carry-in, CCR mux, from the state at step start
  2. CLOCK_N rising (mid-step): every latch commits together (regs, MAR, TEMP, R,
     CCR, IR) and RAM is written; INT_TAKING raw flop samples the pending request
  3. CLOCK rising (step boundary): counters (PC/SP/X inc/dec), '299 shifter
     (sees the bus and CCR_C *after* step 2), step counter / UEND, retimed
     INT_TAKING
Hardware options (HW dict) mirror ucode_gen.CFG plus a few board details. The CFG
switches SHIFT_V_C, SHIFT_C_TAP, MAR_READBACK, PC_LOAD_BYTE_SWAP and DAA_C_OR are followed
here too, so a build and this simulator always assume the same board. (The schematic-level
model, with two-phase timing and bus checks, is sim/sim6800.)
"""
from ucode_gen import decode, CFG

HW = {
    'SEXT_TAP': 'DATA7',     # 'DATA7' (as built) or 'TEMP7'
    'EA_CARRY_EVERY_STEP': True,   # U18A clocked by CLOCK_N every step (as built, D-02)
    'DAA_HI9': True,
    'SWI_BEATS_NMI': True,   # VEC_SEL1 = RESET_LATCH OR (NMI_PENDING AND NOT SWI) - rewire on interrupts page         # DAA high-digit detect includes hi=9 & lo>9
}
CF, VF, ZF, NF, IF, HF = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20


class SimError(Exception):
    pass


def branch_taken(op, cc):
    c, v, z, n = [1 if cc & f else 0 for f in (CF, VF, ZF, NF)]
    return bool({0x20: 1, 0x22: not (c or z), 0x23: c or z, 0x24: not c, 0x25: c,
                 0x26: not z, 0x27: z, 0x28: not v, 0x29: v, 0x2A: not n, 0x2B: n,
                 0x2C: not (n ^ v), 0x2D: n ^ v, 0x2E: not (z or (n ^ v)),
                 0x2F: z or (n ^ v)}.get(op, 0))


class MicroCPU:
    def __init__(self, roms, read, write):
        self.roms, self.read, self.write = roms, read, write
        self.dec = {}
        self.a = self.b = self.x = self.sp = self.pc = 0
        self.ir = self.temp = self.r = self.sh = self.mar = 0
        self.ea_carry = 0
        self.cc = 0xC0
        self.step = 0
        self.reset_latch = 0
        self.int_raw = self.int_taking = 0
        self.nmi_pending = 0
        self.irq_line = 0
        self.halted = False
        self.ucycles = 0
        self.trace = None

    # ---- control unit ------------------------------------------------------
    def reset(self):
        self.reset_latch, self.ir, self.step, self.pc = 1, 0, 0, 0
        self.int_raw = self.int_taking = self.nmi_pending = 0
        self.halted = False

    def start_at(self, pc):
        """put the CPU at an instruction boundary with PC = pc"""
        self.reset_latch = self.int_raw = self.int_taking = 0
        self.ir, self.step, self.pc, self.halted = 0, 0, pc, False

    def nmi(self):
        self.nmi_pending = 1

    def int_request(self, cc):
        return self.nmi_pending or (self.irq_line and not cc & IF)

    def block(self):
        return self.ir | (self.int_taking << 1)

    def control(self):
        a = (self.block() << 5) | self.step
        if a not in self.dec:
            self.dec[a] = decode([r[a] for r in self.roms])
        return self.dec[a]

    def vec_low(self, b0):
        swi = self.ir == 0x3F
        if HW['SWI_BEATS_NMI']:
            s1 = self.reset_latch or (self.nmi_pending and not swi)
            s0 = self.reset_latch or swi
        else:   # as drawn: SEL1 = RESET_LATCH OR NMI_PENDING, SEL0 = RESET_LATCH OR (SWI AND NOT NMI_PENDING)
            s1 = self.reset_latch or self.nmi_pending
            s0 = self.reset_latch or (swi and not self.nmi_pending)
        return 0xF8 | (s1 << 2) | (s0 << 1) | b0

    def drive(self, src, hi):
        if src is None: return None
        if src == 'A': return self.a
        if src == 'B': return self.b
        if src == 'MAR' and CFG['MAR_READBACK'] == 'MUX':
            # U60/U61 read the MAR source mux (D-01): SP or PC, a loop for ALU/DATA
            sel = self._g['MAR_SEL_1'] << 1 | self._g['MAR_SEL_0']
            if sel >= 2:
                raise SimError('MAR readback through its own mux (combinational loop)')
            v = self.sp if sel == 0 else self.pc
            return v >> 8 if hi else v & 0xFF
        if src in ('PC', 'SP', 'X', 'MAR'):
            v = getattr(self, src.lower())
            return v >> 8 if hi else v & 0xFF
        if src == 'ALU': return self.r
        if src == 'SHIFT': return self.sh
        if src == 'CCR': return self.cc | 0xC0
        if src == 'MEM': return self.read(self.mar) & 0xFF
        if src == 'VEC': return 0xFF if hi else self.vec_low(self._vb0)
        raise SimError(src)

    # ---- one microstep -----------------------------------------------------
    def tick(self):
        if self.halted:
            self.ucycles += 1
            if self.int_request(self.cc):
                self.halted = False
            return False
        g = self.control()
        self._g = g
        hi = g['BYTE_SEL']
        self._vb0 = g['VEC_B0']
        src = g['src']
        if src == 'MEM' and g['MEM_WE']:
            raise SimError('MEM read during write')
        bus = self.drive(src, hi)
        d = 0xFF if bus is None else bus

        # ALU
        inv = g['ALU_OP_2']
        bsel = g['b']
        cflag, hflag = self.cc & CF and 1, self.cc & HF and 1
        if bsel == 'TEMP': bop = self.temp
        elif bsel == '00': bop = 0
        elif bsel == '01': bop = 1
        elif bsel == 'FF': bop = 0xFF
        elif bsel == 'SEXT':
            bit = (d if HW['SEXT_TAP'] == 'DATA7' else self.temp) & 0x80
            bop = 0xFF if bit else 0
        else:  # DAA
            lo, hn = d & 0xF, d >> 4
            bop = 0x06 if (hflag or lo > 9) else 0
            if cflag or hn > 9 or (HW['DAA_HI9'] and hn == 9 and lo > 9):
                bop |= 0x60
        mar = g['mar']
        ea_hi = mar == 'ALU' and hi
        b2 = bop ^ (0xFF if inv else 0)
        cin = (int(bool((g['ALU_CIN'] and cflag) or (ea_hi and self.ea_carry)))) ^ inv
        s = d + b2 + cin
        c8, s = s >> 8, s & 0xFF
        hc = ((d & 0xF) + (b2 & 0xF) + cin) >> 4
        av = 1 if (~(d ^ b2) & (d ^ s)) & 0x80 else 0
        res = {'ADD': s, 'AND': d & b2, 'OR': d | b2, 'XOR': d ^ b2}[g['alu']]

        shifting = g['shift'] in ('LEFT', 'RIGHT')
        if shifting:
            out = (self.sh >> 7) & 1 if g['shift'] == 'LEFT' else self.sh & 1
            c_res = out if CFG['SHIFT_C_TAP'] == 'SHIFTED_OUT' else \
                (self.sh & 1 if g['shift'] == 'LEFT' else (self.sh >> 7) & 1)   # U9A, D-03
            v_res = ((d >> 7) & 1) ^ (c_res if CFG['SHIFT_V_C'] == 'ALU_C' else cflag)   # U59B
        else:
            c_res = c8 ^ inv
            if bsel == 'DAA' and CFG['DAA_C_OR']:
                c_res |= cflag
            v_res = av

        reads = []
        # ---------- mid-step commits ----------
        new = {}
        dst = g['dst']
        if dst:
            reads.append(dst)
            if dst in ('A', 'B'):
                new[dst.lower()] = d
            else:
                if dst == 'PC' and g['BR_COND'] and not branch_taken(self.ir, self.cc):
                    pass
                else:
                    old = getattr(self, dst.lower())
                    h = hi ^ (dst == 'PC' and CFG['PC_LOAD_BYTE_SWAP'])     # U84C/D, D-14
                    new[dst.lower()] = (old & 0xFF) | (d << 8) if h else (old & 0xFF00) | d
        elif g['DST_EN']:
            raise SimError('DST code with no register')
        if g['IR_LD']:
            reads.append('IR')
            if not (self.reset_latch or self.int_taking):
                new['ir'] = d
        if g['TEMP_LD']:
            reads.append('TEMP'); new['temp'] = d
        if g['RES_LD']:
            if not (g['alu'] == 'AND' and bop == 0):
                reads.append('R')
            new['r'] = res
        if mar:
            if mar == 'SP': new['mar'] = self.sp
            elif mar == 'PC': new['mar'] = self.pc
            else:
                v = res if mar == 'ALU' else d
                if mar == 'DATA' or not (g['alu'] == 'AND' and bop == 0):
                    reads.append('MAR')
                new['mar'] = (self.mar & 0xFF) | (v << 8) if hi else (self.mar & 0xFF00) | v
            if not (mar in ('ALU', 'DATA') and hi):
                new['ea_carry'] = c8
        if HW['EA_CARRY_EVERY_STEP']:
            new['ea_carry'] = c8
        sel = g['sel']
        lds = [f for n, f in (('V_LD', VF), ('C_LD', CF), ('H_LD', HF), ('I_LD', IF)) if g[n]]
        cc = self.cc
        if sel == 1:
            vals = {f: int(bool(d & f)) for f in (NF, ZF, VF, CF, HF, IF)}
        elif sel == 0:
            vals = {NF: d >> 7, ZF: int(d == 0), VF: v_res, CF: c_res, HF: hc}
        else:
            k = 1 if sel == 3 else 0
            vals = {f: k for f in (VF, CF, HF, IF)}
        for f in lds:
            if f not in vals:
                raise SimError('flag %02X has no source for CCR_SEL %d' % (f, sel))
            cc = (cc | f) if vals[f] else (cc & ~f)
        if g['NZ_LD']:
            reads.append('CCR')
            z = int(d == 0)
            if sel == 1:
                cc = (cc & ~(NF | ZF)) | (d & (NF | ZF))
            elif sel == 0:
                cc = (cc & ~(NF | ZF)) | (NF if d & 0x80 else 0) | (ZF if z else 0)
            elif sel == 2:
                if not CFG['Z16_OPTION_A']: raise SimError('NZ with CLR')
                cc = (cc & ~ZF) | (ZF if z else 0)
            else:
                if not CFG['Z16_OPTION_A']: raise SimError('NZ with SET')
                cc = cc if (z and cc & ZF) else cc & ~ZF
        elif sel == 1 and lds:
            reads.append('CCR')
        new['cc'] = cc | 0xC0
        if g['MEM_WE']:
            reads.append('MEM')
        if bus is None and reads:
            raise SimError('floating bus read by %s (block $%02X step %d)'
                           % (reads, self.block(), self.step))
        # INT_TAKING raw flop samples on the final step's mid-step edge (pre-commit CCR)
        sample = None
        if g['UEND']:
            sample = int(bool(self.int_request(self.cc) and not self.int_taking
                              and not self.reset_latch))
        if g['MEM_WE']:
            self.write(self.mar, d)
        if g['NMI_CLR']:
            self.nmi_pending = 0        # async clear while CLOCK is low (second half of step)
        for k, v in new.items():
            setattr(self, k, v)

        # ---------- step boundary ----------
        if g['shift'] == 'LOAD':
            if src == 'ALU' and g['RES_LD']:
                raise SimError("'299 loads from R in the step R changes")
            self.sh = self.drive(src, hi)
        elif shifting:
            fillsel = g['shsrc']
            if g['shift'] == 'LEFT':
                fill = (self.cc & CF and 1) if fillsel == 0 else 0
                self.sh = ((self.sh << 1) | fill) & 0xFF
            else:
                fill = {1: self.cc & CF and 1, 2: self.sh >> 7}.get(fillsel, 0)
                self.sh = (self.sh >> 1) | (fill << 7)
        if g['PC_INC']: self.pc = (self.pc + 1) & 0xFFFF
        if g['SP_INC']: self.sp = (self.sp + 1) & 0xFFFF
        if g['SP_DEC']: self.sp = (self.sp - 1) & 0xFFFF
        if g['X_INC']: self.x = (self.x + 1) & 0xFFFF
        if g['X_DEC']: self.x = (self.x - 1) & 0xFFFF
        if self.trace:
            self.trace(self, g, bus)
        self.ucycles += 1
        if g['HALT_WAI'] and not self.int_request(self.cc):
            self.halted = True
        if g['UEND']:
            self.int_taking = sample
            self.reset_latch = 0
            if self.int_taking:
                self.ir = 0                 # IR_MR~ held by INT_TAKING
            self.step = 0
            return True
        self.step += 1
        if self.step > 31:
            raise SimError('step counter overflow in block $%02X' % self.block())
        return False

    def run_sequence(self, limit=40):
        """run until UEND (one instruction, the reset or the interrupt entry)"""
        for _ in range(limit + 10000 * self.halted):
            if self.tick():
                return
            if self.halted:
                return
        raise SimError('no UEND in block $%02X' % self.block())

    def run_instruction(self):
        """from a boundary: run one instruction plus any interrupt entry it triggers"""
        self.run_sequence()
        while self.int_taking and not self.halted:
            self.run_sequence()

    # register snapshot, same names as ref6800.CPU6800
    def regs(self):
        return dict(a=self.a, b=self.b, x=self.x, sp=self.sp, pc=self.pc, cc=self.cc | 0xC0)
