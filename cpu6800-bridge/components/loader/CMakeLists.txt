idf_component_register(SRCS "loader_sm.c" "loader.c"
                       INCLUDE_DIRS "include"
                       REQUIRES board bus_link freertos esp_timer)
