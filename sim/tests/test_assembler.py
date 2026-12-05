"""asm6800.py (used by the harness) against Fuzix as6800: one instruction per documented
opcode, every addressing mode, assembled by both; the bytes must be identical."""
import os
import subprocess

from sim6800 import paths
from sim6800.harness.disasm import _m6800

from conftest import needs_as6800


def _sources():
    m = _m6800()
    moto, fuzix = ['        ORG $E000'], ['\t.code']
    for op in sorted(m.OPCODES):
        mn, mode = m.OPCODES[op]
        arg = {'INH': '', 'IMM': '#$12', 'IMM16': '#$1234', 'DIR': '$12', 'IDX': '$12,X',
               'EXT': '$1234'}.get(mode)
        if mode == 'REL':
            moto.append(f'L{op:02X}     {mn} L{op:02X}')
            fuzix.append(f'L{op:02X}:\t{mn.lower()} L{op:02X}')
        else:
            moto.append(f'        {mn} {arg}')
            fuzix.append(f'\t{mn.lower()} {arg.lower()}')
    return '\n'.join(moto) + '\n', '\n'.join(fuzix) + '\n'


@needs_as6800
def test_asm6800_matches_as6800(tmp_path):
    from sim6800.loaders.asm import assemble
    moto, fuzix = _sources()
    (tmp_path / 'all.asm').write_text(moto)
    (tmp_path / 'all.s').write_text(fuzix)
    p = assemble(str(tmp_path / 'all.asm'))
    ours = bytes(p.mem[a] for a in sorted(p.mem))
    subprocess.run([os.path.join(paths.TOOLS_BIN, 'as6800'), 'all.s'], cwd=tmp_path, check=True)
    subprocess.run([os.path.join(paths.TOOLS_BIN, 'ld6800'), '-b', '-C', '57344', '-o', 'all.bin',
                    'all.o'], cwd=tmp_path, check=True)
    theirs = (tmp_path / 'all.bin').read_bytes()[0xE000:]
    assert len(_m6800().OPCODES) == 197
    assert ours == theirs
