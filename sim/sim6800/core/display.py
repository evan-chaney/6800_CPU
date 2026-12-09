"""Hex display: J13 raw byte and the two 7-segment digits through the hexseg GALs.

Board (sheet /serial io/7seg_display):
* U96 '374 latches the byte written to $8002 (+4n); J13 pins 2-9 carry bits 0-7.
* U107 (inputs pins 2-5 = latch bits 0-3) drives LED1; U108 (bits 4-7) drives LED2.
  Both are ATF16V8B, programmed from HEXSEG/hexseg.jed.
* GAL output pin -> resistor -> SA56-11 pin (netlist):
    U107: 12-R79-5, 13-R80-10, 14-R81-9, 15-R82-1, 16-R83-2, 17-R84-4, 18-R85-6, 19-R86-7
    U108: 12-R87-5, 13-R88-10, 14-R89-9, 15-R90-1, 16-R91-2, 17-R92-4, 18-R93-6, 19-R94-7
* SA56-11 (common anode; pins 3/8 = anode) segment pinout from the Kingbright datasheet
  (the schematic symbol only numbers its pins): 1 e, 2 d, 4 c, 5 DP, 6 b, 7 a, 9 f, 10 g.
  A segment lights when its GAL pin drives low; a pin that is not an output (high-Z) is dark.

The segment logic is evaluated from the JEDEC fuse map (no hand-copied font). Rev 01 of the PLD
had its pins in the wrong order for this wiring (D-15); rev 02 (2026-12-05) matches it.
"""
import re

from .. import paths

GAL_PIN_TO_LED_PIN = {12: 5, 13: 10, 14: 9, 15: 1, 16: 2, 17: 4, 18: 6, 19: 7}
LED_PIN_TO_SEGMENT = {1: 'e', 2: 'd', 4: 'c', 5: 'dp', 6: 'b', 7: 'a', 9: 'f', 10: 'g'}
SEGMENTS = ('a', 'b', 'c', 'd', 'e', 'f', 'g', 'dp')

# GAL16V8 simple mode: input pin -> true column (complement = column + 1).
# Pins 6-9 are tied to GND on this board. Other column pairs carry pins 1/11 or output
# feedback, which this fuse map never uses (checked at evaluation time).
_SIMPLE_INPUT_COLUMNS = {2: 0, 3: 4, 4: 8, 5: 12, 6: 16, 7: 20, 8: 24, 9: 28}


def parse_jedec(path=paths.HEXSEG_JED):
    """Return the fuse list (index -> 0/1) from a JEDEC file."""
    text = open(path, encoding='latin-1').read()
    body = text[text.index('\x02') + 1:] if '\x02' in text else text
    m = re.search(r'\*QF(\d+)', body)
    n = int(m.group(1))
    m = re.search(r'\*F([01])', body)
    fuses = [int(m.group(1)) if m else 0] * n
    for m in re.finditer(r'\*L(\d+)\s+([01\s]+)', body):
        addr = int(m.group(1))
        for i, ch in enumerate(re.sub(r'\s', '', m.group(2))):
            fuses[addr + i] = int(ch)
    return fuses


class Gal16V8:
    """GAL16V8 in simple mode (SYN = 1, AC0 = 0), as the fuse map selects.

    Fuse layout (JEDEC, 0 = connected): rows of 32 for OLMCs pin 19 (fuses 0-255) down to
    pin 12 (1792-2047); XOR 2048-2055 (pin 19..12); AC1 2120-2127; PTD 2128-2191; SYN 2192;
    AC0 2193.
    """

    def __init__(self, fuses):
        if len(fuses) != 2194:
            raise ValueError('not a GAL16V8 fuse map')
        if not (fuses[2192] == 1 and fuses[2193] == 0):
            raise NotImplementedError('only GAL16V8 simple mode is modeled')
        self.f = fuses

    def outputs(self, pins):
        """pins: {input pin: 0/1}. Returns {output pin 12..19: 0, 1 or None (high-Z)}."""
        cols = {}
        for pin, col in _SIMPLE_INPUT_COLUMNS.items():
            v = pins.get(pin, 0)
            cols[col], cols[col + 1] = v, 1 - v
        out = {}
        for k, pin in enumerate(range(19, 11, -1)):
            if self.f[2120 + k]:            # AC1 = 1: pin is an input, output off
                out[pin] = None
                continue
            acc = 0
            for row in range(8):
                r = k * 8 + row
                if not self.f[2128 + r]:    # product term disabled
                    continue
                fuse = self.f[r * 32:(r + 1) * 32]
                if any(fuse[2 * j] == 0 and fuse[2 * j + 1] == 0 for j in range(16)):
                    continue                # contains x & !x: always false
                term = 1
                for c in range(32):
                    if fuse[c] == 0:
                        if c not in cols:
                            raise NotImplementedError(f'pin {pin}: column {c} not modeled')
                        term &= cols[c]
                acc |= term
            xor = self.f[2048 + k]
            out[pin] = acc if xor else 1 - acc   # XOR = 0: active-low output
        return out


class Display:
    """Display latch U96 plus both digits."""

    def __init__(self, jedec_path=paths.HEXSEG_JED):
        self.gal = Gal16V8(parse_jedec(jedec_path))
        self.latch = None          # '374 contents; None until first written (power-up unknown)
        self.history = []          # values written, consecutive repeats dropped

    def write(self, value):
        self.latch = value & 0xFF
        if not self.history or self.history[-1] != self.latch:
            self.history.append(self.latch)

    @property
    def j13(self):
        """J13 pins 2-9 = latch bits 0-7 (None before the first write)."""
        return self.latch

    def digit(self, nibble):
        """Set of lit segment names for one digit given its 4-bit GAL input."""
        pins = {2 + i: (nibble >> i) & 1 for i in range(4)}
        levels = self.gal.outputs(pins)
        lit = set()
        for gal_pin, led_pin in GAL_PIN_TO_LED_PIN.items():
            if levels[gal_pin] == 0:
                lit.add(LED_PIN_TO_SEGMENT[led_pin])
        return lit

    def digits(self):
        """{'LED1': segments (low nibble, U107), 'LED2': segments (high nibble, U108)}."""
        if self.latch is None:
            return {'LED1': None, 'LED2': None}
        return {'LED1': self.digit(self.latch & 0xF), 'LED2': self.digit(self.latch >> 4)}


def render_digit(lit):
    """Three text rows for one digit given its lit segments (None = never written)."""
    if lit is None:
        lit = set()
    on = lambda seg, ch: ch if seg in lit else ' '
    return [' ' + on('a', '_') + ' ',
            on('f', '|') + on('g', '_') + on('b', '|'),
            on('e', '|') + on('d', '_') + on('c', '|') + on('dp', '.')]


def render(display):
    """The two digits in reading order (LED2 = high nibble on the left, LED1 = low nibble on
    the right), upright. On the PCB both digits sit upside down under the silkscreen (D-16),
    so this is the view with the board turned to read them."""
    d = display.digits()
    left, right = render_digit(d['LED2']), render_digit(d['LED1'])
    return [f'{l:4s} {r}' for l, r in zip(left, right)]
