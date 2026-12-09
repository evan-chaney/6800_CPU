"""Generate sim/REPORT.md: run every program in sim/programs through the lockstep harness
(strict, then with resync for per-opcode verdicts) and write the results.

    python3 -m sim6800.harness.report [--ucode DIR] [-o REPORT.md]
"""
import argparse
import datetime
import glob
import hashlib
import os
import subprocess

from .. import paths, variants
from ..core.microcode import Microcode
from .disasm import _m6800
from .lockstep import UNDEFINED_FLAGS, Lockstep, load_program


D09_OPS = (0x0E, 0x0F, 0x06, 0x3B)       # CLI, SEI, TAP, RTI: they load I (D-09)


def is_d09(d):
    """A pure interrupt-entry mismatch right after an instruction that loads I: the sample
    vs I-flag race of D-09. Anything else with an interrupt is not explained by it."""
    return (d['summary'].startswith('interrupt entry') and '; ' not in d['summary']
            and d.get('prev_op') in D09_OPS)


def cause(d):
    if is_d09(d):
        return 'D-09 (interrupt sample vs I)'
    if d['summary'].startswith('interrupt entry'):
        return 'unexplained'
    return attribution(d['op']) if d['op'] in _m6800().OPCODES else 'undocumented'


def cell(s):
    """Escape text that comes from a run so it cannot break a markdown table cell."""
    return ''.join('\\' + c if c in '|`*_<>' else c for c in s)


def attribution(op):
    """Which logged discrepancy explains a failure of this opcode (by opcode class)."""
    info = _m6800().OPCODES.get(op)
    if info is None:
        return 'undocumented'
    mn, mode = info
    if mode == 'REL':
        return 'D-01, D-14' + (' (+D-02 across pages)' if mn != 'BSR' else '')
    if mn in ('JMP', 'JSR'):
        return 'D-14' + (', D-01' if mode == 'IDX' else '')
    if mn in ('RTS', 'RTI'):
        return 'D-14'
    if mn in ('LDX', 'LDS', 'STX', 'STS', 'CPX') and mode != 'IMM16':
        return 'D-01 (MAR+1 loop)'
    if mn in ('SWI', 'WAI'):
        return 'D-01 (vector MAR+1 loop)'
    if mn.rstrip('AB') in ('ASR', 'LSR', 'ROR', 'ROL', 'ASL'):
        return 'D-03, D-04'
    if mn == 'DAA':
        return 'D-05'
    return 'unexplained'


