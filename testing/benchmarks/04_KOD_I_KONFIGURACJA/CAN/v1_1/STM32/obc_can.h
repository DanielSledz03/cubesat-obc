/* SilesiaSat1 OBC - CAN benchmark, STM32L452 bxCAN */
#ifndef APPLICATION_USER_CORE_OBC_CAN_H_
#define APPLICATION_USER_CORE_OBC_CAN_H_

#include "stm32l4xx_hal.h"

#define OBC_CAN_ID_HEARTBEAT       0x100U
#define OBC_CAN_ID_HELLO           0x123U
#define OBC_CAN_ID_ACK             0x124U
#define OBC_CAN_ID_BENCH_COMMAND   0x400U
#define OBC_CAN_ID_BENCH_REPLY     0x401U
#define OBC_CAN_ID_BENCH_DATA      0x500U
#define OBC_CAN_PROTOCOL_VERSION  1U
#define OBC_CAN_HEARTBEAT_MS      1000U

HAL_StatusTypeDef OBC_CAN_Init(CAN_HandleTypeDef *hcan);
void OBC_CAN_Process(void);

#endif /* APPLICATION_USER_CORE_OBC_CAN_H_ */
