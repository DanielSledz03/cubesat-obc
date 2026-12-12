#ifndef OBC_SENSORS_H
#define OBC_SENSORS_H
#include "main.h"
#include <stdbool.h>
typedef struct {uint16_t raw_mcu,raw_sd; uint8_t status_mcu,status_sd; uint32_t samples;} OBC_Temperatures;
void OBC_Sensors_Init(ADC_HandleTypeDef *adc);
void OBC_Sensors_Poll(OBC_Temperatures *out);
bool OBC_Sensors_McuTooHot(const OBC_Temperatures *t);
#endif
