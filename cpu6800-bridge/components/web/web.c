/*
 * WebSocket protocol (one socket per browser, path /ws):
 *   browser -> bridge   binary frame : keystrokes for the CPU
 *                       text frame   : JSON command
 *                         {"cmd":"take"}           become the typing client
 *                         {"cmd":"break"}          pulse NMI
 *                         {"cmd":"irq","on":true}  hold / release IRQ
 *                         {"cmd":"abort"}          stop an upload
 *   bridge -> browser   binary frame : CPU terminal output
 *                       text frame   : {"t":"state",...} {"t":"link",...}
 *                                      {"t":"load",...}  {"t":"hello",...}
 */
#include "web.h"
#include "bus_link.h"
#include "loader.h"
#include "net.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static const char *TAG = "web";

#define MAX_CLIENTS     4
#define MAX_UPLOAD      (192 * 1024)
#define TERM_CHUNK      512

typedef struct { const uint8_t *start, *end; const char *type; } asset_t;
#define ASSET(sym, mime) { _binary_##sym##_start, _binary_##sym##_end, mime }
extern const uint8_t _binary_index_html_gz_start[], _binary_index_html_gz_end[];
extern const uint8_t _binary_app_js_gz_start[], _binary_app_js_gz_end[];
extern const uint8_t _binary_tables_js_gz_start[], _binary_tables_js_gz_end[];
extern const uint8_t _binary_xterm_js_gz_start[], _binary_xterm_js_gz_end[];
extern const uint8_t _binary_xterm_css_gz_start[], _binary_xterm_css_gz_end[];
extern const uint8_t _binary_addon_fit_js_gz_start[], _binary_addon_fit_js_gz_end[];

static const struct { const char *uri; asset_t a; } ASSETS[] = {
    { "/",             ASSET(index_html_gz, "text/html") },
    { "/app.js",       ASSET(app_js_gz, "application/javascript") },
    { "/tables.js",    ASSET(tables_js_gz, "application/javascript") },
    { "/xterm.js",     ASSET(xterm_js_gz, "application/javascript") },
    { "/xterm.css",    ASSET(xterm_css_gz, "text/css") },
    { "/addon-fit.js", ASSET(addon_fit_js_gz, "application/javascript") },
};

static httpd_handle_t s_server;
static SemaphoreHandle_t s_clients_lock;
static int s_clients[MAX_CLIENTS];
static int s_owner = -1;                   /* fd allowed to type */
static StreamBufferHandle_t s_termq;

/* ---------- client list ---------- */

static void client_add(int fd)
{
    xSemaphoreTake(s_clients_lock, portMAX_DELAY);
    for (int i = 0; i < MAX_CLIENTS; i++)
        if (s_clients[i] == fd) { xSemaphoreGive(s_clients_lock); return; }
    for (int i = 0; i < MAX_CLIENTS; i++)
        if (s_clients[i] < 0) { s_clients[i] = fd; break; }
    if (s_owner < 0) s_owner = fd;
    xSemaphoreGive(s_clients_lock);
}

static void client_remove(int fd)
{
    xSemaphoreTake(s_clients_lock, portMAX_DELAY);
    for (int i = 0; i < MAX_CLIENTS; i++) if (s_clients[i] == fd) s_clients[i] = -1;
    if (s_owner == fd) {
        s_owner = -1;
        for (int i = 0; i < MAX_CLIENTS; i++) if (s_clients[i] >= 0) { s_owner = s_clients[i]; break; }
    }
    xSemaphoreGive(s_clients_lock);
}

static void on_close(httpd_handle_t hd, int fd)
{
    client_remove(fd);
    close(fd);
}

static void send_to(int fd, httpd_ws_type_t type, const void *data, size_t len)
{
    httpd_ws_frame_t f = { .final = true, .type = type, .payload = (uint8_t *)data, .len = len };
    if (httpd_ws_get_fd_info(s_server, fd) != HTTPD_WS_CLIENT_WEBSOCKET ||
        httpd_ws_send_frame_async(s_server, fd, &f) != ESP_OK)
        client_remove(fd);
}

static void broadcast(httpd_ws_type_t type, const void *data, size_t len)
{
    int fds[MAX_CLIENTS];
    xSemaphoreTake(s_clients_lock, portMAX_DELAY);
    memcpy(fds, s_clients, sizeof fds);
    xSemaphoreGive(s_clients_lock);
    for (int i = 0; i < MAX_CLIENTS; i++) if (fds[i] >= 0) send_to(fds[i], type, data, len);
}

static void broadcast_text(const char *s) { broadcast(HTTPD_WS_TYPE_TEXT, s, strlen(s)); }

