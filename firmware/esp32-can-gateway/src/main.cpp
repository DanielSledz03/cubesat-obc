/**

 * SilesiaSat1 / ESP32-WROOM-32 Ground CAN Gateway

 * For OBC Mission Firmware v0.1 (STM32L452RCT6)

 *

 * TWAI: GPIO17 TX, GPIO16 RX, 500 kbit/s, SN65HVD230.

 * Relays (active LOW): GPIO27 = OBC ON, GPIO14 = camera OFF on boot.
 * LED green: GPIO18 (station connected); LED red: GPIO5 (camera relay ON).
 * Passive buzzer: GPIO2 (connection, disconnection, PHOTO_SAVED).
 * WARNING: GPIO7/GPIO8 belong to the SPI flash on ESP32-WROOM-32.
 *          Use the LED GPIO assignments above.
 * Host must send {"type":"host_heartbeat"} every 1s over USB serial.
 * Silence for >4s means station disconnected; a valid command counts as activity.

 * USB Serial: 921600, JSON Lines (fastest hardware-verified T08 profile).

 *

 * This ESP32 is the EXTERNAL USB/CAN bridge, NOT the ESP32-S3 on OBC.

 * No external ArduinoJson library required.

 *

 * SAFETY: Camera relay is initially DISARMED, even though camera is OFF.

 * To permit OBC-requested camera power send:

 * {"type":"command","id":"arm-1","name":"arm_camera","value":1}

 * The relay acknowledgement reports commanded GPIO state, NOT measured voltage.

 */

#include <Arduino.h>
#include <esp_arduino_version.h>

#include <driver/twai.h>

#include <stdint.h>

#include <string.h>

#include <math.h>

#define CAN_TX_GPIO GPIO_NUM_17

#define CAN_RX_GPIO GPIO_NUM_16

#define RELAY_OBC 27

#define RELAY_CAMERA 14

#define LED_STATION_GPIO 18
#define LED_CAMERA_GPIO 5
#define BUZZER_GPIO 2

#define STATION_TIMEOUT_MS 4000UL
#ifndef HOST_SERIAL_BAUD
#define HOST_SERIAL_BAUD 921600UL
#endif
// Use a passive buzzer. GPIO2 is a boot strapping pin: avoid a heavy pull/load.
#define BUZZER_PWM_FREQ 2000U
#define BUZZER_PWM_BITS 10U
#define BUZZER_LEDC_CHANNEL 4U

#define ID_HEARTBEAT   0x100U

#define ID_NTC_MCU     0x110U

#define ID_NTC_SD      0x111U

#define ID_ACC         0x120U

#define ID_GYRO        0x121U

#define ID_IMU_STATUS  0x122U

#define ID_HELLO       0x123U

#define ID_ACK         0x124U

#define ID_STATUS      0x130U

#define ID_EVENT       0x131U
#define ID_MISSION_TIME 0x132U

#define ID_CAMERA_DIAG 0x133U
#define ID_PHOTO_STATUS 0x134U

#define ID_COMMAND     0x400U

#define ID_RESPONSE    0x401U

#define ID_RELAY_REQ   0x410U

#define ID_RELAY_ACK   0x411U

#define ID_LOG_CHUNK   0x430U

#define ID_PHOTO_META  0x440U

#define ID_PHOTO_DATA  0x441U

#define ID_PHOTO_ACK   0x442U

#define ID_PHOTO_END   0x443U

#define PROTOCOL_VERSION 1U

#define NTC_R25_OHM 10000.0f

#define NTC_BETA_K 3950.0f

#define NTC_FIXED_OHM 10000.0f

#define COMMAND_TIMEOUT_MS 5000UL

#define SERIAL_LINE_MAX 240U

#define PENDING_COUNT 8U

static bool canReady = false;

static bool cameraArmed = false;
static uint8_t obcMode = 0U;
static bool stationConnected = false;
static uint32_t lastStationActivityMs = 0;
static bool buzzerReady = false;

static uint32_t helloCount = 0;

static uint32_t ackCount = 0;

static uint32_t lastDiagMs = 0;

static char serialLine[SERIAL_LINE_MAX];

static size_t serialPos = 0;

static bool serialOverflow = false;

static bool cameraPermission() {
  return cameraArmed || obcMode == 2U;
}

struct PendingCommand {

  bool used;

  uint8_t txid;

  uint8_t opcode;

  uint32_t sentMs;

  char requestId[48];

};

static PendingCommand pending[PENDING_COUNT] = {};

static uint8_t nextTxid = 1U;

struct PhotoStream {

  bool active;

  uint16_t photoId;

  uint32_t size;

  uint16_t nextSequence;

};

static PhotoStream photo = {};

struct EepromRecord {

  bool active;

  uint16_t slot;

  uint8_t bitmap;

  uint8_t bytes[32];

};

static EepromRecord record = {};

static uint16_t u16le(const uint8_t *p) {

  return (uint16_t)p[0] | ((uint16_t)p[1] << 8);

}

static uint32_t u32le(const uint8_t *p) {

  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |

         ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);

}

static void put32(uint8_t *p, uint32_t v) {

  p[0] = (uint8_t)v;

  p[1] = (uint8_t)(v >> 8);

  p[2] = (uint8_t)(v >> 16);

  p[3] = (uint8_t)(v >> 24);

}

static int16_t s16le(const uint8_t *p) {

  return (int16_t)u16le(p);

}

static const char *modeName(uint8_t mode) {

  switch (mode) {

    case 1: return "BENCH";

    case 2: return "AUTONOMOUS";

    case 3: return "SAFE";

    default: return "UNKNOWN";

  }

}

