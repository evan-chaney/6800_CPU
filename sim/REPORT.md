# Lockstep report — microcode simulator vs reference emulator

Generated 2026-12-05 at commit `c0fab55` by `python3 -m sim6800.harness.report`. Do not edit by hand; rerun the script.

Simulator: the board as drawn (`sim/sim6800`), microcode from `6800_microcode_bootrom/u6800/out`, **ideal reset** (PC from `$FFFE`, I set), because the reset microcode itself stops on D-14/D-01 (`sim6800 run --board-reset` shows it). Reference: Fuzix Compiler Kit 6800 core in `tools/build/bin/board6800`. Compared after every instruction: PC, A, B, X, SP, CCR (less undefined flags) and the memory writes.

## Programs

"Strict" stops at the first divergence (what `pytest` checks). "Resync" copies the reference state into the simulator after each failing instruction and continues, so every instruction gets a verdict.

| Program | Instructions | Matched (resync) | Failed (resync) | Strict result |
|---|---:|---:|---:|---|
| `addr_modes.asm` | 27 | 27 | 0 | **pass** (27 instructions) |
| `alu_flags.asm` | 90 | 90 | 0 | **pass** (90 instructions) |
| `alu_matrix.asm` | 275 | 275 | 0 | **pass** (275 instructions) |
| `branches.asm` | 52 | 32 | 20 | **FAIL** at #2 $E003 BRA (diverge); D-01, D-14 (+D-02 across pages) |
| `daa.asm` | 31 | 30 | 1 | **FAIL** at #20 $E01F DAA (diverge); D-05 |
| `edges.asm` | 24621 | 19030 | 5591 | **FAIL** at #3 $E006 STX (bus_error); D-01 (MAR+1 loop) |
| `index.asm` | 31 | 16 | 15 | **FAIL** at #3 $E006 STX (bus_error); D-01 (MAR+1 loop) |
| `rmw.asm` | 409 | 383 | 26 | **FAIL** at #290 $E218 LSRA (diverge); D-03, D-04 |
| `shifts.asm` | 58 | 50 | 8 | **FAIL** at #10 $E00E ASRA (diverge); D-03, D-04 |
| `stack.asm` | 24 | 18 | 6 | **FAIL** at #14 $E013 JSR (diverge); D-14 |
| `swi_rti.asm` | 13 | 11 | 2 | **FAIL** at #7 $E00C SWI (bus_error); D-01 (vector MAR+1 loop) |
| `transfers.asm` | 28 | 28 | 0 | **pass** (28 instructions) |

4 of 12 programs pass.

## Opcode coverage

Each cell is one opcode. `✓` matched every time it ran; `✗` failed at least once (`✗` with a count of passes means mixed, e.g. a branch that fails only when taken); `·` documented but not run by any program; blank = not a 6800 opcode.

| hi\lo | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | A | B | C | D | E | F |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **0x** |   | ✓ |   |   |   |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| **1x** | ✓ | ✓ |   |   |   |   | ✓ | ✓ |   | ✗966/1031 |   | ✓ |   |   |   |   |
| **2x** | ✗ |   | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗4/517 | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗2/3 | ✗1/3 | ✗1/2 |
| **3x** | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✗ |   | ✗ |   |   | ✓ | ✗ |
| **4x** | ✓ |   |   | ✓ | ✗129/516 |   | ✗259/516 | ✗257/517 | ✓ | ✓ | ✓ |   | ✓ | ✓ |   | ✓ |
| **5x** | ✓ |   |   | ✓ | ✗128/517 |   | ✗258/517 | ✗129/516 | ✓ | ✓ | ✓ |   | ✓ | ✓ |   | ✓ |
| **6x** | ✓ |   |   | ✓ | ✗1/3 |   | ✓ | ✗1/3 | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✗ | ✓ |
| **7x** | ✓ |   |   | ✓ | ✗2/5 |   | ✗1/4 | ✗ | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✗ | ✓ |
| **8x** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ |   |
| **9x** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ |   | ✗ | ✗ |
| **Ax** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ |
| **Bx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ |
| **Cx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ |   |   | ✓ |   |
| **Dx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   |   | ✗ | ✗ |
| **Ex** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   |   | ✗ | ✗ |
| **Fx** | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   |   | ✗ | ✗ |

