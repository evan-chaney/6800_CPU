# sim6800 — microstep simulator of the discrete 6800 board

A Python model of the 74HCT 6800 board **as drawn in the KiCad schematics**, one microstep at a
time, driven by the burned microcode images. A lockstep harness runs it against the Fuzix
Compiler Kit's 6800 emulator and stops at the first instruction where they disagree.

| Doc | What |
|---|---|
| `SURVEY.md` | Phase 0 survey: ROM generation, control-word map, sequencer, datapath, reset/interrupts, memory map, GALs |
| `DISCREPANCIES.md` | Where the schematic, the microcode script and the old `usim.py` disagree (D-01…D-16), with fix-path verdicts |
| `REPORT.md` | Generated lockstep results: per program, per opcode, ROM hashes |
| `../tools/README.md`, `../tools/emu6800/PATCHES.md` | Reference emulator and assembler toolchain |

## Quick start

```
tools/setup.sh                 # once: builds tools/build/bin/board6800 (+ as6800 for a test)
cd sim
pytest                         # all unit tests + every program in programs/ in lockstep
bin/sim6800 compare programs/alu_flags.asm
python3 -m sim6800.harness.report   # regenerate REPORT.md
```

Needs Python 3.8+ and pytest. The core (`sim6800/core`, `sim6800/loaders`) is standard library
only and does no subprocess or file-system work beyond reading the ROM/JEDEC files, so it can be
imported under Pyodide later. `ref/` and `harness/` call the reference emulator and are CLI-only.

## CLI

```
bin/sim6800 run     PROG [-n N] [--trace]            run; prints state, display and TX output
bin/sim6800 step    PROG [-n N] [--json]             one line (or StepRecord JSON) per microstep
bin/sim6800 break   PROG ADDR|LABEL...               run until PC reaches an address or label
bin/sim6800 compare PROG [--resync]                  lockstep against board6800
```

`PROG` is an `asm6800` source (`.asm`, assembled in-process with the repo's assembler) or an
S-record file (`.s19`, with a `.sym` beside it if you have one). Common options:

| Option | Effect |
|---|---|
| `--board-reset` | Run the reset microcode as drawn. Default is an **ideal reset** (PC from `$FFFE`, I set), because the reset sequence stops on D-14/D-01 |
| `--lenient` | Bus contention, floating bus and the D-01 loop become warnings instead of errors (floating reads `$FF`) |
| `--ucode DIR` | Use other `ucode_rom0..5.bin` images, e.g. a microcode prototype |
| `--rx TEXT` | Bytes the ESP32 stub delivers on `$8000` |
| `--resync` | (`compare`) after a divergence, copy the reference state into the simulator and keep going, listing every failing instruction |

Exit codes: 0 = full match / ran cleanly, 1 = divergence or simulator fault, 2 = usage or setup
error.

A divergence report gives the instruction (disassembly and source line), expected vs actual
PC/A/B/X/SP/CCR and memory writes, and the microstep trace: ROM address, block.step, raw
control word, bus value in each half, bus driver, registers after the step and the asserted
signal names.

## Model

* **Microcode** comes from the six ROM images; bit names, positions and polarity are imported
  from `ucode_gen.SIGNALS` (never copied). Field decoding (bus source/destination, MAR mux,
  B-mux, CCR mux, shifter) follows the schematic and lives in `core/microcode.py`.
* **One microstep = one CLOCK period** in three parts (`core/machine.py` docstring has the
  refdes list): phase A (CLOCK high) drives the bus and the combinational ALU; the mid-step edge
  latches A, B, TEMP, IR, R, MAR, CCR, EA_CARRY, HALT, the display and the reset/interrupt
  latches; phase B re-drives the bus with the new values, and the step boundary commits RAM
  writes, TX, PC ('161 synchronous load, D-14 byte order), SP/X ('193 transparent load), the
  '299 and the step counter.
* **Bus checks:** two drivers = contention; nothing driving while something latches = floating
  bus; MAR readback through its own mux while it selects ALU/DATA = combinational loop (D-01).
  Errors by default; `--lenient` makes them warnings.
* **Reset** clears what `RESET_BAR` clears and nothing else; the first step after release gets
  only its phase-B and boundary actions.
* **Interrupts:** NMI/IRQ inputs, INT_PENDING, INT_TAKING timing, vector selection and the WAI
  halt are modeled; the harness doesn't drive them (the reference doesn't model them), so they
  are untested. D-09 is modeled as "the sample sees the old I".
* **Memory map:** RAM `$0000–$7FFF`, I/O `$8000–$9FFF` on A1:A0 (data, status, display, none),
  ROM `$E000–$FFFF`, nothing else. The ESP32 is an ideal stub, the same as the reference's.
* **Display:** the U96 latch (J13 raw byte) and both digits evaluated from `HEXSEG/hexseg.jed`
  through the board's GAL→LED wiring, which reproduces D-15.

## Microcode prototypes

`sim6800/proto.py` builds ROM images with the workarounds from the fix-path verdicts in
`DISCREPANCIES.md`, from a private copy of `ucode_gen.py` (the repo's generator and images are
not touched):

```
python3 -m sim6800.proto -o /tmp/ucode [--fix D04 --fix D03 ...] [--listing]
bin/sim6800 compare --ucode /tmp/ucode --board-reset programs/branches.asm
SIM6800_UCODE=/tmp/ucode SIM6800_EXPECT_PASS=1 pytest
```

Fixes: `D04` (shift V config), `D03` (LSR/ASR carry), `D05` (DAA carry), `D01` (no MAR readback
on the PC side, plus the D-14 byte flip), `D01W` (16-bit loads/stores/CPX). `tests/test_proto.py`
runs every program with all of them, from both resets, plus DAA on all inputs and the boot ROM
(`SIM6800_SLOW=1` for its whole POST).

## Reference quirks handled

The reference core is unpatched; `board6800.c` corrects two things after each instruction (see
`tools/emu6800/PATCHES.md`): CCR bits 7–6 always read 1, and the DAA row that upstream gets
wrong (`-0x66`). DAA inputs outside Motorola's table are undocumented, so the harness doesn't
compare A/N/Z/C for them (and carries on from the reference's values).

## Layout

```
sim6800/core/       microcode.py (decode), alu.py, machine.py, memory.py, display.py,
                    records.py (StepRecord), errors.py
sim6800/loaders/    srec.py, asm.py (asm6800 in-process: bytes, symbols, source map)
sim6800/ref/        emu.py (runs board6800, parses its JSON lines)
sim6800/harness/    lockstep.py, disasm.py, report.py
sim6800/proto.py    microcode workaround prototypes (private copy of ucode_gen)
sim6800/cli.py      bin/sim6800 wrapper
programs/           test programs (asm6800 syntax); gen_matrix.py writes alu_matrix/rmw.asm
tests/              pytest
```

## Test programs

Each program sets SP and ends with `WAI`, which stops the reference. They don't end with
`BRA *`, because every taken branch diverges as drawn (D-01). Programs that fail today on a
logged discrepancy are listed in `tests/test_programs.py` (`KNOWN`). They report as xfail only
while the first failure stays at the recorded opcode, so a microcode fix that makes one pass
fails the suite until the entry is removed. `SIM6800_UCODE=DIR` runs the program tests on other
images (a microcode prototype), and `SIM6800_EXPECT_PASS=1` treats every program as expected
to pass.
