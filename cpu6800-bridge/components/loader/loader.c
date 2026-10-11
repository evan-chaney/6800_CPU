#include "loader.h"
#include "bus_link.h"
#include "board.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"
#include <stdlib.h>

static const char *TAG = "loader";
#define MAX_LINES 4096              /* 64 KB of 16-byte records */

static loader_sm_t s_sm;
static size_t *s_offs;
static char *s_text;
static StreamBufferHandle_t s_rxq;
static SemaphoreHandle_t s_mutex;
static TaskHandle_t s_task;
static volatile bool s_active;
static loader_status_cb_t s_cb;
static void *s_cb_arg;

static uint32_t now_ms(void) { return (uint32_t)(esp_timer_get_time() / 1000); }

static void sm_send(void *ctx, const uint8_t *d, size_t n)
{
    while (n) {                     /* the queue drains as the CPU reads */
        size_t k = bus_link_send(BUS_SRC_LOADER, d, n, 1000);
        if (!k) break;
        d += k; n -= k;
    }
}

static void sm_event(void *ctx, const loader_event_t *ev)
{
    if (ev->kind == LDE_FAILED) ESP_LOGW(TAG, "upload failed: %s", ev->message);
    if (ev->kind == LDE_DONE) ESP_LOGI(TAG, "upload done, start $%04X", ev->start_addr);
    if (s_cb) s_cb(ev, s_cb_arg);
}

static void on_cpu_bytes(const uint8_t *d, size_t n, void *arg)
{
    if (s_active) xStreamBufferSend(s_rxq, d, n, 0);
}

static void finish(void)
{
    s_active = false;
    bus_link_unlock(BUS_SRC_LOADER);
    board_led_upload(false);
    free(s_text);
    s_text = NULL;
}

static void loader_task(void *arg)
{
    uint8_t buf[64];
    for (;;) {
        if (!s_active) { ulTaskNotifyTake(pdTRUE, portMAX_DELAY); continue; }
        size_t n = xStreamBufferReceive(s_rxq, buf, sizeof buf, pdMS_TO_TICKS(20));
        xSemaphoreTake(s_mutex, portMAX_DELAY);
        for (size_t i = 0; i < n; i++) loader_sm_rx(&s_sm, buf[i]);
        loader_sm_tick(&s_sm, now_ms());
        bool busy = loader_sm_busy(&s_sm);
        if (!busy) {
            if (s_sm.state == LD_FAILED) bus_link_flush();
            finish();
        }
        xSemaphoreGive(s_mutex);
    }
}

esp_err_t loader_start(loader_status_cb_t cb, void *arg)
{
    s_cb = cb;
    s_cb_arg = arg;
    s_offs = malloc(MAX_LINES * sizeof *s_offs);
    s_rxq = xStreamBufferCreate(1024, 1);
    s_mutex = xSemaphoreCreateMutex();
    if (!s_offs || !s_rxq || !s_mutex) return ESP_ERR_NO_MEM;
    bus_link_add_receiver(on_cpu_bytes, NULL);
    return xTaskCreate(loader_task, "loader", 4096, NULL, 7, &s_task) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

const char *loader_upload(char *text, size_t len, bool autorun)
{
    if (s_active) { free(text); return "an upload is already running"; }
    xSemaphoreTake(s_mutex, portMAX_DELAY);
    s_sm.send = sm_send;
    s_sm.event = sm_event;
    s_sm.line_timeout_ms = CONFIG_BRIDGE_LOADER_LINE_TIMEOUT_MS;
    s_sm.sync_timeout_ms = 1500;
    s_sm.autorun = autorun;
    const char *err = loader_sm_prepare(&s_sm, text, len, s_offs, MAX_LINES);
    if (!err && !bus_link_lock(BUS_SRC_LOADER)) err = "input is locked";
    if (err) {
        free(text);
        xSemaphoreGive(s_mutex);
        return err;
    }
    s_text = text;
    xStreamBufferReset(s_rxq);
    s_active = true;
    board_led_upload(true);
    loader_sm_start(&s_sm, now_ms());
    xSemaphoreGive(s_mutex);
    xTaskNotifyGive(s_task);
    return NULL;
}

void loader_abort(void)
{
    xSemaphoreTake(s_mutex, portMAX_DELAY);
    loader_sm_abort(&s_sm, "aborted by user");
    xSemaphoreGive(s_mutex);
}

bool loader_busy(void) { return s_active; }
