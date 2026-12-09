# Hardware

KiCad 10 files for the CPU board and the ROMBurner board, the libraries they share, and the
fabrication output.

```
hardware/
  cpu-board/        6800_CPU.kicad_pro, .kicad_pcb, the 28 schematic sheets, lib tables
    fabrication/    Gerbers and the JLCPCB production zip for the CPU board
  libraries/
    Project symbols.kicad_sym   Parts drawn for this board (AT28C64B, SA56-11, WeMos S2 mini, ...)
    symbols_global.kicad_sym    The generic symbols the board uses (+5V, C, 74HCT244, switches, header)
    Local Project.pretty/       Footprints for this board
    3d/                         STEP models for the footprints above
    unused-symbols/             Vendor symbols that no sheet uses today
  romburner/        The EEPROM programmer board (its own self-contained KiCad project)
    fabrication/
```

## Open the CPU board

1. Install KiCad 10 (the files are saved with 10.0; KiCad 9 can't open them).
2. Open `hardware/cpu-board/6800_CPU.kicad_pro`.
3. The project's own library tables (`sym-lib-table`, `fp-lib-table`) point at `hardware/libraries/`,
   so the `Project symbols`, `symbols_global` and `Local Project` libraries resolve on their own.

A few symbols and footprints come from KiCad's Plugin and Content Manager (their library names
start with `PCM_`: `PCM_Package_TO_SOT_SMD_AKL`, `PCM_SparkFun-Capacitor`, `PCM_Resistor_US_AKL`,
`PCM_Diode_Zener_AKL`). The schematic and PCB carry their own copies, so everything displays,
but to place or update those parts install the matching PCM packages.

The top sheet has these sub-sheets: power, ALU, interrupts, Program ROM, bus_leds, timer_circuit,
microcode, registers, RAM, serial io and debug_headers. Deeper sheets (the ALU parts, each register,
the microcode sequencer, the 7-segment display, and so on) hang off those.

## Adding a part

* **Symbol:** add it to `libraries/Project symbols.kicad_sym` (Symbol Editor, library
  `Project symbols`).
* **Footprint:** add the `.kicad_mod` to `libraries/Local Project.pretty/`; the file name is the
  footprint name.
* **3D model:** put the STEP file in `libraries/3d/` and link it from the footprint with
  `${KIPRJMOD}/../libraries/3d/<file>`.

## Fabrication output

`cpu-board/fabrication/` holds the Gerbers and `production_files/GERBER-6800_CPU.zip` that were
uploaded to JLCPCB; `romburner/fabrication/` does the same for the programmer. They are generated
from the board files: regenerate them (File > Fabrication Outputs in KiCad) whenever the PCB
changes, and commit the new set together with the change so they never drift from the board.

## Known board issues

See `sim/DISCREPANCIES.md` (D-01 onward) for the errata found by comparing the schematic with the
microcode and the simulator.

## Not in this folder

* `HEXSEG/` has the display-decoder GAL source and fuse map.
* `6800_microcode_bootrom/u6800/` has the microcode and boot ROM sources.
* `ROMBurner/` has the programmer's firmware and PC tool.
