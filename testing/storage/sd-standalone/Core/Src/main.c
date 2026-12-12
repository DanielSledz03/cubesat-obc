#include "main.h"
#include "sd_test.h"
#include "ff.h"

#include <string.h>

#ifndef SD_BUS_WIDTH
#define SD_BUS_WIDTH 4
#endif

#if (SD_BUS_WIDTH != 1) && (SD_BUS_WIDTH != 4)
#error "SD_BUS_WIDTH must be 1 or 4"
#endif

#define SD_TIMEOUT_MS 2000U

SD_HandleTypeDef hsd1;
UART_HandleTypeDef huart3;

volatile sd_test_diag_t sd_test_diag = {
  .magic = SD_DIAG_MAGIC,
  .version = SD_DIAG_VERSION,
  .bus_width = SD_BUS_WIDTH,
  .stage = SD_STAGE_BOOT,
  .result = 0U,
  .hal_status = 0xffffffffU,
  .hal_sd_error = 0U,
  .fatfs_result = 0xffffffffU,
  .expected_length = sizeof("SilesiaSat1 microSD TEST OK") - 1U
};

static FATFS fatfs;
static FIL test_file;
static uint32_t sector0[128];
static uint8_t verify_buffer[64];

static void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_USART3_UART_Init(void);
static void SD_Test_Run(void);

static void uart_text(const char *text)
{
  (void)HAL_UART_Transmit(&huart3, (const uint8_t *)text,
                         (uint16_t)strlen(text), 1000U);
}

static void uart_hex32(uint32_t value)
{
  static const char hex[] = "0123456789ABCDEF";
  uint8_t out[10];
  uint32_t i;
  out[0] = '0';
  out[1] = 'x';
  for (i = 0U; i < 8U; ++i) {
    out[2U + i] = (uint8_t)hex[(value >> (28U - (4U * i))) & 0x0fU];
  }
  (void)HAL_UART_Transmit(&huart3, out, sizeof(out), 1000U);
}

static void stage_begin(sd_test_stage_t stage, const char *name)
{
  sd_test_diag.stage = (uint32_t)stage;
  uart_text("[SD] ");
  uart_text(name);
  uart_text(" ... ");
}

static void stage_ok(void)
{
  uart_text("OK\r\n");
}

static void test_fail(uint32_t detail)
{
  sd_test_diag.hal_sd_error = hsd1.ErrorCode;
  sd_test_diag.sd_power_high =
      ((SD_PWR_EN_GPIO_Port->ODR & SD_PWR_EN_Pin) != 0U) ? 1U : 0U;
  sd_test_diag.result = 0x80000000UL | sd_test_diag.stage;
  uart_text("FAIL detail=");
  uart_hex32(detail);
  uart_text(" HAL_SD_ErrorCode=");
  uart_hex32(sd_test_diag.hal_sd_error);
  uart_text("; SD_PWR_EN remains HIGH\r\n");

  /* Deliberately no f_mount(NULL), HAL_SD_DeInit(), GPIO analog conversion,
   * or SD_PWR_EN reset. OpenOCD can inspect sd_test_diag indefinitely. */
  while (1) {
    __NOP();
  }
}

int main(void)
{
  HAL_Init();
  SystemClock_Config();
  MX_GPIO_Init();
  MX_USART3_UART_Init();

  sd_test_diag.run_count = 1U;
  SD_Test_Run();

  /* One run per reset. Keep power and SDMMC configuration untouched. */
  while (1) {
    __NOP();
  }
}

