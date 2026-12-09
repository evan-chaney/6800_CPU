# sim6800 — microstep simulator of the discrete 6800 board

A Python model of the 74HCT 6800 board **as drawn in the KiCad schematics**, one microstep at a
time, driven by the microcode images in `6800_microcode_bootrom/u6800/out/`. A lockstep harness runs it against the Fuzix
Compiler Kit's 6800 emulator and stops at the first instruction where they disagree.

| Doc | What |
|---|---|
| `SURVEY.md` | Phase 0 survey: ROM generation, control-word map, sequencer, datapath, reset/interrupts, memory map, GALs |
| `DISCREPANCIES.md` | Where the schematic, the microcode script and the old `usim.py` disagree (D-01…D-16), with fix-path verdicts |
| `REPORT.md` | Generated lockstep results: per program, per opcode, ROM hashes |
| `../tools/README.md`, `../tools/emu6800/PATCHES.md` | Reference emulator and assembler toolchain |

**In a browser:** `web/` runs this simulator under Pyodide as a static site (editor, board,
serial terminal, CPU and microcode views); see `web/README.md`.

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
| `--board-reset` | Run the reset microcode (the default; accepted for old scripts) |
| `--ideal-reset` | Skip the reset microcode: PC from `$FFFE`, I set. Default: run it from `RESET_BAR`, as the board does |
| `--lenient` | Bus contention, floating bus and the D-01 loop become warnings instead of errors (floating reads `$FF`) |
| `--ucode DIR` | Use other `ucode_rom0..5.bin` images, e.g. a microcode variant |
| `--rx TEXT` | Bytes the ESP32 stub delivers on `$8000` |
| `--go ADDR` | Start a RAM program as the monitor's `G` does: boot ROM loaded, SP = `$7EFF`, monitor return address pushed, POST skipped. For the programs in `examples/` |
| `--rom FILE` | Load an 8 KiB image at `$E000` (`--go` uses `out/boot.bin`) |
| `-D NAME=VALUE` | Override an `EQU` when assembling, e.g. `-D DELAY=1` to shorten a delay loop |
| `--resync` | (`compare`) after a divergence, copy the reference state into the simulator and keep going, listing every failing instruction |

Exit codes: 0 = full match / ran cleanly, 1 = divergence or simulator fault, 2 = usage or setup
error. Executing an undocumented opcode is a failure (exit 1) in `run` and `compare`, and stops
the web page; `--allow-undocumented` lets `run` carry on.

A divergence report gives the instruction (disassembly and source line), expected vs actual
PC/A/B/X/SP/CCR and memory writes, and the microstep trace: ROM address, block.step, raw
control word, bus value in each half, bus driver, registers after the step and the asserted
signal names.

## Monitor sessions

`harness.lockstep.monitor_start()` starts at the monitor's banner (POST skipped) and
`monitor_load_script(program)` types `L`, the program's S-records and `G` into it. A
`core.run.SerialScript` (or `board6800 --script`) types each step when the serial output ends
with its prompt and RX is empty, identically on both sides, so whole monitor sessions run in
lockstep (`tests/test_script.py`).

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
  through the board's GAL→LED wiring (the rev 02 PLD fixes D-15). `run` draws the two digits,
  upright, high nibble on the left, and lists the values written to the display.

## Interrupts

```
bin/sim6800 run     prog.asm --irq 6:9 --nmi 12      # IRQ low after instruction 6 until after 9
bin/sim6800 compare prog.asm --irq 6:9 --nmi 12      # the same stimuli on both sides
```

* `--irq N:M` holds IRQ low from after instruction N until after instruction M (repeatable;
  without `:M` it stays low); `--nmi N` gives an NMI edge after instruction N. Instruction
  numbers count from 1 after reset. A program can carry these itself in comment lines:
  `* SIM: --irq 6:9 --nmi 12`.
* "After instruction k" is where the CPU samples interrupts: the reference between
  instructions, the board in the UEND microstep of instruction k (`core/run.py`).
