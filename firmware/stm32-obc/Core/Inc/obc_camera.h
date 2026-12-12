#ifndef OBC_CAMERA_H
#define OBC_CAMERA_H
#include "main.h"
#include <stdbool.h>
#include <stdint.h>
typedef enum {CAM_OFF=0,CAM_WAIT_RELAY=1,CAM_BOOT=2,CAM_HEADER=3,
 CAM_IMAGE=4,CAM_CRC=5,CAM_POWERDOWN=6,CAM_ERROR=7} OBC_CameraState;
typedef enum {
 CAM_DIAG_REQUEST=1,CAM_DIAG_RELAY_REQUEST=2,CAM_DIAG_RELAY_ACK=3,
 CAM_DIAG_BOOT_WAIT=4,CAM_DIAG_PING=5,CAM_DIAG_PONG=6,CAM_DIAG_SNAP=7,
 CAM_DIAG_PHOTO_HEADER=8,CAM_DIAG_FILE_OPEN=9,CAM_DIAG_RECEIVE=10,
 CAM_DIAG_FILE_SYNC=11,CAM_DIAG_POWERDOWN=12,CAM_DIAG_COMPLETE=13,
 CAM_DIAG_ERROR=14
} OBC_CameraDiagStage;
typedef enum {
 CAM_ERR_NONE=0,CAM_ERR_RELAY_REJECTED=1,CAM_ERR_RELAY_TIMEOUT=2,
 CAM_ERR_UART_TX=3,CAM_ERR_UART_RX=4,CAM_ERR_UART_OVERRUN=5,
 CAM_ERR_REPLY_TIMEOUT=6,CAM_ERR_ESP=7,CAM_ERR_PROTOCOL=8,
 CAM_ERR_IMAGE_SIZE=9,CAM_ERR_SD_BEGIN=10,CAM_ERR_DATA_HEADER=11,
 CAM_ERR_SEQUENCE=12,CAM_ERR_BLOCK_LENGTH=13,CAM_ERR_BLOCK_CRC=14,
 CAM_ERR_SD_WRITE=15,CAM_ERR_END=16,CAM_ERR_IMAGE_CRC=17,
 CAM_ERR_SD_END=18,CAM_ERR_ABORTED=19,CAM_ERR_POWERDOWN_TIMEOUT=20,
 CAM_ERR_RELAY_REQUEST=21
} OBC_CameraError;
extern volatile OBC_CameraState obcCameraState;
extern volatile uint32_t obcCameraSaved,obcCameraFailed,obcCameraOverrun;
extern volatile uint32_t obcCameraLastImageId;
void OBC_CAMERA_Init(UART_HandleTypeDef *uart);
bool OBC_CAMERA_Request(uint32_t now);
void OBC_CAMERA_RelayAck(uint8_t cmd,uint8_t txid,uint8_t result,uint8_t actual);
void OBC_CAMERA_Process(uint32_t now);
void OBC_CAMERA_Abort(void);
uint8_t OBC_CAMERA_LastEvent(void); /* 0 none, 1 saved, 2 failed */
uint32_t OBC_CAMERA_LastError(void); /* txid:state:detail:reason */
#endif
