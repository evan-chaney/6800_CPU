"""sim6800 command line.

  sim6800 run      PROG [-n N] [--ideal-reset] [--lenient] [--trace] [--rx TEXT]
  sim6800 step     PROG [-n N] ...          one microstep per line (StepRecord.format)
  sim6800 break    PROG ADDR|LABEL [...]    run until PC reaches the address, print state
  sim6800 compare  PROG [--resync] [...]    lockstep against the reference emulator

Common options: --ucode DIR (other ROM images, e.g. a microcode variant), --ideal-reset,
--lenient, --rx TEXT, --irq N[:M], --nmi N, --no-bridge. A program can carry the interrupt
options itself in comment lines starting with '* SIM:'.

PROG is an asm6800 source (.asm, assembled in-process) or an S-record file (.s19, with an
optional .sym beside it). Exit codes: 0 = ok / full match, 1 = divergence or simulator fault,
2 = usage or setup error.
"""
import argparse
import json
import sys

from .core.errors import BusError, SimError
from .core.display import render
from .core.machine import Machine
from .core.microcode import Microcode
from .harness.disasm import disasm
from .core.run import Halted, Runner, Stimuli
from . import paths
from .harness.lockstep import (Lockstep, apply_start, go_start, load_program,
                               parse_sim_args)
from .ref.emu import RefError


def _microcode(args):
    return Microcode.from_dir(args.ucode) if args.ucode else None


def _rom(args):
    if args.rom:
        return args.rom
    return paths.BOOT_BIN if args.go is not None else None


def _start(args):
    return go_start(args.go) if args.go is not None else None


def _machine(args, prog):
    m = Machine(_microcode(args), lenient=args.lenient)
    if _rom(args):
        with open(_rom(args), 'rb') as f:
            m.mem.load_rom_image(f.read())
    for a, b in prog.mem.items():
        m.mem.load(a, [b])
    if args.rx:
        m.mem.rx_add(args.rx.encode())
    if args.ideal_reset or args.go is not None:
        m.reset_ideal()
        if args.go is not None:
            apply_start(m, _start(args))
    else:
        m.reset()
    return m


def _state(m):
    return (f'PC={m.pc:04X} A={m.a:02X} B={m.b:02X} X={m.x:04X} SP={m.sp:04X} '
            f'CC={m.ccr_byte:02X} {m.ccr_str()}')


def _display(m):
    d = m.mem.display
    if d.latch is None:
        return 'display: (never written)'
    hist = ' '.join(f'{v:02X}' for v in d.history[-24:])
    more = '... ' if len(d.history) > 24 else ''
    art = render(d)
    lines = [f'display: J13=${d.latch:02X}   {art[0]}',
             f'                    {art[1]}',
             f'                    {art[2]}']
    if len(d.history) > 1:
        lines.append(f'display history: {more}{hist}')
    return '\n'.join(lines)


def _stimuli(args, prog):
    """--irq/--nmi/--no-bridge from the command line, else the program's '* SIM:' lines."""
    opts = parse_sim_args(prog.sim_args) if hasattr(prog, 'sim_args') else \
        {'irq': [], 'nmi': [], 'bridge': True}
    irq = args.irq if args.irq else opts['irq']
    nmi = args.nmi if args.nmi else opts['nmi']
    bridge = opts['bridge'] and not args.no_bridge
    return irq, nmi, bridge


def _tx_text(data):
    out = []
    for b in data:
        if b in (10, 13) or 32 <= b < 127:
            out.append(chr(b))
        else:
            out.append({5: '<ENQ>', 7: '<BEL>', 0x11: '<DC1>'}.get(b, f'<{b:02X}>'))
    return ''.join(out)


def cmd_run(args, prog, until=None):
    m = _machine(args, prog)
    irq, nmi, bridge = _stimuli(args, prog)
    n = 0
    ints = 0
    try:
        if not (args.ideal_reset or args.go is not None):
            recs = m.run_sequence()               # reset block
            if args.trace:
                print('reset')
                for r in recs:
                    print('    ' + r.format())
        runner = Runner(m, Stimuli(irq, nmi), bridge=bridge,
                        strict_opcodes=not args.allow_undocumented)
        while n < args.n:
            if until is not None and m.pc in until and m.at_instruction_start() \
                    and not m.halt:
                print(f'break at ${m.pc:04X}')
                break
            pc0 = m.pc
            recs, kind = runner.record()
            n += 1
            ints += kind is not None
            if args.trace:
                text, _ = disasm(m.mem.peek_or_ff, pc0)
                tag = f'[{kind.upper()} entry] ' if kind else ''
                print(f'${pc0:04X}  {tag}{text:18s} {_state(m)}')
                for r in recs:
                    print('    ' + r.format())
            if (not kind and m.pc == pc0 and m.mem.peek_or_ff(pc0) == 0x20
                    and m.mem.peek_or_ff(pc0 + 1) == 0xFE):
                print(f'halt (BRA *) at ${pc0:04X}')
                break
    except Halted as e:
        print(f'stopped: {e}')
    except BusError as e:
        print(f'BUS FAULT: {e}')
        if e.record is not None:
            print('  ' + e.record.format())
        print(_state(m))
        return 1
    except SimError as e:
        print(f'ERROR: {e}')
        return 1
    print(f'{n} instructions, {m.steps} microsteps' + (f', {ints} interrupts' if ints else ''))
    print(_state(m))
    print(_display(m))
    if m.mem.tx_log:
        print('tx: ' + _tx_text(m.mem.tx_log))
    return 0


