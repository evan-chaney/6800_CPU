# Discrepancies log

Each entry lists the sources that disagree, where to find them, what each says, and the
effect. The simulator models the board **as drawn in the schematic**. No hardware has been
changed. **Since 2026-12-05 the microcode works around D-01, D-02, D-03, D-04, D-05 and D-14**
(`ucode_gen.CFG`, see "Applied" at the end); the entries below describe the hardware and what the
legacy images did. Script and `usim.py` behaviour is reported only for comparison (`usim.py` now
follows the same CFG switches).

Severity: **Critical** = breaks basic operation (reset/fetch/jumps). **High** = wrong results
for some instructions. **Medium** = wrong in corner cases, or blocks a milestone requirement.
**Low/Info** = no functional effect today, or a modeling note.

| ID | Severity | Summary | Blocks progress? | Fix path (verdict 2026-12-05) |
|---|---|---|---|---|
| D-14 | Critical | PC load byte select is inverted (BYTE_SEL=1 loads PC low byte) | No | **Worked around in microcode** (2026-12-05) |
| D-01 | Critical | MAR→bus buffers read the MAR *mux output*, not the MAR register | No | **Worked around in microcode** (2026-12-05) |
| D-02 | High | EA_CARRY flop is clocked every step; branch page-crossing carry is lost | No | **Worked around in microcode** (branch reorder) |
| D-03 | High | Shifter carry-out tap (U9A) is swapped relative to shift direction | No | **Worked around in microcode** (bodge wire optional) |
| D-04 | High | Shift-V XOR uses stored C; script `CFG['SHIFT_V_C']='ALU_C'` claims otherwise | No | **Config set to the board** (`SHIFT_V_C='CCR_C'`) |
| D-05 | **High** (was Medium) | DAA: C flag has no "OR old C" path; C is cleared on every decimal carry | No | **Worked around in microcode** (DAA +3 steps) |
| D-15 | Medium | Hexseg GAL pin order ≠ board wiring: digits are scrambled, segment a never lights | No | **PLD fixed** (rev 02, `hexseg.jed` regenerated): reprogram U107/U108 |
| D-16 | ~~Low~~ Resolved | Both 7-segment digits are mounted upside down; low nibble is on the left | — | Resolved 2026-12-09: not an issue |
| D-10 | ~~Medium~~ Resolved | Hexseg GAL source added in `f9e5dd5` | — | — |
| D-11 | ~~Medium~~ Resolved | ESP32 firmware expander map fixed in `0bea205` | — | — |
| D-09 | Medium (was Low) | Interrupt sample vs I-flag update race in the same UEND step; seen in lockstep (boot ROM IRQ test, `d09.asm`) | No | **Worked around in microcode** (`I_LOAD_BEFORE_UEND`: CLI/SEI/TAP +1 step) |
| D-17 | Low | An NMI edge in the CLOCK-low half of the NMI_CLR step (IRQ entry, WAI) is lost | No | **Accepted** (2026-12-08): a fix needs a new board |
| D-06 | Low | ROM4 D7: script says `CTRL_VEC_B0`, schematic says `CTRL_EXPANSION_4` (J14 only) | No | Rename only (ROMs unchanged) |
| D-07 | Info | PC/SP/X load timing differs from usim's "all latches mid-step" model | No | None (modeling note) |
| D-08 | Info | ALU logic ops use un-inverted B; usim applies the inversion | No | None (by design) |
| D-12 | Low | `system.py` memory/I-O model ≠ schematic decode | No | `system.py` update (decode intentional) |
| D-13 | Low | Microcode-LED sheet has no connections | No | None (LEDs deliberately excluded from board/BOM) |

---

## D-14 — PC load byte select inverted (Critical)

