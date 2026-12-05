#pragma once
#include "mcp_io.h"

typedef struct { uint8_t addr; const char *name; } mcp_dev_def_t;
extern const mcp_dev_def_t MCP_DEFS[MCP_COUNT];
void mcp_decode(mcp_role_t role, uint8_t gpa, uint8_t gpb, mcp_snapshot_t *s);

/* Open-drain outputs, driven by toggling IODIRB (OLATB stays 0):
 * IRQ on U79 GPB7 (R56), NMI on U113 GPB0 (R105). */
#define IRQ_ROLE    MCP_CORE
#define IRQ_GPB     0x80
#define NMI_ROLE    MCP_IRSTEP
#define NMI_GPB     0x01
