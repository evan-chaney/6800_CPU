/* Expander map and port-to-signal decoding, as wired on the schematic.
 * Edit this file when the wiring changes; nothing else depends on it. */
#include "expanders.h"

const mcp_dev_def_t MCP_DEFS[MCP_COUNT] = {
    [MCP_CORE]   = { 0x20, "U79 data bus + CCR + INT_TAKING + IRQ out" },
    [MCP_ADDR]   = { 0x21, "U112 address bus" },
    [MCP_IRSTEP] = { 0x22, "U113 IR + microstep + status + NMI out" },
    [MCP_REG_AB] = { 0x23, "A, B (not fitted yet)" },
    [MCP_REG_X]  = { 0x24, "X (not fitted yet)" },
    [MCP_REG_SP] = { 0x25, "SP (not fitted yet)" },
    [MCP_REG_PC] = { 0x26, "PC (not fitted yet)" },
    [MCP_REG_TR] = { 0x27, "TEMP, R (not fitted yet)" },
};

static inline uint8_t bit(uint8_t v, int n) { return (v >> n) & 1; }

void mcp_decode(mcp_role_t role, uint8_t gpa, uint8_t gpb, mcp_snapshot_t *s)
{
    switch (role) {
    case MCP_CORE:
        /* U79 GPB0 C, GPB1 V, GPB2 N, GPB3 Z, GPB4 I, GPB5 H, GPB6 INT_TAKING_BAR */
        s->data = gpa;
        s->ccr = (uint8_t)(0xC0 | bit(gpb, 5) << 5 | bit(gpb, 4) << 4 | bit(gpb, 2) << 3 |
                           bit(gpb, 3) << 2 | bit(gpb, 1) << 1 | bit(gpb, 0));
        s->int_taking = !bit(gpb, 6);
        break;
    case MCP_ADDR:
        s->addr = (uint16_t)(gpb << 8 | gpa);
        break;
    case MCP_IRSTEP:
        /* U113 GPA IR; GPB1 RESET_LATCH_BAR, GPB2 HALT, GPB3-7 microstep 0-4 */
        s->ir = gpa;
        s->reset_latch = !bit(gpb, 1);
        s->halt = bit(gpb, 2);
        s->step = gpb >> 3;
        break;
    case MCP_REG_AB: s->a = gpa; s->b = gpb; break;
    case MCP_REG_X:  s->x = (uint16_t)(gpb << 8 | gpa); break;
    case MCP_REG_SP: s->sp = (uint16_t)(gpb << 8 | gpa); break;
    case MCP_REG_PC: s->pc = (uint16_t)(gpb << 8 | gpa); break;
    case MCP_REG_TR: s->temp = gpa; s->r = gpb; break;
    default: break;
    }
}
