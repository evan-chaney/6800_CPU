# ROMBurner — EEPROM programmer for the microcode and boot ROMs

A small Arduino Uno shield that programs the AT28C64B parallel EEPROMs used on the 6800
board (six microcode ROMs plus the boot ROM). It also fits the AT28C256. The Uno runs
`ROMBurner.ino`; `romburn.py` on your PC talks to it over USB serial (115200 8N1).

| File | What |
|---|---|
| `ROMBurner.ino` | Uno firmware. The pin map is in its header comment. |
| `romburn.py` | PC tool: `info`, `write`, `verify`, `read`. |
| `ROMBurner.kicad_*` | Shield schematic and PCB (KiCad). |
| `jlcpcb/` | Fabrication output for the shield. |

## One-time setup

1. Build or order the shield and plug it into an Arduino Uno R3.
2. Flash `ROMBurner.ino` to the Uno with the Arduino IDE (board: Arduino Uno).
3. On the PC: `pip install pyserial`.

## Burning a ROM

Put the EEPROM in the socket, then (replace `COM5` with your port, e.g. `/dev/ttyACM0`):

```
python3 romburn.py COM5 info                      # prints the firmware id; checks the link
python3 romburn.py COM5 write  ucode_rom0.hex     # .hex = Intel HEX, anything else = raw binary
python3 romburn.py COM5 verify ucode_rom0.hex
python3 romburn.py COM5 read   dump.bin           # read the whole chip
```

`write` reads the chip first and only reprograms the 64-byte pages that differ, then reads
everything back to check it. Re-burning a lightly edited image is quick. Options:
`--chip 28c256` (default is `28c64`, 8 KiB), `--offset N` and `--length N` for raw files,
`--no-verify`.

### Which file goes in which chip

Generated images are in `6800_microcode_bootrom/u6800/out/` (rebuild them with the commands
in that folder's README).

| Chip on the board | File |
|---|---|
| Microcode ROM 0–5 | `ucode_rom0.hex` … `ucode_rom5.hex` (or the `.bin` of the same name) |
| Program ROM at `$E000` | `boot.hex` (or `boot.bin`) |

Burn all six microcode ROMs from the same build; mixing images from different builds will
misbehave in confusing ways. Label the chips by number.

## Troubleshooting

* `no ROMBurner firmware answered`: wrong port, firmware not flashed, or the Uno was still
  resetting (it resets when the port opens). Try again.
* `verify` fails right after `write`: the chip probably has software data protection
  enabled (not the factory default), or is not an AT28C64B/AT28C256.
