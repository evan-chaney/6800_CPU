idf_component_register(SRCS "mcp_io.c" "expanders.c" INCLUDE_DIRS "include"
                       REQUIRES board esp_driver_i2c freertos)