static void SD_Test_Run(void)
{
  static const char payload[] = "SilesiaSat1 microSD TEST OK";
  HAL_StatusTypeDef hal_result;
  FRESULT fat_result;
  UINT transferred;

  uart_text("\r\n=== SD_Standalone_Test ");
#if SD_BUS_WIDTH == 4
  uart_text("4-bit");
#else
  uart_text("1-bit");
#endif
  uart_text(" ===\r\n");

  stage_begin(SD_STAGE_POWER_ON, "SD_PWR_EN PA15 HIGH");
  HAL_GPIO_WritePin(SD_PWR_EN_GPIO_Port, SD_PWR_EN_Pin, GPIO_PIN_SET);
  sd_test_diag.sd_power_high = 1U;
  stage_ok();

  stage_begin(SD_STAGE_POWER_WAIT, "power stabilization 100 ms");
  HAL_Delay(100U);
  stage_ok();

  stage_begin(SD_STAGE_HAL_INIT, "HAL_SD_Init");
  hsd1.Instance = SDMMC1;
  hsd1.Init.ClockEdge = SDMMC_CLOCK_EDGE_RISING;
  hsd1.Init.ClockBypass = SDMMC_CLOCK_BYPASS_DISABLE;
  hsd1.Init.ClockPowerSave = SDMMC_CLOCK_POWER_SAVE_DISABLE;
  hsd1.Init.BusWide = SDMMC_BUS_WIDE_1B;
  hsd1.Init.HardwareFlowControl = SDMMC_HARDWARE_FLOW_CONTROL_ENABLE;
  hsd1.Init.ClockDiv = 46U;
  hal_result = HAL_SD_Init(&hsd1);
  sd_test_diag.hal_status = (uint32_t)hal_result;
  sd_test_diag.hal_sd_error = hsd1.ErrorCode;
  if (hal_result != HAL_OK) {
    test_fail((uint32_t)hal_result);
  }
  stage_ok();

  stage_begin(SD_STAGE_BUS_WIDTH, "configure requested bus width");
#if SD_BUS_WIDTH == 4
  hal_result = HAL_SD_ConfigWideBusOperation(&hsd1, SDMMC_BUS_WIDE_4B);
#else
  hal_result = HAL_OK; /* HAL_SD_Init starts and remains in 1-bit mode. */
#endif
  sd_test_diag.hal_status = (uint32_t)hal_result;
  sd_test_diag.hal_sd_error = hsd1.ErrorCode;
  if (hal_result != HAL_OK) {
    test_fail((uint32_t)hal_result);
  }
  sd_test_diag.card_type = hsd1.SdCard.CardType;
  sd_test_diag.card_version = hsd1.SdCard.CardVersion;
  sd_test_diag.card_class = hsd1.SdCard.Class;
  sd_test_diag.card_log_blocks = hsd1.SdCard.LogBlockNbr;
  sd_test_diag.card_block_size = hsd1.SdCard.LogBlockSize;
  stage_ok();

  stage_begin(SD_STAGE_SECTOR0_READ, "read sector 0 (read-only)");
  hal_result = HAL_SD_ReadBlocks(&hsd1, (uint8_t *)sector0, 0U, 1U,
                                 SD_TIMEOUT_MS);
  sd_test_diag.hal_status = (uint32_t)hal_result;
  sd_test_diag.hal_sd_error = hsd1.ErrorCode;
  if (hal_result != HAL_OK) {
    test_fail((uint32_t)hal_result);
  }
  sd_test_diag.sector0_word0 = sector0[0];
  stage_ok();

  stage_begin(SD_STAGE_FATFS_MOUNT, "f_mount 0:");
  fat_result = f_mount(&fatfs, "0:", 1U);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  if (fat_result != FR_OK) {
    test_fail((uint32_t)fat_result);
  }
  stage_ok();

  stage_begin(SD_STAGE_FILE_CREATE, "create 0:/SD_TEST.TXT");
  fat_result = f_open(&test_file, "0:/SD_TEST.TXT", FA_CREATE_ALWAYS | FA_WRITE);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  if (fat_result != FR_OK) {
    test_fail((uint32_t)fat_result);
  }
  stage_ok();

  stage_begin(SD_STAGE_FILE_WRITE, "write test payload");
  transferred = 0U;
  fat_result = f_write(&test_file, payload, sizeof(payload) - 1U, &transferred);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  sd_test_diag.bytes_written = transferred;
  if (fat_result != FR_OK || transferred != (sizeof(payload) - 1U)) {
    test_fail((fat_result != FR_OK) ? (uint32_t)fat_result : transferred);
  }
  stage_ok();

  stage_begin(SD_STAGE_FILE_SYNC, "f_sync");
  fat_result = f_sync(&test_file);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  if (fat_result != FR_OK) {
    test_fail((uint32_t)fat_result);
  }
  stage_ok();

  stage_begin(SD_STAGE_FILE_CLOSE, "f_close after write");
  fat_result = f_close(&test_file);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  if (fat_result != FR_OK) {
    test_fail((uint32_t)fat_result);
  }
  stage_ok();

  stage_begin(SD_STAGE_FILE_REOPEN, "reopen file read-only");
  fat_result = f_open(&test_file, "0:/SD_TEST.TXT", FA_READ);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  if (fat_result != FR_OK) {
    test_fail((uint32_t)fat_result);
  }
  stage_ok();

  stage_begin(SD_STAGE_FILE_READ, "read file contents");
  memset(verify_buffer, 0, sizeof(verify_buffer));
  transferred = 0U;
  fat_result = f_read(&test_file, verify_buffer, sizeof(payload) - 1U, &transferred);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  sd_test_diag.bytes_read = transferred;
  if (fat_result != FR_OK || transferred != (sizeof(payload) - 1U)) {
    test_fail((fat_result != FR_OK) ? (uint32_t)fat_result : transferred);
  }
  stage_ok();

  stage_begin(SD_STAGE_CONTENT_VERIFY, "verify length and payload");
  if (f_size(&test_file) != (sizeof(payload) - 1U) ||
      memcmp(verify_buffer, payload, sizeof(payload) - 1U) != 0) {
    sd_test_diag.content_match = 0U;
    test_fail(0x56455249UL); /* "VERI" */
  }
  sd_test_diag.content_match = 1U;
  stage_ok();

  stage_begin(SD_STAGE_VERIFY_CLOSE, "f_close after verification");
  fat_result = f_close(&test_file);
  sd_test_diag.fatfs_result = (uint32_t)fat_result;
  if (fat_result != FR_OK) {
    test_fail((uint32_t)fat_result);
  }
  stage_ok();

  sd_test_diag.stage = SD_STAGE_PASS;
  sd_test_diag.result = 1U;
  sd_test_diag.hal_sd_error = hsd1.ErrorCode;
  sd_test_diag.sd_power_high =
      ((SD_PWR_EN_GPIO_Port->ODR & SD_PWR_EN_Pin) != 0U) ? 1U : 0U;
  uart_text("[SD] PASS: SD_TEST.TXT verified; SD_PWR_EN remains HIGH\r\n");
}