static const char *eventName(uint8_t code) {

  switch (code) {

    case 1: return "BOOT";

    case 2: return "MODE";

    case 3: return "CONTACT_OPEN";

    case 4: return "CONTACT_CLOSE";

    case 5: return "PHOTO_DUE";

    case 6: return "PHOTO_ERROR";

    case 7: return "PHOTO_SAVED";

    case 8: return "OVERHEAT";

    case 9: return "SD_ERROR";

    case 10: return "EEPROM_ERROR";

    case 11: return "BLACKOUT";

    case 12: return "LOW_BATTERY";
    case 13: return "PHOTO_TX_DONE";
    case 14: return "PHOTO_TX_ERROR";

    default: return "OTHER";

  }

}

static const char *cameraStageName(uint8_t code) {

  switch (code) {

    case 1: return "REQUEST";
    case 2: return "RELAY_REQUEST";
    case 3: return "RELAY_ACK";
    case 4: return "BOOT_WAIT";
    case 5: return "PING";
    case 6: return "PONG";
    case 7: return "SNAP";
    case 8: return "PHOTO_HEADER";
    case 9: return "FILE_OPEN";
    case 10: return "RECEIVE";
    case 11: return "FILE_SYNC";
    case 12: return "POWERDOWN";
    case 13: return "COMPLETE";
    case 14: return "ERROR";
    default: return "UNKNOWN";

  }

}

static const char *cameraErrorName(uint8_t code) {

  switch (code) {

    case 0: return "NONE";
    case 1: return "RELAY_REJECTED";
    case 2: return "RELAY_TIMEOUT";
    case 3: return "UART_TX";
    case 4: return "UART_RX";
    case 5: return "UART_OVERRUN";
    case 6: return "REPLY_TIMEOUT";
    case 7: return "ESP_ERROR";
    case 8: return "PROTOCOL";
    case 9: return "IMAGE_SIZE";
    case 10: return "SD_BEGIN";
    case 11: return "DATA_HEADER";
    case 12: return "SEQUENCE";
    case 13: return "BLOCK_LENGTH";
    case 14: return "BLOCK_CRC";
    case 15: return "SD_WRITE";
    case 16: return "END";
    case 17: return "IMAGE_CRC";
    case 18: return "SD_END";
    case 19: return "ABORTED";
    case 20: return "POWERDOWN_TIMEOUT";
    case 21: return "RELAY_REQUEST";
    default: return "UNKNOWN";

  }

}

static const char *responseName(uint8_t code) {

  switch (code) {

    case 0: return "ok";

    case 1: return "bad_arg";

    case 2: return "unsupported";

    case 3: return "busy";

    case 4: return "no_storage";

    case 5: return "not_ready";

    default: return "error";

  }

}

static const char *commandName(uint8_t code) {

  switch (code) {

    case 1: return "get_status";

    case 2: return "set_mode";

    case 3: return "set_blackout";

    case 4: return "take_photo";

    case 5: return "dump_logs";

    case 6: return "set_battery_mv";

    case 7: return "ping";

    case 8: return "set_auto_photo";

    case 9: return "get_photo";

    default: return "unknown";

  }

}

static void emitError(const char *source, const char *message) {

  Serial.printf("{\"type\":\"error\",\"source\":\"%s\",\"message\":\"%s\"}\n", source, message);

}

static void emitResponse(const char *id, const char *status, const char *message) {

  Serial.printf("{\"type\":\"response\",\"id\":\"%s\",\"status\":\"%s\",\"message\":\"%s\"}\n",

                id, status, message);

}

// Hardware indicators reflect the commanded relay GPIO, not measured supply.
static void syncCameraLed() {
  digitalWrite(LED_CAMERA_GPIO, digitalRead(RELAY_CAMERA) == LOW ? HIGH : LOW);
}

struct SoundStep {
  uint16_t frequencyHz;  // 0 = silence
  uint16_t durationMs;
};

// Three distinct non-blocking sound signatures.
static const SoundStep SOUND_CONNECTED[] = {
  {880, 105}, {0, 65}, {1320, 105}, {0, 65}, {1760, 170}
};
static const SoundStep SOUND_DISCONNECTED[] = {
  {1500, 190}, {0, 80}, {750, 330}
};
static const SoundStep SOUND_PHOTO_SAVED[] = {
  {2100, 65}, {0, 65}, {2100, 65}, {0, 65}, {2600, 200}
};

static const SoundStep *soundSequence = nullptr;
static uint8_t soundStepCount = 0;
static uint8_t soundStepIndex = 0;
static uint32_t soundStepStartMs = 0;

static void setBuzzerFrequency(uint32_t hz) {
  if (!buzzerReady) return;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWriteTone(BUZZER_GPIO, hz);
#else
  ledcWriteTone(BUZZER_LEDC_CHANNEL, hz);
#endif
}

static void startSound(const SoundStep *steps, uint8_t count) {
  if (!buzzerReady || !steps || count == 0U) return;
  soundSequence = steps;
  soundStepCount = count;
  soundStepIndex = 0;
  soundStepStartMs = millis();
  setBuzzerFrequency(soundSequence[0].frequencyHz);
}

static void updateBuzzer(uint32_t now) {
  if (!soundSequence) return;
  if ((uint32_t)(now - soundStepStartMs) < soundSequence[soundStepIndex].durationMs) return;
  soundStepStartMs = now;
  ++soundStepIndex;
  if (soundStepIndex >= soundStepCount) {
    setBuzzerFrequency(0);
    soundSequence = nullptr;
    soundStepCount = 0;
    soundStepIndex = 0;
    return;
  }
  setBuzzerFrequency(soundSequence[soundStepIndex].frequencyHz);
}

