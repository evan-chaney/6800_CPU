/* Activity LEDs: each byte keeps its LED on for CONFIG_BRIDGE_LED_HOLD_MS.
 * A 10 ms esp_timer turns them off and blinks the status / upload patterns. */
#include "board.h"
#include "driver/gpio.h"
#include "esp_timer.h"

static volatile int64_t s_until[2];
static volatile bool s_upload;
static volatile status_led_t s_status = STATUS_BLINK;
static esp_timer_handle_t s_timer;

static void tick(void *arg)
{
    int64_t now = esp_timer_get_time();
    bool slow = (now / 250000) & 1;             /* 2 Hz pattern */
    bool rx = now < s_until[LED_RX] || (s_upload && slow);
    gpio_set_level(PIN_LED_RX, rx);
    gpio_set_level(PIN_LED_TX, now < s_until[LED_TX]);
    gpio_set_level(PIN_LED_STATUS,
                   s_status == STATUS_ON || (s_status == STATUS_BLINK && slow));
}

void board_leds_init(void)
{
    gpio_config_t io = {
        .pin_bit_mask = (1ULL << PIN_LED_RX) | (1ULL << PIN_LED_TX) | (1ULL << PIN_LED_STATUS),
        .mode = GPIO_MODE_OUTPUT,
    };
    gpio_config(&io);
    const esp_timer_create_args_t t = { .callback = tick, .name = "leds" };
    esp_timer_create(&t, &s_timer);
    esp_timer_start_periodic(s_timer, 10000);
}

void board_led_activity(activity_led_t which)
{
    s_until[which] = esp_timer_get_time() + (int64_t)CONFIG_BRIDGE_LED_HOLD_MS * 1000;
}

void board_led_upload(bool active) { s_upload = active; }
void board_led_status(status_led_t mode) { s_status = mode; }
