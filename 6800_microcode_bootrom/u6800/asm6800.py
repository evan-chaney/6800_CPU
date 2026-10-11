#!/usr/bin/env python3
"""
asm6800.py - small two-pass Motorola 6800 assembler.

Syntax (Motorola style):
    label   OPCODE  operand     ; comment       (* in column 0 = comment line)
    label:  OPCODE  operand
Operands:
    #expr         immediate
    expr,X        indexed (unsigned 8-bit offset; ",X" alone = 0,X)
    expr          direct if the value is known in pass 1 and < $100, else extended
    <expr / >expr force direct / extended
Expressions: + - * / & | ^ << >> ( ), $hex, %bin, 'c', decimal, * = current PC,
             HI(x) LO(x)
Pseudo-ops: LBxx label = long conditional branch (inverse Bxx over JMP, 5 bytes)
Directives: ORG EQU SET FCB FDB FCC RMB FILL END INCLUDE "file"
Output: raw binary over a chosen address window (ROM image), Intel HEX of that
        image, Motorola S19 of the used bytes (for the monitor's L command),
        listing, symbol file.  -D NAME=value overrides an EQU.
"""
import re
import sys
import argparse

# ---------------------------------------------------------------------------
# opcode table: mnemonic -> {mode: opcode}
# modes: inh, rel, imm, dir, idx, ext  (imm16 marked separately)
# ---------------------------------------------------------------------------
OPS = {}
IMM16 = {"CPX", "LDS", "LDX"}


def _add(m, **modes):
    OPS[m] = modes


for m, op in [("NOP", 0x01), ("TAP", 0x06), ("TPA", 0x07), ("INX", 0x08), ("DEX", 0x09),
              ("CLV", 0x0A), ("SEV", 0x0B), ("CLC", 0x0C), ("SEC", 0x0D), ("CLI", 0x0E),
              ("SEI", 0x0F), ("SBA", 0x10), ("CBA", 0x11), ("TAB", 0x16), ("TBA", 0x17),
              ("DAA", 0x19), ("ABA", 0x1B), ("TSX", 0x30), ("INS", 0x31), ("PULA", 0x32),
              ("PULB", 0x33), ("DES", 0x34), ("TXS", 0x35), ("PSHA", 0x36), ("PSHB", 0x37),
              ("RTS", 0x39), ("RTI", 0x3B), ("WAI", 0x3E), ("SWI", 0x3F)]:
    _add(m, inh=op)

for m, op in [("BRA", 0x20), ("BHI", 0x22), ("BLS", 0x23), ("BCC", 0x24), ("BHS", 0x24),
              ("BCS", 0x25), ("BLO", 0x25), ("BNE", 0x26), ("BEQ", 0x27), ("BVC", 0x28),
              ("BVS", 0x29), ("BPL", 0x2A), ("BMI", 0x2B), ("BGE", 0x2C), ("BLT", 0x2D),
              ("BGT", 0x2E), ("BLE", 0x2F), ("BSR", 0x8D)]:
    _add(m, rel=op)

# single-operand group: base low nibble
for m, lo in [("NEG", 0x0), ("COM", 0x3), ("LSR", 0x4), ("ROR", 0x6), ("ASR", 0x7),
              ("ASL", 0x8), ("LSL", 0x8), ("ROL", 0x9), ("DEC", 0xA), ("INC", 0xC),
              ("TST", 0xD), ("CLR", 0xF)]:
    _add(m + "A", inh=0x40 | lo)
    _add(m + "B", inh=0x50 | lo)
    _add(m, idx=0x60 | lo, ext=0x70 | lo)
_add("JMP", idx=0x6E, ext=0x7E)

# accumulator group
for m, lo in [("SUB", 0x0), ("CMP", 0x1), ("SBC", 0x2), ("AND", 0x4), ("BIT", 0x5),
              ("LDA", 0x6), ("STA", 0x7), ("EOR", 0x8), ("ADC", 0x9), ("ORA", 0xA),
              ("ADD", 0xB)]:
    for acc, base in (("A", 0x80), ("B", 0xC0)):
        modes = dict(dir=base | 0x10 | lo, idx=base | 0x20 | lo, ext=base | 0x30 | lo)
        if m != "STA":
            modes["imm"] = base | lo
        _add(m + acc, **modes)
