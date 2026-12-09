/*
 * board6800 - reference-emulator wrapper for the discrete 6800 board.
 *
 * Links the UNMODIFIED 6800 core (test/6800.c) from the Fuzix Compiler Kit and supplies
 * the board's memory map and console I/O in its callbacks.  Replaces the kit's own
 * test/emu6800.c driver (which maps RAM everywhere and uses $FExx for exit/putchar).
 * See PATCHES.md.
 *
 * Memory map (sim/SURVEY.md section 6, as wired):
 *   $0000-$7FFF  RAM
 *   $8000-$9FFF  I/O, decoded on A1:A0 only (repeats every 4 bytes)
 *                +0 data:   read = RX byte (clears RX_READY), write = TX byte
 *                +1 status: bit0 RX_READY, bit1 TX_EMPTY, bits 7-2 = 0
 *                +2 display latch (write only; read floats)
 *                +3 nothing (reads float)
 *   $A000-$DFFF  nothing (reads float, writes ignored)
 *   $E000-$FFFF  program ROM (writes ignored: ~WE held high by J12)
 * Floating reads return $FF (data-bus pull-ups R6-R13) and are reported.
 *
 * The ESP32 side is an ideal stub, identical to the simulator's: a transmitted byte is
 * taken at once (TX_EMPTY always reads 1), and RX bytes come from --rx / --rx-file,
 * RX_READY = 1 while any are queued.
 *
 * Output: one JSON object per line on stdout.  Line 1 is the state after reset; then one
 * line per instruction executed; the last line has "stop".  All numbers are decimal.
 *   {"i":N,"pc0":..,"op":..,"pc":..,"a":..,"b":..,"x":..,"sp":..,"cc":..,"cyc":..,
 *    "w":[[addr,val],..],"ev":[[kind,addr,val],..]}
 *   ev kinds: "float" (read of an undriven address), "uninit" (read of RAM never written
 *   or loaded, or of a ROM byte never loaded: those read $FF, like erased flash), "romw" (write to ROM ignored), "nullw" (write to an unmapped address),
 *   "tx" (console byte), "disp" (display latch write), "rx" (console byte read).
 * Stop reasons: "halt" (BRA to itself), "wai", "max" (instruction limit).
 */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include "6800.h"

static uint8_t mem[65536];
static uint8_t valid[65536];     /* RAM: written or loaded; ROM: loaded */
struct m6800 cpu;

static uint8_t rxq[65536];
static unsigned rx_head, rx_len;

/* per-instruction logs */
#define MAXLOG 64
static unsigned wlog[MAXLOG][2], nw;
static struct { const char *k; unsigned a, v; } evlog[MAXLOG];
static unsigned nev;

static void ev(const char *k, unsigned a, unsigned v)
{
    if (nev < MAXLOG) {
        evlog[nev].k = k; evlog[nev].a = a; evlog[nev].v = v;
    }
    nev++;
}

/* ---- callbacks required by 6800.c ------------------------------------------------- */
void m6800_sci_change(struct m6800 *c) { (void)c; }
void m6800_tx_byte(struct m6800 *c, uint8_t b) { (void)c; (void)b; }
void m6800_port_output(struct m6800 *c, int p) { (void)c; (void)p; }
uint8_t m6800_port_input(struct m6800 *c, int p) { (void)c; (void)p; return 0xFF; }
void m68hc11_spi_begin(struct m6800 *c, uint8_t v) { (void)c; (void)v; }
uint8_t m68hc11_spi_done(struct m6800 *c) { (void)c; return 0xFF; }
void m68hc11_port_direction(struct m6800 *c, int p) { (void)c; (void)p; }

static uint8_t bus_read(uint16_t addr, int debug)
{
    if (addr < 0x8000) {
        if (!valid[addr] && !debug)
            ev("uninit", addr, mem[addr]);
        return mem[addr];
    }
    if (addr < 0xA000) {
        switch (addr & 3) {
        case 0:
            if (rx_head < rx_len) {
                uint8_t b = rxq[rx_head];
                if (!debug) {
                    rx_head++;
                    ev("rx", addr, b);
                }
                return b;
            }
            /* The '595 holds the last byte shifted in; with nothing ever received it
               reads as 0 here, matching the simulator stub. */
            return rx_head ? rxq[rx_head - 1] : 0x00;
        case 1:
            return (rx_head < rx_len ? 1 : 0) | 2;
        default:
            if (!debug)
                ev("float", addr, 0xFF);
            return 0xFF;
        }
    }
    if (addr < 0xE000) {
        if (!debug)
            ev("float", addr, 0xFF);
        return 0xFF;
    }
    if (!valid[addr] && !debug)
        ev("uninit", addr, mem[addr]);      /* erased ROM byte (reads $FF) */
    return mem[addr];
}

