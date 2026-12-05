"""Microcode images built with other ``ucode_gen.CFG`` settings, for the simulator.

Since 2026-12-05 the repo's ``ucode_gen.py`` defaults describe the board as drawn (the D-01,
D-03, D-04, D-05 and D-14 workarounds); ``LEGACY_CFG`` holds the settings of the images
before that. This module builds images from a private copy of the generator (the repo's
module and ``out/`` are untouched), so any combination can be run here before burning.

    python3 -m sim6800.variants -o DIR [--preset legacy|board|...] [--set KEY=VALUE ...]
"""
import argparse
import ast
import importlib.util
import os
import sys

from . import paths


def load_generator(name='ucode_gen_variant'):
    """A fresh, private module object for ucode_gen.py."""
    if paths.UCODE_DIR not in sys.path:
        sys.path.insert(0, paths.UCODE_DIR)       # for its "from m6800 import ..."
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(paths.UCODE_DIR, 'ucode_gen.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def presets():
    """name -> CFG overrides. Single-fix presets start from the legacy settings."""
    legacy = dict(load_generator('ucode_gen_presets').LEGACY_CFG)
    return {
        'board': {},
        'legacy': legacy,
        'legacy+D04': {**legacy, 'SHIFT_V_C': 'CCR_C'},
        'legacy+D04+D03': {**legacy, 'SHIFT_V_C': 'CCR_C', 'SHIFT_C_TAP': 'SWAPPED'},
        'legacy+D05': {**legacy, 'DAA_C_OR': False},
        'legacy+D01+D14': {**legacy, 'MAR_READBACK': 'MUX', 'PC_LOAD_BYTE_SWAP': True},
        'board+D09': {'I_LOAD_EARLY': True},
    }


# Prototypes not (yet) in ucode_gen.CFG, applied by patching the private copy.
PROTOTYPES = ('I_LOAD_EARLY',)


def _i_load_early(ug):
    """D-09: CLI, SEI and TAP load I one step before their UEND step, so the interrupt sample
    (U18B, mid-step of UEND) sees the settled flag instead of racing it. +1 step each."""
    st = ug.st
    orig = ug.body_for

    def body_for(op):
        mn = ug.OPCODES[op][0]
        if mn == 'CLI':
            return [st(sel='CLR', ld={'I'}), st(end=True)]
        if mn == 'SEI':
            return [st(sel='SET', ld={'I'}), st(end=True)]
        if mn == 'TAP':
            return [st(src='A', sel='BUS', ld={'NZ', 'V', 'C', 'H', 'I'}), st(end=True)]
        return orig(op)
    ug.body_for = body_for


def build_images(overrides=None):
    """Returns (blocks, images, generator). Raises if the generator reports errors.
    ``overrides`` sets ucode_gen.CFG keys, plus the PROTOTYPES (True to apply)."""
    ug = load_generator()
    for k, v in (overrides or {}).items():
        if k in PROTOTYPES:
            if v:
                {'I_LOAD_EARLY': _i_load_early}[k](ug)
            continue
        if k not in ug.CFG:
            raise KeyError(f'unknown CFG key {k}')
        ug.CFG[k] = v
    blocks = ug.build()
    if ug.errors:
        raise ValueError('generator errors:\n  ' + '\n  '.join(ug.errors[:40]))
    return blocks, ug.images(blocks), ug


def write_images(outdir, overrides=None, listing=False):
    blocks, imgs, ug = build_images(overrides)
    os.makedirs(outdir, exist_ok=True)
    for i, img in enumerate(imgs):
        with open(os.path.join(outdir, f'ucode_rom{i}.bin'), 'wb') as f:
            f.write(img)
    if listing:
        with open(os.path.join(outdir, 'ucode_listing.txt'), 'w') as f:
            f.write(ug.listing(blocks))
    return blocks


def main(argv=None):
    ap = argparse.ArgumentParser(description='Write microcode images for a CFG variant.')
    ap.add_argument('-o', '--out', required=True)
    ap.add_argument('--preset', default='board', choices=sorted(presets()))
    ap.add_argument('--set', action='append', default=[], metavar='KEY=VALUE',
                    help='override one CFG key (Python literal value)')
    ap.add_argument('--listing', action='store_true')
    a = ap.parse_args(argv)
    cfg = dict(presets()[a.preset])
    for kv in a.set:
        k, v = kv.split('=', 1)
        try:
            cfg[k] = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            cfg[k] = v
    blocks = write_images(a.out, cfg, a.listing)
    longest = sorted(((len(s), b) for b, s in blocks.items()), reverse=True)[:5]
    print(f'{a.preset} {cfg or ""} -> {a.out}')
    print('longest blocks: ' + ', '.join(f'${b:02X}={n}' for n, b in longest))


if __name__ == '__main__':
    main()
