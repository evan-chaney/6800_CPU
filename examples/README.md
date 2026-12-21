# Example programs

Small RAM programs for the board. Each has an `.asm` and a matching `.s19` (Motorola
S-records, what the monitor's `L` command reads). All of them start at `$0100`.

| Program | What it does |
|---|---|
| `1_count.asm` | Counts 00–99 in decimal on the two-digit display, forever. `DELAY` sets the speed (smaller = faster). Press NMI to break back to the monitor. |
| `2_fibonacci.asm` | Prints the Fibonacci numbers in decimal on the serial terminal, with the low byte in hex on the display. Stops after 46368 and returns to the monitor. |
| `3_button.asm` | Halts in `WAI` until you press NMI, prints a line each time, and returns to the monitor after 10 presses. Needs the NMI button (or the bridge page's Break button). |
| `4_pi.asm` | Pi by Bellard's formula, shown on the two-digit display: `03`, `14`, `15` (3.1415), one pair at a time with a pause between, then it stays on `15`. `DIGITS` (currently 3) sets how many decimal places are worked out. No serial output. It ends in an idle loop and never returns to the monitor, so press Reset or NMI to leave it. Start it with `G 0100`: its `.s19` has start address 0000 (see below). |
| `5_pi100.asm` | Prints pi to 100 decimal places on the serial terminal (Bellard's formula, fixed-point long division one byte at a time). The display shows a pass counter while it computes, then the last two digits as they are printed. Takes a few minutes on the real board. |
| `bellard.py` | Not a board program: the Python reference for the same algorithm, using only shifts, adds and subtracts. `python3 examples/bellard.py` prints 1000 digits of pi. |

## Run one

1. Open the monitor (bridge page, USB console or a simulator) and wait for the `>` prompt.
2. Type `L`, then send the `.s19` file: paste it into the terminal, or use the bridge page's
   S-record upload.
3. When it prints `LOADED, ERRORS=0 START=0100`, type `G` and Enter. For `4_pi` the line ends
   `START=0000`; type `G 0100` instead (a bare `G` would jump to address 0).

With the ESP32 bridge you can skip steps 2–3: upload the `.s19` from the page (leave
"run after load" checked), or `POST /upload?run=1`. See `cpu6800-bridge/README.md`.

The monitor commands are in `MONITOR.md`.

## Run in the browser

The web simulator (https://evan-chaney.github.io/6800_CPU/, docs in `web/README.md`) lists every
`examples/*.asm` in its example menu, so no download or `.s19` is needed. It can also open your
own `.asm` file (Open file, or drop it on the editor), highlight the source line the CPU is on,
and step back. *Load & run* puts a RAM program in memory and starts it with `G`, like the monitor.

## Build your own

Assemble with the repo's assembler (plain Python 3, no packages):

```
python3 6800_microcode_bootrom/u6800/asm6800.py examples/1_count.asm -S 1_count.s19
```

It prints `warning: N bytes outside window`. That's expected: the assembler is mainly used
for the boot ROM, and RAM programs sit outside its ROM window. The S-record output is
complete. Useful options: `-l FILE` (listing), `-s FILE` (symbols), `-D NAME=VALUE`
(override an `EQU`, e.g. `-D DELAY=1` for a faster counter).

Source format is Motorola style: labels in column 1, `*` starts a comment line, `ORG`, `EQU`,
`FCB`, `FCC`, `END start`. Hardware you can use from a program:

| Address | Use |
|---|---|
| `$8000` | Serial data (read = received byte, write = send) |
| `$8001` | Serial status: bit 0 = byte received, bit 1 = ready to send |
| `$8002` | Two-digit hex display |

The S-record's start address (the `S9` record, used by a bare `G`) is the value of a label called
`START`, not the operand of `END`. If your program has no `START` label the start address is 0;
start it with `G 0100` (or whatever your `ORG` is). `4_pi.asm` names its entry `PI_DIG`, so it is
affected.

Programs may use RAM from `$0000` to `$7EFF`. End with `RTS` to return to the monitor
(`G` pushes the return address). Assembling with `-D` or editing the `.asm` changes the
`.s19`, so regenerate it before loading.
