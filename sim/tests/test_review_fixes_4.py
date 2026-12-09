"""Regression tests for the fourth code-review round (web loads, snapshots, long scripts)."""
import json

import pytest

from conftest import needs_reference
from sim6800 import paths
from sim6800.core.machine import Machine
from sim6800.loaders.srec import to_srec
from sim6800.ref.emu import RefError, run_reference
from sim6800.web import Session, boot_snapshot

ROM_PROG = '        ORG     $E000\nSTART   NOP\n        ORG     $FFFE\n        FDB     START\n'
RAM_PROG = '        ORG     $0100\nSTART   NOP\n        BRA     START\n'


@pytest.fixture(scope='module')
def snapshot():
    return json.dumps(boot_snapshot())


def _session(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    return s


def test_load_via_monitor_reports_whether_it_loaded(snapshot):
    s = _session(snapshot)
    assert json.loads(s.assemble(ROM_PROG))['ok']
    assert 'only RAM' in s.load_via_monitor() and s.last_load_ok is False
    assert json.loads(s.assemble(RAM_PROG))['ok']
    s.load_via_monitor()
    assert s.last_load_ok is True


def test_nothing_assembled_is_not_a_load(snapshot):
    s = _session(snapshot)
    assert s.load_and_run() == 'nothing assembled' and s.last_load_ok is False


def test_snapshot_carries_last_ir(microcode):
    m = Machine(microcode)
    m.last_ir = 0x86
    d = m.snapshot()
    assert d['last_ir'] == 0x86
    m2 = Machine(microcode)
    m2.restore(d)
    assert m2.last_ir == 0x86
    d.pop('last_ir')                                 # a snapshot from before the field existed
    m2.restore(d)
    assert m2.last_ir == m2.ir


def test_run_clears_the_stale_single_step_trace(snapshot):
    s = _session(snapshot)
    s.assemble(RAM_PROG)
    s.load_via_monitor()
    s.step()
    s.microstep()
    assert s.last_trace
    st = json.loads(s.run(50, 100))
    assert st['trace'] == [] and st['micro'] is None


@needs_reference
def test_long_script_lines_are_one_step(tmp_path):
    mem = {0x100: 0xB6, 0x101: 0x80, 0x102: 0x00, 0x103: 0x20, 0x104: 0xFB,     # LDAA $8000; BRA
           0xFFFE: 0x01, 0xFFFF: 0x00}
    (tmp_path / 'p.s19').write_text(to_srec(mem, 0x100))
    (tmp_path / 's.txt').write_text('\t' + 'a' * 20000 + '\n')
    _, instrs, _ = run_reference([str(tmp_path / 'p.s19')], max_instr=50000,
                                 script=str(tmp_path / 's.txt'))
    assert sum(1 for d in instrs for e in d['ev'] if e[0] == 'rx') == 20000


@needs_reference
def test_too_many_script_steps_is_an_error(tmp_path):
    mem = {0x100: 0x20, 0x101: 0xFE, 0xFFFE: 0x01, 0xFFFF: 0x00}
    (tmp_path / 'p.s19').write_text(to_srec(mem, 0x100))
    (tmp_path / 's.txt').write_text('x\ty\n' * 4097)
    with pytest.raises(RefError, match='script steps'):
        run_reference([str(tmp_path / 'p.s19')], max_instr=5, script=str(tmp_path / 's.txt'))
