# Phase 0 Survey — 6800 microcode simulator

Status: **Phase 0 complete, awaiting review.** No simulator code has been written yet.

Sources read (all in this repo, state of commit `4336872`; re-checked after rebasing onto
`95c9fd9`, see "Changes on main since the survey" below):

* Microcode generator and friends: `6800_microcode_bootrom/u6800/` (`ucode_gen.py`, `m6800.py`,
  `usim.py`, `ref6800.py`, `equiv.py`, `wai_test.py`, `system.py`, `asm6800.py`, `build_rom.py`,
  `boot.asm`, `README.md`, `out/*`).
* All 28 KiCad schematic sheets (`*.kicad_sch`, KiCad 10 format, root `6800_CPU.kicad_sch`).
* ESP32 bridge firmware/README (`cpu6800-bridge/`, `bridge-README.md`) for the I/O cross-check.

Method for the schematic: KiCad CLI is not available for KiCad 10 files in this container, so
the netlist was extracted with a small throw-away script (S-expression parse, pin transforms,
wires/junctions/labels/power symbols/hierarchy). Its output was sanity-checked: 2988 of 3123 pins
land on a net with another pin or label; the 135 remaining are no-connect pins, unused gate
outputs, unused ESP32 GPIOs and the microcode-LED sheet (see D-13). Every claim below names
the sheet and reference designator so it can be checked in KiCad. Disagreements between
sources are logged in [`DISCREPANCIES.md`](DISCREPANCIES.md) as **D-nn**.

Clock naming used throughout: a **microstep** is one period of `CLOCK`. It starts at the
**rising edge of CLOCK** (the *step boundary*: the step counter advances, the ROM address
changes). The **mid-step edge** is the falling edge of `CLOCK` = rising edge of `CLOCK_N`
(`U2F`, /Program ROM, inverts CLOCK).

---

## Changes on main since the survey (rebased onto `95c9fd9`)

| Commit | Change | Effect on this survey |
|---|---|---|
| `782632a` | PCB silkscreen text (power rating) | None |
| `f9e5dd5` | `HEXSEG/` CUPL, JEDEC and fitter output for the hexseg GAL | D-10 resolved; new D-15, D-16 (§7) |
| `0bea205` | Bridge firmware: expander map, NMI on U113, GPIO pin map | D-11 resolved (checked against the netlist) |
| `95c9fd9` | `microcode.kicad_sch`: R43–R46, R52 `in_bom no → yes` | BOM flag only, no electrical change |

No microcode, ROM image or CPU logic changed. The ROM and `boot.bin` hashes in §1 are still
correct.

## 1. ROM generation

| File | Role |
|---|---|
| `ucode_gen.py` | **The** microcode source. Instructions are written symbolically: each opcode is a Python list of *steps*, each step a dict built with `st(src=…, dst=…, mar=…, alu=…, ld={…}, cnt={…}, end=True, …)`. `build()` returns `{block: [step, …]}` (block = opcode, `$00` = reset, `$02` = IRQ/NMI). `encode(step)` turns a step into the six physical bytes using the `SIGNALS` table (logical name → ROM, bit, active-low, registry name) and the code tables `SRC_CODES`, `DST_CODES`, `MAR_CODES`, `ALU_CODES`, `B_CODES`, `CCR_CODES`, `SH_MODES`, `SH_SRC`. `check_step()` enforces contention/timing rules. `images()` fills all 256 blocks × 32 steps; unused blocks get `FETCH + END` (a 3-step NOP), unused steps get `END`. `main()` writes `out/ucode_rom0..5.bin/.hex` and `out/ucode_listing.txt`. `decode(word)` is the inverse used by `usim.py`. |
| `m6800.py` | 197-entry opcode table `OPCODES[op] = (mnemonic, mode)`; shared by generator, assembler and simulators. |
| `usim.py` | Existing microstep simulator that executes the ROM images through `ucode_gen.decode`. It encodes a *timing model and a set of hardware assumptions* (`HW` dict + `ucode_gen.CFG`); several differ from the schematic (§9, D-01…D-08). |
| `ref6800.py` | Existing instruction-level 6800 model (golden model used by `equiv.py` and `build_rom.py`). |
| `equiv.py`, `wai_test.py` | Random equivalence test usim vs ref6800; WAI/NMI/SWI scenario tests. |
| `asm6800.py` | In-repo two-pass assembler (S19, Intel HEX, listing, symbol file). |
| `build_rom.py`, `boot.asm`, `posttab.inc` | Boot ROM (POST + monitor) and its generated test tables. |
| `system.py` | Whole-machine model (memory map, display, mock ESP32). |

So the answer to "structured table or raw bytes?" is: **a structured, symbolic table**
(opcode × step → named fields) that is encoded to bytes in one place. Importing
`ucode_gen` has no side effects (`main()` is guarded), and `build()`, `encode()`, `decode()`,
`SIGNALS` and the code tables are importable today.

**Proposed approach (no refactor needed):** the simulator loads the six `.bin` images as the
single source of truth for *what is burned*, and imports only `ucode_gen.SIGNALS` for bit
names/positions/polarity. It never uses `ucode_gen`'s code tables: the bus/ALU/CCR decoding is
taken from the schematic (that is where D-06 shows up). The symbolic `build()` output is used
for the human-readable listing only. Nothing in the generator needs to change, so the ROM
images stay byte-identical by construction.

Baseline (regenerated into a scratch directory with `python3 ucode_gen.py <dir>`: all six
`.bin`, all six `.hex` and `ucode_listing.txt` are byte-identical to the committed `out/`):

