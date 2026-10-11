/* bus_link.h - byte pipe between the ESP32 and the 6800's serial port.
 *
 *  ESP32 -> CPU: wait RX_READY = 0, shift the byte into the '595, pulse RCLK,
 *                pulse RX_SET_N low (sets RX_READY).
 *  CPU -> ESP32: wait TX_EMPTY = 0, read 8 bits from the '165 (Q7 first),
 *                pulse TX_SET_N low (sets TX_EMPTY).
 *  The flags clear on clock edges at the end of the CPU's access, so no
 *  delays are needed at any CPU clock speed.
 *
 *  Control bytes from the CPU (ENQ, BEL, DC1) are handled here and never
 *  reach the terminal.  Everything else goes to every registered receiver.
 */
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include "esp_err.h"

typedef enum {
    BUS_SRC_CONSOLE = 1,    /* USB console passthrough */
    BUS_SRC_WEB,            /* browser terminal */
    BUS_SRC_LOADER,         /* S-record upload */
} bus_src_t;

typedef void (*bus_rx_cb_t)(const uint8_t *data, size_t len, void *arg);
typedef void (*bus_irq_cb_t)(bool assert, void *arg);

typedef struct {
    bool rx_ready;          /* a byte is waiting for the CPU */
    bool tx_empty;          /* nothing waiting from the CPU */
    bool cpu_not_reading;   /* RX_READY stuck at 1 for > 2 s with data queued */
    bool input_locked;      /* an upload owns the input */
    uint32_t to_cpu, from_cpu, queued;
} bus_status_t;

esp_err_t bus_link_start(bus_irq_cb_t irq_cb, void *irq_arg);
esp_err_t bus_link_add_receiver(bus_rx_cb_t cb, void *arg);   /* up to 4 */

/* Queue bytes for the CPU.  Returns the number accepted: 0 when another
 * source holds the input lock or the queue is full after timeout_ms. */
size_t bus_link_send(bus_src_t src, const uint8_t *data, size_t len, uint32_t timeout_ms);

/* Exclusive input for an upload; other sources are refused until unlocked. */
bool bus_link_lock(bus_src_t owner);
void bus_link_unlock(bus_src_t owner);
void bus_link_flush(void);                 /* drop anything still queued */
void bus_link_status(bus_status_t *st);
