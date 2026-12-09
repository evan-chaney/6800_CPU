// sys_tb.cpp - Verilator test bench for the whole FPGA design (cpu6800_fpga.v).
//
// Plays the serial terminal on the UART pins at the bit level and checks:
//   1. power-on: POST display stages 01..0A then FF, and the monitor banner and prompt;
//   2. typed "D0100" + CR: the monitor dumps memory;
//   3. a program loaded with the monitor's L command (S-records typed in), started with G,
//      writes its values to the display port.
// Usage: sys_tb <s19 file> <expected display values, hex, comma separated>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
#include "Vcpu6800_fpga.h"
#include "verilated.h"

static const int BIT = 16;               // clocks per UART bit (CLK_HZ / BAUD in the build)
static Vcpu6800_fpga *top;
static uint64_t cycles = 0;
static std::string out;                  // bytes received from the design
static std::vector<int> disp;            // display values, consecutive repeats dropped
static std::string pending;              // bytes still to send

// UART receiver state (design -> terminal)
static int rx_state = -1, rx_cnt = 0, rx_bits = 0, rx_byte = 0;
// UART transmitter state (terminal -> design)
static int tx_cnt = 0, tx_bit = -1, tx_byte = 0, tx_gap = 0;

static void tick() {
    top->clk = 0; top->eval();
    top->clk = 1; top->eval();
    cycles++;
    // receive what the design transmits
    int line = top->uart_tx;
    if (rx_state < 0) {
        if (!line) { rx_state = 0; rx_cnt = BIT / 2; rx_bits = 0; rx_byte = 0; }
    } else if (--rx_cnt <= 0) {
        rx_cnt = BIT;
        if (rx_state == 0) rx_state = 1;                     // middle of the start bit
        else if (rx_bits < 8) { rx_byte |= line << rx_bits; rx_bits++; }
        else { out += (char)rx_byte; rx_state = -1; }        // stop bit
    }
    // send pending bytes
    if (tx_bit < 0) {
        top->uart_rx = 1;
        if (tx_gap > 0) tx_gap--;
        else if (!pending.empty()) {
            tx_byte = (unsigned char)pending[0]; pending.erase(0, 1);
            tx_bit = 0; tx_cnt = BIT;
        }
    } else {
        top->uart_rx = tx_bit == 0 ? 0 : tx_bit <= 8 ? (tx_byte >> (tx_bit - 1)) & 1 : 1;
        if (--tx_cnt == 0) { tx_cnt = BIT; if (++tx_bit > 9) { tx_bit = -1; tx_gap = BIT; } }
    }
    int d = top->disp;
    static bool seen = false;
    if (!seen || disp.empty() || disp.back() != d) {
        static int last = -1;
        if (d != last) { disp.push_back(d); last = d; }
        seen = true;
    }
}

static bool run_until(const std::string &suffix, uint64_t max) {
    for (uint64_t i = 0; i < max; i++) {
        tick();
        if (out.size() >= suffix.size() && out.compare(out.size() - suffix.size(), suffix.size(), suffix) == 0)
            return true;
    }
    return false;
}

static void fail(const char *what) {
    printf("FAIL: %s\n--- serial output ---\n%s\n--- display:", what, out.c_str());
    for (int v : disp) printf(" %02X", v);
    printf("\n");
    exit(1);
}

int main(int argc, char **argv) {
    Verilated::commandArgs(argc, argv);
    top = new Vcpu6800_fpga;
    top->uart_rx = 1; top->key_reset_n = 1; top->key_nmi_n = 1; top->key_irq_n = 1;
    top->step_mode_n = 1; top->key_step_n = 1; top->ext_nmi_n = 1; top->ext_irq_n = 1;
    top->fast_n = 0;                                          // fast microstep

    // 1. power-on to the monitor prompt
    if (!run_until("\r\n>", 60000000ULL)) fail("no monitor prompt after power-on");
    std::vector<int> want = {0x00, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 0xFF};
    if (disp != want) fail("POST display stages");
    if (out.find("6800 DISCRETE CPU - MONITOR") == std::string::npos) fail("banner");
    printf("power-on: POST 01..0A, FF, banner and prompt after %llu cycles\n",
           (unsigned long long)cycles);

    // 2. a monitor command
    out.clear();
    pending = "D0100\r";
    if (!run_until("\r\n>", 20000000ULL)) fail("no prompt after D0100");
    if (out.find("0170 ") == std::string::npos) fail("D0100 dump");
    printf("D0100: dumped 128 bytes\n");

    // 3. load a program with L, then G
    if (argc > 2) {
        FILE *f = fopen(argv[1], "r");
        if (!f) fail("cannot open the S19 file");
        std::string s19;
        int c;
        while ((c = fgetc(f)) != EOF) { if (c == '\n') s19 += '\r'; s19 += (char)c; }
        fclose(f);
        out.clear();
        pending = "L";
        if (!run_until("L", 2000000ULL)) fail("no echo of L");
        pending = s19;
        if (!run_until("\r\n>", 60000000ULL)) fail("no prompt after the S-records");
        if (out.find("ERRORS=00") == std::string::npos) fail("load errors");
        printf("L: %s", out.substr(out.find("LOADED")).c_str());
        std::vector<int> exp;
        std::string list = argv[2];
        for (size_t p = 0; p < list.size();) {
            size_t q = list.find(',', p);
            exp.push_back(strtol(list.substr(p, q - p).c_str(), nullptr, 16));
            if (q == std::string::npos) break;
            p = q + 1;
        }
        disp.clear();
        pending = "G0100\r";
        for (uint64_t i = 0; i < 80000000ULL && disp.size() < exp.size() + 1; i++) tick();
        std::vector<int> got(disp.begin() + (disp.size() > exp.size() ? disp.size() - exp.size() - 1 : 0), disp.end());
        // find the expected run inside what the display showed
        bool ok = false;
        for (size_t i = 0; i + exp.size() <= disp.size(); i++) {
            bool m = true;
            for (size_t k = 0; k < exp.size(); k++) if (disp[i + k] != exp[k]) { m = false; break; }
            if (m) { ok = true; break; }
        }
        if (!ok) fail("program display values");
        printf("G0100: display showed");
        for (int v : exp) printf(" %02X", v);
        printf("\n");
    }
    printf("PASS (%llu cycles)\n", (unsigned long long)cycles);
    delete top;
    return 0;
}
