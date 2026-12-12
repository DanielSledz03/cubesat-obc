#ifndef OBC_TRANSFER_H
#define OBC_TRANSFER_H
#include <stdint.h>
#include <stdbool.h>
void OBC_TRANSFER_Init(void);
bool OBC_TRANSFER_QueuePhoto(uint32_t photo_id);
void OBC_TRANSFER_Ack(uint8_t kind,uint16_t seq,uint8_t status);
void OBC_TRANSFER_Process(uint32_t now,bool contact);
uint32_t OBC_TRANSFER_Completed(void);
uint32_t OBC_TRANSFER_Errors(void);
uint16_t OBC_TRANSFER_Pending(void);
uint32_t OBC_TRANSFER_ActivePhoto(void);
uint32_t OBC_TRANSFER_LastCompletedPhoto(void);
#endif
