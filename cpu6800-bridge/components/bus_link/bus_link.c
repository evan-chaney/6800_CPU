#include "bus_link.h"
#include "board.h"
#include "ctrl.h"
#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"

static const char *TAG = "bus";

#define TXQ_SIZE        2048
#define MAX_RECEIVERS   4
#define STALL_US        2000000
#define RX_BATCH        64

static StreamBufferHandle_t s_txq;      /* bytes waiting to go to the CPU */
static TaskHandle_t s_task;
static volatile bus_src_t s_lock;
static volatile bool s_ack_pending;
static bus_irq_cb_t s_irq_cb;
static void *s_irq_arg;
static struct { bus_rx_cb_t cb; void *arg; } s_rx[MAX_RECEIVERS];
static int s_nrx;
static volatile uint32_t s_to_cpu, s_from_cpu;
static volatile int64_t s_blocked_since;   /* RX_READY seen high with data queued */
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

static inline void edge_delay(void)
{
#if CONFIG_BRIDGE_BIT_DELAY_US > 0
    esp_rom_delay_us(CONFIG_BRIDGE_BIT_DELAY_US);
#endif
}

static void IRAM_ATTR flag_isr(void *arg)
{
    BaseType_t woken = pdFALSE;
    if (s_task) vTaskNotifyGiveFromISR(s_task, &woken);
    portYIELD_FROM_ISR(woken);
}

static void pulse_low(int pin)
{
    gpio_set_level(pin, 0);
    edge_delay();
    gpio_set_level(pin, 1);
}

static void write_to_cpu(uint8_t b)
{
    for (int i = 0; i < 8; i++) {
#if CONFIG_BRIDGE_595_MSB_FIRST
        int bit = (b >> (7 - i)) & 1;
#else
        int bit = (b >> i) & 1;
#endif
        gpio_set_level(PIN_595_SER, bit);
        edge_delay();
        gpio_set_level(PIN_595_SRCLK, 1);
        edge_delay();
        gpio_set_level(PIN_595_SRCLK, 0);
    }
    gpio_set_level(PIN_595_RCLK, 1);
    edge_delay();
    gpio_set_level(PIN_595_RCLK, 0);
    edge_delay();
    pulse_low(PIN_RX_SET_N);            /* RX_READY = 1: the CPU may read */
    s_to_cpu++;
    board_led_activity(LED_RX);
}

static uint8_t read_from_cpu(void)
{
    uint8_t b = 0;
    gpio_set_level(PIN_165_CE, 0);
    edge_delay();
    for (int i = 0; i < 8; i++) {
        b = (uint8_t)((b << 1) | (gpio_get_level(PIN_165_Q7) & 1));   /* D7 first */
        if (i < 7) {
            gpio_set_level(PIN_165_CP, 1);
            edge_delay();
            gpio_set_level(PIN_165_CP, 0);
            edge_delay();
        }
    }
    gpio_set_level(PIN_165_CE, 1);
    pulse_low(PIN_TX_SET_N);            /* TX_EMPTY = 1: the CPU may write again */
    s_from_cpu++;
    board_led_activity(LED_TX);
    return b;
}

static void deliver(const uint8_t *d, size_t n)
{
    for (int i = 0; i < s_nrx; i++) s_rx[i].cb(d, n, s_rx[i].arg);
}

static void bus_task(void *arg)
{
    uint8_t batch[RX_BATCH];
    size_t nb = 0;
    for (;;) {
        bool worked = false;

        /* 1. CPU -> ESP32 has priority so the CPU never waits on us */
        if (gpio_get_level(PIN_TX_EMPTY) == 0) {
            uint8_t b = read_from_cpu();
            worked = true;
            switch (ctrl_classify(b)) {
            case CTRL_SEND_ACK: s_ack_pending = true; break;
            case CTRL_IRQ_ON:   if (s_irq_cb) s_irq_cb(true, s_irq_arg); break;
            case CTRL_IRQ_OFF:  if (s_irq_cb) s_irq_cb(false, s_irq_arg); break;
            default:
                batch[nb++] = b;
                if (nb == RX_BATCH) { deliver(batch, nb); nb = 0; }
            }
        }

        /* 2. ESP32 -> CPU */
        bool have = s_ack_pending || xStreamBufferBytesAvailable(s_txq) > 0;
        if (have) {
            if (gpio_get_level(PIN_RX_READY) == 0) {
                uint8_t b;
                if (s_ack_pending) { b = CTRL_ACK; s_ack_pending = false; }
                else xStreamBufferReceive(s_txq, &b, 1, 0);
                write_to_cpu(b);
                s_blocked_since = 0;
                worked = true;
            } else if (!s_blocked_since) {
                s_blocked_since = esp_timer_get_time();
            }
        } else {
            s_blocked_since = 0;
        }

        if (!worked) {
            if (nb) { deliver(batch, nb); nb = 0; }
            /* sleep until a flag edge or new data; the timeout covers missed edges */
            ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(have ? 2 : 20));
        }
    }
}

