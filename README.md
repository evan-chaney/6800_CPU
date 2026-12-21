# A 6800 CPU from discrete logic

A Motorola 6800-compatible computer built from 74HCT parts, with a microcode ROM sequencer,
a boot ROM and monitor, an ESP32 serial/Wi-Fi bridge, and the tools around it: a
cycle-accurate-enough Python simulator checked instruction by instruction against a reference
emulator, a browser version of that simulator, and a Verilog port for an FPGA board.

> **No warranty, bench use only.** This is a hobby hardware design and research project, shared
> as is under the GPLv3 (see `LICENSE`). The schematics, PCB, microcode, firmware and tools have
> not been reviewed for safety, EMC or production use, and the board has known errata (listed in
> `sim/DISCREPANCIES.md`). Check everything yourself before you order boards, burn ROMs or power
> anything, and do not use any of it where failure could cause harm or loss. The ESP32 bridge
> firmware has no authentication: use it only on a private, trusted network.

## Start here

| I want to… | Go to |
|---|---|
| Load and run a program with the monitor | `MONITOR.md`, `examples/README.md` |
| Simulate the board on a PC, checked against a reference 6800 | `sim/README.md` |
| Try the simulator in a browser, no install | https://evan-chaney.github.io/6800_CPU/ (build and details: `web/README.md`) |
| Run the design on an FPGA board | `fpga/README.md` |
| Rebuild the microcode and boot ROM | `6800_microcode_bootrom/u6800/README.md` |
| Burn the ROMs, program the display GALs | `ROMBurner/README.md`, `HEXSEG/README.md` |
| Flash the ESP32 bridge | `cpu6800-bridge/README.md` |
| Edit the hardware | `hardware/README.md`; open `hardware/cpu-board/6800_CPU.kicad_pro` in KiCad 10 |

Bringing up a board, in order: build the PCB (`hardware/cpu-board/fabrication/`), burn the six microcode ROMs and the
boot ROM, program the two display GALs, flash the bridge, then reset. The display steps through
the POST stages and ends on `FF`, and the terminal shows the monitor prompt.

## What is where

| Path | What |
|---|---|
| `hardware/` | KiCad 10 project for the CPU board, the shared symbol, footprint and 3D libraries, the ROMBurner board, and fabrication files (`hardware/README.md`) |
| `6800_microcode_bootrom/u6800/` | Microcode generator (`ucode_gen.py`), ROM images (`out/`), assembler, boot ROM and monitor (`boot.asm`) |
| `HEXSEG/` | CUPL source and JEDEC file for the two-digit hex display GAL (`HEXSEG/README.md`) |
| `ROMBurner/` | Arduino sketch and PC tool for the EEPROM programmer (`ROMBurner/README.md`); its board is in `hardware/romburner/` |
| `cpu6800-bridge/` | ESP32-S2 firmware: Wi-Fi terminal, S-record upload, machine-state dashboard |
| `sim/` | `sim6800`, the microstep simulator and lockstep harness (start with `sim/README.md`) |
| `web/` | The simulator in a browser through Pyodide: [live site](https://evan-chaney.github.io/6800_CPU/), docs in `web/README.md` |
| `fpga/` | Verilog port for the EP4CE6E22C8N dev board (`fpga/README.md`) |
| `tools/` | Builds the reference emulator from the Fuzix Compiler Kit (`tools/README.md`) |
| `examples/` | Small programs (`.asm` and `.s19`; see `examples/README.md`) |

## Try it

```
tools/setup.sh                  # once: builds the reference emulator (needs git, a C compiler)
cd sim && python3 -m pytest     # unit tests plus every program in lockstep against the reference
python3 web/build.py            # builds the browser simulator into web/dist
```

`make help` lists the common tasks (`make setup`, `make test`, `make rom`, `make web`, and the
web, FPGA and bridge tests). Python test packages: `make deps`.

## Licence

GPLv3 (`LICENSE`). The reference emulator is not part of this repository: `tools/setup.sh`
fetches the Fuzix Compiler Kit and Fuzix Bintools at pinned commits, under their own licences.
Manufacturer 3D models and library parts in the KiCad project stay under their makers' terms.
`cpu6800-bridge/web/vendor/` holds xterm.js (MIT, see its `LICENSE-xterm.txt`).
