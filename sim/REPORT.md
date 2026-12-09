# Lockstep report — microcode simulator vs reference emulator

Generated 2026-12-09 from the tree at commit `06afa66` by `python3 -m sim6800.harness.report`. Do not edit by hand; rerun the script.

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
| `index.asm` | 31 | 16 | 15 | **FAIL** at #3 $E006 STX (bus_error); D-01 (MAR+1 loop) |
| `rmw.asm` | 799 | 753 | 46 | **FAIL** at #563 $E410 LSRA (diverge); D-03, D-04 |
| `shifts.asm` | 58 | 50 | 8 | **FAIL** at #10 $E00E ASRA (diverge); D-03, D-04 |
| `stack.asm` | 24 | 18 | 6 | **FAIL** at #14 $E013 JSR (diverge); D-14 |
| `swi_rti.asm` | 13 | 11 | 2 | **FAIL** at #7 $E00C SWI (bus_error); D-01 (vector MAR+1 loop) |
| `transfers.asm` | 28 | 28 | 0 | **pass** (28 instructions) |

4 of 11 programs pass.

## Opcode coverage

Each cell is one opcode. `✓` matched every time it ran; `✗` failed at least once (`✗` with a count of passes means mixed, e.g. a branch that fails only when taken); `·` documented but not run by any program; blank = not a 6800 opcode.

