#!/usr/bin/env python3
"""
romburn.py - host tool for the ROMBurner Arduino firmware (ROMBurner.ino).

    pip install pyserial

    romburn.py COM5 info
    romburn.py COM5 write  microcode_rom0.bin
    romburn.py COM5 write  microcode_rom0.hex           # Intel HEX, by extension
    romburn.py COM5 verify microcode_rom0.bin
    romburn.py COM5 read   dump.bin [--chip 28c64]

Options:
    --chip {28c64,28c256}   sets the size used for range checks and for `read`
                            (default 28c64, 8 KiB)
    --offset N              start address for raw .bin files (default 0)
    --length N              bytes to read (default: whole chip)
    --no-verify             skip the final read-back after `write`

`write` first reads the target range and only programs 64-byte pages whose
contents differ, so re-burning a slightly edited microcode image is quick and
doesn't use up write cycles.  For Intel HEX input the range from the lowest to
the highest address in the file is written, and gaps inside it become 0xFF.

The Uno resets when the port is opened, hence the short delay before the
handshake.
"""
import argparse
import struct
import sys
import time

import serial

CHIPS = {"28c64": 0x2000, "28c256": 0x8000}
PAGE = 64
BAUD = 115200
FW_ID = b"ROMBURN 1"


def open_port(port, reset_delay):
    # One timeout for everything, long enough for a full 8 KiB read block.
    # Don't change ser.timeout later: on Windows that reconfigures the port,
    # which drops received bytes and sends junk the firmware sees as commands.
    ser = serial.serial_for_url(port, baudrate=BAUD, timeout=4)
    time.sleep(reset_delay)
    ser.reset_input_buffer()
    for _ in range(3):
        ser.write(b"I")
        if ser.readline().strip() == FW_ID:
            return ser
        ser.reset_input_buffer()
    raise SystemExit(f"no ROMBurner firmware answered on {port}")


def read_block(ser, addr, n):
    out = bytearray()
    while n:
        k = min(n, 0x2000)
        ser.write(b"R" + struct.pack("<HH", addr, k))
        line = ser.readline().strip()
        if line != b"OK":
            raise IOError(f"read @{addr:04X} failed: {line.decode(errors='replace')!r}")
        data = ser.read(k)
        if len(data) != k:
            raise IOError(f"read @{addr:04X}: got {len(data)} of {k} bytes")
        out += data
        addr += k
        n -= k
    return bytes(out)


def write_chunk(ser, addr, chunk):
    ser.write(b"W" + struct.pack("<HB", addr, len(chunk)) + chunk)
    line = ser.readline().strip()
    if line != b"OK":
        raise IOError(f"write @{addr:04X} failed: {line.decode(errors='replace')!r}")


def parse_ihex(text):
    mem, base = {}, 0
    for ln, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise ValueError(f"line {ln}: not an Intel HEX record")
        raw = bytes.fromhex(line[1:])
        if sum(raw) & 0xFF:
            raise ValueError(f"line {ln}: bad checksum")
        n, a, t = raw[0], (raw[1] << 8) | raw[2], raw[3]
        data = raw[4:4 + n]
        if t == 0:
            for i, b in enumerate(data):
                mem[base + a + i] = b
        elif t == 1:
            break
        elif t == 2:
            base = ((data[0] << 8) | data[1]) << 4
        elif t == 4:
            base = ((data[0] << 8) | data[1]) << 16
    if not mem:
        raise ValueError("no data records")
    lo, hi = min(mem), max(mem) + 1
    img = bytearray([0xFF]) * (hi - lo)
    for k, v in mem.items():
        img[k - lo] = v
    return lo, bytes(img)


def load_image(path, offset):
    if path.lower().endswith((".hex", ".ihx", ".ihex")):
        with open(path) as f:
            return parse_ihex(f.read())
    with open(path, "rb") as f:
        return offset, f.read()


def check_range(start, n, size):
    if n == 0:
        raise SystemExit("nothing to do: empty image")
    if start + n > size:
        raise SystemExit(f"range {start:#06x}..{start + n - 1:#06x} does not fit "
                         f"in the selected chip ({size:#x} bytes); use --chip")


def cmd_write(ser, args, size):
    start, data = load_image(args.file, args.offset)
    check_range(start, len(data), size)
    current = read_block(ser, start, len(data))
    written = skipped = 0
    pos = 0
    while pos < len(data):
        addr = start + pos
        n = min(PAGE - addr % PAGE, len(data) - pos)
        chunk = data[pos:pos + n]
        if current[pos:pos + n] == chunk:
            skipped += 1
        else:
            write_chunk(ser, addr, chunk)
            written += 1
        pos += n
    print(f"{len(data)} bytes @ {start:#06x}: {written} pages programmed, {skipped} unchanged")
    if not args.no_verify:
        do_verify(ser, start, data)


def do_verify(ser, start, data):
    got = read_block(ser, start, len(data))
    if got == data:
        print("verify OK")
        return
    bad = [i for i in range(len(data)) if got[i] != data[i]]
    i = bad[0]
    raise SystemExit(f"verify FAILED: {len(bad)} bytes differ, first at "
                     f"{start + i:#06x} (read {got[i]:02X}, expected {data[i]:02X})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("port")
    ap.add_argument("command", choices=["info", "read", "write", "verify"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--chip", choices=CHIPS, default="28c64")
    ap.add_argument("--offset", type=lambda s: int(s, 0), default=0)
    ap.add_argument("--length", type=lambda s: int(s, 0))
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--reset-delay", type=float, default=2.0)
    args = ap.parse_args()
    size = CHIPS[args.chip]
    if args.command != "info" and not args.file:
        ap.error(f"{args.command} needs a file")

    ser = open_port(args.port, args.reset_delay)
    try:
        if args.command == "info":
            print("ROMBurner firmware OK")
        elif args.command == "read":
            n = args.length if args.length is not None else size - args.offset
            check_range(args.offset, n, size)
            data = read_block(ser, args.offset, n)
            with open(args.file, "wb") as f:
                f.write(data)
            print(f"read {len(data)} bytes @ {args.offset:#06x} -> {args.file}")
        elif args.command == "write":
            cmd_write(ser, args, size)
        elif args.command == "verify":
            start, data = load_image(args.file, args.offset)
            check_range(start, len(data), size)
            do_verify(ser, start, data)
    except IOError as e:
        raise SystemExit(str(e))
    finally:
        ser.close()


if __name__ == "__main__":
    main()