static void setupBuzzer() {
  pinMode(BUZZER_GPIO, OUTPUT);
  digitalWrite(BUZZER_GPIO, LOW);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  buzzerReady = ledcAttach(BUZZER_GPIO, BUZZER_PWM_FREQ, BUZZER_PWM_BITS);
#else
  buzzerReady = ledcSetup(BUZZER_LEDC_CHANNEL, BUZZER_PWM_FREQ, BUZZER_PWM_BITS) != 0;
  if (buzzerReady) ledcAttachPin(BUZZER_GPIO, BUZZER_LEDC_CHANNEL);
#endif
  if (!buzzerReady) emitError("buzzer", "pwm_attach_failed");
  else setBuzzerFrequency(0);
}

static void noteStationActivity() {
  lastStationActivityMs = millis();
  if (stationConnected) return;
  stationConnected = true;
  digitalWrite(LED_STATION_GPIO, HIGH);
  Serial.println("{\"type\":\"station_link\",\"connected\":true}");
  startSound(SOUND_CONNECTED, sizeof(SOUND_CONNECTED) / sizeof(SOUND_CONNECTED[0]));
}

static void pollStationConnection(uint32_t now) {
  if (!stationConnected || (uint32_t)(now - lastStationActivityMs) <= STATION_TIMEOUT_MS) return;
  stationConnected = false;
  digitalWrite(LED_STATION_GPIO, LOW);
  Serial.println("{\"type\":\"station_link\",\"connected\":false,\"reason\":\"heartbeat_timeout\"}");
  startSound(SOUND_DISCONNECTED, sizeof(SOUND_DISCONNECTED) / sizeof(SOUND_DISCONNECTED[0]));
}

static bool sendCan(uint16_t id, const uint8_t *data, uint8_t len) {

  if (!canReady || len > 8U) return false;

  twai_message_t msg = {};

  msg.identifier = id;

  msg.extd = 0;

  msg.rtr = 0;

  msg.data_length_code = len;

  if (data && len) memcpy(msg.data, data, len);

  return twai_transmit(&msg, pdMS_TO_TICKS(20)) == ESP_OK;

}

static void sendHelloAck() {

  static const uint8_t data[3] = {'A', 'C', 'K'};

  if (sendCan(ID_ACK, data, 3)) {

    ackCount++;

    Serial.printf("{\"type\":\"ack\",\"count\":%lu,\"queued\":true}\n", (unsigned long)ackCount);

  } else {

    emitError("can", "ack_tx_failed");

  }

}

static float ntcCelsius(uint16_t raw) {

  if (raw == 0U || raw >= 4095U) return NAN;

  const float r = NTC_FIXED_OHM * (float)raw / (4095.0f - (float)raw);

  const float invT = 1.0f / 298.15f + logf(r / NTC_R25_OHM) / NTC_BETA_K;

  return 1.0f / invT - 273.15f;

}

static void bytesToHex(const uint8_t *src, size_t len, char *dst) {

  const char *hex = "0123456789ABCDEF";

  for (size_t i = 0; i < len; ++i) {

    dst[2 * i] = hex[(src[i] >> 4) & 0x0F];

    dst[2 * i + 1] = hex[src[i] & 0x0F];

  }

  dst[2 * len] = '\0';

}

static uint16_t crc16(const uint8_t *bytes, size_t size) {

  uint16_t crc = 0xFFFFU;

  for (size_t i = 0; i < size; ++i) {

    crc ^= (uint16_t)bytes[i] << 8;

    for (unsigned b = 0; b < 8; ++b) {

      crc = (uint16_t)((crc & 0x8000U) ? ((crc << 1) ^ 0x1021U) : (crc << 1));

    }

  }

  return crc;

}

/* This is not a physical power-good feedback. The actual field is GPIO level only. */

static void sendRelayAck(uint8_t requestId, uint8_t status) {

  const uint8_t actual = (digitalRead(RELAY_CAMERA) == LOW) ? 1U : 0U;

  const uint8_t d[8] = {PROTOCOL_VERSION, 1U, requestId, status, actual, 0, 0, 0};

  if (!sendCan(ID_RELAY_ACK, d, 8)) emitError("can", "relay_ack_failed");

  Serial.printf("{\"type\":\"relay\",\"name\":\"camera\",\"on\":%s,\"armed\":%s,\"status\":%u,\"source\":\"gpio_commanded\"}\n",

                actual ? "true" : "false", cameraPermission() ? "true" : "false", (unsigned)status);

}

static void handleRelayRequest(const twai_message_t &msg) {

  if (msg.data_length_code != 8U || msg.data[0] != PROTOCOL_VERSION || msg.data[1] != 1U) return;

  const uint8_t requestId = msg.data[2];

  const uint8_t enable = msg.data[3];

  Serial.printf("{\"type\":\"relay_request\",\"name\":\"camera\",\"request_id\":%u,\"enable\":%u}\n",

                (unsigned)requestId, (unsigned)enable);

  uint8_t status = 0;

  if (enable > 1U) status = 1U;

  else if (enable == 1U && !cameraPermission()) status = 2U;

  else {
    digitalWrite(RELAY_CAMERA, enable ? LOW : HIGH);
    syncCameraLed();
  }

  sendRelayAck(requestId, status);

}

