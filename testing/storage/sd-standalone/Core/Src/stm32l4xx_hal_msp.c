#include "main.h"

void HAL_MspInit(void)
{
  __HAL_RCC_SYSCFG_CLK_ENABLE();
  __HAL_RCC_PWR_CLK_ENABLE();
}

void HAL_SD_MspInit(SD_HandleTypeDef *hsd)
{
  GPIO_InitTypeDef gpio = {0};
  RCC_PeriphCLKInitTypeDef clock = {0};

  if (hsd->Instance != SDMMC1) {
    return;
  }

  /* Identical SDMMC clock source and GPIO electrical configuration to T01-T03. */
  clock.PeriphClockSelection = RCC_PERIPHCLK_SDMMC1;
  clock.Sdmmc1ClockSelection = RCC_SDMMC1CLKSOURCE_PLL;
  if (HAL_RCCEx_PeriphCLKConfig(&clock) != HAL_OK) {
    Error_Handler();
  }

  __HAL_RCC_SDMMC1_CLK_ENABLE();
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_GPIOD_CLK_ENABLE();

  gpio.Pin = GPIO_PIN_8 | GPIO_PIN_9 | GPIO_PIN_10 | GPIO_PIN_11 | GPIO_PIN_12;
  gpio.Mode = GPIO_MODE_AF_PP;
  gpio.Pull = GPIO_NOPULL;
  gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
  gpio.Alternate = GPIO_AF12_SDMMC1;
  HAL_GPIO_Init(GPIOC, &gpio);

  gpio.Pin = GPIO_PIN_2;
  HAL_GPIO_Init(GPIOD, &gpio);
}

/* Kept as a harmless stub only to satisfy the HAL API. This test never calls
 * HAL_SD_DeInit(), and the SDMMC GPIOs are never changed to analog mode. */
void HAL_SD_MspDeInit(SD_HandleTypeDef *hsd)
{
  (void)hsd;
}

void HAL_UART_MspInit(UART_HandleTypeDef *huart)
{
  GPIO_InitTypeDef gpio = {0};
  RCC_PeriphCLKInitTypeDef clock = {0};

  if (huart->Instance != USART3) {
    return;
  }

  clock.PeriphClockSelection = RCC_PERIPHCLK_USART3;
  clock.Usart3ClockSelection = RCC_USART3CLKSOURCE_PCLK1;
  if (HAL_RCCEx_PeriphCLKConfig(&clock) != HAL_OK) {
    Error_Handler();
  }

  __HAL_RCC_USART3_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();

  gpio.Pin = DEBUG_UART_TX_Pin | DEBUG_UART_RX_Pin;
  gpio.Mode = GPIO_MODE_AF_PP;
  gpio.Pull = GPIO_NOPULL;
  gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
  gpio.Alternate = GPIO_AF7_USART3;
  HAL_GPIO_Init(GPIOB, &gpio);
}
