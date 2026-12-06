# emu6800 for this board

**The 6800 core is not patched.** `tools/setup.sh` builds `test/6800.c` from the Fuzix Compiler
Kit unmodified, at a pinned commit, and links it with `board6800.c`, which replaces the kit's
`test/emu6800.c` driver.

| Source | Commit |
|---|---|
| Fuzix-Compiler-Kit (`test/6800.c`, `test/6800.h`) | `7b2a72edea6967e7df0b32e1e898fdea1754cc67` (2025-09-07) |
| Fuzix-Bintools (`as6800`, `ld6800`, `nm6800`; cross-check only) | `791db957f9fb451dfb0b7faf8a77aa435a75ed7b` (2025-08-30) |

## What `board6800.c` changes compared with the kit's `emu6800.c`

| | Kit `emu6800.c` | `board6800.c` |
|---|---|---|
| Memory | 64 KiB RAM everywhere, `$FExx` = emulator I/O | Board map: RAM `$0000–$7FFF`; I/O `$8000–$9FFF` decoded on A1:A0; nothing at `$A000–$DFFF`; ROM `$E000–$FFFF` (writes ignored) |
| Console | writes to `$FEFE` go to stdout; `$FEFF` exits | `$8000` data / `$8001` status, as on the board. Ideal ESP32 stub: TX_EMPTY always 1; RX bytes from `--rx`/`--rx-file`, RX_READY while queued |
| Display | — | writes to `$8002` (+4n) are reported as `disp` events |
| Program load | raw binary at `$0000`, reset vector forced to `$0100` | S-records (RAM/ROM only; anything else is an error) and/or an 8 KiB ROM image; normal reset through `$FFFE` |
| Output | program output only | one JSON line per instruction: PC, A, B, X, SP, CC, cycle count, memory writes, events |
| Stop | write to `$FEFF` | `BRA *` (halt), `WAI` with nothing left that could wake it, or `-n` instruction limit |
| Interrupts | none driven | `--irq N:M` (IRQ low from after instruction N to after M), `--nmi N` (edge after instruction N), and the ESP32 bridge (`BEL`/`DC1` sent during instruction k pull/release IRQ after k+1; `ENQ` queues `ACK`; `--no-bridge` turns it off). A record whose call took an interrupt carries `"int"` and covers the entry plus the handler's first instruction. While waiting in WAI the next scheduled stimulus is applied at once |
| IRQ ending a WAI | upstream clears the wait state before vectoring, so the frame is pushed a second time | SP raised by 7 before the call, so the duplicate push rewrites the same frame in place; those 7 writes are dropped from the log (a 6800 pushes only in WAI) |
| Typed input | — | `--script FILE`: steps `wait<TAB>send`; after each instruction, if RX is empty and the serial output ends with `wait`, `send` is queued (bridge control bytes don't count as output). Same rule as the simulator's `SerialScript` |
| Start state | reset through `$FFFE` | optionally `--sp`, `--push WORD`, `--pc` after reset (the harness's `--go`, emulating the monitor's `G`) |
| WAI with a masked IRQ | upstream clears the wait state and carries on after WAI | stays waiting: a 6800 wakes only for NMI or an unmasked IRQ (the wrapper calls the core only then) |
| CPU | selectable | always `CPU_6800` with `INTIO_NONE` (no on-chip RAM or I/O) |
| DAA | Motorola's table, with a typo in one row (`add = -0x66` for C=1 / upper 0–3 / H=1 / lower 0–3) and no correction outside the table | every DAA recomputed with the 6800's correction logic (as `ref6800.py` and MAME): equal to Motorola's table (M6800 Programming Reference Manual, Appendix A) wherever it is defined. Outside the table the harness does not compare A/N/Z/C; this only makes programs such as the boot ROM POST take the hardware's path |
| CCR bits 7–6 | stored in `cpu.p`, cleared by reset | forced to 1 after reset and after every instruction, as on a real 6800 (otherwise SWI/WAI push `$0x–$3x` until a TAP or RTI happens to set them) |

Floating reads (`$8002/$8003` (+4n), `$A000–$DFFF`) return `$FF`, which is what the data-bus
pull-ups R6–R13 give, and are reported as `float` events. Reads of RAM that was never written or
loaded are reported as `uninit` (both sides start with RAM = 0). The harness decides whether
those events are errors.

## Plain 6800 mode, confirmed

`CLC; LDX #$0001; CPX #$0002` leaves C clear, and `LDX #$8000; CPX #$0001` sets N with V clear.
That's the 6800 behaviour (N and V from the high byte only, C unaffected). A 6801/6803 would set
C in the first case, and in the second would give N clear, V set. Cycle counts in the smoke test
match the 6800 tables: LDAA imm 2, STAA ext 5, LDX imm 3, STX dir 5, LDAB dir 3, ABA 2, BRA 4.

## Known limits of the core (upstream comments)

* No dummy bus cycles are issued as callbacks, so the reference makes only the real operand
  reads and writes. Any extra reads the board's microcode makes appear only in the simulator.
* Undocumented 6800 opcodes follow the core's own guesses; the harness treats executing one as
  a test problem, not a comparison.
* Interrupts are sampled between instructions; the timing convention shared with the simulator
  is in `sim/sim6800/core/run.py`.
