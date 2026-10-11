/* cpu6800-bridge: ESP32-S2 bridge between a browser and the discrete 6800.
 * Start order: LEDs, NVS, expanders, bus link, loader, console, Wi-Fi, web. */
#include "board.h"
#include "bus_link.h"
#include "console.h"
#include "loader.h"
#include "mcp_io.h"
#include "net.h"
#include "web.h"
#include "esp_log.h"
#include "nvs_flash.h"

static void on_irq_request(bool assert, void *arg)     /* BEL / DC1 from the CPU */
{
    mcp_io_set_irq(assert);
}

static void on_snapshot(const mcp_snapshot_t *s, void *arg) { web_publish_snapshot(s); }

static void on_loader(const loader_event_t *ev, void *arg)
{
    web_publish_loader(ev);
    console_loader_event(ev);
}

void app_main(void)
{
    board_leds_init();
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        nvs_flash_init();
    }
    if (mcp_io_start(on_snapshot, NULL) != ESP_OK)
        ESP_LOGE("main", "I2C bus failed to start");
    ESP_ERROR_CHECK(bus_link_start(on_irq_request, NULL));
    ESP_ERROR_CHECK(loader_start(on_loader, NULL));
    console_start();
    ESP_ERROR_CHECK(net_start());
    ESP_ERROR_CHECK(web_start());
}
