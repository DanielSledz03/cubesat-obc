#ifndef OBC_IMU_H
#define OBC_IMU_H
#include "main.h"
#include <stdint.h>
#include <stdbool.h>
typedef struct {int16_t ax,ay,az,gx,gy,gz;uint32_t samples;uint8_t sequence;bool valid;} OBC_ImuSample;
extern volatile uint8_t obcImuState,obcImuAddress,obcImuWhoAmI;
extern volatile uint32_t obcImuErrors;
HAL_StatusTypeDef OBC_IMU_Init(I2C_HandleTypeDef *hi2c);
bool OBC_IMU_Poll(OBC_ImuSample *sample);
#endif
