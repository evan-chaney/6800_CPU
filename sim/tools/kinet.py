#!/usr/bin/env python3
"""Minimal KiCad 10 schematic -> netlist extractor (analysis aid, not part of the simulator).

Written for the Phase 0 survey (sim/SURVEY.md) so its claims, and the schematic references in
the simulator's docstrings, can be re-checked: sim/tests/test_netlist.py rebuilds the netlist
from the repo's .kicad_sch files and checks the facts the model depends on. Standard library
only. Query the result with sim/tools/netq.py.

Handles: hierarchical sheets (single instance), symbols with units, pin transforms
(rotation + mirror, validated empirically), wires (endpoint and mid-segment contacts),
junctions, local/global/hierarchical labels, power symbols, no_connect.
Usage:  python3 kinet.py ROOT.kicad_sch [-o netlist.json]   (default: next to this script)
"""
import sys, os, re, json, math, itertools
from collections import defaultdict

def parse(text):
    tok = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')
    stack, cur = [], []
    for m in tok.finditer(text):
        t = m.group(0)
        if t == '(':
            stack.append(cur); cur = []
        elif t == ')':
            done = cur; cur = stack.pop(); cur.append(done)
        else:
            if t[0] == '"':
                t = bytes(t[1:-1], 'utf-8').decode('unicode_escape').encode('latin-1').decode('utf-8') if '\\' in t else t[1:-1]
            cur.append(t)
    return cur[0]

def kids(n, name):
    return [c for c in n if isinstance(c, list) and c and c[0] == name]

def kid(n, name):
    k = kids(n, name)
    return k[0] if k else None

def prop(n, name):
    for p in kids(n, 'property'):
        if p[1] == name:
            return p[2]
    return None

R = lambda v: round(float(v), 2)

class LibSym:
    def __init__(self, node):
        self.name = node[1]
        self.power = kid(node, 'power') is not None
        self.pins = []    # (unit, style, x, y, number, name, etype)
        base = self.name.split(':')[-1]
        for sub in kids(node, 'symbol'):
            m = re.match(r'(.*)_(\d+)_(\d+)$', sub[1])
            unit, style = int(m.group(2)), int(m.group(3))
            for p in kids(sub, 'pin'):
                at = kid(p, 'at')
                self.pins.append((unit, style, float(at[1]), float(at[2]),
                                  kid(p, 'number')[1], kid(p, 'name')[1], p[1]))
        # pins directly in the node (rare)
        for p in kids(node, 'pin'):
            at = kid(p, 'at')
            self.pins.append((0, 0, float(at[1]), float(at[2]), kid(p, 'number')[1], kid(p, 'name')[1], p[1]))
        ext = kid(node, 'extends')
        self.extends = ext[1] if ext else None

def xform(px, py, rot, mirror, variant):
    # library Y is up; schematic Y is down
    x, y = px, -py
    if variant == 0:
        # KiCad: mirror applied after rotation
        r = math.radians(rot)
        c, s = round(math.cos(r)), round(math.sin(r))
        x, y = x * c + y * s, -x * s + y * c
        if mirror == 'x': y = -y
        if mirror == 'y': x = -x
    else:
        if mirror == 'x': y = -y
        if mirror == 'y': x = -x
        r = math.radians(rot)
        c, s = round(math.cos(r)), round(math.sin(r))
        x, y = x * c + y * s, -x * s + y * c
    return x, y

class Sheet:
    def __init__(self, path, file, name, uuidpath):
        self.path, self.file, self.name, self.uuidpath = path, file, name, uuidpath

def on_seg(p, a, b):
    (x, y), (x1, y1), (x2, y2) = p, a, b
    if abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) > 1e-3:
        return False
    return min(x1, x2) - 1e-3 <= x <= max(x1, x2) + 1e-3 and min(y1, y2) - 1e-3 <= y <= max(y1, y2) + 1e-3

class UF:
    def __init__(self): self.p = {}
    def f(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]; a = self.p[a]
        return a
    def u(self, a, b): self.p[self.f(a)] = self.f(b)

