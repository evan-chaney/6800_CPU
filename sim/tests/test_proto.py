"""Microcode workaround prototypes (sim6800.proto): built from a private copy of ucode_gen,
run on the board-as-drawn simulator."""
import glob
import os
import sys

import pytest

from conftest import SIM, needs_reference
from sim6800 import paths, proto
from sim6800.core.machine import Machine
from sim6800.core.microcode import Microcode

PROGRAMS = sorted(glob.glob(os.path.join(SIM, 'programs', '*.asm')))


@pytest.fixture(scope='module')
def fixed():
    _, imgs, _ = proto.build_images(proto.ALL_FIXES)
    return Microcode(imgs)


def test_prototype_leaves_the_real_generator_alone():
    proto.build_images(proto.ALL_FIXES)
    sys.path.insert(0, paths.UCODE_DIR)
    import ucode_gen
    assert ucode_gen.CFG['SHIFT_V_C'] == 'ALU_C'
    assert ucode_gen.encode is not None and 'proto' not in ucode_gen.__name__


def test_no_mar_readback_and_block_lengths(fixed):
    blocks, _, _ = proto.build_images(proto.ALL_FIXES)
    assert all(s.get('src') != 'MAR' for steps in blocks.values() for s in steps)
    assert max(len(s) for s in blocks.values()) <= 32


@needs_reference
@pytest.mark.parametrize('reset', ['ideal', 'board'])
@pytest.mark.parametrize('path', PROGRAMS, ids=os.path.basename)
def test_every_program_passes_with_all_fixes(path, reset, fixed):
    from sim6800.harness.lockstep import Lockstep, load_program
    res = Lockstep(load_program(path), reset=reset, microcode=fixed).run()
    assert res.ok, res.report


def test_daa_all_inputs_match_ref6800(fixed):
    """All 1024 (A, H, C) inputs against the repo's ref6800.daa, which implements the 6800's
    correction logic (also defined outside Motorola's table)."""
    sys.path.insert(0, paths.UCODE_DIR)
    import ref6800
    m = Machine(fixed)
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
def test_boot_rom_lockstep_from_board_reset(fixed):
    from sim6800.harness.lockstep import Lockstep, load_program
    n = 800000 if os.environ.get('SIM6800_SLOW') == '1' else 20000
    res = Lockstep(load_program(os.path.join(paths.UCODE_DIR, 'boot.asm')), reset='board',
                   microcode=fixed, max_instr=n).run()
    assert res.ok, res.report
    if n > 20000:
        assert res.stop == 'halt'