static void sendPhotoAck(uint8_t kind, uint16_t seq, uint8_t status) {

  const uint8_t d[8] = {PROTOCOL_VERSION, kind, (uint8_t)seq, (uint8_t)(seq >> 8), status, 0, 0, 0};

  if (!sendCan(ID_PHOTO_ACK, d, 8)) emitError("photo", "can_ack_failed");

}

static void handlePhoto(const twai_message_t &msg) {

  const uint8_t *d = msg.data;

  if (msg.data_length_code != 8U) return;

  if (msg.identifier == ID_PHOTO_META || msg.identifier == ID_PHOTO_END) {

    if (d[0] != PROTOCOL_VERSION || d[1] != 1U) return;

    const uint16_t id = u16le(d + 2);

    const uint32_t size = u32le(d + 4);

    if (id == 0U || size == 0U || size > 262144UL) {

      emitError("photo", "invalid_photo_meta");

      return;

    }

    if (msg.identifier == ID_PHOTO_META) {

      const bool resumed = photo.active && photo.photoId == id && photo.size == size;

      if (!resumed) {

        photo.active = true;

        photo.photoId = id;

        photo.size = size;

        photo.nextSequence = 0;

      }

      Serial.printf("{\"type\":\"photo_meta\",\"photo_id\":%u,\"size\":%lu,\"resumed\":%s,\"next_seq\":%u}\n",

                    (unsigned)id, (unsigned long)size, resumed ? "true" : "false", (unsigned)photo.nextSequence);

      sendPhotoAck(0, photo.nextSequence, 0);

      return;

    }

    if (photo.active && photo.photoId == id && photo.size == size &&

        (uint32_t)photo.nextSequence * 6UL >= size) {

      Serial.printf("{\"type\":\"photo_end\",\"photo_id\":%u,\"size\":%lu,\"chunks\":%u}\n",

                    (unsigned)id, (unsigned long)size, (unsigned)photo.nextSequence);

      sendPhotoAck(3, photo.nextSequence, 0);

      photo.active = false;

    } else {

      emitError("photo", "incomplete_photo_end");

    }

    return;

  }

  if (!photo.active) {

    emitError("photo", "data_without_meta");

    return;

  }

  const uint16_t seq = u16le(d);

  if (seq == photo.nextSequence) {

    const uint32_t offset = (uint32_t)seq * 6UL;

    if (offset >= photo.size) return;

    const uint8_t validBytes = (uint8_t)((photo.size - offset) < 6UL ? (photo.size - offset) : 6UL);

    char hex[13];

    bytesToHex(d + 2, validBytes, hex);

    Serial.printf("{\"type\":\"photo_chunk\",\"photo_id\":%u,\"seq\":%u,\"offset\":%lu,\"hex\":\"%s\"}\n",

                  (unsigned)photo.photoId, (unsigned)seq, (unsigned long)offset, hex);

    photo.nextSequence++;

    sendPhotoAck(1, seq, 0);

  } else if (seq < photo.nextSequence) {

    // Duplicate retransmission: ACK again, but do not forward duplicate bytes.

    sendPhotoAck(1, seq, 0);

  } else {

    sendPhotoAck(1, seq, 1);

    emitError("photo", "unexpected_sequence");

  }

}

static void handleEepromChunk(const twai_message_t &msg) {

  if (msg.data_length_code != 8U) return;

  const uint16_t slot = u16le(msg.data);

  const uint8_t frag = msg.data[2];

  if (frag > 7U || msg.data[3] != 4U) return;

  if (!record.active || record.slot != slot) {

    record.active = true;

    record.slot = slot;

    record.bitmap = 0;

    memset(record.bytes, 0, sizeof(record.bytes));

  }

  memcpy(record.bytes + (size_t)frag * 4U, msg.data + 4, 4);

  record.bitmap |= (uint8_t)(1U << frag);

  if (record.bitmap == 0xFFU) {

    const bool valid = record.bytes[0] == 'S' && record.bytes[1] == '1' && record.bytes[2] == 1U &&

        crc16(record.bytes, 24) == u16le(record.bytes + 24);

    char payload[17];

    bytesToHex(record.bytes + 16, 8, payload);

    Serial.printf("{\"type\":\"eeprom_record\",\"slot\":%u,\"valid\":%s,\"event\":%u,\"seq\":%lu,\"boot_count\":%lu,\"uptime_ms\":%lu,\"payload_hex\":\"%s\"}\n",

                  (unsigned)record.slot, valid ? "true" : "false", (unsigned)record.bytes[3],

                  (unsigned long)u32le(record.bytes + 8), (unsigned long)u32le(record.bytes + 12),

                  (unsigned long)u32le(record.bytes + 4), payload);

    record.active = false;

  }

}