uint8_t m6800_read(struct m6800 *c, uint16_t addr) { (void)c; return bus_read(addr, 0); }
uint8_t m6800_debug_read(struct m6800 *c, uint16_t addr) { (void)c; return bus_read(addr, 1); }

void m6800_write(struct m6800 *c, uint16_t addr, uint8_t val)
{
    (void)c;
    if (nw < MAXLOG) {
        wlog[nw][0] = addr; wlog[nw][1] = val;
    }
    nw++;
    if (addr < 0x8000) {
        mem[addr] = val;
        valid[addr] = 1;
    } else if (addr < 0xA000) {
        switch (addr & 3) {
        case 0: ev("tx", addr, val); break;
        case 2: ev("disp", addr, val); break;
        default: ev("nullw", addr, val); break;
        }
    } else if (addr < 0xE000) {
        ev("nullw", addr, val);
    } else {
        ev("romw", addr, val);
    }
}

/* ---- loading ----------------------------------------------------------------------- */
static int hexv(const char *p, int n)
{
    int v = 0;
    while (n--) {
        int c = *p++;
        v <<= 4;
        if (c >= '0' && c <= '9') v |= c - '0';
        else if (c >= 'A' && c <= 'F') v |= c - 'A' + 10;
        else if (c >= 'a' && c <= 'f') v |= c - 'a' + 10;
        else return -1;
    }
    return v;
}

static int hexv_or_die(const char *fn, int ln, const char *p, int n)
{
    int v = hexv(p, n);
    if (v < 0) { fprintf(stderr, "%s:%d: bad hex digit\n", fn, ln); exit(2); }
    return v;
}

static void load_s19(const char *fn)
{
    char line[600];
    int ln = 0;
    FILE *f = fopen(fn, "r");
    if (!f) { perror(fn); exit(2); }
    while (fgets(line, sizeof line, f)) {
        ln++;
        size_t L = strlen(line);
        while (L && isspace((unsigned char)line[L - 1])) line[--L] = 0;
        if (!L) continue;
        if (line[0] != 'S') { fprintf(stderr, "%s:%d: not an S-record\n", fn, ln); exit(2); }
        int cnt = hexv(line + 2, 2);
        if (cnt < 3 || (size_t)(4 + cnt * 2) != L) {
            fprintf(stderr, "%s:%d: bad length\n", fn, ln); exit(2);
        }
        int sum = 0;
        for (int i = 0; i <= cnt; i++) sum += hexv_or_die(fn, ln, line + 2 + i * 2, 2);
        if ((sum & 0xFF) != 0xFF) { fprintf(stderr, "%s:%d: bad checksum\n", fn, ln); exit(2); }
        if (line[1] == '1') {
            int addr = hexv_or_die(fn, ln, line + 4, 4);
            for (int i = 0; i < cnt - 3; i++) {
                unsigned a = (addr + i) & 0xFFFF;
                if (a >= 0x8000 && a < 0xE000) {
                    fprintf(stderr, "%s:%d: data at $%04X is not RAM or ROM\n", fn, ln, a);
                    exit(2);
                }
                mem[a] = hexv_or_die(fn, ln, line + 8 + i * 2, 2);
                valid[a] = 1;
            }
        } else if (line[1] != '0' && line[1] != '9' && line[1] != '5') {
            fprintf(stderr, "%s:%d: unsupported record S%c\n", fn, ln, line[1]); exit(2);
        }
    }
    fclose(f);
}

static void load_rom(const char *fn)
{
    FILE *f = fopen(fn, "rb");
    if (!f) { perror(fn); exit(2); }
    size_t n = fread(mem + 0xE000, 1, 0x2000, f);
    fclose(f);
    if (n != 0x2000) { fprintf(stderr, "%s: ROM image must be 8192 bytes\n", fn); exit(2); }
    memset(valid + 0xE000, 1, 0x2000);
}

static void rx_add(const unsigned char *p, size_t n)
{
    while (n-- && rx_len < sizeof rxq) rxq[rx_len++] = *p++;
}

