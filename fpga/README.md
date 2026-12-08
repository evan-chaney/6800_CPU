# The 6800 board on an FPGA (EP4CE6E22C8N)

A standalone version of the discrete 74HCT 6800 computer for the EP4CE6E22C8N dev board (50 MHz
oscillator, CH340 USB serial, 5 LEDs, keys, ~68 header pins). The CPU is the board's own
design, re-implemented in Verilog from the schematics, running **the board's microcode** and
boot ROM/monitor.

## Bring-up, step by step

You need: **Quartus Prime Lite** (free; it must list Cyclone IV E), a **USB-Blaster** (or
clone) on the 10-pin JTAG header, and a USB-C cable for the CH340 serial port. (The blue "USB
ISP" stick is an AVR programmer, not a USB-Blaster: don't connect it to the JTAG header.)

Set the bank-voltage jumpers (VC/VB) to **3.3 V**.

1. **Board test first** (`quartus/boardtest.qpf`). Compile, then program the `.sof` with the
   USB-Blaster (Tools → Programmer, JTAG). Open a terminal on the CH340's port at
   **115200 8N1**. You should see, about once a second:

       6800 board test  keys 73:1 80:1 88:1 89:1

   * LEDs on pins 1/2/3/7 blink if pins 24/25/90/91 carry a clock. Pin 24 (LED 1) must blink:
     the CPU design uses it as the 50 MHz clock. If only LED 2 blinks, change `PIN_24` to
     `PIN_25` for `clk` in `quartus/cpu6800.qsf`.
   * Press each key: its digit goes 1 → 0 and the LED on pin 11 lights. These are the four
     keys the CPU uses. Note which physical key is which.
   * Typed characters are echoed. No text at all: check the RX/TX jumpers.
   Tell me what you see if anything differs and I'll adjust the pin file.
2. **The CPU** (`quartus/cpu6800.qpf`). Compile and program. The terminal shows the monitor:

       6800 DISCRETE CPU - MONITOR 1.0  (? = help)
       >

   The display port (header pins 38–50) shows the POST stages, then `$FF`.
3. **Keep it after power-off:** File → Convert Programming Files → `.jic` for the board's serial
   configuration flash (the 8-pin chip next to the oscillator; select its type, e.g. EPCS4 or
   EPCS16), with the `.sof` as SOF data and the EP4CE6 flash loader; program the `.jic` over
   JTAG.

## Pins

| Signal | Pin | Notes |
|---|---|---|
| `clk` | 24 | 50 MHz ("50M 24/25" on the board; check with the board test) |
| `uart_rx` / `uart_tx` | 23 / 10 | CH340 ("RX 23 / TX_10"); 115200 8N1 |
| `key_reset_n` | 73 | RESET (SW4) |
| `key_nmi_n` | 80 | NMI (SW7), one edge per press (debounced) |
| `key_irq_n` | 88 | IRQ, low while held |
| `key_step_n` | 89 | one microstep per press, in step mode (SW3) |
| `led[0..4]` | 1, 2, 3, 7, 11 | step mode, WAI (clock stopped), TX, RX, heartbeat |
| `disp[0..7]` | 38, 39, 42, 43, 44, 46, 49, 50 | the `$8002` latch (J13 on the board) |
| `ext_nmi_n`, `ext_irq_n` | 51, 52 | external NMI (edge) / IRQ (level), active low, pulled up |
| `fast_n` | 53 | jumper to GND: 6.25 MHz microsteps instead of 1 MHz |
| `step_mode_n` | 54 | jumper to GND: single-step mode (SW5) |
| `halt_out` | 55 | high while WAI has stopped the clock |

All I/O is 3.3 V LVTTL. Nothing here is 5 V tolerant.

## What's the same, what's different

| | Board | FPGA |
|---|---|---|
| CPU, microcode | 74HCT chips, six AT28C64B | the same design in Verilog; the same microcode, stored as 177 distinct words + an index (fits the block RAM; `tools/gen_mem.py` checks it expands to the six images byte for byte) |
| Microstep clock | 1 MHz max, speed switch, RUN/STEP, STEP | 1 MHz (or 6.25 MHz with `fast_n`), RUN/STEP jumper, STEP key |
| RAM | 32 KB `$0000–$7FFF` | 8 KB `$0000–$1FFF` + 1 KB `$7C00–$7FFF` (monitor stack, vectors, workspace); the rest reads `$FF` |
| Boot ROM | `boot.bin` | `boot.asm` with `RAMEND=$2000` (POST's RAM test covers the 8 KB); generated as `mem/boot_rom.hex` |
| Serial | ESP32 bridge | UART on the CH340, 1 KB receive FIFO; the bridge protocol in logic (ENQ → ACK, BEL/DC1 = IRQ low/high, not transmitted), so POST and the monitor run unchanged |
| Display | hexseg GALs + two digits | the raw latch on 8 pins |
| Removed | — | I²C expanders, status LEDs, ESP32 |

User programs go in `$0000–$1EFF`; `$7C00–$7FFF` belongs to the monitor (`G` starts programs
with SP = `$7EFF`). The board's own `boot.bin` and ROM images are not changed.

## How it was built and checked

* `rtl/cpu6800_core.v` follows the Python model (`sim/sim6800/core/machine.py`) block for block,
  with the schematic references. The board's two clock edges become two enables on the 50 MHz
  clock (`rtl/step_timer2.v`); the tri-state data bus becomes a multiplexer.
* `sim/test_rtl.py` (cocotb + Icarus Verilog) runs every program in `sim/programs` on the RTL
  and on the Python model and compares **every microstep**: all registers, flags, internal
  latches and memory writes, including the interrupt programs. All 18 match to the end
  (157,319 microsteps; `RTL_MAX_RECORDS=100000 pytest test_rtl.py`; the default run stops
  each after 1,500 instructions).
* `sim/test_system.py` (Verilator + `sim/sys_tb.cpp`) runs the whole design with a serial
  terminal on the UART pins: power-on POST (including the bridge's link check and IRQ test) to
  the monitor prompt, `D0100`, and the examples loaded with `L` and run with `G`.
* `sim/test_fpga_map.py`: generated files up to date; the FPGA memory map passes POST in the
  Python model.

```
python3 fpga/tools/gen_mem.py          # regenerate mem/*.hex and rtl/ucode_signals.vh
cd fpga/sim && pytest                  # needs iverilog, verilator, cocotb
```

Size (Yosys estimate; Quartus will report the real figures): about 950 4-input LUTs and 440
flip-flops (~1,000–1,400 of the 6,272 logic elements) and 28 of the 30 M9K blocks.
