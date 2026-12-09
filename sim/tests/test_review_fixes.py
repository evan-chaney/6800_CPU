"""Regression tests for code-review findings on the simulator PR."""
import json
import os
import stat
import types

import pytest

from conftest import needs_reference
from sim6800 import paths
from sim6800.cli import main as cli_main
from sim6800.harness import report
from sim6800.harness.lockstep import Lockstep, Result, load_program
from sim6800.loaders.asm import Program
from sim6800.loaders.srec import SRecError, parse_srec, to_srec
from sim6800.ref.emu import RefError, run_reference


def _rec(t, addr, data):
    body = [len(data) + 3, addr >> 8, addr & 0xFF] + list(data)
    return f'S{t}' + ''.join(f'{b:02X}' for b in body) + f'{~sum(body) & 0xFF:02X}\n'


# ---- report.py: undocumented opcodes -----------------------------------------------------
def test_attribution_of_undocumented_opcode():
    assert report.attribution(0x02) == 'undocumented'


def test_report_survives_an_undocumented_failure(monkeypatch):
    class Fake:
        def __init__(self, prog, **kw):
            pass

        def run(self):
            r = Result('undocumented', report='undocumented opcode $02')
            r.opcodes = {0x01: 1}
            r.instructions = 1
            r.divergences = [{'i': 2, 'pc0': 0x100, 'op': 0x02, 'status': 'undocumented',
                              'summary': 'undocumented opcode $02', 'source': None}]
            r.failed = {0x02: 1}
            return r
    monkeypatch.setattr(report, 'Lockstep', Fake)
    monkeypatch.setattr(report, 'load_program', lambda path: None)
    assert '$02 | ? ?' in report.build_report()


# ---- lockstep resync restores I/O ---------------------------------------------------------
def test_resync_restores_rx_tx_and_display():
    ls = Lockstep(Program('t', {0x100: 0x01}, {}), rx='12')
    ls.runner = types.SimpleNamespace(k=0)      # normally created by run()
    mem = ls.m.mem
    snap = (bytes(mem.ram), bytes(mem.ram_init), mem.io_state())
    mem.read_side_effects(0x8000)                # the failing instruction popped '1' ...
    mem.rx_queue.clear()                         # ... and then left the queue wrong
    mem.display.latch = 0x55
    d = {'i': 1, 'w': [[0x8000, 0x41], [0x8002, 0x7E]], 'ev': [['rx', 0x8000, 0x31]],
         'pc': 0x101, 'a': 0, 'b': 0, 'x': 0, 'sp': 0x7FFF, 'cc': 0xC0}
    ls._resync(d, snap)
    assert bytes(mem.rx_queue) == b'2' and mem.rx_last == 0x31 and mem.rx_ready == 1
    assert bytes(mem.tx_log) == b'A'
    assert mem.display.latch == 0x7E


# ---- CLI: setup errors return 2 -----------------------------------------------------------
def test_cli_rejects_data_in_unmapped_space(tmp_path, capsys):
    p = tmp_path / 'p.s19'
    p.write_text(_rec(1, 0x9000, [1, 2]) + _rec(9, 0, []))
    assert cli_main(['run', str(p)]) == 2
    assert '$9000' in capsys.readouterr().err


def test_load_program_rejects_unmapped_data(tmp_path):
    p = tmp_path / 'p.s19'
    p.write_text(_rec(1, 0xA000, [1]) + _rec(9, 0, []))
    with pytest.raises(ValueError):
        load_program(str(p))


# ---- emu.py: timeouts and garbage output --------------------------------------------------
def _stub(tmp_path, body):
    p = tmp_path / 'stub'
    p.write_text('#!/bin/sh\n' + body + '\n')
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return str(p)


def test_reference_timeout_is_a_referror(tmp_path):
    with pytest.raises(RefError, match='timed out'):
        run_reference([], exe=_stub(tmp_path, 'sleep 5'), timeout=0.2)


def test_reference_garbage_is_a_referror(tmp_path):
    with pytest.raises(RefError, match='non-JSON'):
        run_reference([], exe=_stub(tmp_path, 'echo; echo garbage'))