static void handleCommandResponse(const twai_message_t &msg) {

  if (msg.data_length_code != 8U || msg.data[0] != PROTOCOL_VERSION) return;

  const uint8_t opcode = msg.data[1];

  const uint8_t txid = msg.data[2];

  const uint8_t result = msg.data[3];

  const uint32_t value = u32le(msg.data + 4);

  for (unsigned i = 0; i < PENDING_COUNT; ++i) {

    if (!pending[i].used || pending[i].txid != txid || pending[i].opcode != opcode) continue;

    if (opcode == 1U && result == 0U) {

      const uint8_t mode = (uint8_t)value;

      const bool contact = ((value >> 8) & 1U) != 0;

      const bool sdReady = ((value >> 16) & 1U) != 0;

      const bool eepromReady = ((value >> 17) & 1U) != 0;

      const bool imuReady = ((value >> 18) & 1U) != 0;

      Serial.printf("{\"type\":\"response\",\"id\":\"%s\",\"status\":\"ok\",\"message\":\"OBC %s\",\"op\":\"get_status\",\"value\":%lu,\"mode\":%u,\"contact\":%s,\"sd_ready\":%s,\"eeprom_ready\":%s,\"imu_ready\":%s}\n",

                    pending[i].requestId, modeName(mode), (unsigned long)value, (unsigned)mode,

                    contact ? "true" : "false", sdReady ? "true" : "false", eepromReady ? "true" : "false", imuReady ? "true" : "false");

    } else if (opcode == 7U && result == 0U) {

      Serial.printf("{\"type\":\"response\",\"id\":\"%s\",\"status\":\"ok\",\"message\":\"PONG from OBC\",\"op\":\"ping\",\"signature\":%lu}\n",

                    pending[i].requestId, (unsigned long)value);

    } else {

      Serial.printf("{\"type\":\"response\",\"id\":\"%s\",\"status\":\"%s\",\"message\":\"%s\",\"op\":\"%s\",\"code\":%u,\"value\":%lu}\n",

                    pending[i].requestId, result == 0U ? "ok" : "error", responseName(result),

                    commandName(opcode), (unsigned)result, (unsigned long)value);

    }

    pending[i].used = false;

    return;

  }

  // STM response to a command that the host has already timed out on.

  Serial.printf("{\"type\":\"orphan_response\",\"op\":\"%s\",\"txid\":%u,\"status\":\"%s\",\"value\":%lu}\n",

                commandName(opcode), (unsigned)txid, responseName(result), (unsigned long)value);

}

static void handleCAN(const twai_message_t &msg) {

  if (msg.extd || msg.rtr) return;

  const uint8_t *d = msg.data;

  switch (msg.identifier) {

    case ID_HELLO:

      if (msg.data_length_code == 6U && memcmp(d, "HELLO!", 6) == 0) {

        ++helloCount;

        Serial.printf("{\"type\":\"hello\",\"count\":%lu}\n", (unsigned long)helloCount);

        sendHelloAck();

      }

      break;

    case ID_HEARTBEAT:

      if (msg.data_length_code == 8U) {

        obcMode = d[1];
        if (obcMode == 3U) {
          cameraArmed = false;
          digitalWrite(RELAY_CAMERA, HIGH);
          syncCameraLed();
        }

        Serial.printf("{\"type\":\"heartbeat\",\"version\":%u,\"mode\":%u,\"mode_name\":\"%s\",\"uptime_s\":%lu,\"flags\":%u,\"seq\":%u}\n",

                      (unsigned)d[0], (unsigned)d[1], modeName(d[1]),

                      (unsigned long)u32le(d + 2), (unsigned)d[6], (unsigned)d[7]);

      }

      break;

    case ID_MISSION_TIME:
      if (msg.data_length_code == 8U && d[0] == PROTOCOL_VERSION) {
        Serial.printf("{\"type\":\"mission_time\",\"orbit_number\":%lu,\"orbit_second\":%u,\"contact\":%s,\"auto_photo_enabled\":%s,\"forced_blackout\":%s,\"camera_active\":%s,\"pending_photos\":%u}\n",
                      (unsigned long)u32le(d + 2), (unsigned)d[6],
                      (d[1] & 1U) ? "true" : "false", (d[1] & 2U) ? "true" : "false",
                      (d[1] & 4U) ? "true" : "false", (d[1] & 8U) ? "true" : "false",
                      (unsigned)d[7]);
      }
      break;

    case ID_PHOTO_STATUS:
      if (msg.data_length_code == 8U && d[0] == PROTOCOL_VERSION) {
        Serial.printf("{\"type\":\"photo_status\",\"status\":%u,\"orbit_number\":%u,\"photo_id\":%lu}\n",
                      (unsigned)d[1], (unsigned)u16le(d + 2), (unsigned long)u32le(d + 4));
      }
      break;

    case ID_NTC_MCU:

    case ID_NTC_SD:

      if (msg.data_length_code == 4U) {

        const uint16_t raw = u16le(d);

        const float temp = ntcCelsius(raw);

        const char *name = msg.identifier == ID_NTC_MCU ? "mcu" : "sd";

        if (d[2] == 0U && isfinite(temp)) {

          Serial.printf("{\"type\":\"ntc\",\"sensor\":\"%s\",\"value\":%.3f,\"adc\":%u,\"seq\":%u}\n",

                        name, temp, (unsigned)raw, (unsigned)d[3]);

        } else {

          Serial.printf("{\"type\":\"ntc_error\",\"sensor\":\"%s\",\"adc\":%u,\"status\":%u,\"seq\":%u}\n",

                        name, (unsigned)raw, (unsigned)d[2], (unsigned)d[3]);

        }

      }

      break;

    case ID_ACC:

    case ID_GYRO:

      if (msg.data_length_code == 8U) {

        const float f = msg.identifier == ID_ACC ? 0.000061f : 0.00875f;

        Serial.printf("{\"type\":\"imu\",\"sensor\":\"%s\",\"x\":%.5f,\"y\":%.5f,\"z\":%.5f,\"unit\":\"%s\",\"seq\":%u}\n",

                      msg.identifier == ID_ACC ? "acc" : "gyro",

                      (float)s16le(d) * f, (float)s16le(d + 2) * f, (float)s16le(d + 4) * f,

                      msg.identifier == ID_ACC ? "g" : "dps", (unsigned)d[6]);

      }

      break;

    case ID_IMU_STATUS:

      if (msg.data_length_code == 4U) {

        Serial.printf("{\"type\":\"imu_status\",\"state\":%u,\"address\":%u,\"who_am_i\":%u,\"errors\":%u}\n",

                      (unsigned)d[0], (unsigned)d[1], (unsigned)d[2], (unsigned)d[3]);

      }

      break;

    case ID_STATUS:

      if (msg.data_length_code == 8U) {

        obcMode = d[0];

        Serial.printf("{\"type\":\"obc_status\",\"mode\":%u,\"mode_name\":\"%s\",\"contact\":%s,\"sd_ready\":%s,\"eeprom_ready\":%s,\"camera_state\":%u,\"imu_state\":%u,\"battery_sim_mv\":%u}\n",

                      (unsigned)d[0], modeName(d[0]), d[1] ? "true" : "false", d[2] ? "true" : "false",

                      d[3] ? "true" : "false", (unsigned)d[4], (unsigned)d[5], (unsigned)u16le(d + 6));

      }

      break;

    case ID_EVENT:

      if (msg.data_length_code == 8U) {

        Serial.printf("{\"type\":\"mission_event\",\"code\":%u,\"name\":\"%s\",\"mode\":%u,\"value\":%lu}\n",

                      (unsigned)d[0], eventName(d[0]), (unsigned)d[1], (unsigned long)u32le(d + 4));
        // PHOTO_SAVED is an explicit OBC event; taking a command is not proof of a photo.
        if (d[0] == 7U) {
          startSound(SOUND_PHOTO_SAVED, sizeof(SOUND_PHOTO_SAVED) / sizeof(SOUND_PHOTO_SAVED[0]));
        }

      }

      break;

    case ID_CAMERA_DIAG:

      if (msg.data_length_code == 8U && d[0] == PROTOCOL_VERSION) {

        const uint32_t detail = u32le(d + 4);
        Serial.printf("{\"type\":\"camera_diag\",\"stage_code\":%u,\"stage\":\"%s\",\"result\":%u,\"reason_code\":%u,\"reason\":\"%s\",\"detail\":%lu",

                      (unsigned)d[1], cameraStageName(d[1]), (unsigned)d[2],
                      (unsigned)d[3], cameraErrorName(d[3]), (unsigned long)detail);

        if (d[1] == 14U) {

          Serial.printf(",\"transaction_id\":%u,\"failed_state\":%u,\"error_detail\":%u",

                        (unsigned)(detail >> 24), (unsigned)((detail >> 16) & 0xFFU),
                        (unsigned)((detail >> 8) & 0xFFU));

        }

        Serial.println("}");

      }

      break;

    case ID_RESPONSE: handleCommandResponse(msg); break;

    case ID_RELAY_REQ: handleRelayRequest(msg); break;

    case ID_LOG_CHUNK: handleEepromChunk(msg); break;

    case ID_PHOTO_META:

    case ID_PHOTO_DATA:

    case ID_PHOTO_END: handlePhoto(msg); break;

    default: break;

  }

}

