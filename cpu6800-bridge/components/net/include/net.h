/* net.h - Wi-Fi station (home network) + mDNS.  Credentials: NVS first
 * (set from the USB console), otherwise the menuconfig defaults. */
#pragma once
#include <stdbool.h>
#include "esp_err.h"

esp_err_t net_start(void);
esp_err_t net_set_credentials(const char *ssid, const char *pass);   /* saves + reconnects */
bool net_connected(void);
void net_describe(char *buf, int len);      /* "connected to X, 192.168.1.5" etc. */