197 of 197 documented opcodes covered; 147 always match, 50 fail at least once.

WAI ($3E) counts as covered for its push half only: the reference stops at WAI and interrupts are not driven, so its halt release and vector fetch are not compared. IRQ and NMI entry (block $02) are modeled in the simulator but not exercised.

## Divergences by opcode

First failure of each opcode (resync run). The attribution is by opcode class against `DISCREPANCIES.md`; "unexplained" would need investigation.

| Opcode | Instruction | Failed / run | First failure | Expected vs simulator | Cause |
|---|---|---:|---|---|---|
| $19 | DAA INH | 65 / 1031 | `daa.asm`:22 | CC .IN.VC vs .IN.V. | D-05 |
| $20 | BRA REL | 3 / 3 | `branches.asm`:5 | PC E006 vs 007F | D-01, D-14 (+D-02 across pages) |
| $22 | BHI REL | 1 / 2 | `branches.asm`:22 | PC E022 vs 007F | D-01, D-14 (+D-02 across pages) |
| $23 | BLS REL | 1 / 2 | `branches.asm`:45 | PC E048 vs 007F | D-01, D-14 (+D-02 across pages) |
| $24 | BCC REL | 1 / 2 | `branches.asm`:13 | PC E013 vs 007F | D-01, D-14 (+D-02 across pages) |
| $25 | BCS REL | 1 / 2 | `branches.asm`:36 | PC E039 vs 007F | D-01, D-14 (+D-02 across pages) |
| $26 | BNE REL | 513 / 517 | `branches.asm`:10 | PC E00E vs 007F | D-01, D-14 (+D-02 across pages) |
| $27 | BEQ REL | 1 / 2 | `branches.asm`:33 | PC E034 vs 007F | D-01, D-14 (+D-02 across pages) |
| $28 | BVC REL | 1 / 2 | `branches.asm`:16 | PC E018 vs 007F | D-01, D-14 (+D-02 across pages) |
| $29 | BVS REL | 1 / 2 | `branches.asm`:39 | PC E03E vs 007F | D-01, D-14 (+D-02 across pages) |
| $2A | BPL REL | 1 / 2 | `branches.asm`:19 | PC E01D vs 007F | D-01, D-14 (+D-02 across pages) |
| $2B | BMI REL | 1 / 2 | `branches.asm`:42 | PC E043 vs 007F | D-01, D-14 (+D-02 across pages) |
| $2C | BGE REL | 1 / 2 | `branches.asm`:25 | PC E027 vs 007F | D-01, D-14 (+D-02 across pages) |
| $2D | BLT REL | 1 / 3 | `branches.asm`:50 | PC E050 vs 007F | D-01, D-14 (+D-02 across pages) |
| $2E | BGT REL | 2 / 3 | `branches.asm`:28 | PC E02C vs 007F | D-01, D-14 (+D-02 across pages) |
| $2F | BLE REL | 1 / 2 | `branches.asm`:53 | PC E055 vs 007F | D-01, D-14 (+D-02 across pages) |
| $39 | RTS INH | 1543 / 1543 | `edges.asm`:99 | PC E049 vs 49E0 | D-14 |
| $3B | RTI INH | 1 / 1 | `swi_rti.asm`:16 | PC E00D vs 0DE0 | D-14 |
| $3F | SWI INH | 1 / 1 | `swi_rti.asm`:9 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (vector MAR+1 loop) |
| $44 | LSRA INH | 387 / 516 | `edges.asm`:76 | CC H..Z.. vs H..ZV. | D-03, D-04 |
| $46 | RORA INH | 257 / 516 | `edges.asm`:84 | CC H.N.V. vs H.N... | D-03, D-04 |
| $47 | ASRA INH | 260 / 517 | `edges.asm`:80 | CC H..ZVC vs H..ZV. | D-03, D-04 |
| $54 | LSRB INH | 389 / 517 | `edges.asm`:91 | CC H..ZVC vs H..Z.. | D-03, D-04 |
| $56 | RORB INH | 259 / 517 | `edges.asm`:93 | CC H.N.V. vs H.N... | D-03, D-04 |
| $57 | ASRB INH | 387 / 516 | `edges.asm`:92 | CC H..Z.. vs H..ZV. | D-03, D-04 |
| $64 | LSR IDX | 2 / 3 | `rmw.asm`:312 | CC .I.... vs .I...C | D-03, D-04 |
| $67 | ASR IDX | 2 / 3 | `rmw.asm`:351 | CC .IN.V. vs .IN.VC | D-03, D-04 |
| $6E | JMP IDX | 2 / 2 | `edges.asm`:35 | PC E04F vs 007F | D-14, D-01 |
| $74 | LSR EXT | 3 / 5 | `rmw.asm`:302 | CC .I..VC vs .I..V. | D-03, D-04 |
| $76 | ROR EXT | 3 / 4 | `rmw.asm`:393 | CC .I..VC vs .I...C | D-03, D-04 |
| $77 | ASR EXT | 4 / 4 | `rmw.asm`:341 | CC .IN.V. vs .IN..C | D-03, D-04 |
| $7E | JMP EXT | 2 / 2 | `branches.asm`:63 | PC E0F8 vs F8E0 | D-14 |
| $8D | BSR REL | 1539 / 1539 | `edges.asm`:112 | PC E30A vs FC7E | D-01, D-14 |
| $9C | CPX DIR | 2 / 2 | `edges.asm`:10 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $9E | LDS DIR | 1 / 1 | `index.asm`:28 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $9F | STS DIR | 1 / 1 | `index.asm`:26 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $AC | CPX IDX | 2 / 2 | `edges.asm`:24 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $AD | JSR IDX | 2 / 2 | `edges.asm`:33 | PC E0A4 vs 007F; writes [7F00]=49 [7EFF]=E0 vs [7F00]=49 [7EFF]=00 | D-14, D-01 |
| $AE | LDS IDX | 2 / 2 | `edges.asm`:26 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $AF | STS IDX | 2 / 2 | `edges.asm`:25 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $BC | CPX EXT | 2 / 2 | `edges.asm`:13 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $BD | JSR EXT | 2 / 2 | `edges.asm`:37 | PC E2F8 vs F8E2; writes [7F00]=52 [7EFF]=E0 vs [7F00]=52 [7EFF]=F8 | D-14 |
| $BE | LDS EXT | 2 / 2 | `edges.asm`:14 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $BF | STS EXT | 2 / 2 | `edges.asm`:15 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $DE | LDX DIR | 2 / 2 | `edges.asm`:9 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $DF | STX DIR | 2 / 2 | `edges.asm`:7 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $EE | LDX IDX | 2 / 2 | `edges.asm`:22 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $EF | STX IDX | 3 / 3 | `edges.asm`:18 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $FE | LDX EXT | 2 / 2 | `edges.asm`:12 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $FF | STX EXT | 2 / 2 | `edges.asm`:11 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |

