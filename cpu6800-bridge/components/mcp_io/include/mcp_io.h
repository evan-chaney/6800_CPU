/* mcp_io.h - MCP23018 expanders: IRQ/NMI outputs and the dashboard snapshot.
 *
 * The expander map (address -> what each port watches) lives in expanders.c.
 * Every address is probed at start-up and every few seconds, so chips that
 * are not fitted yet simply don't appear on the dashboard.
 */
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include "esp_err.h"

typedef enum {
    MCP_CORE = 0,   /* 0x20 U79:  GPA = data bus, GPB0-5 = CCR, GPB6 NMI out, GPB7 IRQ out */
    MCP_ADDR,       /* 0x21 U112: GPA = A0-7, GPB = A8-15 */
    MCP_IRSTEP,     /* 0x22:      GPA = IR, GPB0-4 = step, GPB5 INT_TAKING, GPB6 RESET_LATCH, GPB7 HALT */
    MCP_REG_AB,     /* 0x23:      GPA = A, GPB = B */
    MCP_REG_X,      /* 0x24:      GPA = X low, GPB = X high */
    MCP_REG_SP,     /* 0x25 */
    MCP_REG_PC,     /* 0x26 */
    MCP_REG_TR,     /* 0x27:      GPA = TEMP, GPB = R (ALU result) */
    MCP_COUNT
} mcp_role_t;

typedef struct {
    uint8_t present;            /* bit n = role n answered */
    uint8_t data, ccr;          /* ccr in 6800 layout: bit5 H .. bit0 C, bits 7-6 = 1 */
    uint16_t addr;
    uint8_t ir, step;
    bool int_taking, reset_latch, halt;
    uint8_t a, b, temp, r;
    uint16_t x, sp, pc;
    bool irq_out, nmi_out;      /* what the bridge is driving */
    uint32_t cpu_resets;        /* times the expanders were found reset */
} mcp_snapshot_t;

typedef void (*mcp_snapshot_cb_t)(const mcp_snapshot_t *s, void *arg);

esp_err_t mcp_io_start(mcp_snapshot_cb_t cb, void *arg);
esp_err_t mcp_io_set_irq(bool assert);
esp_err_t mcp_io_pulse_nmi(void);           /* Break: NMI low for CONFIG_BRIDGE_NMI_PULSE_MS */
void mcp_io_get(mcp_snapshot_t *out);
