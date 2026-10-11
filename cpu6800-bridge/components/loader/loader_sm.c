#include "loader_sm.h"
#include <string.h>
#include <ctype.h>

static int hexval(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    c = (char)toupper((unsigned char)c);
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int hexbyte(const char *p)
{
    int h = hexval(p[0]), l = hexval(p[1]);
    return (h < 0 || l < 0) ? -1 : (h << 4) | l;
}

/* length of the record at p (up to CR/LF/NUL), trailing blanks dropped */
static size_t rec_len(const char *p, const char *end)
{
    size_t n = 0;
    while (p + n < end && p[n] != '\r' && p[n] != '\n' && p[n] != '\0') n++;
    while (n && (p[n - 1] == ' ' || p[n - 1] == '\t')) n--;
    return n;
}

static bool rec_valid(const char *p, size_t n)
{
    if (n < 10 || (n & 1)) return false;
    int count = hexbyte(p + 2);
    if (count < 3 || (size_t)(4 + 2 * count) != n) return false;
    unsigned sum = 0;
    for (int i = 0; i <= count; i++) {
        int b = hexbyte(p + 2 + 2 * i);
        if (b < 0) return false;
        sum += (unsigned)b;
    }
    return (sum & 0xFF) == 0xFF;
}

const char *loader_sm_prepare(loader_sm_t *sm, const char *text, size_t len,
                              size_t *line_off, size_t max_lines)
{
    const char *end = text + len;
    sm->text = text;
    sm->line_off = line_off;
    sm->max_lines = max_lines;
    sm->n_lines = 0;
    sm->s9[0] = '\0';
    sm->state = LD_IDLE;
    for (const char *p = text; p < end; ) {
        if (*p != 'S' && *p != 's') { p++; continue; }
        size_t n = rec_len(p, end);
        char type = p[1];
        if (n > LOADER_MAX_LINE) return "record too long";
        if (type == '0' || type == '5') { p += n; continue; }
        if (!rec_valid(p, n)) return "bad record or checksum in file";
        if (type == '1') {
            if (sm->s9[0]) return "S1 record after S9";
            if (sm->n_lines >= max_lines) return "too many records";
            line_off[sm->n_lines++] = (size_t)(p - text);
        } else if (type == '9') {
            memcpy(sm->s9, p, n);
            sm->s9[n] = '\0';
        } else {
            return "only S1/S9 records are supported (16-bit addresses)";
        }
        p += n;
    }
    if (!sm->n_lines) return "no S1 records found";
    if (!sm->s9[0]) strcpy(sm->s9, "S9030000FC");   /* start address 0 */
    return NULL;
}

static void emit(loader_sm_t *sm, loader_event_kind_t k, const char *msg)
{
    loader_event_t ev = {
        .kind = k, .line = (int)sm->cur, .of = (int)sm->n_lines,
        .retries_total = sm->retries_total, .start_addr = sm->start_addr,
        .message = msg,
    };
    if (sm->event) sm->event(sm->ctx, &ev);
}

static void sendstr(loader_sm_t *sm, const char *s, size_t n)
{
    sm->send(sm->ctx, (const uint8_t *)s, n);
}

static void arm(loader_sm_t *sm, uint32_t ms)
{
    sm->deadline = ms ? sm->now + ms : 0;
}

static void fail(loader_sm_t *sm, const char *why)
{
    sm->state = LD_FAILED;
    emit(sm, LDE_FAILED, why);
}

static void send_sync(loader_sm_t *sm)
{
    sm->state = LD_SYNC;
    sendstr(sm, "\r", 1);
    arm(sm, sm->sync_timeout_ms);
}

static void send_line(loader_sm_t *sm)
{
    const char *p = sm->text + sm->line_off[sm->cur];
    sendstr(sm, p, rec_len(p, p + LOADER_MAX_LINE + 2));
    sendstr(sm, "\r", 1);
    sm->state = LD_LINE;
    arm(sm, sm->line_timeout_ms);
}

static void send_end(loader_sm_t *sm)
{
    sendstr(sm, sm->s9, strlen(sm->s9));
    sendstr(sm, "\r", 1);
    sm->state = LD_END;
    sm->got_start = false;
    sm->start_digits = -1;
    memset(sm->tail, 0, sizeof sm->tail);
    arm(sm, sm->sync_timeout_ms);
}

void loader_sm_start(loader_sm_t *sm, uint32_t now_ms)
{
    sm->now = now_ms;
    sm->cur = 0;
    sm->tries = 0;
    sm->retries_total = 0;
    sm->sync_tries = 0;
    sm->start_addr = 0;
    send_sync(sm);
}

bool loader_sm_busy(const loader_sm_t *sm)
{
    return sm->state != LD_IDLE && sm->state != LD_DONE && sm->state != LD_FAILED;
}

void loader_sm_abort(loader_sm_t *sm, const char *why)
{
    if (loader_sm_busy(sm)) fail(sm, why ? why : "aborted");
}

void loader_sm_rx(loader_sm_t *sm, uint8_t b)
{
    switch (sm->state) {
    case LD_SYNC:
        if (b == '>') {                 /* monitor prompt */
            sendstr(sm, "L", 1);
            sm->state = LD_CMD;
            arm(sm, sm->sync_timeout_ms);
        }
        break;
    case LD_CMD:
        if (b == 'L') {                 /* command echo: the loader is running */
            sm->tries = 0;
            send_line(sm);
        }
        break;
    case LD_LINE:
        if (b == '.') {
            sm->cur++;
            sm->tries = 0;
            emit(sm, LDE_PROGRESS, NULL);
            if (sm->cur < sm->n_lines) send_line(sm);
            else send_end(sm);
        } else if (b == '?') {
            sm->retries_total++;
            if (++sm->tries > LOADER_RETRIES) {
                fail(sm, "record rejected repeatedly (bad RAM or address?)");
            } else {
                emit(sm, LDE_RETRY, NULL);
                send_line(sm);
            }
        }
        break;
    case LD_END:
        /* wait for "START=" then 4 hex digits */
        if (sm->start_digits >= 0) {
            int v = hexval((char)b);
            if (v < 0) { fail(sm, "garbled end-of-load report"); break; }
            sm->start_addr = (uint16_t)((sm->start_addr << 4) | (unsigned)v);
            if (++sm->start_digits == 4) {
                sm->got_start = true;
                sm->state = LD_PROMPT;
                arm(sm, sm->sync_timeout_ms);
            }
            break;
        }
        memmove(sm->tail, sm->tail + 1, sizeof sm->tail - 1);
        sm->tail[sizeof sm->tail - 1] = (char)b;
        if (memcmp(sm->tail + sizeof sm->tail - 6, "START=", 6) == 0) {
            sm->start_digits = 0;
            sm->start_addr = 0;
        }
        break;
    case LD_PROMPT:
        if (b == '>') {
            if (sm->autorun) sendstr(sm, "G\r", 2);
            sm->state = LD_DONE;
            emit(sm, LDE_DONE, sm->autorun ? "loaded, running" : "loaded");
        }
        break;
    default:
        break;
    }
}

void loader_sm_tick(loader_sm_t *sm, uint32_t now_ms)
{
    sm->now = now_ms;
    if (!loader_sm_busy(sm) || !sm->deadline) return;
    if ((int32_t)(now_ms - sm->deadline) < 0) return;
    switch (sm->state) {
    case LD_SYNC:
        if (++sm->sync_tries >= LOADER_SYNC_TRIES)
            fail(sm, "no monitor prompt (is a program running? press Break)");
        else
            send_sync(sm);
        break;
    case LD_CMD:    fail(sm, "monitor did not accept L"); break;
    case LD_LINE:   fail(sm, "CPU stopped answering during the load"); break;
    case LD_END:    fail(sm, "no end-of-load report"); break;
    case LD_PROMPT: fail(sm, "no prompt after the load"); break;
    default: break;
    }
}
