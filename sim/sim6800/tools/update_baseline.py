"""Rewrite tests/rom_baseline.json from the images ucode_gen.py generates now.

Run this in the same commit as a deliberate microcode change, then update KNOWN in
tests/test_programs.py for any program that now passes (or fails differently)."""
import hashlib
import json
import os
import sys

from .. import paths


def main():
    if paths.UCODE_DIR not in sys.path:
        sys.path.insert(0, paths.UCODE_DIR)
    import ucode_gen
    from ..loaders.asm import assemble
    imgs = ucode_gen.images(ucode_gen.build())
    out = {f'ucode_rom{i}.bin': hashlib.sha256(bytes(b)).hexdigest() for i, b in enumerate(imgs)}
    boot = bytearray([0xFF]) * 0x2000
    for a, b in assemble(os.path.join(paths.UCODE_DIR, 'boot.asm')).mem.items():
        if a >= 0xE000:
            boot[a - 0xE000] = b
    out['boot.bin'] = hashlib.sha256(bytes(boot)).hexdigest()
    path = os.path.join(paths.SIM_DIR, 'tests', 'rom_baseline.json')
    with open(path) as f:
        data = json.load(f)
    data['images'] = out
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
    print(f'wrote {path}')


if __name__ == '__main__':
    main()
