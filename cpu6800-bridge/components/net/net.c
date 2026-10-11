#include "net.h"
#include "board.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "mdns.h"
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/timers.h"
#include <stdio.h>
#include <string.h>

static const char *TAG = "net";
static esp_netif_t *s_netif;
static volatile bool s_up;
static char s_ssid[33];
static TimerHandle_t s_retry;
static int s_backoff_ms = 1000;

static void load_credentials(wifi_config_t *wc)
{
    memset(wc, 0, sizeof *wc);
    nvs_handle_t h;
    size_t n;
    bool ok = false;
    if (nvs_open("wifi", NVS_READONLY, &h) == ESP_OK) {
        n = sizeof wc->sta.ssid;
        ok = nvs_get_str(h, "ssid", (char *)wc->sta.ssid, &n) == ESP_OK;
        n = sizeof wc->sta.password;
        if (ok && nvs_get_str(h, "pass", (char *)wc->sta.password, &n) != ESP_OK)
            wc->sta.password[0] = '\0';
        nvs_close(h);
    }
    if (!ok) {
        strlcpy((char *)wc->sta.ssid, CONFIG_BRIDGE_WIFI_SSID, sizeof wc->sta.ssid);
        strlcpy((char *)wc->sta.password, CONFIG_BRIDGE_WIFI_PASSWORD, sizeof wc->sta.password);
    }
    strlcpy(s_ssid, (char *)wc->sta.ssid, sizeof s_ssid);
}

static void retry_cb(TimerHandle_t t) { esp_wifi_connect(); }

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        if (s_ssid[0]) esp_wifi_connect();
        else ESP_LOGW(TAG, "no Wi-Fi credentials: use the USB console (Ctrl-] then wifi <ssid> <pass>)");
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_up = false;
        board_led_status(STATUS_BLINK);
        xTimerChangePeriod(s_retry, pdMS_TO_TICKS(s_backoff_ms), 0);
        if (s_backoff_ms < 30000) s_backoff_ms *= 2;
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *e = data;
        ESP_LOGI(TAG, "connected, http://" IPSTR "/  (http://%s.local/)",
                 IP2STR(&e->ip_info.ip), CONFIG_BRIDGE_HOSTNAME);
        s_up = true;
        s_backoff_ms = 1000;
        board_led_status(STATUS_ON);
    }
}

esp_err_t net_start(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    esp_err_t e = esp_event_loop_create_default();
    if (e != ESP_OK && e != ESP_ERR_INVALID_STATE) return e;
    s_netif = esp_netif_create_default_wifi_sta();
    esp_netif_set_hostname(s_netif, CONFIG_BRIDGE_HOSTNAME);
    wifi_init_config_t ic = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&ic));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL);
    s_retry = xTimerCreate("wifi_retry", pdMS_TO_TICKS(1000), pdFALSE, NULL, retry_cb);

    wifi_config_t wc;
    load_credentials(&wc);
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wc));
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_wifi_set_ps(WIFI_PS_NONE);          /* lower latency for the terminal */

    if (mdns_init() == ESP_OK) {
        mdns_hostname_set(CONFIG_BRIDGE_HOSTNAME);
        mdns_instance_name_set("6800 CPU bridge");
        mdns_service_add(NULL, "_http", "_tcp", 80, NULL, 0);
    }
    return ESP_OK;
}

esp_err_t net_set_credentials(const char *ssid, const char *pass)
{
    nvs_handle_t h;
    esp_err_t e = nvs_open("wifi", NVS_READWRITE, &h);
    if (e != ESP_OK) return e;
    nvs_set_str(h, "ssid", ssid);
    nvs_set_str(h, "pass", pass ? pass : "");
    e = nvs_commit(h);
    nvs_close(h);
    if (e != ESP_OK) return e;
    wifi_config_t wc;
    load_credentials(&wc);
    esp_wifi_disconnect();
    esp_wifi_set_config(WIFI_IF_STA, &wc);
    s_backoff_ms = 1000;
    return esp_wifi_connect();
}

bool net_connected(void) { return s_up; }

void net_describe(char *buf, int len)
{
    esp_netif_ip_info_t ip;
    if (s_up && esp_netif_get_ip_info(s_netif, &ip) == ESP_OK)
        snprintf(buf, len, "connected to \"%s\", http://" IPSTR "/ or http://%s.local/",
                 s_ssid, IP2STR(&ip.ip), CONFIG_BRIDGE_HOSTNAME);
    else
        snprintf(buf, len, s_ssid[0] ? "not connected (trying \"%s\")" : "no Wi-Fi credentials set%s",
                 s_ssid[0] ? s_ssid : "");
}
