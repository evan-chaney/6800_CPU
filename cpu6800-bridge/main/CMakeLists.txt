idf_component_register(SRCS "app_main.c" "console.c" INCLUDE_DIRS "."
                       REQUIRES board bus_link mcp_io loader net web nvs_flash esp_vfs_console)
