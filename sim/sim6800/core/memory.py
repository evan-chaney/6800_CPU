"""Memory map, serial I/O stub and display latch.

Root sheet / RAM / Program ROM / serial io (SURVEY.md section 6):
* $0000-$7FFF  RAM U1 (AS6C1008, A16 = 0). ~CE1 = A15, ~OE = SRC MEM, ~WE = MEM_WE_BAR | CLOCK
  (U110): written while CLOCK is low, data and address as they stand at CLOCK rising.
* $8000-$9FFF  I/O (U70D, U93A O0), decoded on A1:A0 only by U93B:
    +0 data:    read = RX byte from U48 (also clears RX_READY, U73A, mid-step);
                write = TX byte into U49 '165 (PL asynchronous) and clears TX_EMPTY (U73B).
    +1 status:  U50 '245: bit0 RX_READY, bit1 TX_EMPTY, bits 7-2 = 0. Writes go nowhere.
    +2 display: U96 '374 write only. Reads drive nothing (pull-ups R6-R13 -> $FF).
    +3 nothing.
* $A000-$DFFF  nothing (U93A O1/O2 unconnected).
* $E000-$FFFF  Program ROM U37 (AT28C64B). ~WE on jumper J12 (pull-up): writes ignored.

ESP32 side (not on the schematic as logic; an ideal stub, same as the reference wrapper
``tools/emu6800/board6800.c``): it re-arms TX_EMPTY before the next step, and keeps RX_READY set
while bytes are queued. An empty RX read returns the last byte received (0 if none), which is
what U48 would still hold.

``layout='fpga'`` is the standalone FPGA version (fpga/): RAM only at $0000-$1FFF (8 KB) and
$7C00-$7FFF (1 KB, the monitor's stack, vectors and workspace); the rest of $0000-$7FFF drives
nothing. I/O and ROM are as on the board.
"""
from .display import Display

RAM_END = 0x8000
IO_BASE, IO_END = 0x8000, 0xA000
ROM_BASE = 0xE000


def region(addr):
    if addr < RAM_END:
        return 'ram'
    if addr < IO_END:
        return ('io_data', 'io_status', 'io_disp', 'io_none')[addr & 3]
    if addr < ROM_BASE:
        return 'none'
    return 'rom'


def region_fpga(addr):
    if addr < 0x2000 or 0x7C00 <= addr < 0x8000:
        return 'ram'
    if addr < RAM_END:
        return 'none'
    return region(addr)


class Memory:
    def __init__(self, display=None, layout='board'):
        self.layout = layout
        self.region = {'board': region, 'fpga': region_fpga}[layout]
        self.ram = bytearray(0x8000)
        self.rom = bytearray([0xFF]) * 0x2000
        self.ram_init = bytearray(0x8000)    # 1 = written or loaded
        self.rom_init = bytearray(0x2000)    # 1 = loaded (unloaded ROM reads as erased, $FF)
        self.display = display or Display()
        self.rx_queue = bytearray()
        self.rx_last = 0x00
        self.rx_ready = 0
        self.tx_empty = 1
        self.tx_log = bytearray()

    # ---- loading ------------------------------------------------------------------------
    def load(self, addr, data):
        """Load bytes into RAM or ROM (S-record loader). Anything else is an error."""
        for i, b in enumerate(data):
            a = (addr + i) & 0xFFFF
            r = self.region(a)
            if r == 'ram':
                self.ram[a] = b
                self.ram_init[a] = 1
            elif r == 'rom':
                self.rom[a - ROM_BASE] = b
                self.rom_init[a - ROM_BASE] = 1
            else:
                raise ValueError(f'load at ${a:04X}: not RAM or ROM')

    def load_rom_image(self, data):
        if len(data) != 0x2000:
            raise ValueError('ROM image must be 8 KiB')
        self.rom[:] = data
        self.rom_init[:] = b'\x01' * 0x2000

    def io_state(self):
        """Snapshot of the serial and display state (for lockstep resync)."""
        return (bytes(self.rx_queue), self.rx_last, self.rx_ready, self.tx_empty,
                bytes(self.tx_log), self.display.latch)

    def set_io_state(self, st):
        q, self.rx_last, self.rx_ready, self.tx_empty, tx, self.display.latch = st
        self.rx_queue = bytearray(q)
        self.tx_log = bytearray(tx)

    def rx_add(self, data):
        self.rx_queue += bytes(data)
        self.rx_ready = 1 if self.rx_queue else self.rx_ready

    # ---- bus side -----------------------------------------------------------------------
    def peek(self, addr):
        """Value the device drives for a read at ``addr`` with no side effects, or None if
        nothing drives the bus."""
        r = self.region(addr)
        if r == 'ram':
            return self.ram[addr]
        if r == 'rom':
            return self.rom[addr - ROM_BASE]
        if r == 'io_data':
            return self.rx_queue[0] if self.rx_queue else self.rx_last
        if r == 'io_status':
            return (self.rx_ready & 1) | ((self.tx_empty & 1) << 1)
        return None

    def peek_or_ff(self, addr):
        """As ``peek``, with undriven addresses reading $FF (for disassembly and display)."""
        v = self.peek(addr)
        return 0xFF if v is None else v

    def read_side_effects(self, addr):
        """Mid-step edge of a MEM-sourced step. Returns an event tuple or None."""
        r = self.region(addr)
        if r == 'io_data':
            if self.rx_queue:
                b = self.rx_queue.pop(0)
                self.rx_last = b
                ev = ('rx', addr, b)
            else:
                ev = None
            self.rx_ready = 1 if self.rx_queue else 0   # stub re-arms while queued
            return ev
        if r == 'ram' and not self.ram_init[addr]:
            return ('uninit', addr, self.ram[addr])
        if r == 'rom' and not self.rom_init[addr - ROM_BASE]:
            return ('uninit', addr, self.rom[addr - ROM_BASE])
        return None

    def write(self, addr, value):
        """RAM write / TX at CLOCK rising. Returns an event tuple or None.
        (Display writes are handled by ``display_write`` at the mid-step edge.)"""
        r = self.region(addr)
        value &= 0xFF
        if r == 'ram':
            self.ram[addr] = value
            self.ram_init[addr] = 1
            return None
        if r == 'io_data':
            self.tx_log.append(value)
            self.tx_empty = 1          # ideal ESP32: shifted out before the next step
            return ('tx', addr, value)
        if r == 'rom':
            return ('romw', addr, value)
        if r == 'io_disp':
            return None
        return ('nullw', addr, value)

    def display_write(self, addr, value):
        if self.region(addr) == "io_disp":
            self.display.write(value)
            return ('disp', addr, value & 0xFF)
        return None
