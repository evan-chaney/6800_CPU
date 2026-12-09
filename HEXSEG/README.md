# HEXSEG — hex-to-seven-segment decoder for the display

The two-digit hex display on the board (digits LED1 and LED2) is driven by two
**ATF16V8B** GALs, **U107** (low nibble) and **U108** (high nibble). Both are programmed with
the same file. Each decodes a 4-bit value (`0`–`F`) from the display latch into the seven
segment outputs of its digit (active low, common-anode digits).

## Programming the GALs

Program **`hexseg.jed`** into both chips with any programmer that supports the GAL16V8 /
ATF16V8B and reads JEDEC files. Use the device type for the chip you have (the ATF16V8B is
programmed like a GAL16V8, and the source is written for `g16v8as`).

Check after assembly: at power-on the POST shows its stage numbers on the display
(`01`…`0A`), then `FF` when the monitor is ready. Every digit should look right. If a digit
shows scrambled segments, the `.jed` in use doesn't match the board's GAL-to-LED wiring; see
D-15 in `sim/DISCREPANCIES.md` and use the newest `hexseg.jed` in the repo.

## Files

| File | What |
|---|---|
| `hexseg.PLD` | Source (CUPL). The table maps each hex digit to its segment pattern, with the pin assignment at the top. Edit this to change the font or the pins. |
| `hexseg.jed` | Compiled JEDEC fuse map. This is what you program. |
| other files | Compiler byproducts (`.abs`, `.doc`, `.mx`, `.sim`, `.so`, `.wo`, `.si`, `.im`, `.pdf`). Not needed to program the chip. |

## Rebuilding

Open `hexseg.PLD` in WinCUPL (or any CUPL compiler targeting `g16v8as`), compile, and
replace `hexseg.jed`. The simulator in `sim/` reads `hexseg.jed` directly, so after a
change run its tests (`cd sim && pytest`, see `sim/README.md`) to see what the display shows.
