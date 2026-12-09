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
 * RX_READY = 1 while any are queued. Bridge protocol (boot.asm header, unless --no-bridge):
 * TX $05 ENQ queues $06 ACK; TX $07 BEL pulls IRQ low; TX $11 DC1 releases it.
 *
 * Interrupt stimuli: --irq N:M holds IRQ low from after instruction N until after
 * instruction M; --nmi N gives an NMI edge after instruction N. "After instruction k" is
 * where the CPU samples interrupts before instruction k+1 (the simulator samples in the
 * last microstep of instruction k: the same point). Instruction 0 is the reset. A bridge
 * BEL/DC1 sent during instruction k acts after instruction k+1. While the CPU waits in WAI
 * with nothing to wake it, the next scheduled stimulus is applied at once; with none left
 * the run stops ("wai"). A record whose call took an interrupt has "int":"irq"|"nmi" and
 * covers the entry plus the first handler instruction (pc0 = interrupted PC, op = handler
 * opcode).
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
static void rx_add(const unsigned char *p, size_t n);

/* interrupt stimuli: applied "after instruction k" */
#define MAXSTIM 65536
enum { S_IRQ_ON, S_IRQ_OFF, S_NMI };
static struct { unsigned long k; int kind, done; } stim[MAXSTIM];
static unsigned nstim, stim_next;        /* table sorted by k; entries below stim_next have fired */
static int stim_full;
static int bridge = 1;
static unsigned long cur_instr;           /* instruction being executed (1-based) */

/* typed input that waits for output (--script; same rule as sim6800.core.run.SerialScript) */
#define MAXSTEPS 4096
static struct { unsigned char *wait, *send; size_t nwait, nsend; } script[MAXSTEPS];
static unsigned nscript, script_pos;
static unsigned char tail[256];
static size_t ntail;

static void tail_add(uint8_t b)
{
    if (bridge && (b == 0x05 || b == 0x07 || b == 0x11)) return;
    if (ntail == sizeof tail) { memmove(tail, tail + 1, sizeof tail - 1); ntail--; }
    tail[ntail++] = b;
}

static size_t unescape(const char *s, size_t n, unsigned char *out)
{
    size_t k = 0;
    for (size_t i = 0; i < n; i++) {
        if (s[i] == '\\' && i + 1 < n) {
            char c = s[++i];
            if (c == 'x') {
                if (i + 2 >= n || !isxdigit((unsigned char)s[i + 1])
                    || !isxdigit((unsigned char)s[i + 2])) {
                    fprintf(stderr, "board6800: script: \\x needs two hex digits\n");
                    exit(2);
                }
                char h[3] = { s[i + 1], s[i + 2], 0 };
                out[k++] = (unsigned char)strtoul(h, NULL, 16);
                i += 2;
            } else out[k++] = c == 'r' ? '\r' : c == 'n' ? '\n' : c == 't' ? '\t' : (unsigned char)c;
        } else out[k++] = (unsigned char)s[i];
    }
    return k;
}

/* One line of any length (without the newline); returns 0 at end of file. */
static int read_line(FILE *f, char **buf, size_t *cap)
{
    size_t n = 0;
    if (!*buf) { *cap = 8192; *buf = malloc(*cap); }
    for (;;) {
        if (!fgets(*buf + n, (int)(*cap - n), f)) return n > 0;
        n += strlen(*buf + n);
        if (n && (*buf)[n - 1] == '\n') return 1;
        if (n + 1 < *cap) return 1;               /* last line without a newline */
        *cap *= 2;
        *buf = realloc(*buf, *cap);
    }
}

static void load_script(const char *fn)
{
    char *line = NULL;
    size_t cap = 0;
    FILE *f = fopen(fn, "r");
    if (!f) { perror(fn); exit(2); }
    while (read_line(f, &line, &cap)) {
        size_t L = strlen(line);
        while (L && (line[L - 1] == '\n' || line[L - 1] == '\r')) line[--L] = 0;
        if (!L) continue;
        char *tab = strchr(line, '\t');
        size_t nw = tab ? (size_t)(tab - line) : L;
        const char *sp = tab ? tab + 1 : line + L;
        if (nscript >= MAXSTEPS) {
            fprintf(stderr, "board6800: %s: more than %d script steps\n", fn, MAXSTEPS);
            exit(2);
        }
        script[nscript].wait = malloc(nw + 1);
        script[nscript].send = malloc(strlen(sp) + 1);
        script[nscript].nwait = unescape(line, nw, script[nscript].wait);
        script[nscript].nsend = unescape(sp, strlen(sp), script[nscript].send);
        nscript++;
    }
    fclose(f);
}

static void script_poll(void)
{
    if (script_pos >= nscript || rx_head < rx_len) return;
    size_t nw = script[script_pos].nwait;
    if (nw > ntail || memcmp(tail + ntail - nw, script[script_pos].wait, nw)) return;
    rx_add(script[script_pos].send, script[script_pos].nsend);
    script_pos++;
}

