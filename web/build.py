#!/usr/bin/env python3
"""Build the static web site into web/dist (for GitHub Pages or any static server).

    python3 web/build.py [--local-pyodide DIR] [--out DIR]

* sim.zip            the simulator (sim/sim6800) and the repo files it reads, laid out as in
                     the repo so sim6800.paths works unchanged inside Pyodide
* boot_snapshot.json the board at the monitor prompt: the boot ROM run from a board reset
                     through its POST (about 744,000 instructions, ~30 s here)
* examples.json      examples/*.asm and web/demos/*.asm
* config.js          the Pyodide URL (CDN by default) and a build stamp

--local-pyodide DIR copies a Pyodide runtime (the npm package directory) into the site and
points config.js at it, for testing without network access to the CDN.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import zipfile

WEB = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(WEB)
PYODIDE_VERSION = '314.0.8'
# Default for local use only. The published site is built with --local-pyodide (see
# .github/workflows/pages.yml), so the page runs no script from a CDN.
PYODIDE_CDN = f'https://cdn.jsdelivr.net/npm/pyodide@{PYODIDE_VERSION}/'
STATIC = ['index.html', 'style.css', 'app.js', 'worker.js']
UCODE = '6800_microcode_bootrom/u6800'
REPO_FILES = [f'{UCODE}/ucode_gen.py', f'{UCODE}/m6800.py', f'{UCODE}/asm6800.py',
              f'{UCODE}/boot.asm', f'{UCODE}/posttab.inc', f'{UCODE}/out/boot.bin',
              'HEXSEG/hexseg.jed'] + [f'{UCODE}/out/ucode_rom{i}.bin' for i in range(6)]


def build_zip(path):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(glob.glob(os.path.join(REPO, 'sim', 'sim6800', '**', '*.py'),
                                  recursive=True)):
            z.write(f, os.path.relpath(f, REPO))
        for rel in REPO_FILES:
            z.write(os.path.join(REPO, rel), rel)
        # sim6800.paths needs these directories to exist; the examples are handy too
        for f in sorted(glob.glob(os.path.join(REPO, 'examples', '*.asm'))):
            z.write(f, os.path.relpath(f, REPO))


def examples():
    out = []
    for f in sorted(glob.glob(os.path.join(REPO, 'examples', '*.asm'))) + \
            sorted(glob.glob(os.path.join(WEB, 'demos', '*.asm'))):
        out.append({'name': os.path.splitext(os.path.basename(f))[0],
                    'source': open(f).read()})
    return out


def version():
    try:
        return subprocess.run(['git', 'describe', '--always', '--dirty'], cwd=REPO,
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', default=os.path.join(WEB, 'dist'))
    ap.add_argument('--local-pyodide', metavar='DIR')
    a = ap.parse_args(argv)
    out = os.path.abspath(a.out)
    if os.path.exists(out):
        # only ever replace a previous build (it carries the marker written at the end)
        if os.listdir(out) and not os.path.exists(os.path.join(out, '.nojekyll')):
            sys.exit(f'refusing to delete {out}: it is not empty and not a previous build '
                     '(no .nojekyll marker); pick an empty or new --out')
        shutil.rmtree(out)
    os.makedirs(out)
    for f in STATIC:
        shutil.copy(os.path.join(WEB, f), out)
    pyodide = PYODIDE_CDN
    if a.local_pyodide:
        shutil.copytree(a.local_pyodide, os.path.join(out, 'pyodide'))
        pyodide = 'pyodide/'
    with open(os.path.join(out, 'config.js'), 'w') as f:
        f.write('self.SIM_CONFIG = ' + json.dumps({'pyodide': pyodide, 'version': version()})
                + ';\n')
    build_zip(os.path.join(out, 'sim.zip'))
    with open(os.path.join(out, 'examples.json'), 'w') as f:
        json.dump(examples(), f)
    sys.path.insert(0, os.path.join(REPO, 'sim'))
    from sim6800.web import boot_snapshot
    snap = boot_snapshot()
    with open(os.path.join(out, 'boot_snapshot.json'), 'w') as f:
        json.dump(snap, f)
    open(os.path.join(out, '.nojekyll'), 'w').close()
    size = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _, fns in os.walk(out) for fn in fns)
    print(f'built {out} ({size / 1e6:.1f} MB), snapshot after {snap["meta"]["instructions"]:,} '
          f'instructions, Pyodide from {pyodide}')


if __name__ == '__main__':
    main()
