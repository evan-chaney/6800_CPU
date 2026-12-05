"""ROM images: byte-identical to the baseline, and reproducible from their sources."""
import hashlib
import os
import sys

from sim6800 import paths

# Baseline: the images in out/ since 2026-12-05 (ucode_gen.CFG = the board as drawn, with the
# D-01/D-03/D-04/D-05/D-09/D-14 workarounds; boot.bin unchanged).
BASELINE = {
    'ucode_rom0.bin': '01c42825e43be8e63d402f4db5f28a81a5ca2b5df43fc6aa19a1aaec2f689074',
    'ucode_rom1.bin': 'bee04aaadb1a616ab19f6663afd20a3ac3782d51a6267b633d3274f53efeaafb',
    'ucode_rom2.bin': '7f94a7465f59b92ab86c04c4994448e010458326e215f8005718bbfcb6c45400',
    'ucode_rom3.bin': 'ad1e24d24d5cd238604b7b97539871f9f5a8bf0b0feaa7d05317acadd0d1ba15',
    'ucode_rom4.bin': 'ba2360d43655281564b7901b0b3ff8a0fe1ec3bb2d7e77a6f3e1ceddd7008110',
    'ucode_rom5.bin': 'a497c27e2d1a2d3091906a0f32da84ad0ab2189cdda870687f8c185c6e9af217',
    'boot.bin': 'd4af88a0cba99dcb561a949d45fe4e858b78b214fcf376cde818f7b0361d7e6f',
}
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


def test_images_match_baseline():
    for name, h in BASELINE.items():
        with open(os.path.join(paths.UCODE_OUT, name), 'rb') as f:
            assert sha(f.read()) == h, name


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
