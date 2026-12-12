#ifndef OBC_EEPROM_H
#define OBC_EEPROM_H
#include "main.h"
#include <stdbool.h>
#include <stdint.h>
#define OBC_EEPROM_RECORD_SIZE 32U
#define OBC_EEPROM_CAPACITY 1016U
typedef struct {bool ready; uint32_t seq,boot_count,failures;uint16_t next_slot,count;} OBC_EepromInfo;
void OBC_EEPROM_Init(I2C_HandleTypeDef *hi2c);
bool OBC_EEPROM_Append(uint8_t kind,uint32_t uptime_ms,const uint8_t payload[8]);
bool OBC_EEPROM_ReadSlot(uint16_t slot,uint8_t out[OBC_EEPROM_RECORD_SIZE]);
const OBC_EepromInfo *OBC_EEPROM_Info(void);
#endif
