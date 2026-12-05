"""Every program in sim/programs through the lockstep harness (ideal reset).

Programs that fail on the current ROM images because of a logged discrepancy are reported as
xfail, but only when the first failure is at the recorded opcode. A program that starts passing
(for example after a microcode fix) or fails somewhere else fails the run.
Set SIM6800_EXPECT_PASS=1 to treat every program as expected to pass.
"""
import glob
import os

import pytest

from conftest import SIM, needs_reference

# program -> (first failing opcode, discrepancies that cause it)
KNOWN = {
    'branches.asm': (0x20, 'D-01 (MAR readback = SP), D-14'),
    'daa.asm': (0x19, 'D-05 (DAA clears C)'),
    'edges.asm': (0xDF, 'D-01 (MAR+1 loop in 16-bit DIR)'),
    'rmw.asm': (0x44, 'D-03, D-04 (LSRA: shift C tap and V)'),
    'index.asm': (0xDF, 'D-01 (MAR+1 loop in 16-bit DIR/EXT/IDX)'),
    'shifts.asm': (0x47, 'D-03, D-04 (shift C tap and V)'),
    'stack.asm': (0xBD, 'D-14 (PC loads byte-swapped), D-01 (JSR IDX, BSR)'),
    'swi_rti.asm': (0x3F, 'D-01 (vector low byte via MAR+1), D-14 (RTI)'),
}

PROGRAMS = sorted(os.path.basename(p) for p in glob.glob(os.path.join(SIM, 'programs', '*.asm')))


@needs_reference
@pytest.mark.parametrize('name', PROGRAMS)
def test_program_lockstep(name, microcode):
    from sim6800.harness.lockstep import Lockstep, load_program
    res = Lockstep(load_program(os.path.join(SIM, 'programs', name)), microcode=microcode).run()
    known = KNOWN.get(name) if os.environ.get('SIM6800_EXPECT_PASS') != '1' else None
    if known is None:
        assert res.ok, res.report
    elif res.ok:
        pytest.fail(f'{name} now passes: remove it from KNOWN')
    elif res.failed_opcode == known[0]:
        pytest.xfail(known[1])
    else:
        pytest.fail(f'{name} fails differently than recorded ({known[1]}):\n{res.report}')


def test_programs_exist():
    assert len(PROGRAMS) >= 12
