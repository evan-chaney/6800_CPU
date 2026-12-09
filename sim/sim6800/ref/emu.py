"""Run the reference emulator (tools/build/bin/board6800) and parse its JSON lines."""
import json
import os
import re
import subprocess

from .. import paths


class RefError(RuntimeError):
    pass


def run_reference(s19_paths, max_instr=100000, rom=None, rx=None, exe=paths.BOARD6800,
                  timeout=60, irq=(), nmi=(), bridge=True, start=None, script=None):
    """Returns (reset, instructions, stop). ``instructions`` is a list of dicts with keys
    i, pc0, op, pc, a, b, x, sp, cc, cyc, w [[addr, val]], ev [[kind, addr, val]], and for a
    record that took an interrupt, int ('irq' | 'nmi') and hpc (handler start)."""
    if not os.path.exists(exe):
        raise RefError(f'{exe} not found: run tools/setup.sh')
    cmd = [exe, '-n', str(max_instr)]
    if rom:
        cmd += ['--rom', rom]
    for spec in irq:
        cmd += ['--irq', str(spec)]
    for k in nmi:
        cmd += ['--nmi', str(k)]
    if not bridge:
        cmd += ['--no-bridge']
    if script:
        cmd += ['--script', script]
    if start:
        if start.get('sp') is not None:
            cmd += ['--sp', str(start['sp'])]
        for w in start.get('push', ()):
            cmd += ['--push', str(w)]
        if start.get('pc') is not None:
            cmd += ['--pc', str(start['pc'])]
    if rx:
        cmd += ['--rx-file', rx] if os.path.exists(str(rx)) else ['--rx', rx]
    cmd += list(s19_paths)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RefError(f'board6800 timed out after {timeout}s: lower -n or raise the timeout') \
            from None
    illegal = re.search(r'illegal instruction ([0-9A-Fa-f]{2}) at ([0-9A-Fa-f]{4})', p.stderr)
    if p.returncode != 0 and not illegal:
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
    if illegal and stop is None:
        # the core stops on an opcode it treats as illegal: report it as a stop reason
        stop = {'stop': 'illegal', 'op': int(illegal.group(1), 16),
                'pc': int(illegal.group(2), 16), 'n': len(instrs)}
    if reset is None or stop is None:
        raise RefError('incomplete reference output')
    return reset, instrs, stop
