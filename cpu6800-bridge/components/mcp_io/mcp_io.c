#include "mcp_io.h"
#include "expanders.h"
#include "board.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include <string.h>

static const char *TAG = "mcp";

/* MCP23018 registers, IOCON.BANK = 0 (power-on default) */
#define R_IODIRA 0x00
#define R_IODIRB 0x01
#define R_GPPUA  0x0C
#define R_GPPUB  0x0D
#define R_GPIOA  0x12
#define R_OLATB  0x15

#define PROBE_EVERY_MS 3000
#define XFER_MS        20

static i2c_master_bus_handle_t s_bus;
static i2c_master_dev_handle_t s_dev[MCP_COUNT];
static SemaphoreHandle_t s_lock;
static mcp_snapshot_t s_snap;
static uint8_t s_iodirb[MCP_COUNT] = { [0 ... MCP_COUNT - 1] = 0xFF };  /* 1 = input/released */
static mcp_snapshot_cb_t s_cb;
static void *s_cb_arg;

static esp_err_t wr(mcp_role_t r, uint8_t reg, uint8_t v)
{
    uint8_t buf[2] = { reg, v };
    return i2c_master_transmit(s_dev[r], buf, 2, XFER_MS);
}

static esp_err_t rd(mcp_role_t r, uint8_t reg, uint8_t *out, size_t n)
{
    return i2c_master_transmit_receive(s_dev[r], &reg, 1, out, n, XFER_MS);
}

/* inputs, no pull-ups (GPA on U79 sits on the CPU data bus) */
static void configure(mcp_role_t r)
{
    wr(r, R_IODIRA, 0xFF);
    wr(r, R_GPPUA, 0x00);
    wr(r, R_GPPUB, 0x00);
    wr(r, R_OLATB, 0x00);                   /* outputs (IRQ/NMI) only ever pull low */
    wr(r, R_IODIRB, s_iodirb[r]);
}

static void probe_all(void)
{
    for (int r = 0; r < MCP_COUNT; r++) {
        bool was = s_snap.present & (1u << r);
        bool now = i2c_master_probe(s_bus, MCP_DEFS[r].addr, XFER_MS) == ESP_OK;
        if (now && !s_dev[r]) {
            i2c_device_config_t dc = {
                .dev_addr_length = I2C_ADDR_BIT_LEN_7,
                .device_address = MCP_DEFS[r].addr,
                .scl_speed_hz = CONFIG_BRIDGE_I2C_HZ,
            };
            if (i2c_master_bus_add_device(s_bus, &dc, &s_dev[r]) != ESP_OK) now = false;
        }
        if (now && !was) {
            configure(r);
            ESP_LOGI(TAG, "found 0x%02X %s", MCP_DEFS[r].addr, MCP_DEFS[r].name);
        }
        if (now) s_snap.present |= 1u << r;
        else s_snap.present &= ~(1u << r);
    }
}

static esp_err_t set_out(mcp_role_t r, uint8_t mask, bool assert)
{
    if (!(s_snap.present & (1u << r))) return ESP_ERR_NOT_FOUND;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    if (assert) s_iodirb[r] &= ~mask;          /* output, OLAT = 0: pull low */
    else s_iodirb[r] |= mask;                  /* input: released */
    esp_err_t e = wr(r, R_IODIRB, s_iodirb[r]);
    s_snap.irq_out = !(s_iodirb[IRQ_ROLE] & IRQ_GPB);
    s_snap.nmi_out = !(s_iodirb[NMI_ROLE] & NMI_GPB);
    xSemaphoreGive(s_lock);
    return e;
}

esp_err_t mcp_io_set_irq(bool assert) { return set_out(IRQ_ROLE, IRQ_GPB, assert); }

esp_err_t mcp_io_pulse_nmi(void)
{
    esp_err_t e = set_out(NMI_ROLE, NMI_GPB, true);
    if (e != ESP_OK) return e;
    vTaskDelay(pdMS_TO_TICKS(CONFIG_BRIDGE_NMI_PULSE_MS));
    return set_out(NMI_ROLE, NMI_GPB, false);
}

void mcp_io_get(mcp_snapshot_t *out)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    *out = s_snap;
    xSemaphoreGive(s_lock);
}

static void sample_task(void *arg)
{
    TickType_t last_probe = 0, period = pdMS_TO_TICKS(1000 / CONFIG_BRIDGE_SAMPLE_HZ);
    mcp_snapshot_t prev = {0};
    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        vTaskDelayUntil(&wake, period ? period : 1);
        xSemaphoreTake(s_lock, portMAX_DELAY);
        if (xTaskGetTickCount() - last_probe > pdMS_TO_TICKS(PROBE_EVERY_MS)) {
            probe_all();
            last_probe = xTaskGetTickCount();
        }
        /* A CPU reset also resets the expanders (RESET~ = RESET_BAR): IRQ/NMI
         * are released by it, so adopt that instead of re-asserting. */
        for (int r = 0; r < MCP_COUNT; r++) {
            if (!(s_snap.present & (1u << r)) || s_iodirb[r] == 0xFF) continue;
            uint8_t iodirb;
            if (rd(r, R_IODIRB, &iodirb, 1) == ESP_OK && iodirb != s_iodirb[r]) {
                s_iodirb[r] = 0xFF;            /* expander was reset: line released */
                s_snap.irq_out = !(s_iodirb[IRQ_ROLE] & IRQ_GPB);
                s_snap.nmi_out = !(s_iodirb[NMI_ROLE] & NMI_GPB);
                s_snap.cpu_resets++;
                configure(r);
            }
        }
        for (int r = 0; r < MCP_COUNT; r++) {
            if (!(s_snap.present & (1u << r))) continue;
            uint8_t ab[2];                      /* GPIOA, GPIOB in one transaction */
            if (rd(r, R_GPIOA, ab, 2) == ESP_OK) mcp_decode(r, ab[0], ab[1], &s_snap);
            else s_snap.present &= ~(1u << r);  /* re-probed later */
        }
        mcp_snapshot_t now = s_snap;
        xSemaphoreGive(s_lock);
        if (s_cb && memcmp(&now, &prev, sizeof now) != 0) s_cb(&now, s_cb_arg);
        prev = now;
    }
}

esp_err_t mcp_io_start(mcp_snapshot_cb_t cb, void *arg)
{
    s_cb = cb;
    s_cb_arg = arg;
    s_lock = xSemaphoreCreateMutex();
    i2c_master_bus_config_t bc = {
        .i2c_port = -1,
        .sda_io_num = PIN_I2C_SDA,
        .scl_io_num = PIN_I2C_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = false,   /* R39/R40 on the 3.3V side */
    };
    esp_err_t e = i2c_new_master_bus(&bc, &s_bus);
    if (e != ESP_OK) return e;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    probe_all();
    xSemaphoreGive(s_lock);
    if (!(s_snap.present & (1u << MCP_CORE)))
        ESP_LOGW(TAG, "U79 (0x20) not found: no IRQ, no data bus view");
    if (!(s_snap.present & (1u << MCP_IRSTEP)))
        ESP_LOGW(TAG, "U113 (0x22) not found: no NMI (Break)");
    return xTaskCreate(sample_task, "mcp", 4096, NULL, 6, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}