# ---- srec.py: short records ---------------------------------------------------------------
@pytest.mark.parametrize('line', ['S101FE', 'S901FE'])
def test_short_records_raise_srecerror(line):
    with pytest.raises(SRecError):
        parse_srec(line + '\n')


# ---- board6800 ----------------------------------------------------------------------------
@needs_reference
def test_board_rejects_non_hex_data(tmp_path):
    import subprocess
    p = tmp_path / 'bad.s19'
    good = _rec(1, 0x100, [0x20, 0xFE])
    p.write_text(good[:8] + 'G' + good[9:] + _rec(9, 0, []))
    r = subprocess.run([paths.BOARD6800, '-n', '5', str(p)], capture_output=True, text=True)
    assert r.returncode == 2 and 'bad hex' in r.stderr


@needs_reference
def test_unloaded_rom_reads_erased_in_both_models(tmp_path):
    mem = {0x100: 0xB6, 0x101: 0xF0, 0x102: 0x00, 0x103: 0x20, 0x104: 0xFE,   # LDAA $F000; BRA *
           0xFFFE: 0x01, 0xFFFF: 0x00}
    p = tmp_path / 'rom.s19'
    p.write_text(to_srec(mem, 0x100))
    _, instrs, _ = run_reference([str(p)], max_instr=2)
    assert instrs[0]['a'] == 0xFF
    assert ['uninit', 0xF000, 0xFF] in instrs[0]['ev']
    from sim6800.core.memory import Memory
    m = Memory()
    assert m.peek(0xF000) == 0xFF and m.read_side_effects(0xF000) == ('uninit', 0xF000, 0xFF)


# ---- review of the merged PR: report counts, strict-only failures, .s files, rx, rmw matrix ----
def _fake_lockstep(monkeypatch, result):
    class Fake:
        def __init__(self, prog, **kw):
            pass

        def run(self):
            return result()
    monkeypatch.setattr(report, 'Lockstep', Fake)
    monkeypatch.setattr(report, 'load_program', lambda path: None)


def test_coverage_summary_ignores_undocumented_opcodes(monkeypatch):
    def result():
        r = Result('undocumented', report='undocumented opcode $02')
        r.opcodes = {0x01: 1}
        r.instructions = 1
        r.divergences = [{'i': 2, 'pc0': 0x100, 'op': 0x02, 'status': 'undocumented',
                          'summary': 'undocumented opcode $02', 'source': None}]
        r.failed = {0x02: 1}
        return r
    _fake_lockstep(monkeypatch, result)
    text = report.build_report()
    assert '\n1 of 197 documented opcodes covered; 1 always match, 0 fail' in text


def test_report_survives_a_strict_failure_without_divergences(monkeypatch):
    def result():
        r = Result('error', report='ERROR before instruction #1\n  simulator: boom')
        r.instructions = 0
        return r
    _fake_lockstep(monkeypatch, result)
    assert '**FAIL** (error): ERROR before instruction #1' in report.build_report()


def test_fuzix_dialect_s_files_are_refused(tmp_path):
    p = tmp_path / 'prog.s'
    p.write_text('.code\n')
    with pytest.raises(ValueError, match='Fuzix'):
        load_program(str(p))


def test_rx_text_is_never_taken_for_a_path(tmp_path, monkeypatch):
    stub = tmp_path / 'stub'
    stub.write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/args"\n')
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    os.makedirs(tmp_path / 'tools')                      # a directory named like the text
    monkeypatch.chdir(tmp_path)
    with pytest.raises(RefError):                        # the stub prints no JSON
        run_reference([], rx_text='tools', exe=str(stub))
    args = (tmp_path / 'args').read_text().split()
    assert args[args.index('--rx') + 1] == 'tools' and '--rx-file' not in args


def test_rmw_matrix_runs_every_value_and_is_not_stale(monkeypatch):
    monkeypatch.syspath_prepend(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), 'programs'))
    import gen_matrix
    text = gen_matrix.rmw()
    for v in ('$80', '$FF', '$5A'):
        assert f'LDAA    #{v}' in text
    with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'programs',
                           'rmw.asm')) as f:
        assert f.read() == text, ('sim/programs/rmw.asm is stale: rerun '
                                  '`cd sim/programs && python3 gen_matrix.py`')
