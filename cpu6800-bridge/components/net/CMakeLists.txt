idf_component_register(SRCS "net.c" INCLUDE_DIRS "include"
                       REQUIRES board esp_wifi esp_netif esp_event nvs_flash mdns freertos)
