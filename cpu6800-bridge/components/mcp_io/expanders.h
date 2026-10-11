#pragma once
#include "mcp_io.h"

typedef struct { uint8_t addr; const char *name; } mcp_dev_def_t;
extern const mcp_dev_def_t MCP_DEFS[MCP_COUNT];
void mcp_decode(mcp_role_t role, uint8_t gpa, uint8_t gpb, mcp_snapshot_t *s);

/* U79 port B outputs (open drain, driven by toggling IODIRB; OLATB stays 0) */
#define CORE_GPB_NMI 0x40
#define CORE_GPB_IRQ 0x80
