#ifndef OBC_CAN_H
#define OBC_CAN_H
#include "main.h"
#include "obc_protocol.h"
#include <stdint.h>
#include <stdbool.h>
typedef void (*OBC_CanCommandFn)(uint8_t opcode,uint8_t txid,uint8_t arg,uint32_t value);
typedef void (*OBC_CanRelayAckFn)(uint8_t command,uint8_t txid,uint8_t result,uint8_t actual);
typedef void (*OBC_CanPhotoAckFn)(uint8_t kind,uint16_t seq,uint8_t status);
HAL_StatusTypeDef OBC_CAN_Init(CAN_HandleTypeDef *hcan);
void OBC_CAN_Poll(void);
void OBC_CAN_SetCallbacks(OBC_CanCommandFn c,OBC_CanRelayAckFn r,OBC_CanPhotoAckFn p);
void OBC_CAN_SetDownlink(bool enable);
bool OBC_CAN_DownlinkEnabled(void);
bool OBC_CAN_Send(uint16_t id,const uint8_t *p,uint8_t n);
void OBC_CAN_Response(uint8_t op,uint8_t txid,uint8_t status,uint32_t value);
bool OBC_CAN_RelayPower(uint8_t txid,bool enable);
extern volatile uint32_t obcCanAckCount,obcCanTxQueued,obcCanRxErrors;
#endif