/* Flat JSON parser: expected host sends short command JSON objects.

 * No ArduinoJson dependency; strings support basic JSON escapes.

 */

static void skipSpaces(const char *&p) {

  while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') ++p;

}

static bool readQuoted(const char *&p, char *out, size_t cap) {

  if (*p != '"' || cap < 2U) return false;

  ++p;

  size_t n = 0;

  while (*p && *p != '"') {

    char c = *p++;

    if (c == '\\') {

      c = *p++;

      if (!c) return false;

      if (c == 'n') c = '\n';

      else if (c == 'r') c = '\r';

      else if (c == 't') c = '\t';

      else if (c != '"' && c != '\\' && c != '/') return false;

    }

    if (n + 1U >= cap) return false;

    out[n++] = c;

  }

  if (*p != '"') return false;

  ++p;

  out[n] = '\0';

  return true;

}

static bool jsonField(const char *text, const char *wanted, char *out, size_t cap) {

  const char *p = text;

  skipSpaces(p);

  if (*p++ != '{') return false;

  skipSpaces(p);

  while (*p && *p != '}') {

    char key[32];

    if (!readQuoted(p, key, sizeof(key))) return false;

    skipSpaces(p);

    if (*p++ != ':') return false;

    skipSpaces(p);

    char val[100];

    if (*p == '"') {

      if (!readQuoted(p, val, sizeof(val))) return false;

    } else {

      size_t n = 0;

      while (*p && *p != ',' && *p != '}' && *p != ' ' && *p != '\t') {

        if (n + 1U >= sizeof(val)) return false;

        val[n++] = *p++;

      }

      if (!n) return false;

      val[n] = '\0';

    }

    if (strcmp(key, wanted) == 0) {

      if (strlen(val) + 1U > cap) return false;

      strcpy(out, val);

      return true;

    }

    skipSpaces(p);

    if (*p == ',') { ++p; skipSpaces(p); }

    else if (*p != '}') return false;

  }

  return false;

}

static bool parseU32(const char *s, uint32_t &out) {

  if (strcmp(s, "true") == 0) { out = 1; return true; }

  if (strcmp(s, "false") == 0) { out = 0; return true; }

  if (!*s) return false;

  uint64_t n = 0;

  for (const char *p = s; *p; ++p) {

    if (*p < '0' || *p > '9') return false;

    n = n * 10U + (uint64_t)(*p - '0');

    if (n > 0xFFFFFFFFULL) return false;

  }

  out = (uint32_t)n;

  return true;

}

