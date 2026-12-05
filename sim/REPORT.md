# Lockstep report — microcode simulator vs reference emulator

Generated 2026-12-05 at commit `01faf9a` by `python3 -m sim6800.harness.report`. Do not edit by hand; rerun the script.

Simulator: the board as drawn (`sim/sim6800`), microcode from `6800_microcode_bootrom/u6800/out`, **board reset** (the reset microcode runs, from `RESET_BAR`). Reference: Fuzix Compiler Kit 6800 core in `tools/build/bin/board6800`. Compared after every instruction: PC, A, B, X, SP, CCR (less undefined flags) and the memory writes.

## Programs

"Strict" stops at the first divergence (what `pytest` checks). "Resync" copies the reference state into the simulator after each failing instruction and continues, so every instruction gets a verdict.

| Program | Instructions | Matched (resync) | Failed (resync) | Strict result |
|---|---:|---:|---:|---|
| `addr_modes.asm` | 27 | 27 | 0 | **pass** (27 instructions) |
| `alu_flags.asm` | 90 | 90 | 0 | **pass** (90 instructions) |
| `alu_matrix.asm` | 275 | 275 | 0 | **pass** (275 instructions) |
| `branches.asm` | 52 | 52 | 0 | **pass** (52 instructions) |
| `bridge.asm` | 22 | 22 | 0 | **pass** (22 instructions) |
| `d09.asm` | 11 | 10 | 1 | **FAIL** at #5 $E008 IRQ entry (diverge); D-09 (interrupt sample vs I) |
| `daa.asm` | 31 | 31 | 0 | **pass** (31 instructions) |
| `edges.asm` | 24621 | 24621 | 0 | **pass** (24621 instructions) |
| `index.asm` | 31 | 31 | 0 | **pass** (31 instructions) |
| `irq.asm` | 37 | 37 | 0 | **pass** (37 instructions) |
| `nmi.asm` | 46 | 46 | 0 | **pass** (46 instructions) |
| `rmw.asm` | 409 | 409 | 0 | **pass** (409 instructions) |
| `shifts.asm` | 58 | 58 | 0 | **pass** (58 instructions) |
| `stack.asm` | 24 | 24 | 0 | **pass** (24 instructions) |
| `swi_nmi.asm` | 10 | 10 | 0 | **pass** (10 instructions) |
| `swi_rti.asm` | 13 | 13 | 0 | **pass** (13 instructions) |
| `transfers.asm` | 28 | 28 | 0 | **pass** (28 instructions) |
| `wai.asm` | 18 | 18 | 0 | **pass** (18 instructions) |

17 of 18 programs pass.

## Opcode coverage

Each cell is one opcode. `✓` matched every time it ran; `✗` failed at least once (`✗` with a count of passes means mixed, e.g. a branch that fails only when taken); `·` documented but not run by any program; blank = not a 6800 opcode.

| hi\lo | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | A | B | C | D | E | F |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **0x** |   | ✓ |   |   |   |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| **1x** | ✓ | ✓ |   |   |   |   | ✓ | ✓ |   | ✓ |   | ✓ |   |   |   |   |
| **2x** | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| **3x** | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✓ |   | ✓ |   |   | ✓ | ✓ |
| **4x** | ✓ |   |   | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✓ | ✓ |   | ✓ |
| **5x** | ✓ |   |   | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✓ | ✓ |   | ✓ |
| **6x** | ✓ |   |   | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ |
| **7x** | ✓ |   |   | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ |
| **8x** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   |
| **9x** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✓ | ✓ |
| **Ax** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| **Bx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| **Cx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ |   |   | ✓ |   |
| **Dx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   |   | ✓ | ✓ |
| **Ex** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   |   | ✓ | ✓ |
| **Fx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   |   | ✓ | ✓ |

197 of 197 documented opcodes covered; 197 always match, 0 fail at least once.

WAI ($3E) counts as covered for its push half only: the reference stops at WAI and interrupts are not driven, so its halt release and vector fetch are not compared. IRQ and NMI entry (block $02) are modeled in the simulator but not exercised.

