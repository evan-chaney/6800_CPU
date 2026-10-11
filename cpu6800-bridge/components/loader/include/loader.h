/* loader.h - runs loader_sm against the real bus link in its own task. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include "esp_err.h"
#include "loader_sm.h"

typedef void (*loader_status_cb_t)(const loader_event_t *ev, void *arg);

esp_err_t loader_start(loader_status_cb_t cb, void *arg);

/* Takes ownership of text (heap; freed when done).  Returns NULL when the
 * upload has started, or an error message (text is freed in that case too). */
const char *loader_upload(char *text, size_t len, bool autorun);
void loader_abort(void);
bool loader_busy(void);
