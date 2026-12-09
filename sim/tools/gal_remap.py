#!/usr/bin/env python3
"""Move GAL16V8 (simple mode) output macrocells to other pins in a JEDEC file.

Used for D-15 (sim/DISCREPANCIES.md): HEXSEG/hexseg.jed was compiled with !sa..!sg on pins
12..18, but the board wires pins 19..13 to segments a..g (pin 12 = DP). Moving each OLMC's
eight product-term rows together with its XOR, AC1 and PTD fuses keeps the logic CUPL compiled
and verified, bit for bit, only on other pins. Product terms use only the input columns of
pins 2-5, which do not depend on the OLMC, so nothing else changes.

    python3 sim/tools/gal_remap.py IN.jed OUT.jed 12:19 13:18 14:17 15:16 16:15 17:14 18:13 19:12

Each OLD:NEW moves the macrocell at pin OLD to pin NEW (a permutation of 12..19).
"""
import re
import sys

N = 2194                       # GAL16V8 fuses
XOR, AC1, PTD = 2048, 2120, 2128


def k(pin):                    # OLMC index: pin 19 -> 0 ... pin 12 -> 7
    return 19 - pin


def read(path):
    text = open(path, encoding='latin-1').read()
    stx, etx = text.index('\x02'), text.index('\x03')
    body = text[stx + 1:etx]
    default = int(re.search(r'\*F([01])', body).group(1))
    fuses = [default] * N
    for m in re.finditer(r'\*L(\d+)\s+([01\s]+)', body):
        a = int(m.group(1))
        for i, ch in enumerate(re.sub(r'\s', '', m.group(2))):
            fuses[a + i] = int(ch)
    return text[:stx], fuses


def remap(fuses, moves):
    if sorted(moves) != list(range(12, 20)) or sorted(moves.values()) != list(range(12, 20)):
        raise ValueError('moves must be a permutation of pins 12..19')
    if not (fuses[2192] == 1 and fuses[2193] == 0):
        raise ValueError('not simple mode (SYN=1, AC0=0)')
    out = list(fuses)
    for old, new in moves.items():
        ko, kn = k(old), k(new)
        out[kn * 256:(kn + 1) * 256] = fuses[ko * 256:(ko + 1) * 256]
        out[XOR + kn] = fuses[XOR + ko]
        out[AC1 + kn] = fuses[AC1 + ko]
        out[PTD + kn * 8:PTD + (kn + 1) * 8] = fuses[PTD + ko * 8:PTD + (ko + 1) * 8]
    return out


def checksum(fuses):
    by = bytearray((len(fuses) + 7) // 8)
    for i, b in enumerate(fuses):
        if b:
            by[i // 8] |= 1 << (i % 8)
    return sum(by) & 0xFFFF


def write(path, fuses, header_lines):
    """JEDEC in CUPL's layout (F0, rows that are not all 0, 32-bit lines), LF line ends; the
    transmission checksum is over the bytes as written, STX to ETX."""
    lines = ['\x02'] + header_lines + ['*QP20 ', f'*QF{N} ', '*G0 ', '*F0 ']
    for r in range(64):
        row = fuses[r * 32:(r + 1) * 32]
        if any(row):
            lines.append(f'*L{r * 32:05d} ' + ''.join(map(str, row)))
    for a in range(2048, N, 32):
        chunk = fuses[a:min(a + 32, N)]
        if any(chunk):
            lines.append(f'*L{a:05d} ' + ''.join(map(str, chunk)))
    lines.append(f'*C{checksum(fuses):04X}')
    text = '\n'.join(lines) + '\n*\x03'
    xmit = sum(text.encode('latin-1')) & 0xFFFF
    with open(path, 'w', encoding='latin-1', newline='') as f:
        f.write(text + f'{xmit:04X}')


def main(argv):
    src, dst, *pairs = argv
    moves = {int(a): int(b) for a, b in (p.split(':') for p in pairs)}
    _, fuses = read(src)
    new = remap(fuses, moves)
    text = open(src, encoding='latin-1').read()
    hdr = text[text.index('\x02') + 1:text.index('*QP')].strip('\n').split('\n')
    hdr = [h for h in hdr if h.strip()]
    hdr.append(f'Remapped by sim/tools/gal_remap.py: ' +
               ' '.join(f'{a}->{b}' for a, b in sorted(moves.items())))
    write(dst, new, hdr)
    print(f'{dst}: fuse checksum {checksum(new):04X}')


if __name__ == '__main__':
    main(sys.argv[1:])