## Divergences by opcode

First failure of each opcode (resync run). The attribution is by opcode class against `DISCREPANCIES.md`; "unexplained" would need investigation.

| Opcode | Instruction | Failed / run | First failure | Expected vs simulator | Cause |
|---|---|---:|---|---|---|

Unexplained failures: 0.

## Interrupts

Programs carry their stimuli in `* SIM:` lines (`--irq N:M`, `--nmi N`); the ESP32 bridge (ENQ→ACK, BEL/DC1 = IRQ) is on. Both sides sample interrupts after instruction k (the board: in the UEND step of instruction k). A record with an interrupt is the entry plus the first handler instruction.

| Program | Record | Expected vs simulator | Cause |
|---|---|---|---|
| `d09.asm` | #5 $E008 | interrupt entry: reference irq, simulator none; PC E011 vs E009; SP 7EF9 vs 7F00; CC .I.... vs ...Z..; writes [7F00]=08 [7EFF]=E0 [7EFE]=00 [7EFD]=00 [7EFC]=00 [7EFB]=00 [7EFA]=C4 [0040]=01 vs - | D-09 (interrupt sample vs I) |

Directed microstep tests (`tests/test_interrupts.py`, simulator only) sweep an NMI edge across every microstep of an instruction, of SWI entry and of IRQ entry, between microsteps and in the CLOCK-low half, plus the WAI halt/wake and the IRQ level sample. One window loses an NMI: the CLOCK-low half of the vector-fetch step that asserts NMI_CLR (D-17).

## Undefined-flag masks

| Opcode | Ignored CCR bits | Source |
|---|---|---|
| $19 DAA | V | DAA: "V: Not defined." Motorola M6800 Programming Reference Manual (M68PRM(D), 1976), Appendix A, DAA |

## ROM images

SHA-256 of the images the simulator ran (checked byte-identical to the baseline by `tests/test_roms.py`, which also regenerates them from `ucode_gen.py` and `boot.asm`).

| Image | SHA-256 |
|---|---|
| `ucode_rom0.bin` | `01c42825e43be8e63d402f4db5f28a81a5ca2b5df43fc6aa19a1aaec2f689074` |
| `ucode_rom1.bin` | `bee04aaadb1a616ab19f6663afd20a3ac3782d51a6267b633d3274f53efeaafb` |
| `ucode_rom2.bin` | `7f94a7465f59b92ab86c04c4994448e010458326e215f8005718bbfcb6c45400` |
| `ucode_rom3.bin` | `0a87170bcf0d973a7c112f95302455b8c8163466def0a08205e2d6c422d92f92` |
| `ucode_rom4.bin` | `ba2360d43655281564b7901b0b3ff8a0fe1ec3bb2d7e77a6f3e1ceddd7008110` |
| `ucode_rom5.bin` | `a497c27e2d1a2d3091906a0f32da84ad0ab2189cdda870687f8c185c6e9af217` |
| `boot.bin` | `d4af88a0cba99dcb561a949d45fe4e858b78b214fcf376cde818f7b0361d7e6f` |

## Microcode variants

Since 2026-12-05 `ucode_gen.CFG` describes the board as drawn and applies the D-01, D-03, D-04, D-05 and D-14 workarounds; `LEGACY_CFG` reproduces the images from before (byte for byte, `tests/test_roms.py`). `sim6800.variants` builds any setting from a private copy of the generator: `python3 -m sim6800.variants -o DIR --preset legacy`, then `sim6800 compare --ucode DIR`.

First divergence per program (strict, ideal reset, since the legacy reset sequence itself fails); `ok` = full match.

