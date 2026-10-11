/* ctrl.h - in-band control bytes the 6800 boot ROM sends to the bridge.
 * Pure C, no ESP-IDF dependencies (host-testable). */
#pragma once
#include <stdint.h>

#define CTRL_ENQ 0x05   /* CPU -> bridge: link check, answer ACK */
#define CTRL_ACK 0x06   /* bridge -> CPU */
#define CTRL_BEL 0x07   /* CPU -> bridge: pull IRQ~ low */
#define CTRL_DC1 0x11   /* CPU -> bridge: release IRQ~ */

typedef enum {
    CTRL_PASS = 0,      /* ordinary byte: forward to terminal / loader */
    CTRL_SEND_ACK,      /* reply ACK to the CPU, do not forward */
    CTRL_IRQ_ON,        /* assert IRQ (MCP23018 GPB7), do not forward */
    CTRL_IRQ_OFF,       /* release IRQ, do not forward */
} ctrl_action_t;

ctrl_action_t ctrl_classify(uint8_t byte_from_cpu);
