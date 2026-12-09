# cpu6800-bridge — ESP32-S2 firmware for the discrete 6800

Wi-Fi bridge between a browser and the 6800's serial port, plus the machine-state
dashboard and the Break/IRQ lines. Target: **WEMOS/LOLIN S2 Mini** (ESP32-S2FN4R2),
ESP-IDF **v5.3**.

## What it does
- **Terminal:** browser (xterm.js) or USB console <-> 6800 monitor through the
  '595/'165 handshake (TXB0108). Several browsers can watch; one types at a time.
- **Boot ROM control bytes:** answers ENQ with ACK (POST stage 9), pulls/releases
  IRQ on BEL/DC1 (POST stage A). These never reach the terminal.
- **S-record upload:** POST a `.s19` from the page; the bridge drives the monitor's
  `L` command, resends rejected lines (up to 3 times), optionally runs it with `G`.
- **Dashboard:** samples the MCP23018s at 20 Hz and shows LEDs + hex/decimal.
  Chips that aren't fitted are skipped automatically (probed every 3 s).
- **Break / IRQ buttons:** U79 GPB6 (NMI) and GPB7 (IRQ), open-drain.
- **LEDs:** activity LEDs (30 ms per byte, slow blink during uploads) and the
  on-board LED for Wi-Fi (blinking = connecting, solid = connected).
- **Firmware update** from the page (two OTA slots).

## Security: bench use only
The firmware's web server has **no authentication**. Anyone on the same Wi-Fi network can open
the page, type into the 6800's serial port, pull the Break/IRQ lines, `POST /upload` a program
that runs on the CPU, and `POST /ota` any firmware image (it is not signed or checked beyond
what ESP-IDF's OTA does). Use it on a network you trust, never on a shared, public or
internet-facing one, and do not port-forward it. Anything beyond a private bench needs a
password or token on `/ws`, `/upload` and `/ota` first.

## Build and flash
```
idf.py set-target esp32s2
idf.py menuconfig          # "6800 Bridge": Wi-Fi defaults, host name, pin map
idf.py build
idf.py -p <port> flash monitor
```
First flash of a new S2 Mini: hold **0**, tap **RST**, release **0** (USB download
mode); afterwards the USB port is the console. mDNS comes from the component
manager (`espressif/mdns`, see `components/net/idf_component.yml`).

After editing anything in `web/`: `python3 tools/build_web.py` (the build embeds
`components/web/dist/`). After changing the microcode: `python3 tools/gen_tables.py
<path to u6800>` then `build_web.py`.

## USB console
The monitor commands are in `../MONITOR.md`; example programs to upload are in `../examples/`.

Passthrough to the 6800 monitor by default. **Ctrl-]** toggles bridge commands:
`wifi <ssid> [password]`, `status`, `break`, `irq on|off`, `log on|off`, `reboot`, `exit`.
Wi-Fi credentials set here are stored in NVS and override the menuconfig defaults.

## Pin map (as wired on the schematic, Oct 6)
| Signal | TXB0108 | S2 Mini GPIO |
|---|---|---|
| '595 SER | A1/B1 | 10 |
| '595 SRCLK | A2/B2 | 34 |
| '595 RCLK | A3/B3 | 38 |
| '165 CE̅ | A4/B4 | 6 |
| '165 Q7 (in) | A5/B5 | 5 |
| '165 CP | A6/B6 | 36 |
| TX_EMPTY (in) | A7/B7 | 1 |
| RX_READY (in) | A8/B8 | 40 |
| RX_READY set̄ (R77) | — | 37 |
| TX_EMPTY set̄ (R78) | — | 39 |
| I²C SDA / SCL (PCA9306) | — | 33 / 35 |
| Activity LED into / out of the CPU (R99/D46, R100/D47) | — | 8 / 4 |
| Status LED | — | 15 (on-board) |

These are the menuconfig defaults. Bit order: '595 QH -> DATA_7 (shift MSB
first); '165 D7 appears on Q7 first.

## Expander map (`components/mcp_io/expanders.c`)
| Addr | Chip | Port A | Port B |
|---|---|---|---|
| 0x20 (ADDR to GND) | U79 | data bus | GPB0 C, GPB1 V, GPB2 N, GPB3 Z, GPB4 I, GPB5 H; GPB6 INT_TAKING̅ (in); GPB7 IRQ out (R56) |
| 0x21 (13k/3k) | U112 | A0-A7 | A8-A15 |
| 0x22 (11k/5.1k) | U113 | IR | GPB0 NMI out (R105); GPB1 RESET_LATCH̅; GPB2 HALT; GPB3-7 microstep 0-4 |
| 0x23-0x27 | not fitted | A/B, X, SP, PC, TEMP/R | |
Edit that one file if the wiring changes.

## WebSocket `/ws`
Browser -> bridge: binary = keystrokes; text JSON `{"cmd":"take"|"break"|"abort"|"hello"}`,
`{"cmd":"irq","on":true}`. Bridge -> browser: binary = CPU output; JSON `state`,
`link`, `load`, `hello`. HTTP: `POST /upload?run=1` (S19 text), `POST /ota` (app .bin).

## Host test
`tools/host_test`: builds the protocol code (`ctrl.c`, `loader_sm.c`) for the PC and
runs it against the real boot ROM on the Python simulators:
```
cd tools/host_test && make test U6800=../../../6800_microcode_bootrom/u6800        # reference CPU
python3 test_loader.py --u6800 ../../../6800_microcode_bootrom/u6800 --micro          # microcode simulator
```
Covers POST ENQ/ACK and IRQ, upload + autorun, a line corrupted in transit
(retried), no monitor prompt (clear failure), and bad files.

## Not yet verified on hardware
GPIO timing through the TXB0108, the USB-CDC console input, and real MCP23018s.
Milestone 1 bring-up: flash, open `idf.py monitor`, press reset on the 6800 —
you should see the POST banner and get a working monitor prompt.