Unexplained failures: 0.

## Undefined-flag masks

| Opcode | Ignored CCR bits | Source |
|---|---|---|
| $19 DAA | V | DAA: "V: Not defined." Motorola M6800 Programming Reference Manual (M68PRM(D), 1976), Appendix A, DAA |

## ROM images

SHA-256 of the images the simulator ran (checked byte-identical to the baseline by `tests/test_roms.py`, which also regenerates them from `ucode_gen.py` and `boot.asm`).

| Image | SHA-256 |
|---|---|
| `ucode_rom0.bin` | `7e9644a4b3a6ccb71d36268dc1f1c067a47a5e28be262ddcc6c49395619923c8` |
| `ucode_rom1.bin` | `3424205da0da07fd6aa6bf7cb18d71ec4bd43a7e79f6b8e4e97712203c101335` |
| `ucode_rom2.bin` | `5e7e059305ca5df4132ecd05c5385bea4fd0933d1093d0a966d052728711590c` |
| `ucode_rom3.bin` | `d3b4145af656c1dd3bcbd06d98c54a0fb8186c349cb8e6c11d068579adb5dda5` |
| `ucode_rom4.bin` | `d8694b3d7f540fb64196665a54d19be69fa341e7a3fbe39af3eac152c68072a6` |
| `ucode_rom5.bin` | `500648edf4bbc2adf4db7184f7e333782825153ab9dc6729f535a1c1699ad24b` |
| `boot.bin` | `d4af88a0cba99dcb561a949d45fe4e858b78b214fcf376cde818f7b0361d7e6f` |