def cmd_step(args, prog):
    m = _machine(args, prog)
    try:
        for _ in range(args.n):
            r = m.step()
            print(json.dumps(r.to_dict()) if args.json else r.format())
    except (BusError, SimError) as e:
        print(f'FAULT: {e}')
        rec = getattr(e, 'record', None)
        if rec is not None:
            print('  ' + rec.format())
        return 1
    return 0


def cmd_break(args, prog):
    until = set()
    for t in args.addr:
        if t in prog.symbols:
            until.add(prog.symbols[t])
        else:
            until.add(int(t.lstrip('$'), 16) if t.startswith('$') else int(t, 0))
    return cmd_run(args, prog, until)


def cmd_compare(args, prog):
    ideal = args.ideal_reset or args.go is not None
    ls = Lockstep(prog, reset='ideal' if ideal else 'board', lenient=args.lenient,
                  rx=args.rx, max_instr=args.n, allow_undocumented=args.allow_undocumented,
                  microcode=_microcode(args), resync=args.resync, rom=_rom(args),
                  start=_start(args),
                  **dict(zip(('irq', 'nmi', 'bridge'), _stimuli(args, prog))))
    res = ls.run()
    print(res.report)
    print(_display(ls.m))
    if ls.m.mem.tx_log:
        print('tx: ' + _tx_text(ls.m.mem.tx_log))
    if args.resync and res.divergences:
        print(f'\n{len(res.divergences)} failing instruction(s), {res.instructions} matched:')
        for d in res.divergences:
            print(f"  #{d['i']} ${d['pc0']:04X} op ${d['op']:02X} {d['status']}: {d['summary']}")
    if res.warnings:
        print(f'{len(res.warnings)} warning(s):')
        for w in res.warnings[:50]:
            print('  ' + w)
    return 0 if res.ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog='sim6800', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)

    def common(p, n_default):
        p.add_argument('prog')
        p.add_argument('-n', type=int, default=n_default,
                       help=f'instruction (microstep for "step") limit (default {n_default})')
        g = p.add_mutually_exclusive_group()
        g.add_argument('--ideal-reset', action='store_true',
                       help='skip the reset microcode: PC from $FFFE, I set (default: run it)')
        g.add_argument('--board-reset', action='store_true',
                       help='run the reset microcode (the default; kept for old scripts)')
        p.add_argument('--lenient', action='store_true',
                       help='bus contention, floating bus and loops become warnings')
        p.add_argument('--rx', help='bytes the ESP32 stub delivers on $8000')
        p.add_argument('--ucode', metavar='DIR',
                       help='directory with ucode_rom0..5.bin (default: the repo images)')
        p.add_argument('--irq', action='append', default=[], metavar='N[:M]',
                       help='hold IRQ low from after instruction N until after M (repeatable)')
        p.add_argument('--nmi', action='append', default=[], type=int, metavar='N',
                       help='NMI edge after instruction N (repeatable)')
        p.add_argument('--rom', metavar='FILE', help='8 KiB image for $E000 (e.g. out/boot.bin)')
        p.add_argument('--go', metavar='ADDR', type=lambda v: int(v.replace('$', '0x'), 0),
                       help="start at ADDR as the monitor's G command does (boot ROM loaded, "
                            'SP=$7EFF, return address pushed; POST skipped)')
        p.add_argument('-D', action='append', default=[], metavar='NAME=VALUE',
                       help='override an EQU when assembling (asm6800 -D)')
        p.add_argument('--allow-undocumented', action='store_true',
                       help='run undocumented opcodes instead of stopping (a failure by default)')
        p.add_argument('--no-bridge', action='store_true',
                       help='ESP32 stub ignores ENQ/BEL/DC1 (default: ENQ->ACK, BEL/DC1 = IRQ)')

    p = sub.add_parser('run', help='run a program')
    common(p, 100000)
    p.add_argument('--trace', action='store_true', help='print every microstep')
    p = sub.add_parser('step', help='print microsteps')
    common(p, 64)
    p.add_argument('--json', action='store_true', help='one StepRecord.to_dict() per line')
    p = sub.add_parser('break', help='run to an address or label')
    common(p, 100000)
    p.add_argument('addr', nargs='+')
    p.add_argument('--trace', action='store_true')
    p = sub.add_parser('compare', help='lockstep against the reference emulator')
    common(p, 100000)
    p.add_argument('--resync', action='store_true',
                   help='after a divergence, copy the reference state and continue')

    args = ap.parse_args(argv)
    try:
        defines = {}
        for d in args.D:
            k, _, v = d.partition('=')
            defines[k.upper()] = int(v.replace('$', '0x'), 0)
        prog = load_program(args.prog, defines)
    except Exception as e:          # noqa: BLE001 - report any load/assemble failure
        print(f'cannot load {args.prog}: {e}', file=sys.stderr)
        return 2
    try:
        return {'run': cmd_run, 'step': cmd_step, 'break': cmd_break,
                'compare': cmd_compare}[args.cmd](args, prog)
    except (FileNotFoundError, RefError, ValueError) as e:
        print(f'setup error: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
