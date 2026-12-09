"""Assemble with the repo's ``asm6800.py`` in-process (pure Python, so it also runs under
Pyodide) and keep what the harness needs: bytes, symbols and an address -> source map."""
import importlib
import os
import sys
from dataclasses import dataclass, field

from .. import paths
from .srec import to_srec


@dataclass
class Program:
    name: str
    mem: dict                                    # address -> byte
    symbols: dict                                # NAME -> value
    lines: dict = field(default_factory=dict)    # address -> (file, line, text, bytes)
    sim_args: list = field(default_factory=list) # options from '* SIM:' comment lines

    def srec(self):
        return to_srec(self.mem, self.symbols.get('START', 0))

    def source(self, addr):
        """(file, line, text) of the instruction at ``addr`` or None."""
        e = self.lines.get(addr)
        return e[:3] if e else None

    def label_at(self, addr):
        for k, v in self.symbols.items():
            if v == addr:
                return k
        return None


def _asm_module():
    if paths.UCODE_DIR not in sys.path:
        sys.path.insert(0, paths.UCODE_DIR)
    return importlib.import_module('asm6800')


def assemble(path, defines=None):
    """Assemble a source file. Raises the assembler's AsmError on failure."""
    am = _asm_module()
    a = am.Assembler(dict(defines or {}))
    with open(path) as f:
        text = f.readlines()
    a.assemble_lines(text, path)
    src = am.Assembler.expand(text, path)
    lines = {}
    if len(a.listing) <= len(src):
        for (addr, bs, raw), (fn, ln, _r) in zip(a.listing, src):
            if addr is not None and bs:
                lines[addr] = (os.path.basename(fn), ln, raw.strip(), list(bs))
    sim_args = []
    for raw in text:
        if raw.startswith('* SIM:'):
            sim_args += raw[len('* SIM:'):].split()
    return Program(os.path.basename(path), dict(a.mem), dict(a.sym), lines, sim_args)


def read_symbols(path):
    """Read an asm6800 symbol file (``ADDR  NAME`` per line)."""
    out = {}
    with open(path) as f:
        for line in f:
            p = line.split()
            if len(p) == 2:
                out[p[1]] = int(p[0], 16)
    return out
