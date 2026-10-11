/* loader_sm.h - S-record upload state machine for the 6800 monitor's L command.
 *
 * Pure C with no ESP-IDF calls, so the same code runs on the host against the
 * Python CPU simulator (tools/host_test).  The caller supplies:
 *   - send():  queue bytes to the CPU
 *   - event(): progress / result notifications
 * and drives it with loader_sm_rx() for every byte the CPU sends and
 * loader_sm_tick() periodically (any rate; times are in milliseconds).
 *
 * Sequence:  CR -> wait '>'   (monitor prompt, up to SYNC_TRIES)
 *            'L' -> wait 'L'  (command echo)
 *            each S1 line + CR -> wait '.' (ok) or '?' (bad: resend, up to RETRIES)
 *            S9 line + CR -> wait "START=hhhh" then '>'
 *            optional "G" CR (runs from the S9 address)
 */
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

#define LOADER_MAX_LINE   80
#define LOADER_RETRIES    3
#define LOADER_SYNC_TRIES 3

typedef enum {
    LD_IDLE = 0, LD_SYNC, LD_CMD, LD_LINE, LD_END, LD_PROMPT, LD_DONE, LD_FAILED
} loader_state_t;

typedef enum {
    LDE_PROGRESS,   /* a line was accepted: line/of valid */
    LDE_RETRY,      /* a line was rejected and is being resent */
    LDE_DONE,       /* finished: start_addr valid */
    LDE_FAILED,     /* message says why */
} loader_event_kind_t;

typedef struct {
    loader_event_kind_t kind;
    int line, of, retries_total;
    uint16_t start_addr;
    const char *message;
} loader_event_t;

typedef void (*loader_send_fn)(void *ctx, const uint8_t *data, size_t len);
typedef void (*loader_event_fn)(void *ctx, const loader_event_t *ev);

typedef struct {
    /* configuration */
    loader_send_fn send;
    loader_event_fn event;
    void *ctx;
    uint32_t line_timeout_ms;   /* per S1 line; 0 = wait forever */
    uint32_t sync_timeout_ms;   /* prompt / echo / end waits */
    bool autorun;

    /* parsed input: offsets of the S1 lines and the S9 line inside text */
    const char *text;
    size_t n_lines;             /* S1 lines */
    size_t *line_off;           /* caller-provided array, capacity max_lines */
    size_t max_lines;
    char s9[LOADER_MAX_LINE + 1];

    /* run state */
    loader_state_t state;
    size_t cur;
    int tries, retries_total, sync_tries;
    uint32_t now, deadline;
    char tail[8];               /* last bytes from the CPU, for "START=" */
    int start_digits;
    uint16_t start_addr;
    bool got_start;
} loader_sm_t;

/* Parse and validate text (S0/S5 ignored; S1 and S9 accepted; S2/S3/S7/S8
 * rejected because the 6800 monitor only knows S1/S9).  Returns NULL on
 * success or an error message.  line_off must hold max_lines entries. */
const char *loader_sm_prepare(loader_sm_t *sm, const char *text, size_t len,
                              size_t *line_off, size_t max_lines);
void loader_sm_start(loader_sm_t *sm, uint32_t now_ms);
void loader_sm_rx(loader_sm_t *sm, uint8_t b);
void loader_sm_tick(loader_sm_t *sm, uint32_t now_ms);
void loader_sm_abort(loader_sm_t *sm, const char *why);
bool loader_sm_busy(const loader_sm_t *sm);
