/* web.h - HTTP server: the page, one WebSocket for terminal + dashboard,
 * POST /upload (S-records) and POST /ota (firmware update). */
#pragma once
#include "esp_err.h"
#include "mcp_io.h"
#include "loader_sm.h"

esp_err_t web_start(void);
void web_publish_snapshot(const mcp_snapshot_t *s);     /* from mcp_io */
void web_publish_loader(const loader_event_t *ev);      /* from loader */
