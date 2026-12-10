# 6800 discrete CPU - microcode, boot ROM and simulators

All tools are plain Python 3, no packages needed.

| File | What it does |
|---|---|
| `ucode_gen.py` | Microcode generator. Writes `out/ucode_rom0..5.bin/.hex` (one per AT28C64B) and `out/ucode_listing.txt`. Bit positions come from the CTRL Signal Registry sheet (48 bits, 6 ROMs). Board details are switches in `CFG`; since 2026-12-05 they describe the board as drawn (MAR readback via the mux, PC load byte select, shift carry tap, shift V from the stored C, DAA carry, interrupt sample vs I flag; see `sim/DISCREPANCIES.md`). `LEGACY_CFG` gives the images from before. |
| `m6800.py` | 197-opcode table shared by everything. |
| `usim.py` | Microstep simulator. Runs the ROM images byte for byte (mid-step latch commits, counters and '299 on the step boundary, INT_TAKING retimed). Follows the same `CFG` switches. The schematic-level model with two-phase timing, bus checks and lockstep against a reference emulator is `sim/` at the repo root. |
| `ref6800.py` | Instruction-level reference 6800 (golden model). |
| `equiv.py` | Random equivalence test: every opcode, random registers/memory, microcode vs reference. |
| `asm6800.py` | Two-pass assembler. Motorola syntax, `INCLUDE`, `-D NAME=value`, `LBxx` long branches. Outputs ROM-window binary, Intel HEX, S19, listing, symbols. |
| `boot.asm` | Boot ROM: POST, then serial monitor with S-record loader. |
| `build_rom.py` | Generates `posttab.inc` (branch masks + 290 ALU known-answer vectors computed by `ref6800`) and assembles `out/boot.bin/.hex`. |
| `system.py` | Whole machine: memory map, display, mock ESP32. `python3 system.py micro <rom>` boots the ROM on the microcode. |
| `test_prog.asm` | Small program for testing `L` / `G` / `R` / `C`. |

Regenerate everything:
```
python3 ucode_gen.py && python3 equiv.py 200 && python3 build_rom.py
python3 asm6800.py boot.asm -o /tmp/boot_sim.bin -D RAMEND=0x0800   # short RAM test for simulation
python3 system.py micro /tmp/boot_sim.bin
```

## Burning
(Programmer and step-by-step: `../../ROMBurner/README.md`.)
* The images in `out/` changed on 2026-12-05 (microcode workarounds for the board as drawn). Burn all six microcode ROMs together; the program ROM `boot.hex` did not change.
* `out/ucode_romN.hex` -> microcode ROM N (8 KB each, address = block<<5 | step).
* `out/boot.hex` -> program ROM (AT28C64B at $E000; file offset 0 = $E000).

## POST (display shows the stage; failure shows En and stops)
| Stage | Test |
|---|---|
| 01 | Registers, immediate ops, 16-bit INX/DEX incl. 16-bit Z, LDS/TSX/TXS (no RAM) |
| 02 | RAM: walking 1/0, address lines, 4-pass march $0000-RAMEND (no stack) |
| 03 | Stack: PSH/PUL, DES/INS, TSX |
| 04 | All 15 branches x 16 NZVC patterns |
| 05 | 290 ALU known-answer vectors (flags included; DAA V masked) |
| 06 | DIR/EXT/IDX, index carry into high byte, RMW on memory, 16-bit loads/stores across a page, page-crossing branches |
| 07 | JSR ext/idx, BSR, stacked return addresses |
| 08 | SWI/RTI through the RAM vector, stacked PC/CC, I set in handler |
| 09 | ESP32 link: ENQ -> ACK (not fatal) |
| 0A | IRQ via ESP32 (shows EA on failure, monitor still starts) |
| FF | Monitor running |

At ~1 MHz the POST takes about 6.2 s, almost all of it the RAM march.
On the fail path the ROM also sends `POST FAIL En` on the serial port (best effort).

## ESP32 bridge protocol
* `$05` ENQ from CPU -> reply `$06` ACK
* `$07` BEL from CPU -> pull IRQ~ low; `$11` DC1 -> release IRQ~
* Everything else is terminal text. Line ends CR (LF ignored).
* Serial: $8000 data, $8001 status (bit0 RX ready, bit1 TX empty).

## Monitor
(Full reference: `../../MONITOR.md`.)
`L` S19 load (`.` per record, `?` bad record, then error count and S9 start; the hex display shows each record's high address byte, `EE` after a bad record, `FF` when done),
`G aaaa` call (RTS returns; `G` + Enter uses the S9 address), `M aaaa` examine/deposit
(hh stores, space skips, Enter ends), `D aaaa` dump 128 bytes, `R` registers from the
last SWI/NMI break, `C` continue after a break (registers editable at $7FA8-$7FAE),
`?` help. RAM vectors at $7F80 (IRQ), $7F82 (SWI), $7F84 (NMI) can be redirected by
user programs. Programs started with G get SP = $7EFF; $7F00-$7FFF belongs to the monitor.
