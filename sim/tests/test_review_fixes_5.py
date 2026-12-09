"""Regression tests for the fifth code-review round (web run loop, snapshots, go_start)."""
import json
import types

import pytest

from sim6800.core.machine import Machine
from sim6800.harness.lockstep import go_start
from sim6800.web import Session, boot_snapshot


@pytest.fixture(scope='module')
def snapshot():
    return json.dumps(boot_snapshot())


def _session(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    return s


# ---- disassembly near the top of the address space --------------------------------------------
@pytest.mark.parametrize('pc', [0xFFFE, 0xFFFF])
def test_disassembly_at_the_top_of_memory(snapshot, pc):
    s = _session(snapshot)
    s.m.pc = pc
    lines = s.disassembly()
    assert lines[0]['addr'] == pc and len(lines) == 14
    json.loads(s.state())                                  # state() must not raise


# ---- _run_micro keeps the instruction-level behaviour ----------------------------------------
def _ram_program(s, body):
    r = json.loads(s.assemble('        ORG     $0100\nSTART   ' + body))
    assert r['ok'], r
    s.load_via_monitor()
    s.runner.script = None                                # run the program directly
    s.m.mem.rx_queue.clear()
    s.m.pc, s.m.step_ctr, s.m.int_taking = 0x0100, 0, 0
    s.m.ir = 0


def test_instruction_breakpoint_stops_the_microstep_runner(snapshot):
    s = _session(snapshot)
    _ram_program(s, 'NOP\nTARGET  NOP\n        NOP\n        BRA     START\n')
    s.m.mem.load(0x0100, [0x01, 0x01, 0x01, 0x20, 0xFB])
    s.set_breakpoints([0x0101])
    s.set_micro_breaks([0x7777 & 0x1FFF])                   # a microstep breakpoint that never hits
    st = json.loads(s.run(100000, 1000))
    assert st['status'] == 'stopped' and 'breakpoint at $0101' in st['message']


def test_strict_opcode_check_applies_with_microstep_breakpoints(snapshot):
    s = _session(snapshot)
    _ram_program(s, 'NOP\n')
    s.m.mem.load(0x0100, [0x01, 0x02, 0x01])                # $02 is not a 6800 opcode
    s.set_micro_breaks([0x7777 & 0x1FFF])
    st = json.loads(s.run(100000, 1000))
    assert st['status'] == 'fault' and 'undocumented opcode $02' in st['message']


# ---- snapshots ---------------------------------------------------------------------------------
def test_missing_snapshot_fields_other_than_last_ir_raise(microcode):
    m = Machine(microcode)
    d = m.snapshot()
    d.pop('last_ir')
    Machine(microcode).restore(d)                           # fine: old snapshots lack last_ir
    d.pop('halt')
    with pytest.raises(KeyError):
        Machine(microcode).restore(d)


# ---- go_start ----------------------------------------------------------------------------------
def _prog(lines):
    return types.SimpleNamespace(lines={a: ('f', i, t, []) for i, (a, t) in enumerate(lines)})


def test_go_start_finds_a_labelled_jsr():
    prog = _prog([(0x10, 'LDS     #USTACK'), (0x20, 'GOIT    JSR     0,X'), (0x30, ''),
                  (0x40, 'JSR     OTHER')])
    assert go_start(0x100, prog)['push'] == [0x22]


def test_go_start_errors_are_clear():
    with pytest.raises(ValueError, match='LDS'):
        go_start(0x100, _prog([(0x10, 'NOP')]))
    with pytest.raises(ValueError, match='JSR'):
        go_start(0x100, _prog([(0x10, 'LDS #USTACK'), (0x20, '')]))


# ---- the consumer cache depends only on the control word (reviewed, not a bug) -----------------
def test_consumer_sets_are_pure_functions_of_the_control_word():
    for name in ('_consumers_a', '_consumers_b'):
        assert isinstance(Machine.__dict__[name], staticmethod)     # no access to machine state


# ---- review round 4 ------------------------------------------------------------------------
def test_monitor_without_snapshot_is_a_clear_error():
    from sim6800.web import Session
    with pytest.raises(RuntimeError, match='snapshot'):
        Session().monitor()


def test_serial_script_rejects_waits_longer_than_its_tail():
    from sim6800.core.run import SerialScript, TAIL_MAX
    with pytest.raises(ValueError, match='longer'):
        SerialScript([(b'x' * (TAIL_MAX + 1), b'y')])
    SerialScript([(b'x' * TAIL_MAX, b'y')])


def test_go_start_uses_the_highest_lds_line():
    from sim6800.harness.lockstep import go_start
    from sim6800.loaders.asm import Program
    lines = {0xE100: ('f', 1, 'LDS #USTACK', b''), 0xE200: ('f', 2, 'JSR 0,X', b''),
             0xE010: ('f', 3, 'LDS #USTACK', b''), 0xE020: ('f', 4, 'JSR 0,X', b'')}
    p = Program('t', {}, {})
    p.lines = lines
    assert go_start(0x100, p)['push'] == [0xE202]


def test_build_refuses_to_delete_a_directory_that_is_not_a_build(tmp_path):
    import os
    import subprocess
    import sys
    (tmp_path / 'keep.txt').write_text('x')
    build = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                         'web', 'build.py')
    r = subprocess.run([sys.executable, build, '--out', str(tmp_path)], capture_output=True,
                       text=True)
    assert r.returncode != 0 and 'refusing' in r.stderr
    assert (tmp_path / 'keep.txt').exists()
