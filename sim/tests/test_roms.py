"""ROM images: byte-identical to the baseline, and reproducible from their sources."""
import hashlib
import json
import os
import sys

import pytest

from sim6800 import paths

# Baseline (tests/rom_baseline.json): the images in out/ since 2026-12-05 (ucode_gen.CFG = the board as drawn, with the
# D-01/D-03/D-04/D-05/D-09/D-14 workarounds; boot.bin unchanged).
BASELINE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rom_baseline.json')


def load_baseline():
    with open(BASELINE_FILE) as f:
        return json.load(f)['images']


BASELINE = load_baseline()

# A deliberate microcode change (e.g. fixing a KNOWN discrepancy) changes the images:
# regenerate the baseline in the same commit (python -m sim6800.tools.update_baseline), or run
# with SIM6800_ROM_BASELINE=skip while iterating.
skip_baseline = pytest.mark.skipif(os.environ.get('SIM6800_ROM_BASELINE') == 'skip',
                                   reason='SIM6800_ROM_BASELINE=skip')

# The images before 2026-12-05 (main at 95c9fd9). ucode_gen with LEGACY_CFG must still give
# exactly these, which shows the port touched nothing beyond its switches.
LEGACY = [
    '7e9644a4b3a6ccb71d36268dc1f1c067a47a5e28be262ddcc6c49395619923c8',
    '3424205da0da07fd6aa6bf7cb18d71ec4bd43a7e79f6b8e4e97712203c101335',
    '5e7e059305ca5df4132ecd05c5385bea4fd0933d1093d0a966d052728711590c',
    'd3b4145af656c1dd3bcbd06d98c54a0fb8186c349cb8e6c11d068579adb5dda5',
    'd8694b3d7f540fb64196665a54d19be69fa341e7a3fbe39af3eac152c68072a6',
    '500648edf4bbc2adf4db7184f7e333782825153ab9dc6729f535a1c1699ad24b',
]


def sha(b):
    return hashlib.sha256(bytes(b)).hexdigest()


@skip_baseline
def test_images_match_baseline():
    for name, h in BASELINE.items():
        with open(os.path.join(paths.UCODE_OUT, name), 'rb') as f:
            assert sha(f.read()) == h, name


@skip_baseline
def test_microcode_regenerates_identically():
    if paths.UCODE_DIR not in sys.path:
        sys.path.insert(0, paths.UCODE_DIR)
    import ucode_gen
    imgs = ucode_gen.images(ucode_gen.build())
    assert not ucode_gen.errors
    for i, img in enumerate(imgs):
        assert sha(img) == BASELINE[f'ucode_rom{i}.bin'], f'ROM{i}'


def test_legacy_cfg_reproduces_the_old_images():
    from sim6800.variants import build_images, load_generator
    legacy = load_generator('ucode_gen_legacy_check').LEGACY_CFG
    _, imgs, _ = build_images(legacy)
    assert [sha(i) for i in imgs] == LEGACY


def test_boot_rom_reassembles_identically():
    from sim6800.loaders.asm import assemble
    p = assemble(os.path.join(paths.UCODE_DIR, 'boot.asm'))
    img = bytearray([0xFF]) * 0x2000
    for a, b in p.mem.items():
        if a >= 0xE000:
            img[a - 0xE000] = b
    assert sha(img) == BASELINE['boot.bin']
