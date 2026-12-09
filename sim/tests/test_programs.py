"""Every program in sim/programs through the lockstep harness (board reset).

Programs that fail on the current ROM images because of a logged discrepancy are reported as
xfail, but only when the first failure is at the recorded opcode. A program that starts passing
(for example after a microcode fix) or fails somewhere else fails the run.
Set SIM6800_EXPECT_PASS=1 to treat every program as expected to pass.
"""
import glob
import os

import pytest

from conftest import SIM, needs_reference

# program -> (first failing opcode, cause) for programs expected to fail on the repo images.
# Empty since the 2026-12-05 microcode (including the D-09 fix); tests/test_variants.py keeps the legacy failures.
KNOWN = {}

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
    assert len(PROGRAMS) >= 18


@needs_reference
def test_undocumented_opcode_fails_the_comparison(tmp_path):
    from sim6800.harness.lockstep import Lockstep, load_program
    src = tmp_path / 'u.asm'
    src.write_text('        ORG $E000\nSTART   LDAA #1\n        FCB $02\n        BRA *\n'
                   '        ORG $FFFE\n        FDB START\n')
    res = Lockstep(load_program(str(src))).run()
    assert res.status == 'undocumented' and res.failed_opcode == 0x02 and not res.ok
