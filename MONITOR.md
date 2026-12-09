# Monitor reference

The boot ROM (`boot.asm`, burned at `$E000`) runs a power-on self-test and then a serial
monitor. The monitor is the same whether you reach it through the ESP32 bridge page, the
bridge's USB console, or the simulators.

## Talking to it

* Line ends are **CR**. LF is ignored, so CR LF also works. Set your terminal to send CR
  on Enter.
* Commands are single letters, upper or lower case. Addresses and bytes are hex, with no
  `$` or `0x`.
* Banner and prompt:

      6800 DISCRETE CPU - MONITOR 1.0  (? = help)
      >

* The two-digit display shows `FF` once the monitor is running (see the POST table in
  `6800_microcode_bootrom/u6800/README.md` for the stages before that).
* An unknown command prints `?`. Press Enter on an empty line to get a fresh prompt.

## Commands

| Command | What it does |
|---|---|
| `?` | Print the short help. |
| `L` | Load S-records. Paste or send an S19 file. It prints one `.` per good record and `?` per bad one, then `LOADED, ERRORS=n START=aaaa`. Only `S1` (data) and `S9` (start address) records are used; `S0`/`S5` are skipped. The display shows each record's high address byte, `EE` after a bad record, `FF` when the `S9` arrives. A record whose bytes don't read back (ROM, or no RAM there) counts as bad. |
| `G aaaa` | Call the routine at `aaaa`. SP is set to `$7EFF` and the monitor's return address is pushed, so a program that ends with `RTS` returns to the prompt. |
| `G` + Enter | Same, using the start address from the last loaded `S9` record. |
| `M aaaa` | Examine and deposit. Shows `aaaa  hh`; type two hex digits to store a byte, a space to skip to the next address, Enter to finish. |
| `D aaaa` | Dump 128 bytes (8 lines of 16) starting at `aaaa`. |
| `R` | Show the registers saved by the last `SWI` or NMI break (`CC B A X PC SP`), or `NO BREAK YET`. |
| `C` | Continue after a break (does an `RTI`). The saved registers can be edited first with `M`, see below. |

## Typical session

```
>L
(send the .s19 file)
...
LOADED, ERRORS=0 START=0100
>G
```

To get a `.s19` from assembly, see `examples/README.md`.

## Memory map the monitor assumes

| Range | Use |
|---|---|
| `$0000–$7EFF` | RAM for your programs. The examples start at `$0100`. |
| `$7F00–$7FFF` | Monitor stacks, vectors and workspace. Don't use it. |
| `$8000` | Serial data (read = received byte, write = transmit). |
| `$8001` | Serial status: bit 0 = receive byte ready, bit 1 = transmit empty. |
| `$8002` | The two-digit hex display (write). |
| `$E000–$FFFF` | Boot ROM. |

## Interrupts and breaks

The ROM's hardware vectors jump through three RAM vectors, each holding the 16-bit address
of a handler:

| Vector | Address |
|---|---|
| IRQ | `$7F80` |
| SWI | `$7F82` |
| NMI | `$7F84` |

* By default SWI and NMI enter the monitor's break handler: it prints `BREAK`, saves the
  registers and returns to the prompt. Use `R` to see them and `C` to continue.
* A program can take over an interrupt by storing its own handler address in the vector (see
  `examples/3_button.asm`, which saves the monitor's NMI vector, installs its own, and puts
  the old one back when done). The default IRQ handler is a bare `RTI`.
* To change registers before `C`, edit the saved frame with `M`. It sits at `$7FA8` as
  `CC B A XH XL PCH PCL`.
* Pressing NMI while a program runs breaks back to the monitor, which is how you stop the
  endless demos.

## Bridge control bytes

The ESP32 bridge (and the simulators' stand-in for it) reacts to three bytes the CPU sends;
they never reach the terminal. The POST uses them to test the link, and your own programs
can too.

| CPU sends | Bridge does |
|---|---|
| `$05` ENQ | Replies `$06` ACK. |
| `$07` BEL | Pulls IRQ low. |
| `$11` DC1 | Releases IRQ. |