static void stim_add(unsigned long k, int kind)
{
    unsigned j;
    if (nstim >= MAXSTIM) {                /* the run stops with "stimuli" (main loop) */
        stim_full = 1;
        return;
    }
    for (j = nstim; j > stim_next && stim[j - 1].k > k; j--)   /* stable insert by k */
        stim[j] = stim[j - 1];
    stim[j].k = k; stim[j].kind = kind; stim[j].done = 0; nstim++;
}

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
        case 0:
            ev("tx", addr, val);
            tail_add(val);
            if (bridge && val == 0x05) { uint8_t ack = 0x06; rx_add(&ack, 1); }
            if (bridge && val == 0x07) stim_add(cur_instr + 1, S_IRQ_ON);
            if (bridge && val == 0x11) stim_add(cur_instr + 1, S_IRQ_OFF);
            break;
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

/* ---- interrupt stimuli ---------------------------------------------------------- */
static void apply_stimuli(unsigned long k)
{
    while (stim_next < nstim && stim[stim_next].k <= k) {
        unsigned i = stim_next++;         /* each stimulus fires once */
        switch (stim[i].kind) {
        case S_IRQ_ON:  m6800_raise_interrupt(&cpu, IRQ_IRQ1); break;
        case S_IRQ_OFF: m6800_clear_interrupt(&cpu, IRQ_IRQ1); break;
        case S_NMI:     m6800_raise_interrupt(&cpu, IRQ_NMI); break;
        }
    }
}

static unsigned long next_stimulus(unsigned long k)
{
    return stim_next < nstim && stim[stim_next].k > k ? stim[stim_next].k : (unsigned long)-1;
}

static void usage(void)
{
    fprintf(stderr,
        "usage: board6800 [-n MAX] [--rom FILE.bin] [--rx TEXT] [--rx-file FILE]\n"
        "                 [--irq N:M]... [--nmi N]... [--no-bridge]\n"
        "                 [--sp SP] [--push WORD]... [--pc PC] [--script FILE] PROG.s19...\n"
        "  Loads S-records (RAM/ROM only) and an optional 8 KiB ROM image at $E000,\n"
        "  resets through $FFFE and prints one JSON line per instruction.\n");
    exit(2);
}

