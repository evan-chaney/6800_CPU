"""Regression tests for the second code-review round (interrupts, CLI, generator)."""
import subprocess

import pytest

from conftest import needs_reference
from sim6800 import paths, variants
from sim6800.cli import main as cli_main
from sim6800.core.run import Runner, Stimuli
from sim6800.harness.lockstep import Lockstep, parse_sim_args
from sim6800.harness.report import cause, is_d09
from sim6800.loaders.asm import Program
from sim6800.loaders.srec import to_srec
from sim6800.ref.emu import RefError
from sim6800.ref.emu import run_reference
from test_interrupts import build, run_to, step

NOTE = 'interrupt entry: reference irq, simulator none'


# ---- 1: D-09 only for its signature --------------------------------------------------------
def test_d09_signature_is_attributed():
    d = {'summary': NOTE, 'op': 0x01, 'prev_op': 0x0E}
    assert is_d09(d) and cause(d).startswith('D-09')


@pytest.mark.parametrize('d', [
    {'summary': NOTE, 'op': 0x01, 'prev_op': 0x86},                       # not after CLI/SEI/..
    {'summary': NOTE + '; PC 0200 vs 0300', 'op': 0x01, 'prev_op': 0x0E},  # more than the entry
    {'summary': NOTE, 'op': 0x01, 'prev_op': None},
])
def test_other_interrupt_divergences_are_unexplained(d):
    assert not is_d09(d) and cause(d) == 'unexplained'


# ---- 2, 3: board6800 stimulus options ------------------------------------------------------
def _prog(tmp_path):
    mem = {0x100: 0x0E}                                   # CLI
    mem.update({0x101 + i: 0x01 for i in range(30)})      # NOP...
    mem.update({0x200: 0x20, 0x201: 0xFE, 0xFFF8: 0x02, 0xFFF9: 0x00, 0xFFFE: 0x01, 0xFFFF: 0x00})
    p = tmp_path / 'p.s19'
    p.write_text(to_srec(mem, 0x100))
    return str(p)


@needs_reference
def test_irq_with_empty_release_stays_low(tmp_path):
    _, instrs, _ = run_reference([_prog(tmp_path)], max_instr=20, irq=['5:'])
    assert any(d.get('int') == 'irq' for d in instrs)


@needs_reference
@pytest.mark.parametrize('bad', [['--irq', 'x'], ['--irq', '5:y'], ['--nmi', '3z']])
def test_bad_stimulus_arguments_are_rejected(tmp_path, bad):
    r = subprocess.run([paths.BOARD6800, *bad, _prog(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 2


@needs_reference
def test_full_stimulus_table_is_an_error(tmp_path):
    args = ['--nmi', '1'] * 66000
    r = subprocess.run([paths.BOARD6800, *args, _prog(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0 and '"stop":"stimuli"' in r.stdout      # stops cleanly, no exit(2)
    with pytest.raises(RefError, match='stimuli'):
        run_reference([_prog(tmp_path)], irq=['1'] * 66000)


def test_irq_needs_a_first_field_like_the_reference():
    from sim6800.harness.lockstep import parse_sim_args
    with pytest.raises(ValueError, match='--irq'):
        parse_sim_args(['--irq', ':5'])
    assert parse_sim_args(['--irq', '5:'])['irq'] == ['5:']


# ---- 4: unsupported generator combination --------------------------------------------------
def test_swapped_tap_needs_ccr_c():
    with pytest.raises(ValueError, match='SWAPPED'):
        variants.build_images({'SHIFT_V_C': 'ALU_C', 'SHIFT_C_TAP': 'SWAPPED'})


# ---- 5: WAI wake is reported ----------------------------------------------------------------
def test_record_reports_a_wai_wake(tmp_path, microcode):
    m, sym = build(tmp_path, 'TGT     WAI\nNEXT    NOP\n        WAI\n', microcode)
    run_to(m, sym['TGT'])
    for _ in range(40):
        if step(m).halted:
            break
    m.nmi()
    _, kind = Runner(m, Stimuli(), bridge=False).record()
    assert kind == 'wai-nmi'


# ---- 6: a pending phase-B NMI does not survive reset ----------------------------------------
def test_reset_clears_pending_phase_b_nmi(machine):
    machine.nmi(phase='b')
    machine.reset()
    assert not machine._nmi_phase_b


# ---- 7: malformed '* SIM:' options -----------------------------------------------------------
@pytest.mark.parametrize('args', [['--irq'], ['--nmi'], ['--irq', 'a:b'], ['--nmi', 'x'],
                                  ['--bogus']])
def test_parse_sim_args_errors_are_valueerrors(args):
    with pytest.raises(ValueError):
        parse_sim_args(args)


def test_parse_sim_args_accepts_good_input():
    assert parse_sim_args(['--irq', '5:', '--irq', '3:6', '--nmi', '0x10'])['nmi'] == [16]


def test_cli_reports_a_bad_sim_line(tmp_path, capsys):
    p = tmp_path / 'p.asm'
    p.write_text('* SIM: --irq\n        ORG     $E000\nSTART   BRA     START\n'
                 '        ORG     $FFFE\n        FDB     START\n')
    assert cli_main(['run', str(p)]) == 2
    assert 'needs' in capsys.readouterr().err


# ---- 8: --board-reset still accepted ---------------------------------------------------------
def test_board_reset_is_an_accepted_alias(tmp_path):
    p = tmp_path / 'p.asm'
    p.write_text('        ORG     $E000\nSTART   BRA     START\n        ORG     $FFFE\n'
                 '        FDB     START\n')
    cli_main(['run', str(p), '-n', '3', '--board-reset'])        # must not exit(2)
    with pytest.raises(SystemExit):
        cli_main(['run', str(p), '--board-reset', '--ideal-reset'])