* **Schematic** `/registers/reg_PC` (`reg_PC.kicad_sch`):
  U84C pins 9/10 = `CTRL_BUS_DST_PC`, `CTRL_BYTE_SEL` → pin 8 → U94C pin 9 → pin 8 = label
  `LOAD_HI` → `~PE` of REG_PC_3/REG_PC_4 (Q = `PC_OUT_8..15`).
  U84D pins 12/13 = `CTRL_BUS_DST_PC`, `CTRL_BYTE_SEL^{-}` → U94D → `LOAD_LO` → `~PE` of
  REG_PC_1/REG_PC_2 (Q = `PC_OUT_0..7`). The raw geometry was checked: U84 pin 10 is at
  (41.91, 36.83), exactly on a `CTRL_BYTE_SEL` global label.
  So **BYTE_SEL = 1 loads the PC low byte and BYTE_SEL = 0 loads the high byte.**
* **Everything else** treats BYTE_SEL = 1 as the high byte: PC output buffers (U84A/B →
  U62/U63), SP (U109, U94B), X (U80, U13), MAR load/readback (U92, U83), VEC (U78), EA carry
  (U68B). So does the script: `encode()` sets `BYTE_SEL = 1 if byte == 'H'`.
* **Effect:** every `bus → PC` load lands in the other half. Examples: the reset vector loads
  byte-swapped (`$FFFE→PC.L`, `$FFFF→PC.H`), and so do RTS/RTI return addresses, JMP/JSR
  targets and taken branches.

## D-01 — MAR readback taps the mux, not the register (Critical)