static void SystemClock_Config(void)
{
  RCC_OscInitTypeDef oscillator = {0};
  RCC_ClkInitTypeDef clocks = {0};

  if (HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1) != HAL_OK) {
    Error_Handler();
  }

  oscillator.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  oscillator.HSEState = RCC_HSE_ON;
  oscillator.PLL.PLLState = RCC_PLL_ON;
  oscillator.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  oscillator.PLL.PLLM = 1U;
  oscillator.PLL.PLLN = 24U;
  oscillator.PLL.PLLP = RCC_PLLP_DIV7;
  oscillator.PLL.PLLQ = RCC_PLLQ_DIV4;
  oscillator.PLL.PLLR = RCC_PLLR_DIV4;
  if (HAL_RCC_OscConfig(&oscillator) != HAL_OK) {
    Error_Handler();
  }

  clocks.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK |
                     RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  clocks.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  clocks.AHBCLKDivider = RCC_SYSCLK_DIV1;
  clocks.APB1CLKDivider = RCC_HCLK_DIV1;
  clocks.APB2CLKDivider = RCC_HCLK_DIV1;
  if (HAL_RCC_ClockConfig(&clocks, FLASH_LATENCY_2) != HAL_OK) {
    Error_Handler();
  }
}

static void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef gpio = {0};

  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_GPIOD_CLK_ENABLE();
  __HAL_RCC_GPIOH_CLK_ENABLE();

  /* Preload ODR before enabling output mode, then never write RESET. */
  HAL_GPIO_WritePin(SD_PWR_EN_GPIO_Port, SD_PWR_EN_Pin, GPIO_PIN_SET);
  gpio.Pin = SD_PWR_EN_Pin;
  gpio.Mode = GPIO_MODE_OUTPUT_PP;
  gpio.Pull = GPIO_NOPULL;
  gpio.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(SD_PWR_EN_GPIO_Port, &gpio);
}

static void MX_USART3_UART_Init(void)
{
  huart3.Instance = USART3;
  huart3.Init.BaudRate = 115200U;
  huart3.Init.WordLength = UART_WORDLENGTH_8B;
  huart3.Init.StopBits = UART_STOPBITS_1;
  huart3.Init.Parity = UART_PARITY_NONE;
  huart3.Init.Mode = UART_MODE_TX_RX;
  huart3.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart3.Init.OverSampling = UART_OVERSAMPLING_16;
  huart3.Init.OneBitSampling = UART_ONE_BIT_SAMPLE_DISABLE;
  huart3.AdvancedInit.AdvFeatureInit = UART_ADVFEATURE_NO_INIT;
  if (HAL_UART_Init(&huart3) != HAL_OK) {
    Error_Handler();
  }
}

void Error_Handler(void)
{
  /* No power-down action here. If PA15 was configured, it stays HIGH. */
  while (1) {
    __NOP();
  }
}