static bool parseMode(const char *s, uint32_t &out) {

  if (strcmp(s, "BENCH") == 0 || strcmp(s, "bench") == 0) { out = 1; return true; }

  if (strcmp(s, "AUTONOMOUS") == 0 || strcmp(s, "autonomous") == 0 || strcmp(s, "auto") == 0) { out = 2; return true; }

  if (strcmp(s, "SAFE") == 0 || strcmp(s, "safe") == 0) { out = 3; return true; }

  return parseU32(s, out) && out >= 1 && out <= 3;

}

static bool safeRequestId(const char *id) {

  size_t n = strlen(id);

  if (n == 0 || n >= sizeof(pending[0].requestId)) return false;

  for (const char *p = id; *p; ++p) {

    if (!((*p >= 'A' && *p <= 'Z') || (*p >= 'a' && *p <= 'z') ||

          (*p >= '0' && *p <= '9') || *p == '-' || *p == '_' || *p == '.' || *p == ':')) return false;

  }

  return true;

}

static uint8_t opcodeFor(const char *name) {

  if (strcmp(name, "get_status") == 0) return 1;

  if (strcmp(name, "set_mode") == 0) return 2;

  if (strcmp(name, "set_blackout") == 0) return 3;

  if (strcmp(name, "take_photo") == 0) return 4;

  if (strcmp(name, "dump_logs") == 0) return 5;

  if (strcmp(name, "set_battery_mv") == 0) return 6;

  if (strcmp(name, "ping") == 0) return 7;

  if (strcmp(name, "set_auto_photo") == 0) return 8;

  if (strcmp(name, "get_photo") == 0) return 9;

  return 0;

}

static int reservePending(uint8_t op, const char *id) {

  int freeIndex = -1;

  for (unsigned i = 0; i < PENDING_COUNT; ++i) {

    if (!pending[i].used && freeIndex == -1) freeIndex = (int)i;

    if (pending[i].used && strcmp(pending[i].requestId, id) == 0) return -1;

  }

  if (freeIndex < 0) return -1;

  for (unsigned tries = 0; tries < 255; ++tries) {

    uint8_t candidate = nextTxid++;

    if (candidate == 0U) continue;

    bool occupied = false;

    for (unsigned i = 0; i < PENDING_COUNT; ++i)

      if (pending[i].used && pending[i].txid == candidate) occupied = true;

    if (occupied) continue;

    PendingCommand &p = pending[freeIndex];

    p.used = true;

    p.txid = candidate;

    p.opcode = op;

    p.sentMs = millis();

    strcpy(p.requestId, id);

    return freeIndex;

  }

  return -1;

}

static void handleCommandLine(const char *line) {

  char type[20] = {};

  char name[40] = {};

  char id[48] = {};

  char valueText[48] = {};

  char modeText[24] = {};

  if (!jsonField(line, "type", type, sizeof(type))) {
    emitError("uart", "invalid_json_command");
    return;
  }
  // Send {"type":"host_heartbeat"} once per second from the PC GUI.
  if (strcmp(type, "host_heartbeat") == 0) {
    noteStationActivity();
    return;
  }
  if (strcmp(type, "command") != 0 ||
      !jsonField(line, "name", name, sizeof(name)) ||
      !jsonField(line, "id", id, sizeof(id)) || !safeRequestId(id)) {

    emitError("uart", "invalid_json_command");

    return;

  }

  noteStationActivity();  // Real host command also counts as contact.

  const bool hasValue = jsonField(line, "value", valueText, sizeof(valueText));

  const bool hasMode = jsonField(line, "mode", modeText, sizeof(modeText));

  uint32_t value = 0;

  if (strcmp(name, "arm_camera") == 0) {

    if (!hasValue || !parseU32(valueText, value) || value > 1U) {

      emitResponse(id, "error", "value_must_be_0_or_1"); return;

    }

    cameraArmed = (value == 1U);

    if (!cameraArmed) {
    digitalWrite(RELAY_CAMERA, HIGH);
    syncCameraLed();
  }

    emitResponse(id, "ok", cameraArmed ? "CAMERA_ARMED" : "CAMERA_DISARMED_OFF");

    return;

  }

  const uint8_t op = opcodeFor(name);

  if (op == 0U) { emitResponse(id, "error", "unknown_command"); return; }

  if (op == 2U) {

    if ((!hasMode && !hasValue) || !parseMode(hasMode ? modeText : valueText, value)) {

      emitResponse(id, "error", "invalid_mode"); return;

    }

  } else if (op == 3U || op == 8U || op == 6U || op == 9U) {

    if (!hasValue || !parseU32(valueText, value)) {

      emitResponse(id, "error", "missing_or_invalid_value"); return;

    }

    if ((op == 3U || op == 8U) && value > 1U) {

      emitResponse(id, "error", "value_must_be_0_or_1"); return;

    }

    if (op == 6U && (value < 2500U || value > 4500U)) {

      emitResponse(id, "error", "battery_sim_range_2500_4500"); return;

    }

    if (op == 9U && (value == 0U || value > 65535U)) {

      emitResponse(id, "error", "photo_id_range_1_65535"); return;

    }

  }

  if (!canReady) { emitResponse(id, "error", "can_not_ready"); return; }

  const int index = reservePending(op, id);

  if (index < 0) { emitResponse(id, "error", "pending_full_or_duplicate_id"); return; }

  uint8_t frame[8] = {PROTOCOL_VERSION, op, pending[index].txid, 0, 0, 0, 0, 0};

  put32(frame + 4, value);

  if (!sendCan(ID_COMMAND, frame, 8)) {

    pending[index].used = false;

    emitResponse(id, "error", "can_tx_failed");

    return;

  }

  // "queued" is not success. The response is emitted after STM returns ID 0x401.

  Serial.printf("{\"type\":\"command_queued\",\"id\":\"%s\",\"name\":\"%s\",\"txid\":%u,\"value\":%lu}\n",

                id, name, (unsigned)pending[index].txid, (unsigned long)value);

}

