#ifndef OBC_PROTOCOL_H
#define OBC_PROTOCOL_H
#include <stdint.h>
/* Standard 11-bit CAN, classical CAN, 500kbit/s. */
#define OBC_ID_HEARTBEAT    0x100U
#define OBC_ID_NTC_MCU      0x110U
#define OBC_ID_NTC_SD       0x111U
#define OBC_ID_ACC          0x120U
#define OBC_ID_GYRO         0x121U
#define OBC_ID_IMU_STATUS   0x122U
#define OBC_ID_HELLO        0x123U
#define OBC_ID_ACK          0x124U
#define OBC_ID_STATUS       0x130U
#define OBC_ID_EVENT        0x131U
#define OBC_ID_MISSION_TIME 0x132U
#define OBC_ID_CAMERA_DIAG  0x133U
#define OBC_ID_PHOTO_STATUS 0x134U
#define OBC_ID_COMMAND      0x400U
#define OBC_ID_RESPONSE     0x401U
#define OBC_ID_RELAY_REQ    0x410U
#define OBC_ID_RELAY_ACK    0x411U
#define OBC_ID_LOG_CHUNK    0x430U
#define OBC_ID_PHOTO_META   0x440U
#define OBC_ID_PHOTO_DATA   0x441U
#define OBC_ID_PHOTO_ACK    0x442U
#define OBC_ID_PHOTO_END    0x443U
#define OBC_PROTOCOL_VERSION 1U
#define OBC_CMD_GET_STATUS     0x01U
#define OBC_CMD_SET_MODE       0x02U
#define OBC_CMD_SET_BLACKOUT   0x03U
#define OBC_CMD_TAKE_PHOTO     0x04U
#define OBC_CMD_DUMP_LOGS      0x05U
#define OBC_CMD_SET_BATTERY_MV 0x06U /* SIMULATED battery only! */
#define OBC_CMD_PING           0x07U
#define OBC_CMD_SET_AUTO_PHOTO 0x08U
#define OBC_CMD_GET_PHOTO      0x09U
#define OBC_RESP_OK         0U
#define OBC_RESP_BAD_ARG    1U
#define OBC_RESP_UNSUPPORTED 2U
#define OBC_RESP_BUSY       3U
#define OBC_RESP_NO_STORAGE 4U
#define OBC_RESP_NOT_READY  5U
#define OBC_MODE_BENCH        1U
#define OBC_MODE_AUTONOMOUS   2U
#define OBC_MODE_SAFE         3U
#define OBC_EVENT_BOOT          1U
#define OBC_EVENT_MODE          2U
#define OBC_EVENT_CONTACT_OPEN  3U
#define OBC_EVENT_CONTACT_CLOSE 4U
#define OBC_EVENT_PHOTO_DUE     5U
#define OBC_EVENT_PHOTO_ERROR   6U
#define OBC_EVENT_PHOTO_SAVED   7U
#define OBC_EVENT_OVERHEAT      8U
#define OBC_EVENT_SD_ERROR      9U
#define OBC_EVENT_EEPROM_ERROR 10U
#define OBC_EVENT_BLACKOUT     11U
#define OBC_EVENT_LOW_BATTERY  12U
#define OBC_EVENT_PHOTO_TX_DONE 13U
#define OBC_EVENT_PHOTO_TX_ERROR 14U
static inline uint32_t OBC_LE32(const uint8_t *p) {
 return ((uint32_t)p[0])|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static inline void OBC_PutLE32(uint8_t *p,uint32_t v) {
 p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);p[2]=(uint8_t)(v>>16);p[3]=(uint8_t)(v>>24);
}
#endif