## Prototype microcode workarounds

`sim6800.proto` applies the fix-path verdicts of `DISCREPANCIES.md` to a private copy of `ucode_gen.py` (the repo's generator and images are untouched) and the same simulator runs the result. `python3 -m sim6800.proto -o DIR` writes the images; `sim6800 compare --ucode DIR` or `SIM6800_UCODE=DIR pytest` runs them.

First divergence per program (strict, ideal reset); `ok` = full match.

| Images | addr_modes | alu_flags | alu_matrix | branches | daa | edges | index | rmw | shifts | stack | swi_rti | transfers |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| as drawn | ok | ok | ok | BRA (diverge) | DAA (diverge) | STX (bus_error) | STX (bus_error) | LSRA (diverge) | ASRA (diverge) | JSR (diverge) | SWI (bus_error) | ok |
| D04 | ok | ok | ok | BRA (diverge) | DAA (diverge) | STX (bus_error) | STX (bus_error) | LSR (diverge) | ASRA (diverge) | JSR (diverge) | SWI (bus_error) | ok |
| D04+D03 | ok | ok | ok | BRA (diverge) | DAA (diverge) | STX (bus_error) | STX (bus_error) | JMP (diverge) | ok | JSR (diverge) | SWI (bus_error) | ok |
| D05 | ok | ok | ok | BRA (diverge) | ok | STX (bus_error) | STX (bus_error) | LSRA (diverge) | ASRA (diverge) | JSR (diverge) | SWI (bus_error) | ok |
| D01 (+D-14) | ok | ok | ok | ok | DAA (diverge) | STX (bus_error) | STX (bus_error) | LSRA (diverge) | ASRA (diverge) | ok | ok | ok |
| D01W | ok | ok | ok | BRA (diverge) | DAA (diverge) | JSR (diverge) | ok | LSRA (diverge) | ASRA (diverge) | JSR (diverge) | SWI (bus_error) | ok |
| **all** | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |

Boot ROM with all fixes, **board reset** (the reset microcode as drawn), lockstep: MATCH: 733786 instructions, 6621072 microsteps, reference stopped on halt. This covers the whole POST until it stops for want of an ESP32 link reply.

DAA with all fixes matches `ref6800.py` (the 6800 correction logic) on all 1024 (A, H, C) inputs, including the 640 outside Motorola's table (`tests/test_proto.py`).

Microsteps per instruction that change (including the 2 fetch steps):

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

Longest block after the fixes: 22 steps (limit 32).

| Prototype image | SHA-256 |
|---|---|
| `ucode_rom0.bin` | `01c42825e43be8e63d402f4db5f28a81a5ca2b5df43fc6aa19a1aaec2f689074` |
| `ucode_rom1.bin` | `bee04aaadb1a616ab19f6663afd20a3ac3782d51a6267b633d3274f53efeaafb` |
| `ucode_rom2.bin` | `7f94a7465f59b92ab86c04c4994448e010458326e215f8005718bbfcb6c45400` |
| `ucode_rom3.bin` | `0a87170bcf0d973a7c112f95302455b8c8163466def0a08205e2d6c422d92f92` |
| `ucode_rom4.bin` | `ba2360d43655281564b7901b0b3ff8a0fe1ec3bb2d7e77a6f3e1ceddd7008110` |
| `ucode_rom5.bin` | `a497c27e2d1a2d3091906a0f32da84ad0ab2189cdda870687f8c185c6e9af217` |

## Reference toolchain

```
Fuzix-Compiler-Kit 7b2a72edea6967e7df0b32e1e898fdea1754cc67
Fuzix-Bintools     791db957f9fb451dfb0b7faf8a77aa435a75ed7b
```
