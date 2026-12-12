#ifndef OBC_SD_H
#define OBC_SD_H
#include "main.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
void OBC_SD_Init(SD_HandleTypeDef *hsd);
bool OBC_SD_Start(void);
void OBC_SD_Stop(void);
bool OBC_SD_IsReady(void);
bool OBC_SD_WriteLog(const char *line);
bool OBC_SD_ImageBegin(uint32_t *fileid);
bool OBC_SD_ImageWrite(const uint8_t *bytes,uint16_t count);
bool OBC_SD_ImageEnd(bool keep);
uint32_t OBC_SD_ErrorCount(void);
uint32_t OBC_SD_LastResult(void); /* operation:result, useful for camera diagnostics */
bool OBC_SD_PhotoTxOpen(uint32_t photo_id,uint32_t *size);
bool OBC_SD_PhotoTxSeek(uint32_t offset);
bool OBC_SD_PhotoTxRead(uint8_t *out,uint16_t max,uint16_t *nread);
void OBC_SD_PhotoTxClose(void);
bool OBC_SD_PhotoPendingNext(uint32_t *photo_id);
bool OBC_SD_PhotoIsPending(uint32_t photo_id);
bool OBC_SD_PhotoExists(uint32_t photo_id);
bool OBC_SD_PhotoMarkDelivered(uint32_t photo_id);
uint16_t OBC_SD_PhotoPendingCount(void);
/* Used by diskio glue when FatFs is installed */
SD_HandleTypeDef *OBC_SD_HAL(void);
#endif
