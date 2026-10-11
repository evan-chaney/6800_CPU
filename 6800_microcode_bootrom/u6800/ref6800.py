#!/usr/bin/env python3
"""
ref6800.py - instruction-level Motorola 6800 reference model.

Golden model for checking the discrete CPU's microcode. Follows the
Motorola M6800 Programming Reference Manual for results and flags.
DAA leaves V unchanged (Motorola: undefined) so the microcode and the
reference agree by construction.
"""

C, V, Z, N, I, H = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20


class CPU6800:
    def __init__(self, read, write):
        self.read = read          # read(addr) -> byte
        self.write = write        # write(addr, byte)
        self.a = self.b = 0
        self.x = 0
        self.sp = 0
        self.pc = 0
        self.cc = 0xC0 | I
        self.waiting = False
        self.halted_illegal = None
        self.cycles = 0

    # -- helpers ----------------------------------------------------------
    def rd16(self, ad):
        return (self.read(ad & 0xFFFF) << 8) | self.read((ad + 1) & 0xFFFF)

    def fetch(self):
        v = self.read(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def fetch16(self):
        hi = self.fetch()
        return (hi << 8) | self.fetch()

    def setf(self, mask, cond):
        if cond:
            self.cc |= mask
        else:
            self.cc &= ~mask
        self.cc |= 0xC0

    def f(self, mask):
        return 1 if self.cc & mask else 0

    def nz(self, r):
        self.setf(N, r & 0x80)
        self.setf(Z, (r & 0xFF) == 0)

    def nz16(self, r):
        self.setf(N, r & 0x8000)
        self.setf(Z, (r & 0xFFFF) == 0)

    def push(self, v):
        self.write(self.sp, v & 0xFF)
        self.sp = (self.sp - 1) & 0xFFFF

    def pull(self):
        self.sp = (self.sp + 1) & 0xFFFF
        return self.read(self.sp)

    def push_all(self):
        self.push(self.pc & 0xFF); self.push(self.pc >> 8)
        self.push(self.x & 0xFF); self.push(self.x >> 8)
        self.push(self.a); self.push(self.b); self.push(self.cc | 0xC0)

    # -- ALU --------------------------------------------------------------
    def add(self, a, m, c=0, hflag=True):
        r = a + m + c
        if hflag:
            self.setf(H, ((a & 0xF) + (m & 0xF) + c) > 0xF)
        self.setf(C, r > 0xFF)
        self.setf(V, (~(a ^ m) & (a ^ r)) & 0x80)
        r &= 0xFF
        self.nz(r)
        return r

    def sub(self, a, m, c=0):
        r = a - m - c
        self.setf(C, r < 0)
        self.setf(V, ((a ^ m) & (a ^ r)) & 0x80)
        r &= 0xFF
        self.nz(r)
        return r

    def logic(self, r):
        r &= 0xFF
        self.nz(r)
        self.setf(V, 0)
        return r

    def unary(self, op, m):
        c = self.f(C)
        if op == "NEG":
            r = (-m) & 0xFF
            self.nz(r); self.setf(V, r == 0x80); self.setf(C, r != 0)
        elif op == "COM":
            r = (~m) & 0xFF
            self.nz(r); self.setf(V, 0); self.setf(C, 1)
        elif op == "INC":
            r = (m + 1) & 0xFF
            self.nz(r); self.setf(V, m == 0x7F)
        elif op == "DEC":
            r = (m - 1) & 0xFF
            self.nz(r); self.setf(V, m == 0x80)
        elif op == "TST":
            r = m
            self.nz(r); self.setf(V, 0); self.setf(C, 0)
            return None
        elif op == "CLR":
            r = 0
            self.nz(r); self.setf(V, 0); self.setf(C, 0)
        else:
            if op == "ASL":
                nc, r = m >> 7, (m << 1) & 0xFF
            elif op == "LSR":
                nc, r = m & 1, m >> 1
            elif op == "ASR":
                nc, r = m & 1, (m >> 1) | (m & 0x80)
            elif op == "ROL":
                nc, r = m >> 7, ((m << 1) | c) & 0xFF
            elif op == "ROR":
                nc, r = m & 1, (m >> 1) | (c << 7)
            self.nz(r); self.setf(C, nc)
            self.setf(V, self.f(N) ^ self.f(C))
        return r

    def daa(self):
        a = self.a
        lo, hi = a & 0xF, a >> 4
        cf = 0
        if self.f(H) or lo > 9:
            cf |= 0x06
        if self.f(C) or hi > 9 or (hi == 9 and lo > 9):
            cf |= 0x60
        r = a + cf
        self.setf(C, self.f(C) or r > 0xFF)
        r &= 0xFF
        self.nz(r)
        self.a = r

    def cond(self, op):
        c, v, z, n = self.f(C), self.f(V), self.f(Z), self.f(N)
        return {
            0x20: True, 0x22: not (c or z), 0x23: bool(c or z), 0x24: not c, 0x25: bool(c),
            0x26: not z, 0x27: bool(z), 0x28: not v, 0x29: bool(v), 0x2A: not n,
            0x2B: bool(n), 0x2C: not (n ^ v), 0x2D: bool(n ^ v),
            0x2E: not (z or (n ^ v)), 0x2F: bool(z or (n ^ v)),
        }[op]

    # -- top level --------------------------------------------------------
    def reset(self):
        self.cc |= I
        self.pc = self.rd16(0xFFFE)
        self.waiting = False

    def interrupt(self, vector, stack=True):
        if stack:
            self.push_all()
        self.cc |= I
        self.pc = self.rd16(vector)
        self.waiting = False

    def ea(self, mode):
        if mode == "dir":
            return self.fetch()
        if mode == "ext":
            return self.fetch16()
        if mode == "idx":
            return (self.x + self.fetch()) & 0xFFFF
        raise ValueError(mode)

    def step(self):
        """execute one instruction; returns opcode"""
        if self.waiting:
            return None
        op = self.fetch()
        hi, lo = op >> 4, op & 0xF
        if op in INH:
            self.inherent(op)
        elif 0x20 <= op <= 0x2F:
            off = self.fetch()
            if off & 0x80:
                off -= 0x100
            if op == 0x21:
                self.illegal(op)
            elif self.cond(op):
                self.pc = (self.pc + off) & 0xFFFF
        elif hi in (4, 5, 6, 7):
            name = UNARY.get(lo)
            if hi in (6, 7) and lo == 0xE:
                self.pc = self.ea("idx" if hi == 6 else "ext")
            elif name is None:
                self.illegal(op)
            elif hi in (4, 5):
                reg = self.a if hi == 4 else self.b
                r = self.unary(name, reg)
                if r is not None:
                    if hi == 4:
                        self.a = r
                    else:
                        self.b = r
            else:
                ad = self.ea("idx" if hi == 6 else "ext")
                r = self.unary(name, self.read(ad))
                if r is not None:
                    self.write(ad, r)
        elif hi >= 8:
            self.accop(op)
        else:
            self.illegal(op)
        return op

    def illegal(self, op):
        self.halted_illegal = op
        raise RuntimeError("illegal opcode $%02X at $%04X" % (op, (self.pc - 1) & 0xFFFF))

    def inherent(self, op):
        a, b = self.a, self.b
        if op == 0x01: pass
        elif op == 0x06: self.cc = a | 0xC0
        elif op == 0x07: self.a = self.cc | 0xC0
        elif op == 0x08: self.x = (self.x + 1) & 0xFFFF; self.setf(Z, self.x == 0)
        elif op == 0x09: self.x = (self.x - 1) & 0xFFFF; self.setf(Z, self.x == 0)
        elif op == 0x0A: self.setf(V, 0)
        elif op == 0x0B: self.setf(V, 1)
        elif op == 0x0C: self.setf(C, 0)
        elif op == 0x0D: self.setf(C, 1)
        elif op == 0x0E: self.setf(I, 0)
        elif op == 0x0F: self.setf(I, 1)
        elif op == 0x10: self.a = self.sub(a, b)
        elif op == 0x11: self.sub(a, b)
        elif op == 0x16: self.b = self.logic(a)
        elif op == 0x17: self.a = self.logic(b)
        elif op == 0x19: self.daa()
        elif op == 0x1B: self.a = self.add(a, b)
        elif op == 0x30: self.x = (self.sp + 1) & 0xFFFF
        elif op == 0x31: self.sp = (self.sp + 1) & 0xFFFF
        elif op == 0x32: self.a = self.pull()
        elif op == 0x33: self.b = self.pull()
        elif op == 0x34: self.sp = (self.sp - 1) & 0xFFFF
        elif op == 0x35: self.sp = (self.x - 1) & 0xFFFF
        elif op == 0x36: self.push(a)
        elif op == 0x37: self.push(b)
        elif op == 0x39:
            hi = self.pull(); self.pc = (hi << 8) | self.pull()
        elif op == 0x3B:
            self.cc = self.pull() | 0xC0
            self.b = self.pull(); self.a = self.pull()
            xh = self.pull(); self.x = (xh << 8) | self.pull()
            ph = self.pull(); self.pc = (ph << 8) | self.pull()
        elif op == 0x3E:
            self.push_all(); self.waiting = True
        elif op == 0x3F:
            self.push_all(); self.cc |= I; self.pc = self.rd16(0xFFFA)

    def accop(self, op):
        hi, lo = op >> 4, op & 0xF
        modes = {0x8: "imm", 0x9: "dir", 0xA: "idx", 0xB: "ext",
                 0xC: "imm", 0xD: "dir", 0xE: "idx", 0xF: "ext"}
        mode = modes[hi]
        accb = hi >= 0xC
        # 16-bit and special ops
        if lo in (0xC, 0xD, 0xE, 0xF):
            if op == 0x8D:                      # BSR
                off = self.fetch()
                if off & 0x80:
                    off -= 0x100
                self.push(self.pc & 0xFF); self.push(self.pc >> 8)
                self.pc = (self.pc + off) & 0xFFFF
                return
            if lo == 0xD:
                if op in (0xAD, 0xBD):          # JSR
                    ad = self.ea(mode)
                    self.push(self.pc & 0xFF); self.push(self.pc >> 8)
                    self.pc = ad
                    return
                self.illegal(op)
            if mode == "imm":
                v = self.fetch16(); ad = None
            else:
                ad = self.ea(mode); v = None
            if lo == 0xC and not accb:          # CPX
                if v is None:
                    v = self.rd16(ad)
                xh, mh = self.x >> 8, v >> 8
                d = xh - mh
                self.setf(N, d & 0x80)
                self.setf(V, ((xh ^ mh) & (xh ^ d)) & 0x80)
                self.setf(Z, self.x == v)
                return
            if lo == 0xE:                       # LDS / LDX
                if v is None:
                    v = self.rd16(ad)
                if accb:
                    self.x = v
                else:
                    self.sp = v
                self.nz16(v); self.setf(V, 0)
                return
            if lo == 0xF and ad is not None:    # STS / STX
                v = self.x if accb else self.sp
                self.write(ad, v >> 8); self.write((ad + 1) & 0xFFFF, v & 0xFF)
                self.nz16(v); self.setf(V, 0)
                return
            self.illegal(op)
        if lo in (0x3, ):
            self.illegal(op)
        if lo == 0x7:                           # STA
            if mode == "imm":
                self.illegal(op)
            ad = self.ea(mode)
            r = self.b if accb else self.a
            self.write(ad, r); self.logic(r)
            return
        m = self.fetch() if mode == "imm" else self.read(self.ea(mode))
        r = self.b if accb else self.a
        c = self.f(C)
        res = None
        if lo == 0x0: res = self.sub(r, m)
        elif lo == 0x1: self.sub(r, m)
        elif lo == 0x2: res = self.sub(r, m, c)
        elif lo == 0x4: res = self.logic(r & m)
        elif lo == 0x5: self.logic(r & m)
        elif lo == 0x6: res = self.logic(m)
        elif lo == 0x8: res = self.logic(r ^ m)
        elif lo == 0x9: res = self.add(r, m, c)
        elif lo == 0xA: res = self.logic(r | m)
        elif lo == 0xB: res = self.add(r, m)
        if res is not None:
            if accb:
                self.b = res
            else:
                self.a = res


INH = {0x01, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x16,
       0x17, 0x19, 0x1B, 0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x39, 0x3B, 0x3E,
       0x3F}
UNARY = {0x0: "NEG", 0x3: "COM", 0x4: "LSR", 0x6: "ROR", 0x7: "ASR", 0x8: "ASL",
         0x9: "ROL", 0xA: "DEC", 0xC: "INC", 0xD: "TST", 0xF: "CLR"}


def legal_opcodes():
    """the 197 documented 6800 opcodes"""
    s = set(INH) | {o for o in range(0x20, 0x30) if o != 0x21}
    for hi in (4, 5, 6, 7):
        for lo in UNARY:
            s.add(hi << 4 | lo)
    s |= {0x6E, 0x7E}
    for hi in (8, 9, 0xA, 0xB, 0xC, 0xD, 0xE, 0xF):
        for lo in (0, 1, 2, 4, 5, 6, 8, 9, 0xA, 0xB):
            s.add(hi << 4 | lo)
        if hi not in (8, 0xC):
            s.add(hi << 4 | 7)
    s |= {0x8C, 0x9C, 0xAC, 0xBC, 0x8E, 0x9E, 0xAE, 0xBE, 0x9F, 0xAF, 0xBF, 0x8D, 0xAD, 0xBD,
          0xCE, 0xDE, 0xEE, 0xFE, 0xDF, 0xEF, 0xFF}
    return s


if __name__ == "__main__":
    print(len(legal_opcodes()), "opcodes")
