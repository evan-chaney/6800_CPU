def term_bits(d, E, P):
    """floor(2**(P+E) / d), using only shift, add and subtract."""
    count = P + E                  # number of quotient bits to generate
    if count < 0:
        return 0
    if d == 1:                     # special case: just a single bit
        return 1 << count
    r = 1
    bits = bytearray(b"0")
    for _ in range(count):
        r <<= 1
        if r >= d:
            r -= d
            bits.append(49)        # "1"
        else:
            bits.append(48)        # "0"
    return int(bits, 2)

def pi_digits(digits, guard=64):
    # about 3.33 bits per digit: (n<<2) minus (n>>1) = 3.5n, slightly generous
    P = (digits << 2) - (digits >> 1) + guard
    total = 0
    d4, d10 = 1, 1                 # 4n+1 and 10n+1
    base = 0                       # -10n
    n_odd = False
    while P + base + 2 >= 0:
        rows = (                   # (d, E, sign)
            (d4,      base - 1, -1),
            (d4 + 2,  base - 6, -1),
            (d10,     base + 2,  1),
            (d10 + 2, base,     -1),
            (d10 + 4, base - 4, -1),
            (d10 + 6, base - 4, -1),
            (d10 + 8, base - 6,  1),
        )
        for d, E, sign in rows:
            t = term_bits(d, E, P)
            if (sign < 0) != n_odd:
                total -= t
            else:
                total += t
        d4 += 4
        d10 += 10
        base -= 10
        n_odd = not n_odd

    # binary to decimal: 10x = (x<<3) + (x<<1)
    mask = (1 << P) - 1
    out = [str(total >> P), "."]
    frac = total & mask
    for _ in range(digits):
        frac = (frac << 3) + (frac << 1)
        out.append(str(frac >> P))
        frac &= mask
    return "".join(out)

if __name__ == "__main__":
    print(pi_digits(1000))