| Image | SHA-256 |
|---|---|
| `ucode_rom0.bin` | `7e9644a4b3a6ccb71d36268dc1f1c067a47a5e28be262ddcc6c49395619923c8` |
| `ucode_rom1.bin` | `3424205da0da07fd6aa6bf7cb18d71ec4bd43a7e79f6b8e4e97712203c101335` |
| `ucode_rom2.bin` | `5e7e059305ca5df4132ecd05c5385bea4fd0933d1093d0a966d052728711590c` |
| `ucode_rom3.bin` | `d3b4145af656c1dd3bcbd06d98c54a0fb8186c349cb8e6c11d068579adb5dda5` |
| `ucode_rom4.bin` | `d8694b3d7f540fb64196665a54d19be69fa341e7a3fbe39af3eac152c68072a6` |
| `ucode_rom5.bin` | `500648edf4bbc2adf4db7184f7e333782825153ab9dc6729f535a1c1699ad24b` |
| `boot.bin` (program ROM) | `d4af88a0cba99dcb561a949d45fe4e858b78b214fcf376cde818f7b0361d7e6f` |

> **Update 2026-12-05:** these are now the *legacy* images. The microcode workarounds were applied
> to `ucode_gen.py` (`CFG` = the board as drawn) and `out/` was regenerated; the new hashes are in
> `tests/test_roms.py` and `REPORT.md`. `ucode_gen` with `LEGACY_CFG` still reproduces the six
> hashes above byte for byte. `boot.bin` is unchanged.

---

## 2. Control-word bit map (schematic vs `ucode_gen.SIGNALS`)

Sheet `/microcode` (`microcode.kicad_sch`), chips `ROM_0`…`ROM_5` (AT28C64B, `CE`/`OE` tied to
GND, `WE` on jumpers J2–J6/J11 with 10 k pull-ups). Data pin 11–13,15–19 = D0–D7.
**43 of the 44 bits the script defines agree with the schematic exactly** (name, ROM, bit).
The one mismatch is ROM4 D7 (D-06).

"Level" = the level that asserts the function.

### ROM0
| Bit | Net | Level | Drives (sheet: refdes) |
|---|---|---|---|
| D0 | `CTRL_BUS_DST_0` | code | /microcode/CTRL_BUS_MUX: U54 A1 (pins 3, 13) |
| D1 | `CTRL_BUS_DST_1` | code | bank select: U57A pin 1 (ORed with EN_BAR → U54 1E), U2E pin 11 → U57B → U54 2E |
| D2 | `CTRL_BUS_DST_2` | code | U54 A0 (pins 2, 14) |
| D3 | `CTRL_BUS_DST_EN_BAR` | **low** | U57A/U57B → U54 1E/2E |
| D4 | `CTRL_BYTE_SEL` | 1 = high byte | U2B (→ `CTRL_BYTE_SEL^-`), byte gating in reg_PC (U84), reg_SP (U109), reg_X (U13, U80), reg_MAR (U92, U83), VEC (U78), EA carry (U68B) |
| D5–D7 | `CTRL_EXPANSION_0..2` | — | J14 pins 6, 5, 4 only (expansion header) |

