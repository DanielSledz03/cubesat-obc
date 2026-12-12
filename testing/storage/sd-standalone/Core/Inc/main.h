#ifndef SD_STANDALONE_MAIN_H
#define SD_STANDALONE_MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

#include "stm32l4xx_hal.h"

#define DEBUG_UART_TX_Pin       GPIO_PIN_10
#define DEBUG_UART_TX_GPIO_Port GPIOB
#define DEBUG_UART_RX_Pin       GPIO_PIN_11
#define DEBUG_UART_RX_GPIO_Port GPIOB
#define SD_PWR_EN_Pin           GPIO_PIN_15
#define SD_PWR_EN_GPIO_Port     GPIOA

void Error_Handler(void);

#ifdef __cplusplus
}
#endif

#endif