* The ESP32 stub speaks the bridge protocol on both sides: ENQ → ACK, BEL pulls IRQ low and
  DC1 releases it (one instruction after the byte is sent). `--no-bridge` turns it off.
* WAI: the run skips ahead to the next scheduled stimulus; with none left it stops.
* A record with an interrupt is the entry plus the handler's first instruction; `--trace` marks
  it `[IRQ entry]` / `[NMI entry]`.
* `tests/test_interrupts.py` sweeps NMI/IRQ timing across every microstep (SWI entry, IRQ
  entry, WAI, the IRQ level sample). See D-09 and D-17 in `DISCREPANCIES.md`.

## Microcode variants

Since 2026-12-05 `ucode_gen.py`'s `CFG` describes the board as drawn and applies the
workarounds for D-01, D-03, D-04, D-05, D-09 and D-14; `LEGACY_CFG` reproduces the images from
before, byte for byte. `sim6800/variants.py` builds any setting from a private copy of the
generator (the repo's module and `out/` are not touched):

```
python3 -m sim6800.variants -o /tmp/ucode --preset legacy        # or legacy+D05, ... or --set KEY=VALUE
bin/sim6800 compare --ucode /tmp/ucode --ideal-reset programs/daa.asm
SIM6800_UCODE=/tmp/ucode pytest
```

`tests/test_variants.py` checks that the repo images are the default build, that every program
passes from both resets, that the legacy images still fail where `DISCREPANCIES.md` says, DAA on
all 1024 inputs, and the boot ROM in lockstep (`SIM6800_SLOW=1` for its whole POST).

## Reference quirks handled

The reference core is unpatched; `board6800.c` works around its quirks (see
`tools/emu6800/PATCHES.md`): CCR bits 7–6 always read 1; DAA follows the 6800's correction
logic (upstream has a typo in one table row and no correction outside the table); an IRQ that
ends a WAI doesn't push the frame twice; a masked IRQ doesn't end a WAI. DAA inputs outside
Motorola's table are undocumented, so the harness doesn't compare A/N/Z/C for them (and
carries on from the reference's values).

## Layout

```
sim6800/core/       microcode.py (decode), alu.py, machine.py, memory.py, display.py,
                    records.py (StepRecord), errors.py
sim6800/loaders/    srec.py, asm.py (asm6800 in-process: bytes, symbols, source map)
sim6800/ref/        emu.py (runs board6800, parses its JSON lines)
sim6800/harness/    lockstep.py, disasm.py, report.py
sim6800/variants.py microcode images for other ucode_gen.CFG settings
sim6800/cli.py      bin/sim6800 wrapper
programs/           test programs (asm6800 syntax); gen_matrix.py writes alu_matrix/rmw.asm
tests/              pytest
tools/              kinet.py (KiCad netlist extractor), netq.py (netlist queries)
```

`python3 tools/netq.py U28 U7` lists those parts' pins and what each connects to;
`python3 tools/netq.py -n NMI` finds nets by name. `tests/test_netlist.py` rebuilds the netlist
from the schematics and checks the facts the model depends on (D-01, D-14, the display latch
clock, the GAL-to-LED wiring, the bus pull-ups, the NMI input).

## Test programs

Each program sets SP and ends with `WAI`, which stops the reference (they were written when
every taken branch still diverged, so none relies on `BRA *`). All of them pass on the repo
images. If a program is expected to fail on some images, list it in `tests/test_programs.py`
(`KNOWN`): it then reports as xfail only while the first failure stays at the recorded opcode.
`SIM6800_UCODE=DIR` runs the program tests on other images, and `SIM6800_EXPECT_PASS=1` ignores
`KNOWN`.

Fixing a discrepancy in the microcode changes the ROM images, which `tests/test_roms.py` pins to
`tests/rom_baseline.json`. In the same commit: regenerate the baseline
(`python -m sim6800.tools.update_baseline`) and remove or update any affected `KNOWN` entry.
`SIM6800_ROM_BASELINE=skip` disables the two hash tests while iterating.