| hi\lo | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | A | B | C | D | E | F |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **0x** |   | ✓ |   |   |   |   | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| **1x** | ✓ | ✓ |   |   |   |   | ✓ | ✓ |   | ✗6/7 |   | ✓ |   |   |   |   |
| **2x** | ✗ |   | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗2/5 | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗1/2 | ✗2/3 | ✗1/3 | ✗1/2 |
| **3x** | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |   | ✗ |   | ✗ |   |   | ✓ | ✗ |
| **4x** | ✓ |   |   | ✓ | ✗3/7 |   | ✗5/7 | ✗2/8 | ✓ | ✓ | ✓ |   | ✓ | ✓ |   | ✓ |
| **5x** | ✓ |   |   | ✓ | ✗ |   | ✗2/8 | ✗1/7 | ✓ | ✓ | ✓ |   | ✓ | ✓ |   | ✓ |
| **6x** | ✓ |   |   | ✓ | ✗3/6 |   | ✓ | ✗3/6 | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✗ | ✓ |
| **7x** | ✓ |   |   | ✓ | ✗3/8 |   | ✗3/7 | ✗1/7 | ✓ | ✓ | ✓ |   | ✓ | ✓ | ✗ | ✓ |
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
| $19 | DAA INH | 1 / 7 | `daa.asm`:22 | CC .IN.VC vs .IN.V. | D-05 |
| $20 | BRA REL | 2 / 2 | `branches.asm`:5 | PC E006 vs 007F | D-01, D-14 (+D-02 across pages) |
| $22 | BHI REL | 1 / 2 | `branches.asm`:22 | PC E022 vs 007F | D-01, D-14 (+D-02 across pages) |
| $23 | BLS REL | 1 / 2 | `branches.asm`:45 | PC E048 vs 007F | D-01, D-14 (+D-02 across pages) |
| $24 | BCC REL | 1 / 2 | `branches.asm`:13 | PC E013 vs 007F | D-01, D-14 (+D-02 across pages) |
| $25 | BCS REL | 1 / 2 | `branches.asm`:36 | PC E039 vs 007F | D-01, D-14 (+D-02 across pages) |
| $26 | BNE REL | 3 / 5 | `branches.asm`:10 | PC E00E vs 007F | D-01, D-14 (+D-02 across pages) |
| $27 | BEQ REL | 1 / 2 | `branches.asm`:33 | PC E034 vs 007F | D-01, D-14 (+D-02 across pages) |
| $28 | BVC REL | 1 / 2 | `branches.asm`:16 | PC E018 vs 007F | D-01, D-14 (+D-02 across pages) |
| $29 | BVS REL | 1 / 2 | `branches.asm`:39 | PC E03E vs 007F | D-01, D-14 (+D-02 across pages) |
| $2A | BPL REL | 1 / 2 | `branches.asm`:19 | PC E01D vs 007F | D-01, D-14 (+D-02 across pages) |
| $2B | BMI REL | 1 / 2 | `branches.asm`:42 | PC E043 vs 007F | D-01, D-14 (+D-02 across pages) |
| $2C | BGE REL | 1 / 2 | `branches.asm`:25 | PC E027 vs 007F | D-01, D-14 (+D-02 across pages) |
| $2D | BLT REL | 1 / 3 | `branches.asm`:50 | PC E050 vs 007F | D-01, D-14 (+D-02 across pages) |
| $2E | BGT REL | 2 / 3 | `branches.asm`:28 | PC E02C vs 007F | D-01, D-14 (+D-02 across pages) |
| $2F | BLE REL | 1 / 2 | `branches.asm`:53 | PC E055 vs 007F | D-01, D-14 (+D-02 across pages) |
| $39 | RTS INH | 3 / 3 | `stack.asm`:23 | PC E016 vs 16E0 | D-14 |
| $3B | RTI INH | 1 / 1 | `swi_rti.asm`:16 | PC E00D vs 0DE0 | D-14 |
| $3F | SWI INH | 1 / 1 | `swi_rti.asm`:9 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (vector MAR+1 loop) |
| $44 | LSRA INH | 4 / 7 | `rmw.asm`:566 | CC .I.Z.. vs .I.ZV. | D-03, D-04 |
| $46 | RORA INH | 2 / 7 | `rmw.asm`:761 | CC .IN.V. vs .IN... | D-03, D-04 |
| $47 | ASRA INH | 6 / 8 | `rmw.asm`:644 | CC .I.Z.. vs .I.ZV. | D-03, D-04 |
| $54 | LSRB INH | 8 / 8 | `rmw.asm`:569 | CC .I..VC vs .I...C | D-03, D-04 |
| $56 | RORB INH | 6 / 8 | `rmw.asm`:725 | CC .I..VC vs .I...C | D-03, D-04 |
| $57 | ASRB INH | 6 / 7 | `rmw.asm`:647 | CC .IN..C vs .IN.VC | D-03, D-04 |
| $64 | LSR IDX | 3 / 6 | `rmw.asm`:585 | CC .I.... vs .I...C | D-03, D-04 |
| $67 | ASR IDX | 3 / 6 | `rmw.asm`:663 | CC .IN.V. vs .IN.VC | D-03, D-04 |
| $6E | JMP IDX | 1 / 1 | `rmw.asm`:800 | PC E5C4 vs 007F | D-14, D-01 |
| $74 | LSR EXT | 5 / 8 | `rmw.asm`:575 | CC .I..VC vs .I..V. | D-03, D-04 |
| $76 | ROR EXT | 4 / 7 | `rmw.asm`:744 | CC .I..VC vs .I...C | D-03, D-04 |
| $77 | ASR EXT | 6 / 7 | `rmw.asm`:653 | CC .IN.V. vs .IN..C | D-03, D-04 |
| $7E | JMP EXT | 1 / 1 | `branches.asm`:63 | PC E0F8 vs F8E0 | D-14 |
| $8D | BSR REL | 1 / 1 | `stack.asm`:19 | PC E024 vs FE7E | D-01, D-14 |
| $9C | CPX DIR | 1 / 1 | `index.asm`:21 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $9E | LDS DIR | 1 / 1 | `index.asm`:28 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $9F | STS DIR | 1 / 1 | `index.asm`:26 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $AC | CPX IDX | 1 / 1 | `index.asm`:24 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $AD | JSR IDX | 1 / 1 | `stack.asm`:18 | PC E021 vs 007F; writes [7F00]=1B [7EFF]=E0 vs [7F00]=1B [7EFF]=00 | D-14, D-01 |
| $AE | LDS IDX | 1 / 1 | `index.asm`:32 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $AF | STS IDX | 1 / 1 | `index.asm`:31 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $BC | CPX EXT | 1 / 1 | `index.asm`:22 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $BD | JSR EXT | 1 / 1 | `stack.asm`:16 | PC E01E vs 1EE0; writes [7F00]=16 [7EFF]=E0 vs [7F00]=16 [7EFF]=1E | D-14 |
| $BE | LDS EXT | 1 / 1 | `index.asm`:29 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $BF | STS EXT | 1 / 1 | `index.asm`:27 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $DE | LDX DIR | 1 / 1 | `index.asm`:7 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $DF | STX DIR | 1 / 1 | `index.asm`:5 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $EE | LDX IDX | 1 / 1 | `index.asm`:12 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $EF | STX IDX | 1 / 1 | `index.asm`:11 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $FE | LDX EXT | 1 / 1 | `index.asm`:10 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |
| $FF | STX EXT | 1 / 1 | `index.asm`:8 | phase A: MAR readback through its own mux (SEL=ALU) is a combinational loop (D-01) | D-01 (MAR+1 loop) |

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

## Reference toolchain

```
Fuzix-Compiler-Kit 7b2a72edea6967e7df0b32e1e898fdea1754cc67
Fuzix-Bintools     791db957f9fb451dfb0b7faf8a77aa435a75ed7b
```