static void readHostCommands() {

  while (Serial.available() > 0) {

    const char c = (char)Serial.read();

    if (c == '\r') continue;

    if (c == '\n') {

      if (!serialOverflow && serialPos > 0) {

        serialLine[serialPos] = '\0';

        handleCommandLine(serialLine);

      }

      serialPos = 0;

      serialOverflow = false;

    } else if (!serialOverflow && serialPos + 1U < sizeof(serialLine)) {

      serialLine[serialPos++] = c;

    } else {

      serialOverflow = true;

      serialPos = 0;

    }

  }

}

static void pollPendingTimeouts(uint32_t now) {

  for (unsigned i = 0; i < PENDING_COUNT; ++i) {

    if (pending[i].used && (uint32_t)(now - pending[i].sentMs) > COMMAND_TIMEOUT_MS) {

      Serial.printf("{\"type\":\"response\",\"id\":\"%s\",\"status\":\"timeout\",\"message\":\"no_obc_response\",\"op\":\"%s\"}\n",

                    pending[i].requestId, commandName(pending[i].opcode));

      pending[i].used = false;

    }

  }

}

static void emitCanDiag(uint32_t now) {

  if ((uint32_t)(now - lastDiagMs) < 10000UL || !canReady) return;

  lastDiagMs = now;

  twai_status_info_t s = {};

  if (twai_get_status_info(&s) == ESP_OK) {

    Serial.printf("{\"type\":\"can_diag\",\"state\":%d,\"rx_missed\":%lu,\"rx_overrun\":%lu,\"bus_errors\":%lu,\"tx_failed\":%lu}\n",

                  (int)s.state, (unsigned long)s.rx_missed_count,

                  (unsigned long)s.rx_overrun_count, (unsigned long)s.bus_error_count,

                  (unsigned long)s.tx_failed_count);

  }

}

static void emitCapabilities() {
  Serial.println("{\"type\":\"capabilities\",\"version\":2,\"board\":\"ESP32-WROOM-32\",\"firmware\":\"Mission-2.0-T08\",\"protocol\":\"SilesiaSat1-Mission-v2\",\"commands\":[\"ping\",\"get_status\",\"set_mode\",\"set_blackout\",\"take_photo\",\"dump_logs\",\"set_battery_mv\",\"set_auto_photo\",\"get_photo\",\"arm_camera\"]}");
}

void setup() {

  // Set desired inactive levels before switching GPIOs to OUTPUT.

  digitalWrite(RELAY_OBC, LOW);

  pinMode(RELAY_OBC, OUTPUT);

  digitalWrite(RELAY_CAMERA, HIGH);

  pinMode(RELAY_CAMERA, OUTPUT);

  cameraArmed = false;

  digitalWrite(LED_STATION_GPIO, LOW);
  pinMode(LED_STATION_GPIO, OUTPUT);
  digitalWrite(LED_CAMERA_GPIO, LOW);
  pinMode(LED_CAMERA_GPIO, OUTPUT);
  syncCameraLed();

  Serial.begin(HOST_SERIAL_BAUD);

  delay(300);
  setupBuzzer();

  twai_general_config_t general = TWAI_GENERAL_CONFIG_DEFAULT(CAN_TX_GPIO, CAN_RX_GPIO, TWAI_MODE_NORMAL);

  general.rx_queue_len = 128;

  general.tx_queue_len = 16;

  twai_timing_config_t timing = TWAI_TIMING_CONFIG_500KBITS();

  twai_filter_config_t filter = TWAI_FILTER_CONFIG_ACCEPT_ALL();

  if (twai_driver_install(&general, &timing, &filter) != ESP_OK) {

    emitError("can", "driver_install_failed"); return;

  }

  if (twai_start() != ESP_OK) {

    emitError("can", "twai_start_failed");

    twai_driver_uninstall(); return;

  }

  canReady = true;

  emitCapabilities();

  Serial.println("{\"type\":\"relay\",\"name\":\"camera\",\"on\":false,\"armed\":false,\"source\":\"gpio_commanded\"}");

  Serial.printf("{\"type\":\"ready\",\"can_bitrate\":500000,\"usb_baud\":%lu,\"obc_relay_on\":true,\"camera_relay_on\":false,\"station_heartbeat_ms\":1000,\"station_timeout_ms\":4000,\"led_station_gpio\":18,\"led_camera_gpio\":5,\"buzzer_gpio\":2}\n", (unsigned long)HOST_SERIAL_BAUD);

}

void loop() {

  readHostCommands();

  if (canReady) {

    twai_message_t msg = {};

    unsigned processed = 0;

    while (processed < 64U && twai_receive(&msg, 0) == ESP_OK) {

      handleCAN(msg);

      ++processed;

    }

  }

  const uint32_t now = millis();
  static uint32_t lastCapabilitiesMs = 0;
  if (canReady && now - lastCapabilitiesMs >= 2000UL) {
    lastCapabilitiesMs = now;
    emitCapabilities();
  }

  pollPendingTimeouts(now);

  pollStationConnection(now);
  syncCameraLed();
  updateBuzzer(now);

  emitCanDiag(now);

  delay(1);

}