def netlist(root):
    """Build with both pin-transform variants and keep the better-connected one (as the
    command line does). Returns the JSON-ready dict."""
    best = None
    for v in (0, 1):
        comps, nets, _stats = build(root, v)
        conn = sum(1 for n in nets.values() for p in n['pins'] if len(n['pins']) > 1 or n['aliases'])
        if best is None or conn > best[0]:
            best = (conn, v, comps, nets)
    _, v, comps, nets = best
    return dict(variant=v,
                components={r: dict(c, units=sorted(c['units']),
                                    pins={k: list(vv) for k, vv in c['pins'].items()})
                            for r, c in comps.items()},
                nets={k: dict(pins=sorted(n['pins']), aliases=sorted(n['aliases']), nc=n['nc'])
                      for k, n in nets.items()})


def build(root, variant=0):
    d = os.path.dirname(os.path.abspath(root))
    uf = UF()
    comps = {}           # ref -> {value, lib, footprint, sheet, pins:{num:(name,type,node)}}
    names = defaultdict(set)   # union node -> label names
    nc_nodes = set()
    stats = dict(pins=0, pin_hits=0)
    rootdoc = parse(open(root).read())
    rootuuid = kid(rootdoc, 'uuid')[1]

    def walk(file, sheetname, uuidpath, sheetpins_parent):
        doc = parse(open(os.path.join(d, file)).read())
        libs = {}
        for s in kids(kid(doc, 'lib_symbols') or [], 'symbol'):
            ls = LibSym(s); libs[ls.name] = ls
        S = sheetname
        node = lambda x, y: (S, R(x), R(y))
        wires = []
        for w in kids(doc, 'wire'):
            pts = [(R(p[1]), R(p[2])) for p in kids(kid(w, 'pts'), 'xy')]
            for a, b in zip(pts, pts[1:]):
                wires.append((a, b)); uf.u(node(*a), node(*b))
        points = []      # all connection points in this sheet
        def attach(pt):
            hit = False
            for a, b in wires:
                if pt == a or pt == b or on_seg(pt, a, b):
                    uf.u(node(*pt), node(*a)); hit = True
            points.append(pt)
            return hit
        for j in kids(doc, 'junction'):
            at = kid(j, 'at'); attach((R(at[1]), R(at[2])))
        for n in kids(doc, 'no_connect'):
            at = kid(n, 'at'); pt = (R(at[1]), R(at[2])); attach(pt); nc_nodes.add(node(*pt))
        for kind in ('label', 'global_label', 'hierarchical_label'):
            for l in kids(doc, kind):
                at = kid(l, 'at'); pt = (R(at[1]), R(at[2])); attach(pt)
                nm = l[1]
                if kind == 'global_label':
                    key = ('G', nm)
                elif kind == 'label':
                    key = ('L', S, nm)
                else:
                    key = ('H', S, nm)
                uf.u(node(*pt), key); names[key].add((kind, nm, S))
        # symbols
        for sym in kids(doc, 'symbol'):
            lid = kid(sym, 'lib_id')[1]
            ls = libs[lid]
            at = kid(sym, 'at'); x0, y0, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0
            mir = kid(sym, 'mirror'); mir = mir[1] if mir else None
            unit = int(kid(sym, 'unit')[1]) if kid(sym, 'unit') else 1
            ref = prop(sym, 'Reference'); val = prop(sym, 'Value')
            inst = kid(sym, 'instances')
            if inst:
                for proj in kids(inst, 'project'):
                    for pth in kids(proj, 'path'):
                        if pth[1] == uuidpath:
                            ref = kid(pth, 'reference')[1]
                            if kid(pth, 'unit'): unit = int(kid(pth, 'unit')[1])
            style = 1
            if kid(sym, 'body_style'): style = int(kid(sym, 'body_style')[1])
            pins = ls.pins
            if not pins and ls.extends:
                pins = libs[[k for k in libs if k.endswith(ls.extends)][0]].pins
            if ls.power:
                if val == 'PWR_FLAG':
                    continue
                for (u, st, px, py, num, pname, et) in pins:
                    dx, dy = xform(px, py, rot, mir, variant)
                    pt = (R(x0 + dx), R(y0 + dy)); attach(pt)
                    uf.u(node(*pt), ('G', val)); names[('G', val)].add(('power', val, S))
                continue
            c = comps.setdefault(ref, dict(value=val, lib=lid, footprint=prop(sym, 'Footprint'),
                                           sheet=S, file=file, pins={}, units=set(),
                                           dnp=bool(kid(sym, 'dnp') and kid(sym, 'dnp')[1] == 'yes')))
            c['units'].add(unit)
            for (u, st, px, py, num, pname, et) in pins:
                if u not in (0, unit) or st not in (0, style):
                    continue
                dx, dy = xform(px, py, rot, mir, variant)
                pt = (R(x0 + dx), R(y0 + dy))
                hit = attach(pt)
                stats['pins'] += 1
                key = ('P', ref, num)
                uf.u(key, node(*pt))
                c['pins'][num] = (pname, et, unit)
                pin_at[(S, pt)].append(key)
        # pins touching pins / labels directly (no wire)
        # sheets
        for sh in kids(doc, 'sheet'):
            sname = prop(sh, 'Sheetname') or prop(sh, 'Sheet name')
            sfile = prop(sh, 'Sheetfile') or prop(sh, 'Sheet file')
            suuid = kid(sh, 'uuid')[1]
            child = S + '/' + sname if S != '/' else '/' + sname
            for p in kids(sh, 'pin'):
                at = kid(p, 'at'); pt = (R(at[1]), R(at[2])); attach(pt)
                uf.u(node(*pt), ('H', child, p[1]))
            walk(sfile, child, uuidpath + '/' + suuid, None)
        # coincident points (pins on pins, labels on pins)
        bypt = defaultdict(list)
        for pt in points: bypt[pt].append(pt)
        return

    pin_at = defaultdict(list)
    walk(os.path.basename(root), '/', '/' + rootuuid, None)
    # pin-hit statistic for transform validation: pin node shares a set with >1 thing
    members = defaultdict(list)
    for k in list(uf.p):
        members[uf.f(k)].append(k)
    hits = 0
    for (S, pt), keys in pin_at.items():
        for key in keys:
            grp = members[uf.f(key)]
            if len(grp) > 2 or any(g[0] in ('G', 'L', 'H') for g in grp if isinstance(g[0], str) and len(g) <= 3 and g[0] in 'GLH'):
                hits += 1
    stats['pin_hits'] = hits
    # nets
    nets = {}
    for rootk, grp in members.items():
        pins = sorted(k for k in grp if k[0] == 'P')
        labels = sorted({n for k in grp if k[0] in ('G', 'L', 'H') for n in names.get(k, ())} |
                        {('global_label', k[1], '') for k in grp if k[0] == 'G'})
        if not pins and not labels:
            continue
        nc = any(k in nc_nodes for k in grp)
        gl = sorted({k[1] for k in grp if k[0] == 'G'})
        ll = sorted({(k[1], k[2]) for k in grp if k[0] in ('L', 'H')})
        if gl: nm = gl[0]
        elif ll: nm = (ll[0][0].rstrip('/') + '/' + ll[0][1]) if True else None
        elif pins: nm = f'Net-({pins[0][1]}-Pad{pins[0][2]})'
        nets.setdefault(nm, dict(pins=[], aliases=set(), nc=False))
        n = nets[nm]
        n['pins'] += [(p[1], p[2]) for p in pins]
        n['aliases'] |= set(gl) | {f'{a}:{b}' for a, b in ll}
        n['nc'] |= nc
    return comps, nets, stats

