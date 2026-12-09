"""ROM images: byte-identical to the baseline, and reproducible from their sources."""
import hashlib
import json
import os
import sys

import pytest

from sim6800 import paths

# Baseline (tests/rom_baseline.json): the images on main at 95c9fd9 (ucode_gen.py / build_rom.py).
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
    for i, img in enumerate(imgs):
        assert sha(img) == BASELINE[f'ucode_rom{i}.bin'], f'ROM{i}'


def test_boot_rom_reassembles_identically():
    from sim6800.loaders.asm import assemble
    p = assemble(os.path.join(paths.UCODE_DIR, 'boot.asm'))
    img = bytearray([0xFF]) * 0x2000
    for a, b in p.mem.items():
        if a >= 0xE000:
            img[a - 0xE000] = b
    assert sha(img) == BASELINE['boot.bin']
