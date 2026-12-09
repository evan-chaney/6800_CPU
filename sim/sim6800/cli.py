"""sim6800 command line.

  sim6800 run      PROG [-n N] [--board-reset] [--lenient] [--trace] [--rx TEXT]
  sim6800 step     PROG [-n N] ...          one microstep per line (StepRecord.format)
  sim6800 break    PROG ADDR|LABEL [...]    run until PC reaches the address, print state
  sim6800 compare  PROG [--resync] [...]    lockstep against the reference emulator

Common options: --ucode DIR (other ROM images, e.g. a microcode prototype), --board-reset,
--lenient, --rx TEXT.

PROG is an asm6800 source (.asm, assembled in-process) or an S-record file (.s19, with an
optional .sym beside it). Exit codes: 0 = ok / full match, 1 = divergence or simulator fault,
2 = usage or setup error.
"""
import argparse
import json
import sys

from .core.errors import BusError, HaltedError, SimError
from .core.machine import Machine
from .core.microcode import Microcode
from .harness.disasm import disasm
from .harness.lockstep import Lockstep, load_program
from .ref.emu import RefError


def _microcode(args):
    return Microcode.from_dir(args.ucode) if args.ucode else None


def _machine(args, prog):
    m = Machine(_microcode(args), lenient=args.lenient)
    for a, b in prog.mem.items():
        m.mem.load(a, [b])
    if args.rx:
        m.mem.rx_add(args.rx.encode())
    if args.board_reset:
        m.reset()
    else:
        m.reset_ideal()
    return m


def _state(m):
    return (f'PC={m.pc:04X} A={m.a:02X} B={m.b:02X} X={m.x:04X} SP={m.sp:04X} '
            f'CC={m.ccr_byte:02X} {m.ccr_str()}')


def _display(m):
    d = m.mem.display
    if d.latch is None:
        return 'display: (never written)'
    segs = d.digits()
    return (f'display: J13=${d.latch:02X}  LED1 (U107, low nibble) {"".join(sorted(segs["LED1"]))}'
            f'  LED2 (U108, high nibble) {"".join(sorted(segs["LED2"]))}')


def cmd_run(args, prog, until=None):
    m = _machine(args, prog)
    n = 0
    try:
        while n < args.n:
            if until is not None and m.pc in until and m.at_instruction_start():
                print(f'break at ${m.pc:04X}')
                break
            pc0 = m.pc
            recs = m.run_sequence()
            n += 1
            if args.trace:
                text, _ = disasm(m.mem.peek_or_ff, pc0)
                print(f'${pc0:04X}  {text:18s} {_state(m)}')
                for r in recs:
                    print('    ' + r.format())
            if (m.pc == pc0 and m.mem.peek_or_ff(pc0) == 0x20
                    and m.mem.peek_or_ff(pc0 + 1) == 0xFE):
                print(f'halt (BRA *) at ${pc0:04X}')
                break
    except HaltedError as e:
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
    print(f'{n} instructions, {m.steps} microsteps')
    print(_state(m))
    print(_display(m))
    if m.mem.tx_log:
        print('tx: ' + m.mem.tx_log.decode('latin-1'))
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
    ls = Lockstep(prog, reset='board' if args.board_reset else 'ideal', lenient=args.lenient,
                  rx=args.rx, max_instr=args.n, allow_undocumented=args.allow_undocumented,
                  microcode=_microcode(args), resync=args.resync)
    res = ls.run()
    print(res.report)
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
        p.add_argument('--board-reset', action='store_true',
                       help='run the reset microcode as drawn (default: ideal reset, PC from $FFFE)')
        p.add_argument('--lenient', action='store_true',
                       help='bus contention, floating bus and loops become warnings')
        p.add_argument('--rx', help='bytes the ESP32 stub delivers on $8000')
        p.add_argument('--ucode', metavar='DIR',
                       help='directory with ucode_rom0..5.bin (default: the repo images)')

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
    p.add_argument('--allow-undocumented', action='store_true')
    p.add_argument('--resync', action='store_true',
                   help='after a divergence, copy the reference state and continue')

    args = ap.parse_args(argv)
    try:
        prog = load_program(args.prog)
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