* **Schematic** `/registers/reg_MAR` (`reg_MAR.kicad_sch`): U60 ('244, low byte) and U61 (high
  byte) A inputs are on local labels `Address_bit_0..15`. Those labels are the outputs of the
  MAR source muxes U6, U16, U17, U43–U47 ('153), which are also the **D inputs** of
  U_REG_MAR_1/2 ('377). The '377 **Q outputs** are `ADDRESS_0..15` (the address bus) and do
  not reach U60/U61. Checked in raw geometry: U60 pin 2 (250.19, 36.83) carries label
  `Address_bit_0`; the same label sits on U6 pin 7 (Za) and U_REG_MAR_1 pin 3 (D0).
* **Script** (`ucode_gen.py` `mar_to_pc`, `mar_inc`, `vector_fetch`, JSR IDX) and **usim**
  (`MicroCPU.drive('MAR')` returns `self.mar`) assume `MAR → bus` reads the MAR register.
* **Effect as drawn:** in a `MAR → bus` step the bus carries whatever the mux selects in
  *that* step:
  * With no MAR load in the step, `MAR_DMUX_SEL = 00`, so the bus gets **SP**. This hits 18
    blocks: all 15 conditional/unconditional branches + BSR (`PC ← MAR`), JMP IDX, JSR IDX.
  * With `mar='ALU'` (`MAR ← MAR+1`), the mux selects the ALU output, which is computed from
    the bus. That is a **combinational loop** (bus = bus + 1). It hits 19 blocks:
    LDX/LDS/STX/STS/CPX (DIR/EXT/IDX), SWI, WAI, IRQ/NMI entry and **RESET** (vector low-byte
    address).

## D-02 — EA_CARRY captured every step (High)

* **Schematic** `/ALU/ALU_carry-in`: U18A ('74) D = `CARRY_OUT` (U_ALU_2 C4), CP = `CLOCK_N`
  (unconditional), Q = `EA_CARRY`. It is used by U68D only when `MAR←ALU` high byte (`EA_HI`).
  So `EA_CARRY` is the adder carry-out of **the immediately preceding step**, whatever that
  step did.
* **usim** updates `ea_carry` only in steps that load MAR (and not on ALU/DATA high-byte
  loads), so the carry survives intervening steps.
* **Script** `rel_target()` (all branches and BSR) has an intervening step
  (`st(src='ALU', temp=True)`) between `MAR.L ← PC.L + off` and `MAR.H ← PC.H + sign + EA_CARRY`.
  As drawn, `EA_CARRY` = carry(sign byte + offset) = 0 for forward and 1 for backward offsets,
  so the high byte always equals PC.H. **A branch can never cross a page.** The other 50 users
  (indexed EA, `mar_inc`) have the low-byte add in the directly preceding step and are fine.

## D-03 — Shift carry-out tap swapped (High)

* **Schematic** `/ALU/ALU_shift_rotate`: U7 74HCT299 with IO7 = DATA_7 (MSB), S0 = MODE_0,
  S1 = MODE_1. On a '299, S1:S0 = 01 shifts toward Q7 (DS0 → Q0; the bit leaving is Q7),
  and 10 shifts toward Q0 (DS7 → Q7; the bit leaving is Q0). The serial-fill wiring (U8 → DS0 /
  DS7) agrees that mode 01 is a 6800 *left* shift and mode 10 a *right* shift. But U9A (`ALU_C`
  source, same S1:S0) has I1a (mode 01) = **Q0** (U7 pin 8) and I2a (mode 10) = **Q7**
  (U7 pin 17): the bit that is *not* shifted out.
* **usim**: `c_res = Q7 if LEFT else Q0`, the opposite. The script comment
  ("while the '299 is shifting ALU_C is the bit falling out of it") assumes the same as usim.
* **Effect:** LSR/ASR (RIGHT mode, C loaded in the shift step) get C = old bit 7 instead of
  old bit 0. ROR's V trick (LEFT mode, expects `ALU_C` = Q7 = N) gets Q0.
  Affects LSRA/LSRB/LSR IDX/EXT, ASRA/ASRB/ASR IDX/EXT, RORA/RORB/ROR IDX/EXT.

## D-04 — Shift-V XOR uses the stored C flag (High)

* **Schematic** `/ALU` U59B: pin 4 = `CCR_C` (REG_CCR_2 Q), pin 5 = `ALU_N` (DATA_7), pin 6 =
  `ALU_V_shift_output` → U9B I1b/I2b. So in shift modes V = DATA_7 ⊕ **stored** C, as the
  flag stands before this step's mid-step edge.
* **Script** `CFG['SHIFT_V_C'] = 'ALU_C'` with the comment *"U9 pin 7, the new carry (as
  built)"*. The script itself has a `'CCR_C'` variant (C in the shift step, V one step later),
  and that is the variant matching the wiring. **usim** follows the CFG value.
* **Effect:** LSR/ASR load C and V in the same step, so V = N ⊕ old C instead of N ⊕ new C.
  ROR is affected as described in D-03.
* **Update (2026-12-05):** the U59B rewiring to stored C was deliberate (your Oct 2026 decision).
  The repo's `'ALU_C'` setting is stale. **The checked-in ROM images in
  `6800_microcode_bootrom/u6800/out/` were built with `'ALU_C'`.** Regenerating with `'ALU_C'`
  reproduces all six images byte for byte; `'CCR_C'` changes ROMs 0–4 (ROM5 unchanged). If those
  images are what's burned, LSR/ASR/ROR set V wrong on the board, and ROR's V is wrong too.

## D-05 — DAA carry flag (Medium)

* **Schematic** `/registers/CCR` U31B: C source for CCR_SEL 0 is `ALU_C` only (U9A → in
  HOLD mode the adder carry ⊕ OP_SEL_2, via U101C). There is no OR with the old C flag.
* **usim** `HW['DAA_C_OR'] = True`: C = old C OR adder carry. Motorola: DAA sets C if it was
  set or if the correction produced a carry.
* **Effect:** if C was set and adding the correction doesn't carry, the board clears C.
  Example: `$90 + $90` → A = `$20`, C = 1; DAA adds `$60` → A = `$80` with no carry, so
  C becomes 0 (should stay 1). After a valid BCD add that carries out, A ≤ `$3x`, so adding
  the correction never carries: **C is cleared on every decimal carry** and multi-byte BCD
  breaks. Raised to High on 2026-12-05.

## D-06 — ROM4 D7: CTRL_VEC_B0 vs CTRL_EXPANSION_4 (Low)

* **Script** `SIGNALS`: `('VEC_B0', 4, 7, False, 'CTRL_VEC_B0')`.
* **Schematic** `/microcode` ROM_4 pin 19 (D7) → net `CTRL_EXPANSION_4` → J14 pin 2 only.
  In `/interrupts`, the vector's bit 0 is U78A = `GND ∨ CTRL_BYTE_SEL`, so 0 for the low byte.
  No ROM bit reaches it.
* **Effect today:** none. `vector_fetch()` never sets `vecb0` and uses `MAR.L + 1` instead.
  (That `MAR.L + 1` step is itself hit by D-01.)

## D-07 — PC/SP/X load timing (Info / modeling)

* **Schematic:** PC = 74HCT161, `~PE` **synchronous at CLOCK↑**, so it samples the bus at the
  end of the step. SP/X = 74HCT193, `~LOAD` low while CLOCK is low: an **asynchronous,
  transparent** load whose final value is the bus at CLOCK↑ (U109, U80/U94).
  A/B/IR/TEMP/R/MAR/CCR latch at the mid-step edge.
* **usim** commits all register loads at the mid-step edge.
* **Effect:** none when the bus is stable for the whole step. It matters if the bus source
  changes at the mid-step edge (for example R or the MAR mux output). The new simulator samples
  the bus separately for each edge.

## D-08 — ALU logic ops use un-inverted B (Info)

* **Schematic** `/ALU`: U19 (AND), U21 (OR), U38/U40 (XOR) take `/ALU/B0..7`, the B-mux
  output *before* the `OP_SEL_2` XORs U23/U35. Only the adder sees inverted B.
* **usim:** `res = {'AND': d & b2, ...}` with `b2` already inverted.
* **Effect today:** none. The microcode never combines `inv` with a logic op.

## D-09 — Interrupt sample vs I-flag update race (Low, needs decision)

* **Schematic:** `INT_TAKING_RAW` (U18B) is clocked by `LATCH_CLEAR` = NOR(CLOCK, UEND_BAR)
  (U74A, one gate after CLOCK↓). The I flag (REG_CCR_3A) is clocked by `CLOCK_N` AND
  `CTRL_CCR_I_LD` (U2F + U58C, two gates after CLOCK↓). Its output feeds `IRQ_REQ` (U72B) →
  `INT_PENDING` → U18B D.
* In a single-step UEND instruction that loads I (CLI, SEI, TAP), whether the sample sees the
  old or new I depends on propagation delays. That is not determinable from the schematic.
* **usim** uses the old (pre-commit) CCR.
* **Decision needed:** model "old I" (likely, given the gate counts), or flag it as
  indeterminate?
* **Update 2026-12-05 (interrupt lockstep):** the simulator models "old I". With IRQ already
  low and I set, `CLI` therefore lets one more instruction run before the IRQ is taken; the
  reference takes it straight after CLI. This shows up in `programs/d09.asm` and in the boot
  ROM's POST stage A (BEL, then CLI). Software can't tell the difference, but on the board the
  outcome is a race between two gates, so it may differ from board to board or with
  temperature. The same applies to SEI and TAP in their UEND step. (RTI is not affected: it
  pulls the CCR first.)
* **Prototype:** `sim6800.variants` preset `board+D09` (`I_LOAD_EARLY`) moves the I load of
  CLI, SEI and TAP into a step before UEND (+1 step each), so the sample always sees the
  settled flag. With it `d09.asm` and all other programs match, and the boot ROM runs in
  lockstep from reset through POST (link check and IRQ test) to the monitor prompt (760,000
  instructions).
* **Applied (2026-12-05, your option 1):** `ucode_gen.CFG['I_LOAD_BEFORE_UEND'] = True`
  (`LEGACY_CFG` has it off). Only ROM3 changes. The images equal the proven prototype, every
  program including `d09.asm` matches, and the boot ROM runs in lockstep to the monitor.

## D-17 — NMI edge lost during NMI_CLR (Low)

* **Schematic** `/interrupts`: NMI_PENDING is U69A ('74), clocked by the NMI edge. Its
  asynchronous clear is `CTRL_NMI_CLR_BAR` gated with CLOCK low (U71A → U72A), asserted in the
  `VEC.L → MAR.L` step of the IRQ/NMI entry (block `$02`) and of WAI.
* **Effect:** an NMI edge that falls in the CLOCK-low half of that step arrives while the clear
  is held, so the flop never sets: that NMI is lost. An edge earlier in the step steals the
  vector and is serviced; a later one is serviced after the handler's first instruction.
  Shown by `tests/test_interrupts.py::test_nmi_during_irq_entry`. The window is half a
  microstep (0.5 µs at 1 MHz) once per IRQ entry or WAI wake.
* **Fix path:** none in microcode (any clear of an edge latch has such a window); a hardware
  change would be a second flop or a pulse-stretcher on NMI.
* **Decision (2026-12-08): accepted.** A fix needs a new board. The window is half a microstep
  per IRQ entry or WAI wake; software that depends on every NMI edge (counting pulses) can miss
  one arriving exactly then. The FPGA version (fpga/) reproduces the board, so it has the same
  window.

## D-10 — Hexseg GAL source missing (Resolved by `f9e5dd5`)

* **Was:** no `.pld`/`.jed` for U107/U108 in the repo.
* **Now:** `HEXSEG/hexseg.PLD` (CUPL) and `HEXSEG/hexseg.jed` were added. The table is the standard
  hex font, and CUPL's expanded equations match it for all 16 inputs. Their pin assignment does
  not match the board: see D-15.

## D-11 — ESP32 firmware expander map vs schematic (Resolved by `0bea205`)

* **Was:** the firmware drove NMI on U79 GPB6 (really INT_TAKING_BAR, a '74 output), read
  N and Z swapped, and assumed a different 0x22 map.
* **Now:** `expanders.c/.h`, `mcp_io.c/.h` and the bridge README match the netlist:
  * U79: GPB0–5 = C V N Z I H, with N/Z swapped back into CCR order when decoded; GPB6 =
    INT_TAKING_BAR (input only); GPB7 = IRQ (R56).
  * U113 (0x22): GPB0 = NMI (R105), GPB1 = RESET_LATCH_BAR, GPB2 = HALT, GPB3–7 = UADDR_0–4.

  Checked pin by pin against the extracted netlist. Nothing left open.

## D-12 — `system.py` memory/I-O model vs schematic (Low)

* **Schematic:** I/O decodes on A1:A0 only, so `$8000–$8003` repeat every 4 bytes over
  `$8000–$9FFF`. Nothing drives the bus for reads of `$8002`, `$8003` or `$A000–$DFFF` (pull-ups
  give `$FF`). `TX_EMPTY` is a real flop: cleared by a CPU write, set by the ESP32 and by reset.
* **system.py:** exact-address decode only; returns `$FF` for all unmapped reads; status bit 1
  is always 1.
* **Effect:** the new simulator reports those reads as floating-bus errors by default
  (downgradable to warnings, value `$FF`).

## D-13 — Microcode-LED sheet unconnected (Low)

* **Schematic** `/microcode/microcode_LEDS` (`microcode_leds.kicad_sch`): D1–D25 and R14–R38
  have no labels, no hierarchical pins and no power symbols. The LED anodes are unconnected,
  and the common resistor rail ends in an open wire end at (74.93, 111.76).
* **Effect:** none on CPU behaviour; the microcode LEDs would not light. Not modeled.

## D-15 — Hexseg GAL pin order vs board wiring (Medium)

* **CUPL** `HEXSEG/hexseg.PLD`: `PIN 12 = !sa; PIN 13 = !sb; … PIN 18 = !sg;` with no DP and
  nothing on pin 19. The JEDEC agrees: simple mode, pins 12–18 combinational active-low outputs,
  and pin 19 AC1 = 1 (input, output off).
* **Schematic** `/serial io/7seg_display`: U107 pin 12→R79→LED1.5, 13→R80→LED1.10, 14→R81→LED1.9,
  15→R82→LED1.1, 16→R83→LED1.2, 17→R84→LED1.4, 18→R85→LED1.6, 19→R86→LED1.7. U108→R87–R94→LED2
  is wired the same way. The schematic symbol's pins are numbered only. Using the SA56-11 datasheet
  pinout (1 e, 2 d, 4 c, 5 DP, 6 b, 7 a, 9 f, 10 g), the board wants pins 19…12 = a b c d e f g DP.
  That is the reverse of the PLD, offset by one pin.
* **Effect as built:** DP shows a, g shows b, f shows c, e shows d, d shows e, c shows f, b shows
  g, and a is never lit. The digits are unreadable: for example, `1` and `7` differ only in the
  DP. The full per-nibble table is in `SURVEY.md` §7.
* **The simulator** derives the segment outputs from the JEDEC plus the netlist, so it shows
  exactly this. Fixing it needs either the PLD pins changed to `19 = !sa … 13 = !sg, 12 = DP` and
  the GAL reprogrammed, or the board rewired.
* **Fixed (2026-12-05):** `HEXSEG/hexseg.PLD` rev 02 has `PIN 19 = !sa … PIN 13 = !sg`, pin 12
  (DP) unused. No CUPL compiler was available, so `hexseg.jed` was produced by moving each
  output macrocell of the CUPL-compiled rev 01 fuse map to its new pin (`sim/tools/gal_remap.py`:
  product-term rows, XOR, AC1 and PTD bits). That keeps CUPL's verified logic unchanged; the
  product terms use only the pin 2–5 input columns, which don't depend on the macrocell. The
  simulator, evaluating the new fuses through the board wiring, lights exactly the PLD's TABLE
  for all 16 values (`tests/test_display.py`); both checksums are valid as stored. Recompiling
  rev 02 in WinCUPL should give an equivalent map. The other CUPL outputs in `HEXSEG/`
  (`.doc`, `.sim`, `.abs`, …) are from the rev 01 compile. Both GALs (U107, U108) need
  reprogramming.

## D-16 — 7-segment digit orientation and order (Resolved: not an issue)

Resolved 2026-12-09 as not an issue (decided by the board's owner). The analysis below is kept
for the record; nothing needs changing in the PLD, the PCB or the simulator.

* **PCB** `6800_CPU.kicad_pcb`: LED1 (U107, low nibble) is at (38.0, 26.7) and LED2 (U108, high
  nibble) at (58.2, 26.7). Both use footprint `DIP10_SA56-11_KNB`, rotated −90°, under an
  upright `DISPLAY` silkscreen. Pads 1–5 run right to left along the top edge and pads 6–10 left
  to right along the bottom.
* **Datasheet** (SA56-11, top view): pins 1–5 run left to right along the bottom. So each digit
  is rotated 180° relative to the silkscreen: upside down, with the DP at the top left.
* **Effect:** read with the board upright, the low nibble is on the left and the digits are
  inverted. Turn the board 180° and the digits are upright with the high nibble on the left,
  which is the correct reading order. Still unconfirmed on the board. The GAL fix (D-15) does
  not compensate for it: if the digits really are upside down, the PLD could also rotate the
  font (a↔d, b↔e, c↔f); the digit order can only be changed by software (swap nibbles) or
  wiring. The CLI draws the digits upright in reading order (high nibble left).

---

## Fix-path verdicts (review of 2026-12-05)

A proposal from another session was checked against the netlist and `ucode_gen.py`. **Nothing
below has been implemented or simulated.** Each workaround is to be proven in the simulator (which
models the board as drawn) before any ROM is burned. Step counts are estimates; every block must
stay within 32 steps (longest today: WAI 22, SWI 21, `$02` interrupt entry 19).

Hardware facts these verdicts rely on (netlist):
* Adder carry-in = `OP_SEL_2 ⊕ ((ALU_CIN ∧ CCR_C) ∨ (EA_HI ∧ EA_CARRY))` (U59A, U57D, U58A, U68).
  `EA_HI = MAR_LD ∧ MAR_SEL = ALU ∧ BYTE_SEL`. There is no "+1 with TEMP": a forced carry-in of 1
  needs `OP_SEL_2`, which also inverts B.
* TEMP feeds only the ALU B input; it is not a bus source.
* MAR byte gating (U92): with `MAR_SEL` = SP or PC, both MAR bytes load regardless of BYTE_SEL.
  Only `MAR←ALU`/`MAR←DATA` are byte-selected.
* The DAA correction is computed from the data bus (DATA_1–7) plus flags, not from register A.
* VEC.H is always `$FF`. VEC.L changes when `NMI_CLR` fires and whenever NMI_PENDING or
  RESET_LATCH change.
* The '299 can load from the bus (LOAD) and drive the bus (`src=SHIFT`) in HOLD mode, so it can
  serve as a scratch byte.

| ID | Proposal | Verdict | Working approach (sketch) | Est. cost |
|---|---|---|---|---|
| D-04 | Set `SHIFT_V_C = 'CCR_C'` | **Agreed.** Board intentional, repo config stale | Regenerate with `'CCR_C'` | ROM0–4 change |
| D-03 | LSR/ASR take C from the adder, like ROR | **Agreed** (applies to the `'CCR_C'` variant; ASL/ROL already use the adder) | LOAD step also computes `R ← m AND 1`; then `R + $FF` loads C (HOLD mode, adder path) | +1 step for LSR/ASR |
| D-05 | Add the correction to a constant | **Doesn't work:** the correction is computed from whatever is on the bus, so A must be on the bus | `TEMP←A` and `R←A+DAA` in one step; `A←R` (N/Z); `R←A−TEMP` (= correction `$00/06/60/66`); `TEMP←R`; `R←R+TEMP`; `R+TEMP` loads C (3 × correction carries iff correction ≥ `$60`) | ~+4 steps; software fallback stays valid |
| D-01 vectors | Re-read VEC, +1 into MAR | **Unsafe:** VEC changes after `NMI_CLR`, or when an NMI arrives during IRQ/SWI entry | In the `VEC.L→MAR.L` step also compute `R ← VEC.L + 1`; later load `MAR.L` from R | 0 steps |
| D-01 branches/BSR | Target into R, PC from R, recompute low byte | **Right idea, but the order as written fails** (offset vs sign both need TEMP: this is D-02) | `TEMP←sign`; `R←PC.H+sign`; `TEMP←offset` (MEM again); `PC.L+TEMP` (EA carry); `R←R+0+EA` (dummy `MAR.H←ALU`); `PC.H←R`; `R←PC.L+TEMP`; `PC.L←R`. For BSR the pushes go between the `TEMP←offset` and `PC.L+TEMP` steps (they touch neither TEMP nor R). Also fixes D-02 | ~+2 steps |
| D-01 JMP/JSR IDX | (same) | **Agreed in principle** | `X.L+off` (EA); `R←X.H+0+EA`; [JSR: shuffle hi→TEMP via the '299]; `R←X.L+off`; PC from R | ~+1 step |
| D-01 16-bit LD/ST | Latch the low byte into TEMP, +1 from TEMP | **Doesn't work:** no TEMP+1 path; for EXT, TEMP already holds the address high byte; for IDX, the low address byte is never on the bus; CPX uses TEMP and R; LDX IDX overwrites X.H | DIR/EXT: '299 holds the address low byte (LOAD while it is on the bus), R holds the high byte; `SHIFT+1→MAR.L`, `R+0+EA→MAR.H` (DIR: `VEC.H($FF)+1+EA`). IDX: `X_INC`, recompute `X+off`, `X_DEC` (counters change at the step boundary); LDX IDX parks the high operand in the '299. CPX EXT re-reads the address high byte from PC−2 | DIR/EXT 0; IDX 0–1; CPX IDX +1; CPX EXT ~+3 |
| D-14 | Flip BYTE_SEL on PC-load steps | **Agreed, once D-01 is fixed** (PC then loads only from MEM or R; the full `MAR←SP` load in `jsr_tail` ignores BYTE_SEL) | Invert BYTE_SEL in `encode()` when `dst=PC`; assert no other byte user in that step | 0 steps |
| D-02 | High add directly after low add | **Not possible as written** (see D-01 branches) | Covered by the branch reorder | — |
| D-15 | PLD pins 19 = !sa … 13 = !sg, 12 = DP off | **Correct.** Deferred until you check the board | — | — |
| D-06, D-08, D-12, D-13 | Rename / by design / update `system.py` / intentional | **Agreed** | — | — |
| D-09 | Model "old I" | **Agreed.** The simulator will do this | — | — |

Net: no board rework is required. The two-pin swap on U9A (D-03) remains an optional
alternative to the code fix.

### Applied (2026-12-05)

All of the microcode workarounds above were first prototyped on a private copy of
`ucode_gen.py`, proven on the board-as-drawn simulator, and then (your option 2) ported into
`ucode_gen.py` as `CFG` switches set to the board: `SHIFT_V_C='CCR_C'` (D-04),
`SHIFT_C_TAP='SWAPPED'` (D-03), `MAR_READBACK='MUX'` (D-01, D-02), `PC_LOAD_BYTE_SWAP=True`
(D-14), `DAA_C_OR=False` (D-05). `out/` was regenerated. The port is byte-identical to the
proven prototype, and `LEGACY_CFG` reproduces the old images byte for byte. Evidence:

* all 12 test programs match with ideal and with board reset (`tests/test_variants.py`); each
  fix on its own fixes exactly its target programs (`REPORT.md`, "Microcode variants");
* the boot ROM runs from a real board reset through the whole POST (733,786 instructions) in
  lockstep;
* DAA matches `ref6800.py` on all 1024 (A, H, C) inputs;
* `equiv.py 200` (the repo's `usim.py`, now following the same switches, against `ref6800.py`)
  passes all 196 opcodes, and `system.py micro` boots through every POST stage (including the
  IRQ test with its mock ESP32) into the monitor and runs its scripted session.

Differences from the sketches above, found while building them:

| ID | As built in the prototype | Cost (incl. fetch) |
|---|---|---|
| D-04 | as proposed (`'CCR_C'`); RORA/RORB/ROR get 2 steps shorter | −2 for ROR |
| D-03 | as proposed; C loads in its own HOLD step (the shift step can't, U9A taps the '299 there) | +1 LSR/ASR |
| D-05 | `TEMP←A, R←A+corr`; `A←R (N,Z)` **and** `R←R−TEMP` in one step; `TEMP←R`; `R←R+TEMP`; `R+TEMP` loads C | +3 (DAA 4 → 7) |
| D-01 vectors | as proposed: `R←VEC.L+1` in the `VEC.L→MAR.L` step, later `MAR.L←R` | 0 |
| D-01 branches/BSR | as proposed (sign into TEMP, `R←PC.H+sign`, offset re-read, low add, `R+EA` with a dummy `MAR.H←ALU`, `PC.H←R`, low add again, `PC.L←R`) | +2 |
| D-01 JMP/JSR IDX | target hi into R via the EA carry; JSR parks it in the '299 and moves it to TEMP for `jsr_tail` | +1 |
| D-01 16-bit DIR/EXT | address low byte captured in the '299 by a separate `MEM→'299` step (it can't share the `MEM→MAR.L` step: the '299 loads from the **phase-B** bus, which already reads the new address). EXT keeps the high byte in R; DIR uses `$FF+1+EA` | +1 each (sketch said 0) |
| D-01 16-bit IDX | `X_INC`, recompute `X+off`, `X_DEC` in the high-byte step; STX counts in its own step (X is on the bus while RAM latches); LDX/CPX park the high operand in the '299 | +1 each |
| D-01 CPX EXT | no re-read needed: MAR+1 is formed right after the high operand is read, while R still holds the address high byte | +1 (sketch said ~+3) |
| D-14 | `encode()` flips BYTE_SEL on every bus→PC step, asserting no other BYTE_SEL user in it | 0 |

Longest block after all fixes: still 22 (WAI). The new images have **not been burned** yet.

## Superseded notes (from your known-issue list)

These were **refuted** by the current schematic (details in `SURVEY.md` §8): DST '139 A1 tied
to GND; no ROM slot for PC_INC/SP_INC/SP_DEC/MAR_DMUX_SEL; HALT latch clocked by
CTRL_HALT_WAI / WAI can't resume. "CTRL_ALU_OE has no ROM slot" is true but harmless (the ALU
output enable is bus-source code 5). "NMI clear via CTRL_NMI_CLR_BAR on ROM5 D7" is confirmed.
