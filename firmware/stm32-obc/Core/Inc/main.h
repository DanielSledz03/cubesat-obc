/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.h
  * @brief          : Header for main.c file.
  *                   This file contains the common defines of the application.
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "stm32l4xx_hal.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Exported types ------------------------------------------------------------*/
/* USER CODE BEGIN ET */

/* USER CODE END ET */

/* Exported constants --------------------------------------------------------*/
/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* Exported macro ------------------------------------------------------------*/
/* USER CODE BEGIN EM */

/* USER CODE END EM */

/* Exported functions prototypes ---------------------------------------------*/
void Error_Handler(void);

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

/* Private defines -----------------------------------------------------------*/
#define OBC_MCU_TEMP_ADC_Pin GPIO_PIN_1
#define OBC_MCU_TEMP_ADC_GPIO_Port GPIOC
#define OBC_SD_TEMP_ADC_Pin GPIO_PIN_2
#define OBC_SD_TEMP_ADC_GPIO_Port GPIOC
#define DEBUG_UART_TX_Pin GPIO_PIN_10
#define DEBUG_UART_TX_GPIO_Port GPIOB
#define DEBUG_UART_RX_Pin GPIO_PIN_11
#define DEBUG_UART_RX_GPIO_Port GPIOB
#define OBC_WDG_KICK_Pin GPIO_PIN_8
#define OBC_WDG_KICK_GPIO_Port GPIOA
#define OBC_CAM_TX_Pin GPIO_PIN_9
#define OBC_CAM_TX_GPIO_Port GPIOA
#define OBC_CAM_RX_Pin GPIO_PIN_10
#define OBC_CAM_RX_GPIO_Port GPIOA
#define ESP_RESET_Pin GPIO_PIN_11
#define ESP_RESET_GPIO_Port GPIOA
#define SWDIO_Pin GPIO_PIN_13
#define SWDIO_GPIO_Port GPIOA
#define SWCLK_Pin GPIO_PIN_14
#define SWCLK_GPIO_Port GPIOA
#define SD_PWR_EN_Pin GPIO_PIN_15
#define SD_PWR_EN_GPIO_Port GPIOA
#define SWO_Pin GPIO_PIN_3
#define SWO_GPIO_Port GPIOB
#define ASM_INT_Pin GPIO_PIN_4
#define ASM_INT_GPIO_Port GPIOB
#define EEPROM_WP_Pin GPIO_PIN_5
#define EEPROM_WP_GPIO_Port GPIOB

/* USER CODE BEGIN Private defines */

/* USER CODE END Private defines */

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
