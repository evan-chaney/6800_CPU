# Discrete-logic 6800

A Motorola 6800-compatible computer built from 74HCT logic, with a microcoded CPU: six
EEPROMs hold the microcode, a boot ROM holds a power-on self-test and a serial monitor, and
an ESP32 board bridges the serial port to a web page. This repo has the KiCad design, the
microcode and boot ROM sources, the firmware for the bridge, a cycle-level simulator, and
the tools around them.

## Start here

| I want to… | Go to |
|---|---|
| Use the monitor (load and run a program) | `MONITOR.md` |
| Run or write a program | `examples/README.md` |
| Simulate the board on a PC and check it against a reference 6800 | `sim/README.md` |
| Rebuild the microcode and boot ROM, run the POST in a simulator | `6800_microcode_bootrom/u6800/README.md` |
| Burn the ROMs | `ROMBurner/README.md` |
| Program the display GALs | `HEXSEG/README.md` |
| Flash the ESP32 Wi-Fi bridge and use the web terminal | `cpu6800-bridge/README.md` |
| Build the reference emulator and assembler the tests use | `tools/README.md` |
| Look at or edit the hardware | open `6800_CPU.kicad_pro` in KiCad |

## Quick tries

Simulate (needs Python 3.8+, pytest, a C compiler, git and network access once):

```
tools/setup.sh                              # builds the reference emulator
cd sim && pytest                            # unit tests and every test program, in lockstep
bin/sim6800 run programs/alu_flags.asm      # run one program
```

Rebuild the microcode and boot ROM (plain Python 3):

```
cd 6800_microcode_bootrom/u6800
python3 ucode_gen.py && python3 build_rom.py   # writes out/ucode_rom0..5.* and out/boot.*
```

Assemble a program for the monitor:

```
python3 6800_microcode_bootrom/u6800/asm6800.py examples/1_count.asm -S 1_count.s19
```

## Bringing up a board

1. Build and populate the PCB (`jlcpcb/` has the fabrication files).
2. Burn the six microcode ROMs and the boot ROM (`ROMBurner/README.md`), and program the two
   display GALs (`HEXSEG/README.md`).
3. Flash the ESP32 bridge (`cpu6800-bridge/README.md`), or connect to the serial port
   another way.
4. Reset the board. The display steps through the POST stages and ends on `FF`; the terminal
   shows the monitor prompt. Then follow `MONITOR.md`.

## What's in the repo

| Path | Contents |
|---|---|
| `6800_CPU.kicad_pro`, `*.kicad_sch`, `6800_CPU.kicad_pcb` | The board. The top sheet has sub-sheets for power, ALU, registers, interrupts, microcode, RAM, program ROM, serial I/O, timer, bus LEDs and debug headers. |
| `*.kicad_sym`, `*.kicad_mod`, `*.step`, `*.stp` | Symbols, footprints and 3D models for the parts used. |
| `jlcpcb/` | Gerbers and production files for the main board. |
| `6800_microcode_bootrom/u6800/` | Microcode generator, 6800 assembler, boot ROM source, reference model and simulator, and the generated ROM images in `out/`. |
| `boot.asm` | A copy of the boot ROM source (`6800_microcode_bootrom/u6800/boot.asm` is the one the build uses). |
| `sim/` | Schematic-level microstep simulator and lockstep test harness. |
| `tools/` | Script that builds the reference emulator and Fuzix assembler. |
| `cpu6800-bridge/` | ESP32-S2 firmware and web page for the serial bridge. |
| `ROMBurner/` | Arduino-based EEPROM programmer (hardware, firmware, PC tool). |
| `HEXSEG/` | Source and fuse map for the display decoder GALs. |
| `examples/` | Demo programs. |
| `6800_CPU.zip` | Archive of a KiCad project snapshot; not needed to use the repo. |

## License

GPL v3; see `LICENSE`.
