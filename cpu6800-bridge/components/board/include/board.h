/* board.h - pin map and the small LED helpers shared by every component. */
#pragma once
#include <stdbool.h>
#include "sdkconfig.h"

#define PIN_595_SER     CONFIG_BRIDGE_PIN_595_SER
#define PIN_595_SRCLK   CONFIG_BRIDGE_PIN_595_SRCLK
#define PIN_595_RCLK    CONFIG_BRIDGE_PIN_595_RCLK
#define PIN_165_CE      CONFIG_BRIDGE_PIN_165_CE
#define PIN_165_CP      CONFIG_BRIDGE_PIN_165_CP
#define PIN_165_Q7      CONFIG_BRIDGE_PIN_165_Q7
#define PIN_TX_EMPTY    CONFIG_BRIDGE_PIN_TX_EMPTY
#define PIN_RX_READY    CONFIG_BRIDGE_PIN_RX_READY
#define PIN_RX_SET_N    CONFIG_BRIDGE_PIN_RX_SET_N
#define PIN_TX_SET_N    CONFIG_BRIDGE_PIN_TX_SET_N
#define PIN_I2C_SDA     CONFIG_BRIDGE_PIN_I2C_SDA
#define PIN_I2C_SCL     CONFIG_BRIDGE_PIN_I2C_SCL
#define PIN_LED_RX      CONFIG_BRIDGE_PIN_LED_RX
#define PIN_LED_TX      CONFIG_BRIDGE_PIN_LED_TX
#define PIN_LED_STATUS  CONFIG_BRIDGE_PIN_LED_STATUS

typedef enum { LED_RX = 0, LED_TX = 1 } activity_led_t;
typedef enum { STATUS_OFF, STATUS_BLINK, STATUS_ON } status_led_t;

void board_leds_init(void);
void board_led_activity(activity_led_t which);   /* retriggerable, ISR-unsafe */
void board_led_upload(bool active);              /* slow RX blink while uploading */
void board_led_status(status_led_t mode);
