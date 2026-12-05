# Reference toolchain

```
tools/setup.sh           # fetch pinned sources, build into tools/build/bin
tools/setup.sh --clean   # same, from scratch
```

Needs git, a C compiler, make and network access to github.com. Produces:

| Binary | What |
|---|---|
| `tools/build/bin/board6800` | Reference emulator: Fuzix Compiler Kit 6800 core + board wrapper. See `emu6800/PATCHES.md` |
| `tools/build/bin/as6800`, `ld6800`, `nm6800` | Fuzix-Bintools, used to cross-check assembler output |

Pinned commits are in `setup.sh` and written to `tools/build/VERSIONS`.

```
board6800 [-n MAX] [--rom ROM.bin] [--rx TEXT] [--rx-file FILE] PROG.s19...
```

## Assembler evaluation

Two assemblers were tried against the requirements (S1/S9 output, symbols and a listing with
addresses).

| | `asm6800.py` (in this repo) | Fuzix `as6800`/`ld6800` |
|---|---|---|
| S1/S9 S-records | Yes (`-S`) | No: needs a converter from the absolute binary plus the link map |
| Symbols | Yes, absolute (`-s`) | `ld6800 -b` strips them. Absolute values have to be rebuilt from `nm6800` on the object plus segment bases from the map (works for single-file programs) |
| Listing | Yes, absolute addresses | Yes, but addresses are relative to each segment |
| Syntax | Motorola style (`ORG`, `FCB`, `EQU`); same as `boot.asm` | Fuzix style (`.code`, `.byte`, lowercase) |
| Runs in a browser (Pyodide) | Yes, pure Python | No (C) |
| Maturity | Home-grown, used for the boot ROM | Heavily used as the 6800 C compiler's backend |
| Encoding check | **Byte-identical to `as6800` for all 197 documented opcodes** (one instruction per opcode, every addressing mode, assembled by both) | — |
