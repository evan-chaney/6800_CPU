#!/usr/bin/env python3
"""Query the board's netlist (built from the repo's KiCad schematics by kinet.py).

    python3 sim/tools/netq.py U28 U7          # each pin: net and what else is on it
    python3 sim/tools/netq.py -n NMI DISPLAY  # nets whose name matches (regex)
    python3 sim/tools/netq.py -f netlist.json ...   # use a saved netlist instead
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)


def load(path=None):
    if path:
        return json.load(open(path))
    import kinet
    return kinet.netlist(os.path.join(REPO, 'hardware', 'cpu-board', '6800_CPU.kicad_sch'))


def natkey(k):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', k)]


def main(args):
    path = None
    if args[:1] == ['-f']:
        path, args = args[1], args[2:]
    n = load(path)
    comps, nets = n['components'], n['nets']
    pin2net = {(r, p): nm for nm, d in nets.items() for r, p in d['pins']}

    def members(nm, skip=None, maxn=14):
        ps = [f'{r}.{p}' for r, p in nets[nm]['pins'] if (r, p) != skip]
        return ' '.join(ps[:maxn]) + (f' …(+{len(ps) - maxn})' if len(ps) > maxn else '')

    if args[:1] == ['-n']:
        for pat in args[1:]:
            for nm in sorted(nets, key=natkey):
                if re.search(pat, nm) or any(re.search(pat, a) for a in nets[nm]['aliases']):
                    print(f'{nm:28s} {members(nm, maxn=40)}')
        return
    for ref in args:
        c = comps[ref]
        print(f'== {ref} {c["value"]} ({c["sheet"]}){" DNP" if c.get("dnp") else ""}')
        for num in sorted(c['pins'], key=natkey):
            name = c['pins'][num][0]
            nm = pin2net.get((ref, num), '?')
            print(f'  {num:>3} {name:12s} {nm:26s} | {members(nm, (ref, num)) if nm in nets else ""}')


if __name__ == '__main__':
    main(sys.argv[1:])
