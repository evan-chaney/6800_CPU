"""Run the reference emulator (tools/build/bin/board6800) and parse its JSON lines."""
import json
import os
import subprocess

from .. import paths


class RefError(RuntimeError):
    pass


def run_reference(s19_paths, max_instr=100000, rom=None, *, rx=None, rx_text=None, rx_file=None,
                  exe=paths.BOARD6800, timeout=60, irq=(), nmi=(), bridge=True):
    """Returns (reset, instructions, stop). ``instructions`` is a list of dicts with keys
    i, pc0, op, pc, a, b, x, sp, cc, cyc, w [[addr, val]], ev [[kind, addr, val]], and for a
    record that took an interrupt, int ('irq' | 'nmi') and hpc (handler start)."""
    if not os.path.exists(exe):
        raise RefError(f'{exe} not found: run tools/setup.sh')
    if rx is not None:              # deprecated alias: a path if such a file exists, else text
        if os.path.isfile(str(rx)):
            rx_file = rx_file or rx
        else:
            rx_text = rx_text or rx
    cmd = [exe, '-n', str(max_instr)]
    if rom:
        cmd += ['--rom', rom]
    for spec in irq:
        cmd += ['--irq', str(spec)]
    for k in nmi:
        cmd += ['--nmi', str(k)]
    if not bridge:
        cmd += ['--no-bridge']
    if rx_text:                     # literal bytes (never mistaken for a path)
        cmd += ['--rx', rx_text]
    if rx_file:
        cmd += ['--rx-file', rx_file]
    cmd += list(s19_paths)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RefError(f'board6800 timed out after {timeout}s: lower -n or raise the timeout') \
            from None
    if p.returncode != 0:
        raise RefError(f'board6800 failed ({p.returncode}): {p.stderr.strip()}')
    reset, instrs, stop = None, [], None
    for line in p.stdout.splitlines():
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            raise RefError(f'board6800 printed a non-JSON line: {line[:80]!r}') from None
        if 'reset' in d:
            reset = d
        elif 'stop' in d:
            stop = d
        else:
            instrs.append(d)
    if reset is None or stop is None:
        raise RefError('incomplete reference output')
    if stop.get('stop') == 'stimuli':
        raise RefError('board6800: more IRQ/BEL stimuli than its table holds (65536)')
    return reset, instrs, stop
