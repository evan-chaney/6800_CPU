idf_component_register(SRCS "bus_link.c" INCLUDE_DIRS "include"
                       REQUIRES board proto esp_driver_gpio esp_timer freertos)