/* ---- output ------------------------------------------------------------------------ */
static void state(void)
{
    printf("\"pc\":%u,\"a\":%u,\"b\":%u,\"x\":%u,\"sp\":%u,\"cc\":%u",
           cpu.pc, cpu.a, cpu.b, cpu.x, cpu.s, (unsigned)(cpu.p | 0xC0));
}

static void logs(void)
{
    printf(",\"w\":[");
    for (unsigned i = 0; i < nw && i < MAXLOG; i++)
        printf("%s[%u,%u]", i ? "," : "", wlog[i][0], wlog[i][1]);
    printf("],\"ev\":[");
    for (unsigned i = 0; i < nev && i < MAXLOG; i++)
        printf("%s[\"%s\",%u,%u]", i ? "," : "", evlog[i].k, evlog[i].a, evlog[i].v);
    printf("]");
    if (nw > MAXLOG || nev > MAXLOG)
        printf(",\"truncated\":1");
}

static void usage(void)
{
    fprintf(stderr,
        "usage: board6800 [-n MAX] [--rom FILE.bin] [--rx TEXT] [--rx-file FILE] PROG.s19...\n"
        "  Loads S-records (RAM/ROM only) and an optional 8 KiB ROM image at $E000,\n"
        "  resets through $FFFE and prints one JSON line per instruction.\n");
    exit(2);
}

int main(int argc, char *argv[])
{
    unsigned long max = 1000000, n = 0;
    unsigned long cycles = 0;
    int nprog = 0;

    memset(mem + 0xE000, 0xFF, 0x2000);     /* erased AT28C64B, as Memory.rom in the simulator */
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-n") && i + 1 < argc) max = strtoul(argv[++i], NULL, 0);
        else if (!strcmp(argv[i], "--rom") && i + 1 < argc) load_rom(argv[++i]);
        else if (!strcmp(argv[i], "--rx") && i + 1 < argc) {
            i++; rx_add((const unsigned char *)argv[i], strlen(argv[i]));
        } else if (!strcmp(argv[i], "--rx-file") && i + 1 < argc) {
            unsigned char buf[4096]; size_t k;
            FILE *f = fopen(argv[++i], "rb");
            if (!f) { perror(argv[i]); exit(2); }
            while ((k = fread(buf, 1, sizeof buf, f)) > 0) rx_add(buf, k);
            fclose(f);
        } else if (argv[i][0] == '-') usage();
        else { load_s19(argv[i]); nprog++; }
    }
    if (!nprog && !valid[0xFFFE]) usage();

    /* Plain 6800: no on-chip I/O or RAM (INTIO_NONE). */
    m6800_reset(&cpu, CPU_6800, INTIO_NONE, 3);
    /* CCR bits 7-6 are not storage on a 6800: they always read (and push) as 1. The core
     * keeps them in cpu.p and clears them at reset, so SWI/WAI would push $0x-$3x until a
     * TAP or RTI sets them. Force them here and after every instruction. */
    cpu.p |= 0xC0;
    printf("{\"reset\":1,"); state(); printf(",\"cyc\":0}\n");

    const char *why = "max";
    while (n < max) {
        uint16_t pc0 = cpu.pc;
        uint8_t op = bus_read(pc0, 1);
        nw = nev = 0;
        uint8_t a0 = cpu.a, p0 = cpu.p;
        cycles += m6800_execute(&cpu);
        cpu.p |= 0xC0;
        /* Upstream DAA has "add = -0x66" for the Motorola table row C=1, upper digit 0-3,
         * H=1, lower digit 0-3, where the table says add $66 and set C. Correct that row
         * only; inputs outside the table are left to the harness (undocumented). */
        if (op == 0x19 && (p0 & 0x01) && (p0 & 0x20) && (a0 >> 4) <= 3 && (a0 & 15) <= 3) {
            cpu.a = (uint8_t)(a0 + 0x66);
            cpu.p &= ~0x0C;
            if (cpu.a & 0x80) cpu.p |= 0x08;
            if (cpu.a == 0) cpu.p |= 0x04;
            cpu.p |= 0x01;
        }
        n++;
        printf("{\"i\":%lu,\"pc0\":%u,\"op\":%u,", n, pc0, op);
        state();
        printf(",\"cyc\":%lu", cycles);
        logs();
        printf("}\n");
        if (op == 0x20 && cpu.pc == pc0) { why = "halt"; break; }
        if (op == 0x3E) { why = "wai"; break; }      /* IRQ/NMI not modeled yet */
    }
    printf("{\"stop\":\"%s\",\"n\":%lu}\n", why, n);
    return 0;
}