_add("CPX", imm=0x8C, dir=0x9C, idx=0xAC, ext=0xBC)
_add("LDS", imm=0x8E, dir=0x9E, idx=0xAE, ext=0xBE)
_add("STS", dir=0x9F, idx=0xAF, ext=0xBF)
_add("JSR", idx=0xAD, ext=0xBD)
_add("LDX", imm=0xCE, dir=0xDE, idx=0xEE, ext=0xFE)
_add("STX", dir=0xDF, idx=0xEF, ext=0xFF)


class AsmError(Exception):
    pass


# ---------------------------------------------------------------------------
# expression evaluator
# ---------------------------------------------------------------------------
TOK = re.compile(r"\s*(\$[0-9A-Fa-f]+|%[01]+|'.'|\d+|[A-Za-z_.@][A-Za-z0-9_.@]*|<<|>>|[-+*/&|^()~,])")


class Expr:
    def __init__(self, text, symbols, pc, final):
        self.toks = self._tokenize(text)
        self.i = 0
        self.sym = symbols
        self.pc = pc
        self.final = final
        self.unknown = False

    @staticmethod
    def _tokenize(text):
        toks, pos = [], 0
        text = text.strip()
        while pos < len(text):
            m = TOK.match(text, pos)
            if not m:
                raise AsmError("bad expression near '%s'" % text[pos:])
            toks.append(m.group(1))
            pos = m.end()
        return toks

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self):
        t = self.peek()
        self.i += 1
        return t

    def parse(self):
        v = self.p_or()
        if self.peek() is not None:
            raise AsmError("junk in expression: %s" % " ".join(self.toks[self.i:]))
        return v

    def p_or(self):
        v = self.p_xor()
        while self.peek() == "|":
            self.take(); v |= self.p_xor()
        return v

    def p_xor(self):
        v = self.p_and()
        while self.peek() == "^":
            self.take(); v ^= self.p_and()
        return v

    def p_and(self):
        v = self.p_shift()
        while self.peek() == "&":
            self.take(); v &= self.p_shift()
        return v

    def p_shift(self):
        v = self.p_add()
        while self.peek() in ("<<", ">>"):
            op = self.take(); r = self.p_add()
            v = v << r if op == "<<" else v >> r
        return v

    def p_add(self):
        v = self.p_mul()
        while self.peek() in ("+", "-"):
            op = self.take(); r = self.p_mul()
            v = v + r if op == "+" else v - r
        return v

    def p_mul(self):
        v = self.p_unary()
        while self.peek() in ("*", "/"):
            op = self.take(); r = self.p_unary()
            v = v * r if op == "*" else (v // r if r else 0)
        return v

    def p_unary(self):
        t = self.peek()
        if t == "-":
            self.take(); return -self.p_unary()
        if t == "+":
            self.take(); return self.p_unary()
        if t == "~":
            self.take(); return ~self.p_unary()
        return self.p_atom()

    def p_atom(self):
        t = self.take()
        if t is None:
            raise AsmError("unexpected end of expression")
        if t == "(":
            v = self.p_or()
            if self.take() != ")":
                raise AsmError("missing )")
            return v
        if t == "*":
            return self.pc
        if t.startswith("$"):
            return int(t[1:], 16)
        if t.startswith("%"):
            return int(t[1:], 2)
        if t.startswith("'"):
            return ord(t[1])
        if t.isdigit():
            return int(t)
        u = t.upper()
        if u in ("HI", "LO") and self.peek() == "(":
            self.take(); v = self.p_or()
            if self.take() != ")":
                raise AsmError("missing )")
            return (v >> 8) & 0xFF if u == "HI" else v & 0xFF
        if u in self.sym:
            return self.sym[u]
        if self.final:
            raise AsmError("undefined symbol: %s" % t)
        self.unknown = True
        return 0


def split_operands(s):
    """split on commas not inside quotes"""
    out, cur, q = [], "", None
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = None
        elif ch in "'\"":
            q = ch; cur += ch
        elif ch == ",":
            out.append(cur); cur = ""
        else:
            cur += ch
    out.append(cur)
    return [o.strip() for o in out]


def cut_operand(arg, op):
    """Motorola style: the operand field ends at the first blank outside quotes;
    anything after it is a comment."""
    if op == "FCC" and arg:
        end = arg.find(arg[0], 1)
        return arg[:end + 1] if end > 0 else arg
    i = 0
    while i < len(arg):
        ch = arg[i]
        if ch == "'" and i + 2 < len(arg) and arg[i + 2] == "'":
            i += 3; continue
        if ch == '"':
            j = arg.find('"', i + 1)
            i = (j + 1) if j > 0 else len(arg); continue
        if ch.isspace():
            return arg[:i]
        i += 1
    return arg


def strip_comment(line):
    q = None
    for i, ch in enumerate(line):
        if q:
            if ch == q:
                q = None
        elif ch in "'\"":
            # a lone quote char literal like 'c' is fine; treat as quote start
            q = ch
        elif ch == ";":
            return line[:i]
    return line


class Assembler:
    def __init__(self, predefined=None):
        self.sym = dict(predefined or {})
        self.locked = set(self.sym)          # -D overrides win over EQU
        self.mem = {}
        self.listing = []
        self.sizes = {}

    def ev(self, text, pc, final):
        e = Expr(text, self.sym, pc, final)
        v = e.parse()
        return v, e.unknown

    def emit(self, bs):
        for b in bs:
            if self.final and self.pc in self.mem:
                raise AsmError("overlapping code at $%04X" % self.pc)
            self.mem[self.pc] = b & 0xFF
            self.pc = (self.pc + 1) & 0xFFFF

    def line(self, raw, ln):
        if not raw.strip() or raw.lstrip().startswith(";") or raw.startswith("*"):
            self.listing.append((None, [], raw)); return
        text = strip_comment(raw)
        label = None
        if text and not text[0].isspace():
            parts = text.split(None, 1)
            label = parts[0].rstrip(":")
            text = parts[1] if len(parts) > 1 else ""
        else:
            m = re.match(r"\s*([A-Za-z_.@][A-Za-z0-9_.@]*):(.*)", text)
            if m:
                label, text = m.group(1), m.group(2)
        parts = text.strip().split(None, 1)
        op = parts[0].upper() if parts else ""
        arg = parts[1].strip() if len(parts) > 1 else ""
        if op in OPS and "inh" in OPS[op]:
            arg = ""                    # everything after an inherent op is comment
        arg = cut_operand(arg, op)
        start = self.pc

        if op in ("EQU", "SET", "="):
            if not label:
                raise AsmError("EQU needs a label")
            v, unk = self.ev(arg, self.pc, self.final)
            if label.upper() not in self.locked:
                self.sym[label.upper()] = v & 0xFFFF
            self.listing.append((None, [], raw)); return
        if label:
            L = label.upper()
            if L in self._defined_this_pass:
                raise AsmError("duplicate label %s" % label)
            self.sym[L] = self.pc
            self._defined_this_pass.add(L)

        if op == "":
            pass
        elif op == "ORG":
            v, _ = self.ev(arg, self.pc, True)
            self.pc = v & 0xFFFF; start = self.pc
        elif op == "END":
            self._end = True
        elif op == "RMB":
            v, _ = self.ev(arg, self.pc, True)
            self.pc = (self.pc + v) & 0xFFFF
        elif op == "FILL":
            a = split_operands(arg)
            val, _ = self.ev(a[0], self.pc, True)
            cnt, _ = self.ev(a[1], self.pc, True)
            self.emit([val] * cnt)
        elif op == "FCB":
            out = []
            for a in split_operands(arg):
                if len(a) >= 2 and a[0] in "\"" and a[-1] == a[0]:
                    out += [ord(c) for c in a[1:-1]]
                else:
                    v, _ = self.ev(a, self.pc, self.final)
                    if self.final and not -128 <= v <= 255:
                        raise AsmError("FCB value out of range: %d" % v)
                    out.append(v)
            self.emit(out)
        elif op == "FDB":
            out = []
            for a in split_operands(arg):
                v, _ = self.ev(a, self.pc, self.final)
                out += [(v >> 8) & 0xFF, v & 0xFF]
            self.emit(out)
        elif op == "FCC":
            d = arg[0]
            end = arg.index(d, 1)
            self.emit([ord(c) for c in arg[1:end]])
        elif op in OPS:
            self.emit(self.encode(op, arg, ln))
        elif op[0] == "L" and op[1:] in OPS and "rel" in OPS[op[1:]] and op != "LBSR":
            # long conditional branch: inverse branch over a JMP (always 5 bytes; LBRA = JMP)
            v, _ = self.ev(arg, self.pc, self.final)
            if op == "LBRA":
                self.emit([0x7E, (v >> 8) & 0xFF, v & 0xFF])
            else:
                self.emit([OPS[op[1:]]["rel"] ^ 1, 3, 0x7E, (v >> 8) & 0xFF, v & 0xFF])
        else:
            raise AsmError("unknown mnemonic/directive: %s" % op)
        if self.final:
            self.listing.append((start, [self.mem[(start + i) & 0xFFFF]
                                         for i in range((self.pc - start) & 0xFFFF)
                                         if (start + i) & 0xFFFF in self.mem][:64], raw))

    @staticmethod
    def expand(lines, fname, depth=0):
        import os
        out = []
        for ln, raw in enumerate(lines, 1):
            m = re.match(r'\s+INCLUDE\s+"([^"]+)"', raw, re.I)
            if m:
                path = os.path.join(os.path.dirname(fname), m.group(1))
                if depth > 8:
                    raise AsmError('%s:%d: INCLUDE nested too deep' % (fname, ln))
                out += Assembler.expand(open(path).readlines(), path, depth + 1)
            else:
                out.append((fname, ln, raw))
        return out

    def assemble_lines(self, lines, fname="<src>"):
        src = self.expand(lines, fname)
        for pas in (1, 2):
            self.final = pas == 2
            self._defined_this_pass = set()
            self._end = False
            self.pc = 0
            self.mem = {}
            self.listing = []
            for idx, (fn, ln, raw) in enumerate(src, 1):
                try:
                    self.line(raw.rstrip("\n"), idx)
                except AsmError as e:
                    raise AsmError("%s:%d: %s\n    %s" % (fn, ln, e, raw.rstrip()))
                if self._end:
                    break

    def encode(self, op, arg, ln):
        modes = OPS[op]
        if "inh" in modes:
            if arg:
                raise AsmError("%s takes no operand" % op)
            return [modes["inh"]]
        if "rel" in modes:
            v, unk = self.ev(arg, self.pc, self.final)
            off = v - (self.pc + 2)
            if self.final and not -128 <= off <= 127:
                raise AsmError("branch out of range (%d)" % off)
            return [modes["rel"], off & 0xFF]
        if arg.startswith("#"):
            if "imm" not in modes:
                raise AsmError("%s has no immediate mode" % op)
            v, _ = self.ev(arg[1:], self.pc, self.final)
            if op in IMM16:
                return [modes["imm"], (v >> 8) & 0xFF, v & 0xFF]
            if self.final and not -128 <= v <= 255:
                raise AsmError("immediate out of range: %d" % v)
            return [modes["imm"], v & 0xFF]
        ops = split_operands(arg)
        if len(ops) == 2 and ops[1].upper() == "X":
            if "idx" not in modes:
                raise AsmError("%s has no indexed mode" % op)
            v, _ = self.ev(ops[0], self.pc, self.final) if ops[0] else (0, False)
            if self.final and not 0 <= v <= 255:
                raise AsmError("indexed offset out of range (0-255): %d" % v)
            return [modes["idx"], v & 0xFF]
        force = None
        if arg.startswith("<"):
            force, arg = "dir", arg[1:]
        elif arg.startswith(">"):
            force, arg = "ext", arg[1:]
        v, unk = self.ev(arg, self.pc, self.final)
        key = (ln,)
        if force:
            mode = force
        elif not self.final:
            mode = "dir" if ("dir" in modes and not unk and 0 <= v <= 0xFF) else "ext"
            self.sizes[key] = mode
        else:
            mode = self.sizes.get(key, "ext")
        if mode not in modes:
            mode = "ext"
        if mode == "dir":
            return [modes["dir"], v & 0xFF]
        return [modes["ext"], (v >> 8) & 0xFF, v & 0xFF]


def write_srec(path, mem, start=None):
    """S1 records of up to 16 bytes over contiguous runs, then S9 (start address or 0)"""
    def rec(t, addr, data):
        body = [len(data) + 3, addr >> 8, addr & 0xFF] + list(data)
        return "S%d" % t + "".join("%02X" % b for b in body) + "%02X\n" % (~sum(body) & 0xFF)
    with open(path, "w") as f:
        addrs = sorted(mem)
        i = 0
        while i < len(addrs):
            a0 = addrs[i]
            data = [mem[a0]]
            i += 1
            while i < len(addrs) and addrs[i] == a0 + len(data) and len(data) < 16:
                data.append(mem[addrs[i]]); i += 1
            f.write(rec(1, a0, data))
        f.write(rec(9, start or 0, []))


def main():
    ap = argparse.ArgumentParser(description="6800 assembler")
    ap.add_argument("src")
    ap.add_argument("-o", "--out", help="binary output")
    ap.add_argument("--base", default="0xE000", help="first address of binary window")
    ap.add_argument("--size", default="0x2000", help="size of binary window")
    ap.add_argument("--fill", default="0xFF")
    ap.add_argument("-l", "--listing")
    ap.add_argument("-x", "--ihex", help="Intel HEX of the binary window (for the EEPROM burner)")
    ap.add_argument("-S", "--srec", help="Motorola S19 of all assembled bytes (for the monitor L command)")
    ap.add_argument("-s", "--symbols")
    ap.add_argument("-D", action="append", default=[], help="NAME=value override")
    a = ap.parse_args()
    pre = {}
    for d in a.D:
        k, v = d.split("=")
        pre[k.upper()] = int(v, 0)
    asm = Assembler(pre)
    try:
        asm.assemble_lines(open(a.src).readlines(), a.src)
    except AsmError as e:
        print("error:", e, file=sys.stderr)
        sys.exit(1)
    base, size, fill = int(a.base, 0), int(a.size, 0), int(a.fill, 0)
    img = bytearray([fill]) * size
    outside = [ad for ad in asm.mem if not base <= ad < base + size]
    if outside:
        print("warning: %d bytes outside window, first at $%04X" % (len(outside), min(outside)),
              file=sys.stderr)
    for ad, b in asm.mem.items():
        if base <= ad < base + size:
            img[ad - base] = b
    if a.out:
        open(a.out, "wb").write(img)
    if a.ihex:
        with open(a.ihex, "w") as f:
            for off in range(0, size, 16):
                chunk = img[off:off + 16]
                rec = [len(chunk), off >> 8, off & 0xFF, 0] + list(chunk)
                f.write(":" + "".join("%02X" % x for x in rec) + "%02X\n" % ((-sum(rec)) & 0xFF))
            f.write(":00000001FF\n")
    if a.srec:
        write_srec(a.srec, asm.mem, asm.sym.get("START"))
    if a.listing:
        with open(a.listing, "w") as f:
            for addr, bs, raw in asm.listing:
                if addr is None:
                    f.write("%-24s%s\n" % ("", raw))
                else:
                    hx = " ".join("%02X" % b for b in bs[:8])
                    f.write("%04X  %-17s %s\n" % (addr, hx, raw))
    if a.symbols:
        with open(a.symbols, "w") as f:
            for k in sorted(asm.sym, key=lambda k: asm.sym[k]):
                f.write("%04X  %s\n" % (asm.sym[k], k))
    used = len([ad for ad in asm.mem if base <= ad < base + size])
    print("assembled %d bytes into $%04X-$%04X" % (used, base, base + size - 1))


if __name__ == "__main__":
    main()