static void send_hello(int fd)
{
    char buf[256], net[160];
    net_describe(net, sizeof net);
    snprintf(buf, sizeof buf, "{\"t\":\"hello\",\"owner\":%s,\"net\":\"%s\"}",
             fd == s_owner ? "true" : "false", net);
    send_to(fd, HTTPD_WS_TYPE_TEXT, buf, strlen(buf));
}

/* ---------- publishers ---------- */

void web_publish_snapshot(const mcp_snapshot_t *s)
{
    char j[400];
    snprintf(j, sizeof j,
        "{\"t\":\"state\",\"present\":%u,\"data\":%u,\"ccr\":%u,\"addr\":%u,"
        "\"ir\":%u,\"step\":%u,\"int_taking\":%d,\"reset_latch\":%d,\"halt\":%d,"
        "\"a\":%u,\"b\":%u,\"x\":%u,\"sp\":%u,\"pc\":%u,\"temp\":%u,\"r\":%u,"
        "\"irq\":%d,\"nmi\":%d}",
        s->present, s->data, s->ccr, s->addr, s->ir, s->step, s->int_taking,
        s->reset_latch, s->halt, s->a, s->b, s->x, s->sp, s->pc, s->temp, s->r,
        s->irq_out, s->nmi_out);
    broadcast_text(j);
}

void web_publish_loader(const loader_event_t *ev)
{
    static const char *K[] = { "progress", "retry", "done", "failed" };
    char j[256];
    snprintf(j, sizeof j,
        "{\"t\":\"load\",\"kind\":\"%s\",\"line\":%d,\"of\":%d,\"retries\":%d,"
        "\"start\":%u,\"msg\":\"%s\"}",
        K[ev->kind], ev->line, ev->of, ev->retries_total, ev->start_addr,
        ev->message ? ev->message : "");
    broadcast_text(j);
}

/* CPU output -> stream buffer -> this task -> every browser */
static void on_cpu_bytes(const uint8_t *d, size_t n, void *arg)
{
    xStreamBufferSend(s_termq, d, n, 0);       /* never blocks the bus task */
}

static void term_task(void *arg)
{
    static uint8_t buf[TERM_CHUNK];
    bus_status_t last = {0};
    int64_t last_link = 0;
    for (;;) {
        size_t n = xStreamBufferReceive(s_termq, buf, sizeof buf, pdMS_TO_TICKS(30));
        if (n) broadcast(HTTPD_WS_TYPE_BINARY, buf, n);
        int64_t now = esp_timer_get_time();
        if (now - last_link > 200000) {        /* link flags at 5 Hz, on change */
            bus_status_t st;
            bus_link_status(&st);
            if (st.rx_ready != last.rx_ready || st.tx_empty != last.tx_empty ||
                st.cpu_not_reading != last.cpu_not_reading ||
                st.input_locked != last.input_locked || now - last_link > 2000000) {
                char j[200];
                snprintf(j, sizeof j,
                    "{\"t\":\"link\",\"rx_ready\":%d,\"tx_empty\":%d,\"stalled\":%d,"
                    "\"locked\":%d,\"to_cpu\":%lu,\"from_cpu\":%lu}",
                    st.rx_ready, st.tx_empty, st.cpu_not_reading, st.input_locked,
                    (unsigned long)st.to_cpu, (unsigned long)st.from_cpu);
                broadcast_text(j);
                last = st;
            }
            last_link = now;
        }
    }
}

/* ---------- handlers ---------- */

static esp_err_t asset_get(httpd_req_t *req)
{
    const asset_t *a = req->user_ctx;
    httpd_resp_set_type(req, a->type);
    httpd_resp_set_hdr(req, "Content-Encoding", "gzip");
    httpd_resp_set_hdr(req, "Cache-Control", "no-cache");
    return httpd_resp_send(req, (const char *)a->start, a->end - a->start);
}

static bool json_has(const char *j, const char *needle) { return strstr(j, needle) != NULL; }

static void handle_command(int fd, const char *j)
{
    if (json_has(j, "\"take\"")) {
        s_owner = fd;
        broadcast_text("{\"t\":\"owner_changed\"}");
    } else if (json_has(j, "\"break\"")) {
        mcp_io_pulse_nmi();
    } else if (json_has(j, "\"irq\"")) {
        mcp_io_set_irq(json_has(j, "true"));
    } else if (json_has(j, "\"abort\"")) {
        loader_abort();
    } else if (json_has(j, "\"hello\"")) {
        send_hello(fd);
    }
}

