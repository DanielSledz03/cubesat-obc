#ifndef OBC_SD_BENCH_H
#define OBC_SD_BENCH_H
#include "stm32l4xx_hal.h"
#include <stdint.h>

/* SD benchmark CAN IDs: commands 0x410; ack 0x411; samples 0x412..0x414 */
#define OBC_SD_ID_CMD   0x410U
#define OBC_SD_ID_ACK   0x411U
#define OBC_SD_ID_RATE  0x412U
#define OBC_SD_ID_TIMES 0x413U
#define OBC_SD_ID_ERRS  0x414U

/* Must be called only AFTER SD power-on + MX_SDMMC1_SD_Init and OBC_CAN_Init. */
void OBC_SD_Bench_Init(SD_HandleTypeDef *hsd, CAN_HandleTypeDef *hcan);
void OBC_SD_Bench_OnCanCommand(const uint8_t data[8]);
/* Call once per main loop, AFTER OBC_CAN_Process. No RTOS/interrupt use. */
void OBC_SD_Bench_Process(void);
#endif
