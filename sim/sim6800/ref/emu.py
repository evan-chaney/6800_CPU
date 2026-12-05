"""Run the reference emulator (tools/build/bin/board6800) and parse its JSON lines."""
import json
import os
import subprocess

from .. import paths


class RefError(RuntimeError):
    pass


def run_reference(s19_paths, max_instr=100000, rom=None, rx=None, exe=paths.BOARD6800,
                  timeout=60):
    """Returns (reset, instructions, stop). ``instructions`` is a list of dicts with keys
    i, pc0, op, pc, a, b, x, sp, cc, cyc, w [[addr, val]], ev [[kind, addr, val]]."""
    if not os.path.exists(exe):
        raise RefError(f'{exe} not found: run tools/setup.sh')
    cmd = [exe, '-n', str(max_instr)]
    if rom:
        cmd += ['--rom', rom]
    if rx:
        cmd += ['--rx-file', rx] if os.path.exists(str(rx)) else ['--rx', rx]
    cmd += list(s19_paths)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RefError(f'board6800 failed ({p.returncode}): {p.stderr.strip()}')
    reset, instrs, stop = None, [], None
    for line in p.stdout.splitlines():
        d = json.loads(line)
        if 'reset' in d:
            reset = d
        elif 'stop' in d:
            stop = d
        else:
            instrs.append(d)
    if reset is None or stop is None:
        raise RefError('incomplete reference output')
    return reset, instrs, stop