def _git(*args):
    try:
        return subprocess.run(['git', *args], cwd=paths.REPO, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return '?'


def build_report(ucode_dir=None, slow=False):
    m = _m6800()
    uc = Microcode.from_dir(ucode_dir) if ucode_dir else Microcode.from_dir()
    progs = sorted(glob.glob(os.path.join(paths.SIM_DIR, 'programs', '*.asm')))
    rows, executed, matched, failed, first_fail = [], {}, {}, {}, {}
    int_divs = []                    # D-09 interrupt-entry races (see is_d09)
    unexpl_divs = []                 # divergences nothing in DISCREPANCIES.md explains
    for path in progs:
        name = os.path.basename(path)
        strict = Lockstep(load_program(path), microcode=uc).run()
        full = Lockstep(load_program(path), microcode=uc, resync=True).run()
        for op, k in full.opcodes.items():
            matched[op] = matched.get(op, 0) + k
            executed[op] = executed.get(op, 0) + k
        for d in full.divergences:
            if is_d09(d):
                int_divs.append((name, d))
                continue
            op = d['op']
            if cause(d) == 'unexplained':
                unexpl_divs.append((name, d))
            failed[op] = failed.get(op, 0) + 1
            executed[op] = executed.get(op, 0) + 1
            first_fail.setdefault(op, (name, d))
        total = full.instructions + len(full.divergences)
        if strict.ok:
            verdict = f'**pass** ({strict.instructions} instructions)'
        else:
            if full.divergences:
                d = full.divergences[0]
                mn = m.OPCODES.get(d['op'], ('?',))[0]
                if d['summary'].startswith('interrupt entry'):
                    mn = f'{(d.get("int") or "interrupt").upper()} entry'
                verdict = (f'**FAIL** at #{d["i"]} ${d["pc0"]:04X} {mn} ({strict.status}); '
                           f'{cause(d)}')
            else:       # the strict run failed (setup or reference error) but resync recorded nothing
                first = (strict.report.splitlines() or [''])[0]
                verdict = f'**FAIL** ({strict.status}): {cell(first)}'
        rows.append((name, total, full.instructions, len(full.divergences), verdict))

    out = []
    w = out.append
    head = _git('rev-parse', '--short', 'HEAD')
    dirty = ' plus uncommitted changes' if _git('status', '--porcelain', '--', 'sim') not in ('', '?') else ''
    w('# Lockstep report — microcode simulator vs reference emulator\n')
    w(f'Generated {datetime.date.today().isoformat()} from the tree at commit `{head}`{dirty} by '
      '`python3 -m sim6800.harness.report`. Do not edit by hand; rerun the script.\n')
    w('Simulator: the board as drawn (`sim/sim6800`), microcode from '
      f'`{os.path.relpath(ucode_dir or paths.UCODE_OUT, paths.REPO)}`, **board reset** (the '
      'reset microcode runs, from `RESET_BAR`). Reference: Fuzix Compiler Kit 6800 core in '
      '`tools/build/bin/board6800`. Compared after every instruction: PC, A, B, X, SP, CCR '
      '(less undefined flags) and the memory writes.\n')

    w('## Programs\n')
    w('"Strict" stops at the first divergence (what `pytest` checks). "Resync" copies the '
      'reference state into the simulator after each failing instruction and continues, so '
      'every instruction gets a verdict.\n')
    w('| Program | Instructions | Matched (resync) | Failed (resync) | Strict result |')
    w('|---|---:|---:|---:|---|')
    for r in rows:
        w(f'| `{r[0]}` | {r[1]} | {r[2]} | {r[3]} | {r[4]} |')
    npass = sum(1 for r in rows if r[4].startswith('**pass'))
    w(f'\n{npass} of {len(rows)} programs pass.\n')

    w('## Opcode coverage\n')
    w('Each cell is one opcode. `✓` matched every time it ran; `✗` failed at least once '
      '(`✗` with a count of passes means mixed, e.g. a branch that fails only when taken); '
      '`·` documented but not run by any program; blank = not a 6800 opcode.\n')
    w('| hi\\lo | ' + ' | '.join(f'{lo:X}' for lo in range(16)) + ' |')
    w('|---|' + '---|' * 16)
    for hi in range(16):
        cells = []
        for lo in range(16):
            op = hi << 4 | lo
            if op not in m.OPCODES:
                cells.append(' ')
            elif op not in executed:
                cells.append('·')
            elif op in failed:
                cells.append('✗' if op not in matched else f'✗{matched[op]}/{executed[op]}')
            else:
                cells.append('✓')
        w(f'| **{hi:X}x** | ' + ' | '.join(cells) + ' |')
    ndoc = len(m.OPCODES)
    ncov = len(set(executed) & set(m.OPCODES))      # undocumented opcodes are not coverage
    nfail = len(set(failed) & set(m.OPCODES))
    w(f'\n{ncov} of {ndoc} documented opcodes covered; {ncov - nfail} always match, '
      f'{nfail} fail at least once.\n')
    w('WAI ($3E) counts as covered for its push half only: the reference stops at WAI and '
      'interrupts are not driven, so its halt release and vector fetch are not compared. IRQ '
      'and NMI entry (block $02) are modeled in the simulator but not exercised.\n')
    uncovered = sorted(set(m.OPCODES) - set(executed))
    if uncovered:
        w('Not covered: ' + ', '.join(f'${op:02X} {m.OPCODES[op][0]} {m.OPCODES[op][1]}'
                                      for op in uncovered) + '.\n')

    w('## Divergences by opcode\n')
    w('First failure of each opcode (resync run). The attribution is by opcode class against '
      '`DISCREPANCIES.md`; "unexplained" would need investigation.\n')
    w('| Opcode | Instruction | Failed / run | First failure | Expected vs simulator | '
      'Cause |')
    w('|---|---|---:|---|---|---|')
    for op in sorted(failed):
        mn, mode = m.OPCODES.get(op, ('?', '?'))
        name, d = first_fail[op]
        src = d['source']
        where = f'`{name}`:{src[1]}' if src else f'`{name}`'
        summ = cell(d['summary'])
        w(f'| ${op:02X} | {mn} {mode} | {failed[op]} / {executed[op]} | {where} | {summ} | '
          f'{cause(d)} |')
    n_unexpl = len(unexpl_divs)
    w(f'\nUnexplained failures: {n_unexpl}.\n')

    w('## Interrupts\n')
    w('Programs carry their stimuli in `* SIM:` lines (`--irq N:M`, `--nmi N`); the ESP32 bridge '
      '(ENQ→ACK, BEL/DC1 = IRQ) is on. Both sides sample interrupts after instruction k '
      '(the board: in the UEND step of instruction k). A record with an interrupt is the entry '
      'plus the first handler instruction.\n')
    if int_divs:
        w('| Program | Record | Expected vs simulator | Cause |')
        w('|---|---|---|---|')
        for name, d in int_divs:
            w(f'| `{name}` | #{d["i"]} ${d["pc0"]:04X} | {d["summary"].replace("|", chr(92) + "|")} '
              f'| {cause(d)} |')
        w('')
    else:
        w('No interrupt divergences.\n')
    w('Directed microstep tests (`tests/test_interrupts.py`, simulator only) sweep an NMI edge '
      'across every microstep of an instruction, of SWI entry and of IRQ entry, between '
      'microsteps and in the CLOCK-low half, plus the WAI halt/wake and the IRQ level sample. '
      'One window loses an NMI: the CLOCK-low half of the vector-fetch step that asserts '
      'NMI_CLR (D-17).\n')
    w('## Undefined-flag masks\n')
    w('| Opcode | Ignored CCR bits | Source |')
    w('|---|---|---|')
    for op, (mask, cite) in sorted(UNDEFINED_FLAGS.items()):
        bits = ''.join(n for n, b in zip('HINZVC', (5, 4, 3, 2, 1, 0)) if mask >> b & 1)
        w(f'| ${op:02X} {m.OPCODES[op][0]} | {bits} | {cite} |')
    w('')

    w('## ROM images\n')
    w('SHA-256 of the images the simulator ran (checked byte-identical to the baseline by '
      '`tests/test_roms.py`, which also regenerates them from `ucode_gen.py` and `boot.asm`).\n')
    w('| Image | SHA-256 |')
    w('|---|---|')
    d = ucode_dir or paths.UCODE_OUT
    for i in range(6):
        with open(os.path.join(d, f'ucode_rom{i}.bin'), 'rb') as f:
            w(f'| `ucode_rom{i}.bin` | `{hashlib.sha256(f.read()).hexdigest()}` |')
    with open(paths.BOOT_BIN, 'rb') as f:
        w(f'| `boot.bin` | `{hashlib.sha256(f.read()).hexdigest()}` |')
    w('')
    out += variants_section(progs, slow)
    vers = os.path.join(paths.REPO, 'tools', 'build', 'VERSIONS')
    if os.path.exists(vers):
        w('## Reference toolchain\n')
        w('```')
        w(open(vers).read().strip())
        w('```\n')
    return '\n'.join(out)


def _block_name(m, b):
    if b == 0:
        return 'RESET'
    if b == 2:
        return 'IRQ/NMI'
    mn, mode = m.OPCODES[b]
    return mn if mode in ('INH', 'REL') else f'{mn} {mode}'


def variants_section(progs, slow=False):
    """The repo images against the legacy images and single-fix variants."""
    m = _m6800()
    out = []
    w = out.append
    w('## Microcode variants\n')
    w('Since 2026-12-05 `ucode_gen.CFG` describes the board as drawn and applies the D-01, '
      'D-03, D-04, D-05, D-09 and D-14 workarounds; `LEGACY_CFG` reproduces the images from before '
      '(byte for byte, `tests/test_roms.py`). `sim6800.variants` builds any setting from a '
      'private copy of the generator: `python3 -m sim6800.variants -o DIR --preset legacy`, '
      'then `sim6800 compare --ucode DIR`.\n')
    pre = variants.presets()
    sets = [('legacy', pre['legacy']), ('legacy + D04', pre['legacy+D04']),
            ('legacy + D04 + D03', pre['legacy+D04+D03']), ('legacy + D05', pre['legacy+D05']),
            ('legacy + D01 + D14', pre['legacy+D01+D14']), ('legacy + D09', pre['legacy+D09']),
            ('**repo images**', None)]
    names = [os.path.basename(p)[:-4] for p in progs]
    w('First divergence per program (strict, ideal reset, since the legacy reset sequence '
      'itself fails); `ok` = full match.\n')
    w('| Images | ' + ' | '.join(names) + ' |')
    w('|---|' + '---|' * len(names))
    for label, cfg in sets:
        uc = Microcode.from_dir() if cfg is None else Microcode(variants.build_images(cfg)[1])
        cells = []
        for p in progs:
            r = Lockstep(load_program(p), reset='ideal', microcode=uc).run()
            cells.append('ok' if r.ok else
                         f'{m.OPCODES.get(r.failed_opcode, ("?",))[0]} ({r.status})')
        w(f'| {label} | ' + ' | '.join(cells) + ' |')
    w('')
    n_boot = 760000 if slow else 20000
    boot_path = os.path.join(paths.UCODE_DIR, 'boot.asm')
    boot = Lockstep(load_program(boot_path), reset='board', microcode=Microcode.from_dir(),
                    max_instr=n_boot).run()
    w(f'Boot ROM on the repo images, board reset, lockstep, with the ESP32 bridge: '
      f'{boot.report.splitlines()[0]}' +
      ('. POST passes, including the link check and the IRQ test, and the monitor waits at '
       'its prompt.' if boot.ok and slow else '.'))
    if not slow:
        w('\nRun `python3 -m sim6800.harness.report --slow` for the whole boot (760,000 '
          'instructions).')
    w('')
    w('DAA on the repo images matches `ref6800.py` (the 6800 correction logic) on all 1024 '
      '(A, H, C) inputs, including the 640 outside Motorola\'s table '
      '(`tests/test_variants.py`).\n')
    base = variants.build_images(pre['legacy'])[0]
    blocks = variants.build_images({})[0]
    groups = {}
    for b in sorted(blocks):
        if len(blocks[b]) != len(base[b]):
            groups.setdefault((len(base[b]), len(blocks[b])), []).append(_block_name(m, b))
    w('Microsteps per instruction, legacy → repo images (including the 2 fetch steps):\n')
    w('| Before → after | Instructions |')
    w('|---|---|')
    for (o, n), bs in sorted(groups.items(), key=lambda kv: (kv[0][1] - kv[0][0], kv[0][0])):
        w(f'| {o} → {n} ({n - o:+d}) | {", ".join(bs)} |')
    longest = max(len(s) for s in blocks.values())
    w(f'\nLongest block: {longest} steps (limit 32).\n')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--ucode', metavar='DIR')
    ap.add_argument('-o', '--output', default=os.path.join(paths.SIM_DIR, 'REPORT.md'))
    ap.add_argument('--slow', action='store_true', help='run the whole boot ROM POST (~90 s)')
    a = ap.parse_args(argv)
    text = build_report(a.ucode, a.slow)
    with open(a.output, 'w') as f:
        f.write(text)
    print(f'wrote {a.output}')


if __name__ == '__main__':
    main()