if __name__ == '__main__':
    args = sys.argv[1:]
    out_path = None
    if '-o' in args:
        i = args.index('-o')
        out_path = args[i + 1]
        del args[i:i + 2]
    root = args[0]
    best = None
    for v in (0, 1):
        comps, nets, stats = build(root, v)
        # score: fraction of pins in nets with >=2 members or a label
        conn = sum(1 for n in nets.values() for p in n['pins'] if len(n['pins']) > 1 or n['aliases'])
        tot = sum(len(n['pins']) for n in nets.values())
        print(f'variant {v}: {len(comps)} comps, {len(nets)} nets, pins connected {conn}/{tot}', file=sys.stderr)
        if best is None or conn > best[0]:
            best = (conn, v, comps, nets)
    _, v, comps, nets = best
    out = dict(variant=v,
               components={r: dict(c, units=sorted(c['units']),
                                   pins={k: list(vv) for k, vv in c['pins'].items()}) for r, c in comps.items()},
               nets={k: dict(pins=sorted(n['pins']), aliases=sorted(n['aliases']), nc=n['nc']) for k, n in nets.items()})
    path = out_path or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'netlist.json')
    json.dump(out, open(path, 'w'), indent=1, sort_keys=True)
    print('wrote', path, file=sys.stderr)