| Images | addr_modes | alu_flags | alu_matrix | branches | bridge | d09 | daa | edges | index | irq | nmi | rmw | shifts | stack | swi_nmi | swi_rti | transfers | wai |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| legacy | ok | ok | ok | BRA (diverge) | INC (bus_error) | INC (diverge) | DAA (diverge) | STX (bus_error) | STX (bus_error) | INC (bus_error) | INC (bus_error) | LSRA (diverge) | ASRA (diverge) | JSR (diverge) | SWI (bus_error) | SWI (bus_error) | ok | INC (bus_error) |
| legacy + D04 | ok | ok | ok | BRA (diverge) | INC (bus_error) | INC (diverge) | DAA (diverge) | STX (bus_error) | STX (bus_error) | INC (bus_error) | INC (bus_error) | LSR (diverge) | ASRA (diverge) | JSR (diverge) | SWI (bus_error) | SWI (bus_error) | ok | INC (bus_error) |
| legacy + D04 + D03 | ok | ok | ok | BRA (diverge) | INC (bus_error) | INC (diverge) | DAA (diverge) | STX (bus_error) | STX (bus_error) | INC (bus_error) | INC (bus_error) | JMP (diverge) | ok | JSR (diverge) | SWI (bus_error) | SWI (bus_error) | ok | INC (bus_error) |
| legacy + D05 | ok | ok | ok | BRA (diverge) | INC (bus_error) | INC (diverge) | ok | STX (bus_error) | STX (bus_error) | INC (bus_error) | INC (bus_error) | LSRA (diverge) | ASRA (diverge) | JSR (diverge) | SWI (bus_error) | SWI (bus_error) | ok | INC (bus_error) |
| legacy + D01 + D14 | ok | ok | ok | ok | ok | INC (diverge) | DAA (diverge) | DAA (diverge) | ok | ok | ok | LSRA (diverge) | ASRA (diverge) | ok | ok | ok | ok | ok |
| **repo images** | ok | ok | ok | ok | ok | INC (diverge) | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| repo + I_LOAD_EARLY (D-09 prototype) | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |

Boot ROM, board reset, lockstep, with the ESP32 bridge:

* repo images: DIVERGENCE after instruction #742578 at $E3CB: LDX #$0000 (POST stage A: BEL, then CLI with the IRQ already low; D-09)
* repo + I_LOAD_EARLY (D-09 prototype): MATCH: 760000 instructions, 6844899 microsteps, reference stopped on max (POST passes, including the link check and the IRQ test, and the monitor waits at its prompt)

DAA on the repo images matches `ref6800.py` (the 6800 correction logic) on all 1024 (A, H, C) inputs, including the 640 outside Motorola's table (`tests/test_variants.py`).

Microsteps per instruction, legacy → repo images (including the 2 fetch steps):

| Before → after | Instructions |
|---|---|
| 8 → 6 (-2) | RORA, RORB |
| 12 → 10 (-2) | ROR IDX |
| 13 → 11 (-2) | ROR EXT |
| 5 → 6 (+1) | LSRA, ASRA, LSRB, ASRB |
| 8 → 9 (+1) | JMP IDX |
| 9 → 10 (+1) | LSR IDX, ASR IDX, LDS DIR, STS DIR, LDX DIR, STX DIR |
| 10 → 11 (+1) | LSR EXT, ASR EXT, LDX IDX, STX IDX |
| 11 → 12 (+1) | LDS EXT, STS EXT, LDX EXT, STX EXT |
| 13 → 14 (+1) | CPX DIR |
| 14 → 15 (+1) | CPX IDX, JSR IDX |
| 15 → 16 (+1) | CPX EXT |
| 11 → 13 (+2) | BRA, BHI, BLS, BCC, BCS, BNE, BEQ, BVC, BVS, BPL, BMI, BGE, BLT, BGT, BLE |
| 15 → 17 (+2) | BSR |
| 4 → 7 (+3) | DAA |

Longest block: 22 steps (limit 32).

## Reference toolchain

```
Fuzix-Compiler-Kit 7b2a72edea6967e7df0b32e1e898fdea1754cc67
Fuzix-Bintools     791db957f9fb451dfb0b7faf8a77aa435a75ed7b
```
