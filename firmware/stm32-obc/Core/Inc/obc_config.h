#ifndef OBC_CONFIG_H
#define OBC_CONFIG_H
/* Project-level switch. FATFS requires INSTALL_FATFS.command before setting 1. */
#define OBC_ENABLE_FATFS 1
#define OBC_NTC_PERIOD_MS 1000U
#define OBC_IMU_PERIOD_MS 1000U
#define OBC_HEARTBEAT_PERIOD_MS 1000U
#define OBC_HELLO_PERIOD_MS 3000U
#define OBC_STATUS_PERIOD_MS 5000U
#define OBC_ORBIT_PERIOD_MS 90000U
#define OBC_CONTACT_WINDOW_MS 20000U
#define OBC_PHOTO_AT_MS 45000U
#define OBC_LOG_PERIOD_MS 1000U
/* NTC 10k B3950, 10k pullup; ADC lower than ~830 at ~60C */
#define OBC_NTC_HIGH_TEMP_ADC 830U
/* AUTONOMOUS owns the one-photo-per-orbit schedule. Power-up remains guarded
 * by the CAN relay ACK, camera state machine, SD readiness and SAFE checks. */
#define OBC_CAMERA_AUTONOMOUS_ENABLED 1
#define OBC_EEPROM_I2C_ADDR 0x50U
#endif