int main(int argc, char *argv[])
{
    unsigned long max = 1000000, n = 0;
    long start_pc = -1, start_sp = -1;
    unsigned pushes[16], npush = 0;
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
        } else if (!strcmp(argv[i], "--irq") && i + 1 < argc) {
            /* N or N:M; "N:" (empty M) means no release, as in the simulator's Stimuli */
            char *e, *e2;
            unsigned long a = strtoul(argv[++i], &e, 0), b = (unsigned long)-1;
            if (e == argv[i] || (*e && *e != ':')) usage();
            if (*e == ':' && e[1]) {
                b = strtoul(e + 1, &e2, 0);
                if (e2 == e + 1 || *e2) usage();
            }
            stim_add(a, S_IRQ_ON);
            if (b != (unsigned long)-1) stim_add(b, S_IRQ_OFF);
        } else if (!strcmp(argv[i], "--nmi") && i + 1 < argc) {
            char *e;
            unsigned long k = strtoul(argv[++i], &e, 0);
            if (e == argv[i] || *e) usage();
            stim_add(k, S_NMI);
        } else if (!strcmp(argv[i], "--no-bridge")) bridge = 0;
        else if (!strcmp(argv[i], "--script") && i + 1 < argc) load_script(argv[++i]);
        else if (!strcmp(argv[i], "--pc") && i + 1 < argc) start_pc = strtol(argv[++i], NULL, 0);
        else if (!strcmp(argv[i], "--sp") && i + 1 < argc) start_sp = strtol(argv[++i], NULL, 0);
        else if (!strcmp(argv[i], "--push") && i + 1 < argc && npush < 16)
            pushes[npush++] = (unsigned)strtoul(argv[++i], NULL, 0);
        else if (argv[i][0] == '-') usage();
        else { load_s19(argv[i]); nprog++; }
    }
    if (!nprog && !valid[0xFFFE]) usage();

    /* Plain 6800: no on-chip I/O or RAM (INTIO_NONE). */
    m6800_reset(&cpu, CPU_6800, INTIO_NONE, 3);
    /* CCR bits 7-6 are not storage on a 6800: they always read (and push) as 1. The core
     * keeps them in cpu.p and clears them at reset, so SWI/WAI would push $0x-$3x until a
     * TAP or RTI sets them. Force them here and after every instruction. */
    cpu.p |= 0xC0;
    /* Start elsewhere, e.g. as the monitor's G command does (LDS #USTACK, JSR 0,X):
     * --sp $7EFF --push <return address> --pc <program>. */
    if (start_sp >= 0) cpu.s = (uint16_t)start_sp;
    for (unsigned i = 0; i < npush; i++) {
        mem[cpu.s] = pushes[i] & 0xFF; valid[cpu.s] = 1; cpu.s--;
        mem[cpu.s] = pushes[i] >> 8;   valid[cpu.s] = 1; cpu.s--;
    }
    if (start_pc >= 0) cpu.pc = (uint16_t)start_pc;
    printf("{\"reset\":1,"); state(); printf(",\"cyc\":0}\n");

    const char *why = "max";
    apply_stimuli(0);
    while (n < max) {
        if (cpu.wait) {
            /* WAI: wake only on NMI or an unmasked IRQ. (Upstream's masked-IRQ path clears
             * the wait state without vectoring; a 6800 keeps waiting.) */
            while (!(cpu.irq & IRQ_NMI) && !((cpu.irq & IRQ_IRQ1) && !(cpu.p & P_I))) {
                unsigned long next = next_stimulus(n);
                if (next == (unsigned long)-1) break;
                apply_stimuli(next);
            }
            if (!(cpu.irq & IRQ_NMI) && !((cpu.irq & IRQ_IRQ1) && !(cpu.p & P_I))) {
                why = "wai";
                break;
            }
        }
        uint16_t pc0 = cpu.pc;
        const char *intr = NULL;
        uint16_t epc = pc0;                 /* where the executed instruction starts */
        if (cpu.irq & IRQ_NMI) intr = "nmi";
        else if ((cpu.irq & IRQ_IRQ1) && !(cpu.p & P_I)) intr = "irq";
        if (intr) {
            uint16_t v = strcmp(intr, "nmi") ? 0xFFF8 : 0xFFFC;
            epc = (uint16_t)(bus_read(v, 1) << 8 | bus_read(v + 1, 1));
        }
        uint8_t op = bus_read(epc, 1);
        nw = nev = 0;
        cur_instr = n + 1;
        uint8_t a0 = cpu.a, p0 = cpu.p;
        /* Upstream's IRQ path (m6800_vector_masked) clears the wait state before calling
         * m6800_vector, which only skips the push when it is set, so an IRQ that ends a WAI
         * pushes the frame a second time. Raise SP by 7 first: the duplicate push rewrites
         * the identical frame in place; its 7 writes are dropped from the log below. */
        int wai_irq = cpu.wait && intr && !strcmp(intr, "irq");
        uint16_t s_keep = cpu.s;
        if (wai_irq)
            cpu.s = (uint16_t)(cpu.s + 7);
        cycles += m6800_execute(&cpu);
        if (wai_irq)
            cpu.s = s_keep;               /* the duplicate push leaves SP here; make it certain */
        cpu.p |= 0xC0;
        if (wai_irq && nw >= 7) {
            for (unsigned i = 7; i < nw && i < MAXLOG; i++) {
                wlog[i - 7][0] = wlog[i][0]; wlog[i - 7][1] = wlog[i][1];
            }
            nw -= 7;
        }
        /* DAA: upstream implements Motorola's table with a typo (row C=1, upper 0-3, H=1,
         * lower 0-3 adds -$66 instead of $66) and adds nothing for inputs outside the table.
         * Recompute every DAA with the 6800's correction logic (the same as ref6800.py and
         * MAME): identical to the table where the table is defined; outside it the harness
         * does not compare A/N/Z/C, but programs (the boot ROM POST) then take the same path
         * as on real hardware. V is left as upstream leaves it (undefined). */
        if (op == 0x19) {
            unsigned lo = a0 & 15, hi = a0 >> 4, cf = 0, r;
            if ((p0 & 0x20) || lo > 9) cf |= 0x06;
            if ((p0 & 0x01) || hi > 9 || (hi == 9 && lo > 9)) cf |= 0x60;
            r = a0 + cf;
            cpu.a = (uint8_t)r;
            cpu.p &= ~0x0D;
            if (cpu.a & 0x80) cpu.p |= 0x08;
            if (cpu.a == 0) cpu.p |= 0x04;
            if ((p0 & 0x01) || r > 0xFF) cpu.p |= 0x01;
        }
        n++;
        printf("{\"i\":%lu,\"pc0\":%u,\"op\":%u,", n, pc0, op);
        if (intr) printf("\"int\":\"%s\",\"hpc\":%u,", intr, epc);
        state();
        printf(",\"cyc\":%lu", cycles);
        logs();
        printf("}\n");
        apply_stimuli(n);
        script_poll();
        if (stim_full) { why = "stimuli"; break; }     /* more BEL/DC1 than the table holds */
        if (op == 0x20 && cpu.pc == epc && !intr) { why = "halt"; break; }
    }
    printf("{\"stop\":\"%s\",\"n\":%lu}\n", why, n);
    return 0;
}
