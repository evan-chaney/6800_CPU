/*
 * USB console (idf.py monitor, or any serial terminal on the S2's USB port).
 *
 * Passthrough by default: what you type goes to the 6800 monitor, CPU output
 * is printed.  Ctrl-] switches to bridge commands:
 *     wifi <ssid> [password]   save credentials and reconnect
 *     status                   Wi-Fi, link flags, expanders
 *     break                    pulse NMI
 *     irq on|off               hold / release IRQ
 *     log on|off               ESP log output (off keeps the terminal clean)
 *     reboot
 *     exit  (or Ctrl-])        back to passthrough
 */
#include "console.h"
#include "bus_link.h"
#include "mcp_io.h"
#include "net.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_vfs_cdcacm.h"
#include "freertos/FreeRTOS.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define CTRL_RBRACKET 0x1D

static StreamBufferHandle_t s_outq;
static volatile bool s_cmd_mode;

static void out(const char *s) { fwrite(s, 1, strlen(s), stdout); fflush(stdout); }

static void on_cpu_bytes(const uint8_t *d, size_t n, void *arg)
{
    xStreamBufferSend(s_outq, d, n, 0);
}

static void out_task(void *arg)
{
    uint8_t buf[128];
    for (;;) {
        size_t n = xStreamBufferReceive(s_outq, buf, sizeof buf, portMAX_DELAY);
        if (!s_cmd_mode) { fwrite(buf, 1, n, stdout); fflush(stdout); }
    }
}

void console_loader_event(const loader_event_t *ev)
{
    char b[160];
    if (ev->kind == LDE_DONE)
        snprintf(b, sizeof b, "\r\n[bridge] upload done: %d records, %d retries, start $%04X\r\n",
                 ev->of, ev->retries_total, ev->start_addr);
    else if (ev->kind == LDE_FAILED)
        snprintf(b, sizeof b, "\r\n[bridge] upload failed: %s\r\n", ev->message);
    else return;
    out(b);
}

static void cmd_status(void)
{
    char b[200];
    net_describe(b, sizeof b);
    out("wifi: "); out(b); out("\r\n");
    bus_status_t st;
    bus_link_status(&st);
    snprintf(b, sizeof b, "link: RX_READY=%d TX_EMPTY=%d%s%s  to CPU %lu, from CPU %lu\r\n",
             st.rx_ready, st.tx_empty, st.cpu_not_reading ? "  CPU NOT READING" : "",
             st.input_locked ? "  (upload running)" : "",
             (unsigned long)st.to_cpu, (unsigned long)st.from_cpu);
    out(b);
    mcp_snapshot_t s;
    mcp_io_get(&s);
    snprintf(b, sizeof b, "expanders present: 0x%02X  data=$%02X ccr=$%02X addr=$%04X irq=%d nmi=%d\r\n",
             s.present, s.data, s.ccr, s.addr, s.irq_out, s.nmi_out);
    out(b);
}

static void run_command(char *line)
{
    char *argv[4] = {0};
    int argc = 0;
    for (char *t = strtok(line, " "); t && argc < 4; t = strtok(NULL, " ")) argv[argc++] = t;
    if (!argc) return;
    if (!strcmp(argv[0], "wifi") && argc >= 2) {
        out(net_set_credentials(argv[1], argc >= 3 ? argv[2] : "") == ESP_OK
            ? "saved, connecting...\r\n" : "failed to save\r\n");
    } else if (!strcmp(argv[0], "status")) {
        cmd_status();
    } else if (!strcmp(argv[0], "break")) {
        out(mcp_io_pulse_nmi() == ESP_OK ? "NMI pulsed\r\n" : "U79 not found\r\n");
    } else if (!strcmp(argv[0], "irq") && argc == 2) {
        mcp_io_set_irq(!strcmp(argv[1], "on"));
    } else if (!strcmp(argv[0], "log") && argc == 2) {
        esp_log_level_set("*", strcmp(argv[1], "on") ? ESP_LOG_WARN : ESP_LOG_INFO);
    } else if (!strcmp(argv[0], "reboot")) {
        esp_restart();
    } else if (!strcmp(argv[0], "exit")) {
        s_cmd_mode = false;
        out("\r\n[passthrough]\r\n");
    } else {
        out("commands: wifi <ssid> [pass] | status | break | irq on|off | log on|off | reboot | exit\r\n");
    }
}

static void in_task(void *arg)
{
    char line[128];
    size_t len = 0;
    bool last_cr = false;
    for (;;) {
        uint8_t c;
        if (read(STDIN_FILENO, &c, 1) != 1) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
        if (c == CTRL_RBRACKET) {
            s_cmd_mode = !s_cmd_mode;
            out(s_cmd_mode ? "\r\n[bridge] > " : "\r\n[passthrough]\r\n");
            len = 0;
            continue;
        }
        if (!s_cmd_mode) {
            /* the 6800 monitor wants CR; drop the LF of CR LF, turn a lone LF into CR */
            if (c == '\n') { if (last_cr) { last_cr = false; continue; } c = '\r'; }
            last_cr = c == '\r';
            if (!bus_link_send(BUS_SRC_CONSOLE, &c, 1, 100)) {
                bus_status_t st;
                bus_link_status(&st);
                if (st.input_locked) out("\r\n[bridge] upload running, input ignored\r\n");
            }
            continue;
        }
        if (c == '\r' || c == '\n') {
            out("\r\n");
            line[len] = 0;
            run_command(line);
            len = 0;
            if (s_cmd_mode) out("[bridge] > ");
        } else if ((c == 0x08 || c == 0x7F) && len) {
            len--;
            out("\b \b");
        } else if (c >= ' ' && len < sizeof line - 1) {
            line[len++] = (char)c;
            char e[2] = { (char)c, 0 };
            out(e);
        }
    }
}

void console_start(void)
{
    s_outq = xStreamBufferCreate(2048, 1);
    #if CONFIG_ESP_CONSOLE_USB_CDC
        esp_vfs_dev_cdcacm_set_rx_line_endings(ESP_LINE_ENDINGS_LF);   /* no translation */
        esp_vfs_dev_cdcacm_set_tx_line_endings(ESP_LINE_ENDINGS_LF);
    #endif
    fcntl(STDIN_FILENO, F_SETFL, fcntl(STDIN_FILENO, F_GETFL) | O_NONBLOCK);
    setvbuf(stdin, NULL, _IONBF, 0);
    bus_link_add_receiver(on_cpu_bytes, NULL);
    esp_log_level_set("*", ESP_LOG_WARN);
    out("\r\n[bridge] 6800 bridge ready. Ctrl-] for bridge commands.\r\n");
    xTaskCreate(out_task, "con_out", 3072, NULL, 4, NULL);
    xTaskCreate(in_task, "con_in", 4096, NULL, 4, NULL);
}
