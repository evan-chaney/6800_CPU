# Web simulator

The microstep simulator (`sim/sim6800`, Python) running in the browser with
[Pyodide](https://pyodide.org). It's a static site: no server code.

```
python3 web/build.py                     # -> web/dist (about 240 KB, Pyodide comes from the CDN)
python3 -m http.server -d web/dist 8000  # then open http://localhost:8000
```

`node web/ui_test.js` checks the built site in headless Chromium (needs Playwright): that the
controls that need the simulator are off while it loads, the monitor banner, every digit value's
segments in both digits, the one-light-per-bit register view, no page errors.

Opening `index.html` straight from disk doesn't work (the page fetches files and starts a
module worker); serve the directory. `--local-pyodide DIR` copies a Pyodide runtime (the npm
package directory) into the site for use without network access to the CDN.

**GitHub Pages:** `.github/workflows/pages.yml` builds and publishes the site on every push to
`main`. One-time setup: Settings → Pages → Source: *GitHub Actions*. Pages needs a public
repository on GitHub Free (or a paid plan for a private one; the published site is public
either way).

## What's in it

| File | What |
|---|---|
| `index.html`, `style.css`, `app.js` | The page: editor, board (7-segment digits, J13 LEDs, buttons), serial terminal, CPU and disassembly, microcode view, memory |
| `worker.js` | Web Worker (module): loads Pyodide, unpacks `sim.zip`, drives `sim6800.web.Session` |
| `build.py` | Builds `dist/`: the static files, `sim.zip` (the simulator and the repo files it reads), `boot_snapshot.json` (the board at the monitor prompt, after the boot ROM's POST), `examples.json`, `config.js` |
| `demos/` | Extra example programs for the menu (besides `examples/`) |

## Features

* **Program:** editor with the examples; *Load & run* (RAM program into RAM + `G`, or ROM
  program replacing the boot ROM + reset); *Load via monitor (L)* types `L` and the S-records
  into the monitor, then `G`, as on the board; *Open file…* (or dropping a file on the editor)
  loads a local text file of up to 256 KB (Ctrl+Z undoes it); *Share* puts the program in the
  URL (`#p=…`, deflate + base64url) and copies the link.
* **Board:** the two digits (high nibble on the left), J13 LEDs, the address bus (= MAR) and
  the data bus of the last microstep as lights, Run/Step/Microstep, speed, Reset, Monitor, NMI,
  IRQ (hold).
* **Terminal:** type directly, a line at a time, or several lines that are typed one per `>`
  prompt (the same `SerialScript` rule the lockstep tests use).
* **CPU:** registers (as hex, or with *one light per bit* as lights like J13), flags,
  interrupt lines, live disassembly with source; click a line for a breakpoint.
* **Datapath:** a block diagram of the step just executed (after Step/Microstep, with bus
  values) or the next one: which block drives the bus, which latch, which count.
* **Microcode:** the next control word decoded with its signals, microstep breakpoints
  (block/step), and the microstep trace.
* **Source line:** while stopped, the editor line for the current PC is highlighted (and scrolled
  into view); a failed assembly marks the line it stopped at. Both marks go away when you edit the
  text, because the line numbers belong to the text that was assembled. Only your program is
  mapped, not the boot ROM.
* **Editing:** while the board is stopped, click a memory byte (RAM only), a register (PC, A, B,
  X, SP, CC) or a flag to change it; type `$1F`, `0x1F`, `%101` or a number in the base the box
  shows, Enter to commit, Esc to cancel. Register edits wait for an instruction boundary (Step to
  the end of the instruction first); memory edits work at any microstep. Edits are logged like
  typed bytes, so stepping back and forward replays them. *follow PC / follow SP* keeps the dump
  on a register. Bytes and registers that changed in the last step or edit are shown in amber.
* **Step back:** *◀ Step* (to the start of the previous instruction), *◀ Microstep* and
  *⏮ Breakpoint* (to the last time a breakpointed instruction was about to run) rewind the board.
  The simulator keeps a snapshot about every 500 instructions while running (the last 64), the
  start of every instruction, and the inputs you gave (typed bytes, NMI, IRQ); a rewind restores
  the nearest snapshot and replays forward to the target. That is about 30,000 instructions of
  history, and running costs about 7% of the speed. Not rewound: the serial terminal keeps its
  text (a re-run does not type it twice), and a *Type them* script starts the history over.
* **Memory:** hex dump anywhere.
* **Number format:** the CPU and Datapath cards each have a HEX / DEC / BIN selector (remembered
  in the browser). At *max* speed, Datapath, Microcode and Memory only refresh about 4 times a second, so
  each shows a "not live at max speed" note while running there; Pause or Step for exact values.

The page fetches `examples.json` and decodes `#p=` links itself, so the editor is usable while
Pyodide downloads (every control that sends the worker a command stays disabled until it is
ready). The worker sends numbers, not text, for datapath memory accesses and microstep breakpoints go to
Python as block/step pairs, so number formats and the ROM address layout stay on one side each.

The simulator in the page is the same code `pytest` checks; `sim6800/web.py` is the thin API
the worker calls. The board starts from the snapshot so it's at the monitor prompt at once;
**Reset** runs the reset microcode and the full POST instead (about 45 s in a browser).
While running, the worker sends the light state (registers, flags, display, terminal output,
counts) every tick and the heavy views (disassembly, microcode, datapath, memory) about 4 times a
second, or every tick at 1 kHz and below. Fixed speeds keep a running account of the microsteps
owed, because the simulator only stops between instructions.
Speed is about 130,000 microsteps per second (the real board runs 1,000,000).
