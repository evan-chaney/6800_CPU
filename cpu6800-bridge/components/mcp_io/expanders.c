/* Expander map and port-to-signal decoding.  Edit this file when the
 * schematic assigns pins differently; nothing else depends on the wiring. */
#include "expanders.h"

const mcp_dev_def_t MCP_DEFS[MCP_COUNT] = {
    [MCP_CORE]   = { 0x20, "U79 data bus + CCR + IRQ/NMI" },
    [MCP_ADDR]   = { 0x21, "U112 address bus" },
    [MCP_IRSTEP] = { 0x22, "IR + microstep + status" },
    [MCP_REG_AB] = { 0x23, "A, B" },
    [MCP_REG_X]  = { 0x24, "X" },
    [MCP_REG_SP] = { 0x25, "SP" },
    [MCP_REG_PC] = { 0x26, "PC" },
    [MCP_REG_TR] = { 0x27, "TEMP, R" },
};

/* U79 GPB0..5 carry C, V, Z, N, I, H - the same order as the 6800 CCR bits */
#define CORE_GPB_CCR_MASK 0x3F

void mcp_decode(mcp_role_t role, uint8_t gpa, uint8_t gpb, mcp_snapshot_t *s)
{
    switch (role) {
    case MCP_CORE:
        s->data = gpa;
        s->ccr = 0xC0 | (gpb & CORE_GPB_CCR_MASK);
        break;
    case MCP_ADDR:
        s->addr = (uint16_t)(gpb << 8 | gpa);
        break;
    case MCP_IRSTEP:
        s->ir = gpa;
        s->step = gpb & 0x1F;
        s->int_taking = gpb & 0x20;
        s->reset_latch = gpb & 0x40;
        s->halt = gpb & 0x80;
        break;
    case MCP_REG_AB: s->a = gpa; s->b = gpb; break;
    case MCP_REG_X:  s->x = (uint16_t)(gpb << 8 | gpa); break;
    case MCP_REG_SP: s->sp = (uint16_t)(gpb << 8 | gpa); break;
    case MCP_REG_PC: s->pc = (uint16_t)(gpb << 8 | gpa); break;
    case MCP_REG_TR: s->temp = gpa; s->r = gpb; break;
    default: break;
    }
}
