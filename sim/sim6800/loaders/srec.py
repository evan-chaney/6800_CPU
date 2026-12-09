"""Motorola S-record reader (S0/S1/S5/S9; S2/S3/S7/S8 refused: the board is 16-bit)."""


class SRecError(ValueError):
    pass


def parse_srec(text):
    """Return (segments, start) where segments is a list of (address, bytes)."""
    segs, start = [], None
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith('S') or len(line) < 4:
            raise SRecError(f'line {n}: not an S-record')
        t = line[1]
        try:
            body = bytes.fromhex(line[2:])
        except ValueError:
            raise SRecError(f'line {n}: bad hex') from None
        if body[0] != len(body) - 1:
            raise SRecError(f'line {n}: length mismatch')
        if (sum(body) & 0xFF) != 0xFF:
            raise SRecError(f'line {n}: checksum')
        if t == '1' and len(body) < 4 or t == '9' and len(body) < 3:
            raise SRecError(f'line {n}: record too short for S{t}')
        if t == '1':
            segs.append((body[1] << 8 | body[2], body[3:-1]))
        elif t == '9':
            start = body[1] << 8 | body[2]
        elif t in '05':
            continue
        else:
            raise SRecError(f'line {n}: S{t} records are not supported (16-bit addresses only)')
    return segs, start


def load_srec_file(path):
    with open(path) as f:
        return parse_srec(f.read())


def to_srec(mem, start=0):
    """S1/S9 text for {address: byte} (used for programs assembled in-process)."""
    out = []

    def rec(t, addr, data):
        body = [len(data) + 3, addr >> 8, addr & 0xFF] + list(data)
        return f'S{t}' + ''.join(f'{b:02X}' for b in body) + f'{~sum(body) & 0xFF:02X}'
    addrs = sorted(mem)
    i = 0
    while i < len(addrs):
        a0 = addrs[i]
        data = [mem[a0]]
        i += 1
        while i < len(addrs) and addrs[i] == a0 + len(data) and len(data) < 16:
            data.append(mem[addrs[i]])
            i += 1
        out.append(rec(1, a0, data))
    out.append(rec(9, start or 0, []))
    return '\n'.join(out) + '\n'
