"""The repo images (ucode_gen defaults = board as drawn) against legacy and single-fix
variants, all built from private copies of the generator."""
import glob
import os
import sys

import pytest

from conftest import SIM, needs_reference
from sim6800 import paths
from sim6800.core.machine import Machine
from sim6800.core.microcode import Microcode
from sim6800.variants import build_images, presets

PROGRAMS = sorted(glob.glob(os.path.join(SIM, 'programs', '*.asm')))

# Legacy images (before 2026-12-05): first failing opcode per program, and why.
LEGACY_FAILS = {
    'branches.asm': (0x20, 'D-01 (MAR readback = SP), D-14'),
    'bridge.asm': (0x7C, 'D-01 (interrupt vector via MAR+1)'),
    'd09.asm': (0x7C, 'D-01 (interrupt vector via MAR+1)'),
    'irq.asm': (0x7C, 'D-01 (interrupt vector via MAR+1)'),
    'nmi.asm': (0x7C, 'D-01 (interrupt vector via MAR+1)'),
    'swi_nmi.asm': (0x3F, 'D-01 (vector low byte via MAR+1)'),
    'wai.asm': (0x7C, 'D-01 (interrupt vector via MAR+1)'),
    'daa.asm': (0x19, 'D-05 (DAA clears C)'),
    'edges.asm': (0xDF, 'D-01 (MAR+1 loop in 16-bit DIR)'),
    'index.asm': (0xDF, 'D-01 (MAR+1 loop in 16-bit DIR/EXT/IDX)'),
    'rmw.asm': (0x44, 'D-03, D-04 (LSRA)'),
    'shifts.asm': (0x47, 'D-03, D-04 (ASRA)'),
    'stack.asm': (0xBD, 'D-14 (PC loads byte-swapped)'),
    'swi_rti.asm': (0x3F, 'D-01 (vector low byte via MAR+1)'),
}


@pytest.fixture(scope='module')
def legacy():
    return Microcode(build_images(presets()['legacy'])[1])


def test_repo_images_are_the_board_preset(microcode):
    if os.environ.get('SIM6800_UCODE'):
        pytest.skip('SIM6800_UCODE set')
    _, imgs, _ = build_images({})
    assert [bytes(i) for i in imgs] == microcode.images


def test_no_mar_readback_and_block_lengths():
    blocks, _, _ = build_images({})
    assert all(s.get('src') != 'MAR' for steps in blocks.values() for s in steps)
    assert max(len(s) for s in blocks.values()) <= 32


@needs_reference
@pytest.mark.parametrize('path', PROGRAMS, ids=os.path.basename)
def test_ideal_reset_every_program(path, microcode):
    from sim6800.harness.lockstep import Lockstep, load_program
    from test_programs import KNOWN
    res = Lockstep(load_program(path), reset='ideal', microcode=microcode).run()
    known = KNOWN.get(os.path.basename(path))
    if known and not res.ok and res.failed_opcode == known[0]:
        pytest.xfail(known[1])
    assert res.ok, res.report


@needs_reference
@pytest.mark.parametrize('path', PROGRAMS, ids=os.path.basename)
def test_legacy_images_fail_where_recorded(path, legacy):
    from sim6800.harness.lockstep import Lockstep, load_program
    res = Lockstep(load_program(path), reset='ideal', microcode=legacy).run()
    want = LEGACY_FAILS.get(os.path.basename(path))
    if want is None:
        assert res.ok, res.report
    else:
        assert not res.ok and res.failed_opcode == want[0], res.report


def test_daa_all_inputs_match_ref6800(microcode):
    """All 1024 (A, H, C) inputs against the repo's ref6800.daa, which implements the 6800's
    correction logic (also defined outside Motorola's table)."""
    sys.path.insert(0, paths.UCODE_DIR)
    import ref6800
    m = Machine(microcode)
    m.mem.load(0xE000, [0x19])
    ref = ref6800.CPU6800(lambda a: 0, lambda a, v: None)
    for a in range(256):
        for cc in (0xC0, 0xC1, 0xE0, 0xE1):
            m.step_ctr, m.pc, m.a, m.ccr_byte = 0, 0xE000, a, cc
            m.run_sequence()
            ref.a, ref.cc = a, cc & 0x3F
            ref.daa()
            assert (m.a, m.ccr_byte & 0x2D) == (ref.a, (ref.cc | 0xC0) & 0x2D), (hex(a), hex(cc))


@needs_reference
def test_boot_rom_lockstep_from_board_reset(microcode):
    from sim6800.harness.lockstep import Lockstep, load_program
    n = 800000 if os.environ.get('SIM6800_SLOW') == '1' else 20000
    res = Lockstep(load_program(os.path.join(paths.UCODE_DIR, 'boot.asm')), reset='board',
                   microcode=microcode, max_instr=n).run()
    assert res.ok, res.report
    if n > 20000:
        assert res.stop == 'halt'


@needs_reference
def test_d09_prototype_passes_every_program():
    """The I_LOAD_EARLY prototype (CLI/SEI/TAP load I before UEND) removes the D-09 latency
    difference: every program matches, d09.asm included."""
    from sim6800.harness.lockstep import Lockstep, load_program
    uc = Microcode(build_images(presets()['board+D09'])[1])
    for path in PROGRAMS:
        res = Lockstep(load_program(path), microcode=uc).run()
        assert res.ok, res.report