### ROM1
| Bit | Net | Level | Drives |
|---|---|---|---|
| D0 | `CTRL_BUS_SRC_0` | code | U52/U53 A1 (pins 3, 13) |
| D1 | `CTRL_BUS_SRC_1` | code | U52/U53 A0 (pins 2, 14) |
| D2 | `CTRL_BUS_SRC_2` | code | U26 group enables, U2C |
| D3 | `CTRL_BUS_SRC_3` | code | U26 group enables, U2D |
| D4 | `CTRL_MEM_WE_BAR` | **low** | /RAM U110 (OR with CLOCK) → `CTRL_MEM_WE_BAR-CLOCKED` → U1 ~WE, U95 (serial/display write) |
| D5 | `CTRL_MAR_LD` | high | /registers/reg_MAR U92 (→ '377 ~E), /ALU/ALU_carry-in U68A (EA mode) |
| D6 | `CTRL_MAR_DMUX_SEL_0` | code | reg_MAR U6, U16, U17, U43–U47 S0; U14A → U68C |
| D7 | `CTRL_MAR_DMUX_SEL_1` | code | same muxes S1; U92A/B; U68A |

### ROM2
| Bit | Net | Level | Drives |
|---|---|---|---|
| D0 | `CTRL_ALU_OP_SEL_0` | code | /ALU result muxes U36, U39, U41, U42 S0 |
| D1 | `CTRL_ALU_OP_SEL_1` | code | same, S1 |
| D2 | `CTRL_ALU_OP_SEL_2` | 1 = invert B (subtract) | U23, U35 (B ⊕), U59A (carry-in ⊕), U101C (carry-out ⊕) |
| D3 | `CTRL_ALU_CIN` | high | /ALU/ALU_PWR U58A (AND `CCR_C`) |
| D4 | `CTRL_ALU_B_SEL_0` | code | /ALU/ALU_shift_rotate U85 I1a (bit 0 of constant), U14C → U90D (FF vs SEXT) |
| D5 | `CTRL_ALU_B_SEL_1` | code | B-mux U85–U88 S0 |
| D6 | `CTRL_ALU_B_SEL_2` | code | B-mux U85–U88 S1 |
| D7 | `CTRL_TEMP_LD_BAR` | **low** | /ALU U74B (NOR CLOCK) → REG_TEMP_1 CP |

### ROM3
| Bit | Net | Level | Drives |
|---|---|---|---|
| D0 | `CTRL_CCR_NZ_LD` | high | /registers/CCR U32A/B (AND CLOCK_N) → REG_CCR_1 (N, Z) CP |
| D1 | `CTRL_CCR_V_LD` | high | U32C → REG_CCR_2A (V) CP |
| D2 | `CTRL_CCR_C_LD` | high | U32D → REG_CCR_2B (C) CP |
| D3 | `CTRL_CCR_SEL_0` | code | CCR muxes U29, U31, U33 S0 |
| D4 | `CTRL_CCR_SEL_1` | code | same, S1 |
| D5 | `CTRL_CCR_H_LD` | high | /ALU/ALU_PWR U58D → REG_CCR_3B (H) CP |
| D6 | `CTRL_CCR_I_LD` | high | U58C → REG_CCR_3A (I) CP |
| D7 | `CTRL_UEND_BAR` | **low** | /microcode/microcode_sequencer U56/U67 ~PE; /ALU U74A → `LATCH_CLEAR` |

### ROM4
| Bit | Net | Level | Drives |
|---|---|---|---|
| D0 | `CTRL_SHIFT_MODE_0` | code | /ALU/ALU_shift_rotate U7 ('299) S0, U9 S0 |
| D1 | `CTRL_SHIFT_MODE_1` | code | U7 S1, U9 S1 |
| D2 | `CTRL_SHIFT_SRC_0` | code | U8 S0 (serial-fill mux) |
| D3 | `CTRL_SHIFT_SRC_1` | code | U8 S1 |
| D4 | `CTRL_EXPANSION_3` | — | J14 pin 3 only |
| D5 | `CTRL_ALU_RESULT_LD` | high | /ALU/ALU_output U34B (AND CLOCK_N) → U28 ('574 R register) CP |
| D6 | `CTRL_BR_COND` | high | U34D (AND `BRANCH_NOT_TAKEN`) → `BR_BLOCK` → reg_PC U94 |
| D7 | `CTRL_EXPANSION_4` | — | **J14 pin 2 only.** The script names this bit `CTRL_VEC_B0`: no vector logic is attached (D-06) |

### ROM5
| Bit | Net | Level | Drives |
|---|---|---|---|
| D0 | `CTRL_PC_INC` | high | /registers/reg_PC REG_PC_1 CET |
| D1 | `CTRL_SP_INC` | high | /registers/reg_X U5A (NAND CLOCK_N) → REG_SP_1 UP |
| D2 | `CTRL_SP_DEC` | high | U5B → REG_SP_1 DOWN |
| D3 | `CTRL_X_INC` | high | U5C → REG_X_1 UP |
| D4 | `CTRL_X_DEC` | high | U5D → REG_X_1 DOWN |
| D5 | `CTRL_HALT_WAI` | high | /ALU/ALU_output U34C (AND `INT_PENDING_BAR`) → /timer_circuit UCLOCK1B D |
| D6 | `CTRL_BUS_DST_IR` | high | /ALU/ALU_PWR U58B (AND CLOCK_N) → U_REG_IR1 CP |
| D7 | `CTRL_NMI_CLR_BAR` | **low** | /interrupts U71A (OR CLOCK) → U72A → U69A ~R (NMI_PENDING) |

### Decoded fields (from the schematic)

**Bus source** (`U26` makes four group enables from SRC3:SRC2; each '139 half uses
A1 = SRC_0, A0 = SRC_1):

| Code (SRC3..0) | Source | Output buffer / OE |
|---|---|---|
| 0 | A | REG_A1 ('374) OE |
| 1 | PC (byte per BYTE_SEL) | reg_PC U62 (lo) / U63 (hi) via U84A/B |
| 2 | B | REG_B1 OE |
| 3 | SP | reg_SP U55 / U64 via U109 |
| 4 | X | reg_X U81 / U82 via U13 |
| 5 | ALU (R register) | /ALU/ALU_output U28 ('574) OE |
| 6 | MEM | RAM U1 ~OE, ROM U37 ~OE, I/O read gating U95A/C |
| 7 | SHIFTER | U7 ('299) OE1/OE2 |
| 8 | MAR (byte per BYTE_SEL) | reg_MAR U60 / U61 via U83A/B (**reads the mux output, not the MAR register, D-01**) |
| 9 | VEC | /interrupts U76 ('244) |
| 10 | CCR | /registers/CCR U51 ('244): `1 1 H I N Z V C` |
| 11–15 | nothing | bus pulled up to `$FF` by R6–R13 (10 k, root sheet) |

This matches `SRC_CODES` exactly. **PC_OE, SP_OE and ALU_OE are codes 1, 3, 5.**

**Bus destination** (U54 '139: half 1 enabled when `DST_1=0`, half 2 when `DST_1=1`, both
gated by `DST_EN_BAR`; A1 = DST_0, A0 = DST_2):

| DST_1, DST_0, DST_2 | Destination |
|---|---|
| 0,0,0 | A |
| 0,0,1 | B |
| 0,1,0 | PC (byte per BYTE_SEL, **inverted on the load side**, D-14) |
| 0,1,1 | SP (byte per BYTE_SEL) |
| 1,0,0 | — (U54 pin 12 unconnected) |
| 1,0,1 | X (byte per BYTE_SEL) |
| 1,1,0 | — (pin 10 unconnected) |
| 1,1,1 | `CTRL_BUS_DST_CCR` label, **no load** |

IR is not on this decoder. It has its own bit, ROM5 D6. Matches `DST_CODES`.

**MAR mux** (`CTRL_MAR_DMUX_SEL_1:0`): 0 = SP, 1 = PC, 2 = ALU output (combinational, *before*
the R register), 3 = DATA bus. For codes 0/1 both MAR bytes load. For codes 2/3 only the byte
chosen by `BYTE_SEL` loads (U92: `LO_OK`/`HI_OK`). Matches `MAR_CODES`.

**ALU op** (`OP_SEL_1:0` → result mux U36/U39/U41/U42): 0 = SUM (adder), 1 = AND, 2 = OR, 3 = XOR.
`OP_SEL_2` is a raw "invert B" bit. It feeds only the adder path (U23/U35 → '283), the carry-in
XOR (U59A) and the carry-out XOR (U101C). **AND/OR/XOR take the un-inverted B** (U19/U21/U38
inputs come from `/ALU/Bn` before U23/U35) (D-08). There is no DAA opcode slot: DAA is B-mux
code 6/7 (the correction constant) with SUM.

**B-mux** (U85–U88 '153, S1 = B_SEL_2, S0 = B_SEL_1; B_SEL_0 selects within a pair):

| B_SEL_2..0 | B operand |
|---|---|
| 000 / 001 | TEMP (REG_TEMP_1, OE tied low) |
| 010 | `$00` |
| 011 | `$01` |
| 100 | `$FF` |
| 101 | SEXT = `$FF` if DATA_7 else `$00` (U90D taps `ALU_N` = DATA_7) |
| 110 / 111 | DAA correction: `$06`·LO_CORR + `$60`·HI_CORR |

`B_CODES` uses 000 for TEMP; 001 also selects TEMP on the board.

**CCR source** (`CCR_SEL_1:0`, muxes U29/U31/U33):

| SEL | N | Z | V | C | H | I |
|---|---|---|---|---|---|---|
| 0 "ALU" | DATA_7 | bus = 0 (`ALU_Z`) | `ALU_V` (U9B) | `ALU_C` (U9A) | adder C4 (`ALU_H`) | 0 |
| 1 "BUS" | DATA_3 | DATA_2 | DATA_1 | DATA_0 | DATA_5 | DATA_4 |
| 2 | hold | `ALU_Z` | 0 | 0 | 0 | 0 |
| 3 | hold | `ALU_Z` AND `CCR_Z` (U77B) | 1 | 1 | 1 | 1 |

SEL 2/3 for N/Z is "Option A" for 16-bit Z (`CFG['Z16_OPTION_A']`): **built**. Each flag
only changes if its own `*_LD` bit is set (NZ share one bit).

**Shifter** (U7 74HCT299, Q7 = DATA_7 = MSB; CP = CLOCK, so it acts at the step boundary;
MR tied high, so it has no reset):

| MODE_1:0 | '299 function | 6800 sense | Serial in | `ALU_C` (U9A) | `ALU_V` (U9B) |
|---|---|---|---|---|---|
| 0 HOLD | hold | — | — | adder carry ⊕ OP_SEL_2 | adder overflow |
| 1 | shift toward Q7 (DS0 → Q0) | **left** | U8A: SRC 0 → `CCR_C`, else 0 | **Q0** (U7 pin 8) | DATA_7 ⊕ `CCR_C` (U59B) |
| 2 | shift toward Q0 (DS7 → Q7) | **right** | U8B: SRC 1 → `CCR_C`, 2 → Q7, else 0 | **Q7** (U7 pin 17) | DATA_7 ⊕ `CCR_C` |
| 3 LOAD | parallel load from bus | — | — | adder carry ⊕ OP_SEL_2 | adder overflow |

The shift-out tap is swapped relative to the shift direction (D-03), and the shift-V
XOR uses the *stored* C (D-04).

---

## 3. Microsequencer

Sheet `/microcode/microcode_sequencer`: U56 + U67 (74HCT161).

* **ROM address** (13 bits, all six ROMs in parallel):
  `A4..A0` = step counter (`UADDR_4..0`: U56 Q0–Q3, U67 Q0; U67 Q1–Q3 unused, so it wraps mod 32);
  `A5` = IR0, `A6` = `UADDR_IR1` = IR1 **OR** `INT_TAKING` (U57C, /ALU/ALU_carry-in),
  `A7..A12` = IR2..IR7. So **address = (IR | INT_TAKING<<1) << 5 | step**, the same as the
  script's `block<<5 | step`. No flags enter the address.
* **Counting:** U56 CEP=CET=1, U67 CEP = U56 TC. Counts on CLOCK↑.
* **End of instruction:** `CTRL_UEND_BAR` (ROM3 D7, active low) drives both '161 `~PE` with
  D = 0, so step := 0 at the next CLOCK↑ (synchronous). The same signal makes
  `LATCH_CLEAR = NOR(CLOCK, UEND_BAR)` (U74A): a pulse in the second half of the UEND step whose
  rising edge clocks the reset latch (U69B) and the interrupt-sample flop (U18B).
* **Reset of the counter:** `~MR` = `RESET_BAR` (async).
* **Opcode fetch:** there is no separate fetch state. Steps 0–1 of *every* block are the
  common `FETCH` prologue (`MAR←PC, PC++`; `MEM→IR`). They run in the block of the *previous*
  opcode, because IR only changes at step 1's mid-step edge. That is why the generator checks
  that all blocks start with identical words. Exception: block `$02` (interrupt entry), which is
  entered with IR held clear and `INT_TAKING` forcing A6.
* **Instruction-boundary detection for the harness:** a step whose `UEND_BAR` is low ends a
  sequence. If `INT_TAKING` becomes 1 at that boundary, an interrupt-entry sequence (block
  `$02`) follows before the next opcode.
* Instruction lengths in the current images: max 22 steps (WAI); SWI 21, IRQ/NMI 19, RTI 17, CPX 15.

---

## 4. Datapath

Data bus `DATA_0..7` (bit 7's net is named `ALU_N`), 10 k pull-ups R6–R13. Address bus
`ADDRESS_0..15` comes only from the MAR.

| Block | Parts (sheet) | Loads from | Control | Latch edge |
|---|---|---|---|---|
| A, B | REG_A1, REG_B1 '374 (/registers) | bus | DST code → U15A/B `NOR(CLOCK, DST_x)` | **mid-step** (CLOCK↓) |
| IR | U_REG_IR1 '273 (/registers/reg_IR) | bus | `CTRL_BUS_DST_IR` AND CLOCK_N (U58B); `~MR` = RESET_LATCH_BAR AND INT_TAKING_BAR (U77D) | **mid-step**; held clear asynchronously during reset block and interrupt entry |
| TEMP | REG_TEMP_1 '374 (/ALU) | bus | `NOR(CLOCK, TEMP_LD_BAR)` (U74B) | **mid-step** |
| R (ALU result) | U28 '574 (/ALU/ALU_output) | ALU output | `ALU_RESULT_LD` AND CLOCK_N (U34B) | **mid-step** |
| PC | REG_PC_1..4 '161 (/registers/reg_PC) | bus, byte per BYTE_SEL, **inverted** | `LOAD_HI` (REG_PC_3/4) = `DST_PC` ∨ `BYTE_SEL` ∨ `BR_BLOCK` (U84C, U94C); `LOAD_LO` (REG_PC_1/2) = `DST_PC` ∨ `BYTE_SEL^-` ∨ `BR_BLOCK` (U84D, U94D). **BYTE_SEL=1 loads the low byte** (D-14). CET = `PC_INC` | load **synchronous at CLOCK↑ (step boundary)**; count at CLOCK↑. `~MR` = RESET_BAR → PC = 0 |
| SP | REG_SP_1..4 '193 (/registers/reg_SP) | bus, byte | `~LOAD` = `DST_SP`+byte OR CLOCK (U109) | **asynchronous, transparent while CLOCK is low**: holds the bus value present at CLOCK↑; UP/DOWN = NAND(INC/DEC, CLOCK_N) → count at CLOCK↑. No reset |
| X | REG_X_1..4 '193 (/registers/reg_X) | bus, byte | `~LOAD` via U80 (same scheme) | same as SP |
| MAR | U_REG_MAR_1/2 '377 (/registers/reg_MAR) | mux U6,U16,U17,U43–U47: SP / PC / ALU / DATA | `~E` = NAND(MAR_LD, LO_OK/HI_OK) (U92); CP = CLOCK_N | **mid-step**. MAR Q → `ADDRESS_n` |
| MAR → bus | U60 / U61 '244 | **mux output** (`Address_bit_n`, the '377 D side) | SRC code 8 + byte (U83A/B) | combinational (D-01) |
| CCR | REG_CCR_1..3 '74 (/registers/CCR) | U29/U31/U33 | per-flag `*_LD` AND CLOCK_N (U32, U58C/D) | **mid-step**; no reset |
| EA carry | U18A '74 (/ALU/ALU_carry-in) | adder carry-out (`CARRY_OUT`) | **CP = CLOCK_N every step** | mid-step (D-02) |
| Shifter | U7 '299 | bus (LOAD) / itself | MODE, SRC | CLOCK↑ |
| Halt latch | UCLOCK1B '74 (/timer_circuit) | `HALT_WAI` AND NOT `INT_PENDING` | CP = `UNGATED_CLOCK_BAR` | mid-step |

**ALU** (/ALU): two 74HCT283 (U_ALU_1 low nibble, U_ALU_2 high), A input = data bus,
B input = B-mux ⊕ OP_SEL_2. Carry-in `C_IN0` = ((`ALU_CIN` AND `CCR_C`) OR (`EA_HI` AND
`EA_CARRY`)) ⊕ OP_SEL_2 (U58A, U68D, U57D, U59A). `EA_HI` = MAR_LD ∧ SEL=ALU ∧ BYTE_SEL=H
(U68A–C). `ALU_H` = carry out of bit 3 (raw). Carry flag = carry-out ⊕ OP_SEL_2 (U101C), so it
reads as a borrow on subtract. Overflow = (A7 ⊕ S7) ∧ (B7′ ⊕ S7) (U59C/D, U91A). Zero detect
`ALU_Z` = NOR of the **data bus** (U65, U66, U11A), not of the ALU output. N/Z therefore come
from whatever drives the bus in the step that loads them.

**DAA correction** (/ALU/ALU_shift_rotate/DAA_Corrections): LO_GT9 = D3∧(D1∨D2),
HI_GT9 = D7∧(D5∨D6), HI_EQ9 = D7∧¬D6∧¬D5∧D4 (on the **bus**, i.e. the accumulator being driven).
LO_CORR = LO_GT9 ∨ H; HI_CORR = C ∨ HI_GT9 ∨ (HI_EQ9 ∧ LO_GT9). The C flag for DAA comes
only from the adder carry; there is no "OR old C" term (D-05).

**Branch condition** (/registers/reg_PC): U100 '151, S2..S0 = IR3..IR1, inputs
I0 = 0, I1 = C∨Z, I2 = C, I3 = Z, I4 = V, I5 = N, I6 = N⊕V, I7 = Z∨(N⊕V);
`BRANCH_NOT_TAKEN` = mux ⊕ IR0 (U101B). With `CTRL_BR_COND` set it blocks the PC `~PE`
(both bytes). This matches the 6800 table for $20, $22–$2F.

**Address-bus mux:** the address bus is only the MAR register output. The program never sees
PC/SP on the address lines directly. Every memory access goes `MAR ← {SP, PC, ALU, DATA}` one
step (or more) earlier.

---

## 5. Reset, clock, halt and interrupts (as wired)

**Clock** (/timer_circuit): Y1 ECS-2100A-020 oscillator (2.0 MHz by part number) → U12 4040
divider → SW1 12-way speed select (555 U3 is DNP) → U4 Schmitt → UCLOCK1A toggle (÷2) =
`RUN_CLOCK`. U111B synchronizes the RUN/STEP switch SW5. U25 picks `RUN_CLOCK` or the
debounced step button SW3 → `UNGATED_CLOCK`. **`CLOCK` = `UNGATED_CLOCK` AND `HALT~`** (U34A,
via R51). Max microstep rate is 1 MHz.

**Halt / WAI:** UCLOCK1B samples D = `CTRL_HALT_WAI` ∧ ¬`INT_PENDING` on each falling edge of
`UNGATED_CLOCK` (mid-step). In a WAI halt step with nothing pending, `HALT` sets, so CLOCK
stays low and the step never reaches its boundary. Once `INT_PENDING` goes high, the next
`UNGATED_CLOCK` falling edge clears `HALT` and CLOCK resumes. **WAI resumes on an interrupt.**

**Reset** (SW4 → RC → U4 Schmitt ×2 → `RESET_BAR`; the RC also gives power-on reset).
`RESET_BAR` low:
PC := 0, step := 0, UCLOCK1 (toggle + HALT) cleared, U18 (EA_CARRY, INT_TAKING_RAW) cleared,
U111A INT_TAKING cleared, U69A NMI_PENDING cleared (via U72A), **U69B RESET_LATCH set**,
U73A RX_READY cleared, U73B TX_EMPTY set (via U91D), MCP23018 expanders reset. **Not reset:** A, B, X, SP, CCR, TEMP, R,
MAR, '299. IR is held at 0 by RESET_LATCH (U77D → '273 ~MR), so block `$00` runs. The clock
toggle restarts with CLOCK low, so the first event after release is a CLOCK↑. Block `$00`
step 0 therefore only gets its boundary actions (`PC_INC`, so PC becomes 1; `MAR←PC` never
happens). Steps 1+ run normally. The reset block is `FETCH` (IR load suppressed) + vector fetch:
`MAR.H←$FF`, `MAR.L←VEC.L` (= `$FE`: RESET_LATCH forces VEC_SEL1/0 = 1/1), `PC.H←[MAR]`,
`MAR.L←MAR.L+1`, `PC.L←[MAR]`, `I←1` (as intended by the microcode; on the board as drawn D-01
and D-14 break this sequence). RESET_LATCH clears at the `LATCH_CLEAR` edge of the
block's UEND step.

**Interrupts** (/interrupts):

* NMI: `NMI` (J9, SW7, U113 GPB0 via R105; 10 k pull-up) → U70A Schmitt inverter → U69A clock:
  **edge-triggered** `NMI_PENDING`. Cleared async when `CTRL_NMI_CLR_BAR` is asserted **and**
  CLOCK is low (U71A → U72A), or by reset.
* IRQ: `IRQ` (J10, U79 GPB7 via R56; pull-up) → U70B → `IRQ_REQ` = IRQ ∧ ¬I (U72B).
  **Level-sensitive.**
* `INT_PENDING` = NMI_PENDING ∨ IRQ_REQ (U71B).
* `INT_TAKING_RAW` (U18B) is clocked by `LATCH_CLEAR` (mid-step of every UEND step) with
  D = INT_PENDING ∧ ¬INT_TAKING ∧ ¬RESET_LATCH (U72C, U77C). `INT_TAKING` (U111A) copies
  it on every CLOCK↑. So interrupt entry starts at a step boundary (the "re-timed" option is
  **built**). At that boundary IR is cleared (U77D) and A6 is forced, so the next step is
  block `$02` step 0: push PC, X, A, B, CC, then vector fetch with `NMI_CLR`.
* Vector low byte (U76 + U78): bits 7–3 = 1; bit 2 = BYTE_SEL ∨ VEC_SEL1;
  bit 1 = BYTE_SEL ∨ VEC_SEL0; **bit 0 = BYTE_SEL** (always 0 for the low byte).
  VEC_SEL1 = RESET_LATCH ∨ (NMI_PENDING ∧ ¬SWI), VEC_SEL0 = RESET_LATCH ∨ SWI
  (U71C/D, U72D). SWI decode = IR = `$3F` (U75 NAND8 + U14E/F). That gives
  RESET `$FFFE`, NMI `$FFFC`, SWI `$FFFA` (SWI beats a pending NMI), IRQ `$FFF8`. High byte `$FF`.
* Timing note: `INT_TAKING_RAW` and the CCR flops are clocked by different gates off the same
  CLOCK edge. In a UEND step that also loads I (CLI/SEI/TAP), which I value the interrupt sample
  sees is a race (D-09).

---

## 6. Memory map and I/O

| Range | Device | Decode (sheet: refdes) |
|---|---|---|
| `$0000–$7FFF` | RAM U1 AS6C1008 (A16 = 0) | `~CE1` = A15 (/RAM). `~OE` = SRC MEM. `~WE` = MEM_WE_BAR ∨ CLOCK (U110): **writes during CLOCK low, data taken at CLOCK↑** |
| `$8000–$9FFF` | I/O, decoded on **A1:A0 only** (repeats every 4 bytes) | U70D (¬A15) → U93A ('139 on A14:A13) O0 → U93B ('139 on A1:A0) |
| `$8000` (+4n) | Serial data. Read = RX byte from U48 '595 (`SERIAL_DATA_RD` = IO ∨ SRC_MEM); the read also clears `RX_READY` (U73A, clock = NOR(SERIAL_DATA_RD, CLOCK), mid-step). Write = U49 '165 parallel load and clears `TX_EMPTY` (U73B, at CLOCK↑) | /serial io |
| `$8001` (+4n) | Status read via U50 '245: bit0 = RX_READY, bit1 = TX_EMPTY, bits 7–2 = 0. Write: nothing | /serial io |
| `$8002` (+4n) | Display latch U96 '374, write only; CP = NOR(CLOCK, DISPLAY_WR) (mid-step). **Read: nothing drives the bus** (pull-ups → `$FF`) | /serial io |
| `$8003` (+4n) | nothing | |
| `$A000–$DFFF` | nothing (U93A O1/O2 unconnected) | |
| `$E000–$FFFF` | Program ROM U37 AT28C64B. `~CE` = U93A O3, `~OE` = SRC MEM. `~WE` on jumper J12 (pull-up), so not writable in normal use | /Program ROM |

The ESP32 sets `RX_READY` / `TX_EMPTY` via `~S` (GPIO37/39 through R77/R78; TX_EMPTY's set is
ANDed with RESET_BAR in U91D) and exchanges bytes serially through U27 TXB0108 (3.3 V ↔ 5 V).
The boot ROM agrees: `SDATA $8000`, `SSTAT $8001`, `DISP $8002`, RAM to `$7FFF`, RAM vectors at
`$7F80/82/84`, user SP `$7EFF`.

**ESP32 debug expanders** (MCP23018 on I²C through U24 NLA9306), as wired:
U79 GPA = data bus, GPB0–5 = C V **N Z** I H, GPB6 = **INT_TAKING_BAR** (input), GPB7 = IRQ
drive (via R56). U112 = address bus. U113 (/registers/reg_IR) GPA = IR, GPB0 = **NMI drive**
(via R105), GPB1 = RESET_LATCH_BAR, GPB2 = HALT, GPB3–7 = step counter. The firmware's map
matched before `0bea205`; it now matches this wiring (D-11, resolved). The simulator only needs
an IRQ/NMI stub, so this is out of scope here.

**J13** (/serial io/7seg_display) carries the **raw latched byte**: pin 1 = +5 V, pins 2–9 =
latch bits 0–7, pin 10 = GND. The segments are not on J13.

---

## 7. Hexseg GALs

U107 (low nibble → LED1) and U108 (high nibble → LED2), ATF16V8B. Inputs pin 2–5 = latch
bits 0–3 (U107) / 4–7 (U108); pin 1, 6–9, 11 tied low. Outputs through 330 Ω to SA56-11
**common-anode** digits (segment on = output low):

| GAL pin | 19 | 18 | 17 | 16 | 15 | 14 | 13 | 12 |
|---|---|---|---|---|---|---|---|---|
| Segment | a | b | c | d | e | f | g | DP |

(Segment letters use the standard SA56-11 pinout: 7 = a, 6 = b, 4 = c, 2 = d, 1 = e, 9 = f,
10 = g, 5 = DP.)

**GAL source** (added on main in `f9e5dd5`): `HEXSEG/hexseg.PLD` and `HEXSEG/hexseg.jed`
(device `g16v8as`). The `TABLE nib => seg` is the standard hex font: 0–F = `3F 06 5B 4F 66 6D 7D
07 7F 6F 77 7C 39 5E 79 71` (bit 0 = a … bit 6 = g, no DP). CUPL's expanded equations
(`HEXSEG/HEXSEG.sim`) reproduce that table for all 16 inputs. The JEDEC fuses give simple mode
(SYN = 1, AC0 = 0), XOR = 0 on every OLMC (active-low outputs), AC1 = 0 on pins 12–18
(combinational outputs) and AC1 = 1 on pin 19 (input, so the output is **off / high-Z**).

**But the PLD's pin assignment does not match the board (D-15).** The PLD puts `!sa … !sg` on
pins 12 … 18. The board wires pin 12 to DP, pins 13–18 to g … b, and pin 19 to a. So as built:

| GAL pin | 19 | 18 | 17 | 16 | 15 | 14 | 13 | 12 |
|---|---|---|---|---|---|---|---|---|
| Board segment | a | b | c | d | e | f | g | DP |
| PLD signal | (high-Z) | sg | sf | se | sd | sc | sb | sa |

Lit segments per nibble, as built (by board segment letter):

| Nibble | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|
| Lit | cdefg·DP | fg | bdeg·DP | befg·DP | bcfg | bcef·DP | bcdef·DP | fg·DP |

| Nibble | 8 | 9 | A | B | C | D | E | F |
|---|---|---|---|---|---|---|---|---|
| Lit | bcdefg·DP | bcefg·DP | bcdfg·DP | bcdef | cde·DP | bdefg | bcde·DP | bcd·DP |

Segment a never lights. "1" and "7" differ only in the DP.

**Digit placement** (from `6800_CPU.kicad_pcb`, D-16): LED1 (low nibble) is at x = 38.0 mm and
LED2 (high nibble) at x = 58.2 mm, both rotated −90°, below the upright `DISPLAY` silkscreen.
With the standard SA56-11 pinout, both digits are mounted **upside down** relative to that text:
pin 1 sits at the top right of each digit. Read with the silkscreen upright, the low nibble is on
the left. Read with the board turned so the digits are upright, the high nibble is on the left.

The simulator will model J13 exactly (the raw byte). It will also expose the eight segment
lines per digit as wired, computed from the JEDEC fuse map and the board wiring above, with no
hand-copied table.

---

## 8. Known-issue check

| Item (from your notes) | Verdict | Evidence |
|---|---|---|
| CTRL_BUS_DST decoder A1 tied to GND (only 4 of 8 codes); EN polarity | **Refuted (out of date).** A1 = `CTRL_BUS_DST_0` on both halves, A0 = `CTRL_BUS_DST_2`, bank = `DST_1`. All 8 codes decode; 5 have loads (A, B, PC, SP, X), CCR is labelled but unconnected, 2 unused. EN is active low (`DST_EN_BAR`, ROM0 D3), and the script encodes it active low | /microcode/CTRL_BUS_MUX U54 pins 2, 3, 13, 14; U57A/B; U2E |
| SRC codes cover PC_OE / SP_OE / ALU_OE? | **Yes**: PC = 1, SP = 3, ALU = 5 | U52 1Y2, 1Y3, 2Y2 |
| CTRL_ALU_OE has no ROM slot | **True but not a problem**: the ALU (R register U28) output enable *is* bus-source code 5. No separate signal is needed | U52 pin 10 → U28 pin 1 |
| ALU op-select 3-bit encoding; is SUB raw or decoded? DAA slot? | OP_SEL_1:0 select SUM/AND/OR/XOR; **OP_SEL_2 is a raw "invert B + invert carry" (SUB) bit**. No DAA ALU op: DAA uses B-mux codes 6/7 + SUM. DAA's C flag lacks the OR-with-old-C term (D-05) | /ALU U36,U39,U41,U42; U23,U35,U59A,U101C; U85–U88 |
| No ROM slot for PC_INC, SP_INC, SP_DEC, MAR_DMUX_SEL[1:0] | **Refuted (out of date)**: PC_INC/SP_INC/SP_DEC = ROM5 D0/D1/D2; MAR_DMUX_SEL_0/1 = ROM1 D6/D7 | ROM_5 pins 11–13; ROM_1 pins 18–19 |
| HALT latch (FF2) clocked directly by CTRL_HALT_WAI; WAI can't resume | **Refuted (out of date)**: UCLOCK1B is clocked by `UNGATED_CLOCK_BAR`, D = HALT_WAI ∧ ¬INT_PENDING (U34C), and gates CLOCK (U34A). WAI resumes when an interrupt is pending | /timer_circuit UCLOCK1 pins 11, 12; /ALU/ALU_output U34 |
| NMI-pending clear via CTRL_NMI_CLR_BAR on ROM5 D7 | **Confirmed**: ROM_5 pin 19 → U71A (OR CLOCK) → U72A (AND RESET_BAR) → U69A ~R. Clears asynchronously in the CLOCK-low half of the step | /interrupts U71, U72, U69 |

The script's `CFG`/`HW` hardware switches, checked against the schematic:

| Switch | Script/usim value | Schematic |
|---|---|---|
| `CFG['Z16_OPTION_A']` | True | **built** (U29 I2b/I3b, U77B) |
| `CFG['INT_RETIMED']` | True | **built** (U18B → U111A) |
| `CFG['RESET_HOLDS_IR']` | True | **built** (U77D → IR ~MR) |
| `CFG['SHIFT_V_C']` | `'ALU_C'` ("as built") | **`'CCR_C'`** (U59B pin 4 = `CCR_C`) — D-04 |
| `HW['SEXT_TAP']` | `'DATA7'` | **DATA7** (U90D pin 12) |
| `HW['DAA_C_OR']` | True | **not built** — D-05 |
| `HW['DAA_HI9']` | True | **built** (U89, U90B/C) |
| `HW['SWI_BEATS_NMI']` | True | **built** (U72D, U71C) |

Other `usim.py` modeling assumptions that differ from the schematic: PC load byte order (D-14),
MAR readback (D-01),
EA_CARRY update rule (D-02), shift carry tap (D-03), logic ops on inverted B (D-08),
PC/SP/X load timing (D-07).

---

## 9. Opcode coverage (from the ROM images, not the generator)

Each of the 256 blocks was read from the six `.bin` files and compared with the filler
pattern (`FETCH` + `END`):

* **All 197 documented 6800 opcodes have microcode.** 196 have distinct blocks. NOP (`$01`) is
  `FETCH` + `END`, so it is byte-identical to the filler (correct for a NOP).
* Blocks `$00` (reset) and `$02` (IRQ/NMI entry) are also used. Both are undocumented
  opcodes on a real 6800. If a program executes byte `$00` or `$02` as an opcode, the CPU runs
  that block from step 2: `$00` jumps through the vector chosen by the VEC logic, and `$02`
  runs the middle of the interrupt sequence (its steps 0–1 are not a fetch).
* The other 58 undocumented opcodes act as 3-step NOPs.
* The script flags no opcode as `UNVERIFIED`.

How each opcode behaves on the board **as wired** is what Phases 2–4 will measure. From this
survey alone:

* D-14 (PC load byte swap) affects every block that loads PC from the bus: RESET, IRQ/NMI,
  SWI, WAI, RTS, RTI, JMP, JSR, BSR and every taken branch.
* D-01 (MAR readback) affects 37 blocks: all 16 branches incl. BSR, JMP/JSR indexed
  (`PC ← MAR` reads SP instead), LDX/LDS/STX/STS/CPX in DIR/EXT/IDX, SWI, WAI, IRQ/NMI and
  **RESET** (`MAR ← MAR+1` becomes a combinational loop).
* D-02 affects the 16 relative-branch blocks: the target can never leave the current page.
* D-03 and D-04 affect the C and V flags of LSR/ASR/ROR (12 blocks).
* D-05 affects DAA's C flag.

---

## 10. Implications for the simulator design (for your review)

1. **Two-phase step model.** Mid-step commits (A, B, IR, TEMP, R, MAR, CCR, EA_CARRY, RAM write
   data, display, NMI clear) use the bus as it stands in the first half of the step.
   Step-boundary commits (PC load and count, SP/X final value and count, '299, step counter,
   INT_TAKING) use the bus **after** the mid-step commits. The two can differ, e.g. when R or
   MAR changes mid-step. The model evaluates the combinational network twice per step.
2. **Combinational loops** (MAR→bus through the mux while the mux selects ALU/DATA) are
   detected and reported as errors, like bus contention.
3. **Floating bus**: an error by default. If downgraded, it reads `$FF` (pull-ups R6–R13).
   Reading `$8002`, `$8003` or `$A000–$DFFF` is a floating read.
4. Microcode comes only from `out/ucode_rom*.bin`; signal names, bits and polarities come only
   from `ucode_gen.SIGNALS` (one import). All field decoding is the schematic's, in one module,
   with refdes citations.
5. The existing `usim.py` / `ref6800.py` / `asm6800.py` are useful references, but `usim.py`'s
   model is not the board as drawn, so the new core does not reuse its logic.

## 11. Questions for you

1. **Hexseg** (answered by `f9e5dd5`, but raises D-15/D-16): the GAL pin order doesn't match the
   board wiring, and the digits appear to be mounted upside down. The simulator will reproduce
   the board as built. Please confirm the board you have matches the schematic and PCB here: has
   the GAL been reprogrammed or rewired?
2. **D-09 race** (interrupt sample vs I-flag update in the same UEND step): model it as
   "sample sees the old I" (what usim does), or flag it as indeterminate?
3. **Undocumented opcodes**: should the harness treat executing a non-6800 opcode as a
   test failure, or just run the microcode?
   **Answered 2026-12-08: a failure.** The lockstep harness, `sim6800 run` and the web page
   stop on one (`--allow-undocumented` overrides it on the command line).
4. The netlist extractor written for this survey (about 250 lines, standard library only) could be
   committed under `sim/tools/` so `SURVEY.md` claims are reproducible and the simulator's
   refdes citations can be checked automatically. OK to include it in Phase 1/2?
   **Done 2026-12-08:** `sim/tools/kinet.py` (extractor), `sim/tools/netq.py` (queries) and
   `sim/tests/test_netlist.py` (schematic facts the model depends on).