esp_err_t bus_link_add_receiver(bus_rx_cb_t cb, void *arg)
{
    if (s_nrx >= MAX_RECEIVERS) return ESP_ERR_NO_MEM;
    s_rx[s_nrx].cb = cb;
    s_rx[s_nrx].arg = arg;
    s_nrx++;
    return ESP_OK;
}

size_t bus_link_send(bus_src_t src, const uint8_t *data, size_t len, uint32_t timeout_ms)
{
    bus_src_t lock = s_lock;
    if (lock && lock != src) return 0;
    size_t n = xStreamBufferSend(s_txq, data, len, pdMS_TO_TICKS(timeout_ms));
    if (n && s_task) xTaskNotifyGive(s_task);
    return n;
}

bool bus_link_lock(bus_src_t owner)
{
    bool ok = false;
    portENTER_CRITICAL(&s_mux);
    if (!s_lock || s_lock == owner) { s_lock = owner; ok = true; }
    portEXIT_CRITICAL(&s_mux);
    return ok;
}

void bus_link_unlock(bus_src_t owner)
{
    portENTER_CRITICAL(&s_mux);
    if (s_lock == owner) s_lock = 0;
    portEXIT_CRITICAL(&s_mux);
}

void bus_link_flush(void)
{
    xStreamBufferReset(s_txq);
}

void bus_link_status(bus_status_t *st)
{
    int64_t since = s_blocked_since;
    st->rx_ready = gpio_get_level(PIN_RX_READY);
    st->tx_empty = gpio_get_level(PIN_TX_EMPTY);
    st->cpu_not_reading = since && esp_timer_get_time() - since > STALL_US;
    st->input_locked = s_lock != 0;
    st->to_cpu = s_to_cpu;
    st->from_cpu = s_from_cpu;
    st->queued = xStreamBufferBytesAvailable(s_txq);
}

esp_err_t bus_link_start(bus_irq_cb_t irq_cb, void *irq_arg)
{
    s_irq_cb = irq_cb;
    s_irq_arg = irq_arg;
    s_txq = xStreamBufferCreate(TXQ_SIZE, 1);
    if (!s_txq) return ESP_ERR_NO_MEM;

    gpio_config_t out = {
        .pin_bit_mask = (1ULL << PIN_595_SER) | (1ULL << PIN_595_SRCLK) | (1ULL << PIN_595_RCLK) |
                        (1ULL << PIN_165_CE) | (1ULL << PIN_165_CP) |
                        (1ULL << PIN_RX_SET_N) | (1ULL << PIN_TX_SET_N),
        .mode = GPIO_MODE_OUTPUT,
    };
    /* idle levels before the pins are driven: set lines and CE high, clocks low */
    gpio_set_level(PIN_RX_SET_N, 1);
    gpio_set_level(PIN_TX_SET_N, 1);
    gpio_set_level(PIN_165_CE, 1);
    gpio_set_level(PIN_165_CP, 0);
    gpio_set_level(PIN_595_SRCLK, 0);
    gpio_set_level(PIN_595_RCLK, 0);
    ESP_ERROR_CHECK(gpio_config(&out));

    gpio_config_t in = {
        .pin_bit_mask = (1ULL << PIN_165_Q7),
        .mode = GPIO_MODE_INPUT,
    };
    ESP_ERROR_CHECK(gpio_config(&in));
    gpio_config_t flags = {
        .pin_bit_mask = (1ULL << PIN_TX_EMPTY) | (1ULL << PIN_RX_READY),
        .mode = GPIO_MODE_INPUT,
        .intr_type = GPIO_INTR_NEGEDGE,     /* CPU wrote a byte / CPU read our byte */
    };
    ESP_ERROR_CHECK(gpio_config(&flags));
    esp_err_t e = gpio_install_isr_service(0);
    if (e != ESP_OK && e != ESP_ERR_INVALID_STATE) return e;
    gpio_isr_handler_add(PIN_TX_EMPTY, flag_isr, NULL);
    gpio_isr_handler_add(PIN_RX_READY, flag_isr, NULL);

    /* priority above the web server and console, below Wi-Fi */
    if (xTaskCreate(bus_task, "bus_link", 4096, NULL, 10, &s_task) != pdPASS)
        return ESP_ERR_NO_MEM;
    ESP_LOGI(TAG, "started");
    return ESP_OK;
}
