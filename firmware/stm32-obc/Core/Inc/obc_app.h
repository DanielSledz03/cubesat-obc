#ifndef OBC_APP_H
#define OBC_APP_H
#include "main.h"
void OBC_APP_Init(ADC_HandleTypeDef *adc,CAN_HandleTypeDef *can,
                  I2C_HandleTypeDef *i2c,SD_HandleTypeDef *sd,
                  UART_HandleTypeDef *camera_uart);
void OBC_APP_Process(void);
#endif