static esp_err_t ws_handler(httpd_req_t *req)
{
    int fd = httpd_req_to_sockfd(req);
    if (req->method == HTTP_GET) {          /* handshake */
        client_add(fd);
        return ESP_OK;
    }
    httpd_ws_frame_t f = { 0 };
    esp_err_t e = httpd_ws_recv_frame(req, &f, 0);
    if (e != ESP_OK || f.len > 1024) return e;
    uint8_t buf[1025];
    f.payload = buf;
    if (f.len && (e = httpd_ws_recv_frame(req, &f, f.len)) != ESP_OK) return e;
    buf[f.len] = 0;
    client_add(fd);
    if (f.type == HTTPD_WS_TYPE_BINARY) {
        if (fd == s_owner && !loader_busy())
            bus_link_send(BUS_SRC_WEB, buf, f.len, 200);
    } else if (f.type == HTTPD_WS_TYPE_TEXT) {
        handle_command(fd, (const char *)buf);
    }
    return ESP_OK;
}

static esp_err_t upload_post(httpd_req_t *req)
{
    if (req->content_len == 0 || req->content_len > MAX_UPLOAD) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "empty or too large");
        return ESP_FAIL;
    }
    char *text = malloc(req->content_len + 1);
    if (!text) { httpd_resp_send_500(req); return ESP_FAIL; }
    size_t got = 0;
    while (got < req->content_len) {
        int r = httpd_req_recv(req, text + got, req->content_len - got);
        if (r <= 0) { free(text); httpd_resp_send_500(req); return ESP_FAIL; }
        got += r;
    }
    text[got] = 0;
    char q[32] = "", v[4] = "";
    bool autorun = httpd_req_get_url_query_str(req, q, sizeof q) == ESP_OK &&
                   httpd_query_key_value(q, "run", v, sizeof v) == ESP_OK && v[0] == '1';
    const char *err = loader_upload(text, got, autorun);   /* takes ownership */
    if (err) {
        httpd_resp_set_status(req, "409 Conflict");
        return httpd_resp_sendstr(req, err);
    }
    return httpd_resp_sendstr(req, "started");
}

static esp_err_t ota_post(httpd_req_t *req)
{
    const esp_partition_t *part = esp_ota_get_next_update_partition(NULL);
    esp_ota_handle_t h;
    if (!part || esp_ota_begin(part, OTA_SIZE_UNKNOWN, &h) != ESP_OK) {
        httpd_resp_send_500(req);
        return ESP_FAIL;
    }
    char *buf = malloc(4096);
    int left = req->content_len;
    esp_err_t e = buf ? ESP_OK : ESP_ERR_NO_MEM;
    while (e == ESP_OK && left > 0) {
        int r = httpd_req_recv(req, buf, left < 4096 ? left : 4096);
        if (r == HTTPD_SOCK_ERR_TIMEOUT) continue;
        if (r <= 0) { e = ESP_FAIL; break; }
        e = esp_ota_write(h, buf, r);
        left -= r;
    }
    free(buf);
    if (e == ESP_OK) e = esp_ota_end(h); else esp_ota_abort(h);
    if (e == ESP_OK) e = esp_ota_set_boot_partition(part);
    if (e != ESP_OK) {
        httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, esp_err_to_name(e));
        return ESP_FAIL;
    }
    httpd_resp_sendstr(req, "updated, restarting");
    vTaskDelay(pdMS_TO_TICKS(500));
    esp_restart();
    return ESP_OK;
}

esp_err_t web_start(void)
{
    for (int i = 0; i < MAX_CLIENTS; i++) s_clients[i] = -1;
    s_clients_lock = xSemaphoreCreateMutex();
    s_termq = xStreamBufferCreate(8192, 1);
    if (!s_clients_lock || !s_termq) return ESP_ERR_NO_MEM;

    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.max_uri_handlers = 12;
    cfg.close_fn = on_close;
    cfg.lru_purge_enable = true;
    cfg.recv_wait_timeout = 10;
    cfg.stack_size = 6144;
    esp_err_t e = httpd_start(&s_server, &cfg);
    if (e != ESP_OK) return e;

    for (size_t i = 0; i < sizeof ASSETS / sizeof ASSETS[0]; i++) {
        httpd_uri_t u = { .uri = ASSETS[i].uri, .method = HTTP_GET,
                          .handler = asset_get, .user_ctx = (void *)&ASSETS[i].a };
        httpd_register_uri_handler(s_server, &u);
    }
    httpd_uri_t ws = { .uri = "/ws", .method = HTTP_GET, .handler = ws_handler,
                       .is_websocket = true };
    httpd_uri_t up = { .uri = "/upload", .method = HTTP_POST, .handler = upload_post };
    httpd_uri_t ota = { .uri = "/ota", .method = HTTP_POST, .handler = ota_post };
    httpd_register_uri_handler(s_server, &ws);
    httpd_register_uri_handler(s_server, &up);
    httpd_register_uri_handler(s_server, &ota);

    bus_link_add_receiver(on_cpu_bytes, NULL);
    xTaskCreate(term_task, "web_term", 4096, NULL, 5, NULL);
    ESP_LOGI(TAG, "server started");
    return ESP_OK;
}
