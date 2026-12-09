"""Regression tests for the third code-review round (web session, strict opcodes, scripts)."""
import glob
import json
import subprocess
import tempfile

import pytest

from conftest import needs_reference
from sim6800 import paths
from sim6800.core.run import Runner, SerialScript, Stimuli, UndocumentedOpcode
from sim6800.harness.lockstep import Lockstep
from sim6800.web import Session
from test_interrupts import build

PROG = '        ORG     $0100\nSTART   NOP\n        NOP\n        NOP\n        NOP\n        NOP\n        NOP\n'


def _session(src):
    s = Session()
    assert json.loads(s.assemble(src))['ok']
    return s


# ---- 1: disassembly follows PC ---------------------------------------------------------------
def test_disassembly_starts_at_pc_outside_the_program():
    s = _session(PROG)
    s.m.pc = 0xE400
    lines = s.disassembly()
    assert lines[0]['addr'] == 0xE400 and lines[0]['pc']


def test_disassembly_shows_context_inside_the_program():
    s = _session(PROG)
    s.m.pc = 0x0104
    lines = s.disassembly()
    assert lines[0]['addr'] == 0x0100 and any(x['pc'] and x['addr'] == 0x0104 for x in lines)


def test_disassembly_skips_data_before_pc():
    s = _session('        ORG     $0100\nTAB     FCB     $7E,$01,$02\nSTART   NOP\n        NOP\n'
                 '        NOP\n')
    s.m.pc = 0x0104
    assert s.disassembly()[0]['addr'] == 0x0103      # starts after the FCB line, not inside it


# ---- 4: strict opcode check with an interrupt pending -----------------------------------------
def test_strict_opcodes_ignore_the_cleared_ir_when_an_interrupt_follows(tmp_path, microcode):
    m, sym = build(tmp_path, '        CLI\nLOOP    NOP\n        BRA     LOOP\n', microcode)
    r = Runner(m, Stimuli(nmi=[4]), bridge=False, strict_opcodes=True)
    kinds = []
    for _ in range(12):
        try:
            kinds.append(r.record()[1])
        except UndocumentedOpcode as e:             # the old behaviour: "undocumented opcode $00"
            pytest.fail(str(e))
    assert 'nmi' in kinds


# ---- 7: assemble() ----------------------------------------------------------------------------
def test_assemble_rejects_an_empty_program_and_unmapped_data():
    s = Session()
    r = json.loads(s.assemble('* nothing here\nX       EQU     $10\n'))
    assert not r['ok'] and 'no bytes' in r['error']
    r = json.loads(s.assemble('        ORG     $9000\n        FCB     1\n'))
    assert not r['ok'] and '$9000' in r['error']
    assert s.load_and_run() == 'nothing assembled'


def test_assemble_leaves_no_temp_directories():
    s = Session()
    before = set(glob.glob(tempfile.gettempdir() + '/tmp*'))
    for _ in range(3):
        s.assemble(PROG)
    assert set(glob.glob(tempfile.gettempdir() + '/tmp*')) <= before


# ---- 8: \x escapes ----------------------------------------------------------------------------
@pytest.mark.parametrize('bad', ['a\\x4', '\\x', '\\x4g', '\\xz1'])
def test_python_script_rejects_malformed_hex_escapes(bad):
    with pytest.raises(ValueError):
        SerialScript._unescape(bad)


def test_python_script_accepts_good_escapes():
    assert SerialScript._unescape('A\\x4a\\r\\\\') == b'AJ\r\\'


@needs_reference
def test_board_script_rejects_the_same_malformed_escape(tmp_path):
    mem = {0x100: 0x20, 0x101: 0xFE, 0xFFFE: 0x01, 0xFFFF: 0x00}
    from sim6800.loaders.srec import to_srec
    (tmp_path / 'p.s19').write_text(to_srec(mem, 0x100))
    (tmp_path / 's.txt').write_text('go\\x4\tsend\n')
    r = subprocess.run([paths.BOARD6800, '-n', '3', '--script', str(tmp_path / 's.txt'),
                        str(tmp_path / 'p.s19')], capture_output=True, text=True)
    assert r.returncode == 2 and 'two hex digits' in r.stderr


# ---- 9: docstring -----------------------------------------------------------------------------
def test_lockstep_docstring_documents_resync():
    assert 'resync' in Lockstep.__init__.__doc__
