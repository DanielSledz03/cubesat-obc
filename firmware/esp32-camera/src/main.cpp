#include <Arduino.h>
#include <esp_camera.h>
#include <cstring>

// Dedicated link already routed on the OBC PCB through U1:
// STM32 PA9 TX -> ESP GPIO2 RX; ESP GPIO1 TX -> STM32 PA10 RX.
// Programming/debug uses separate UART0 GPIO43 TX / GPIO44 RX on J2.
HardwareSerial obc(1);
constexpr uint32_t BAUD = 115200;
constexpr size_t CHUNK_SIZE = 512;
constexpr uint32_t ACK_TIMEOUT_MS = 5000;
constexpr size_t MAX_JPEG_SIZE = 512 * 1024;
esp_err_t cameraResult = ESP_FAIL;
uint32_t nextImageId = 0;

static uint32_t crc32(const uint8_t *data, size_t size) {
  uint32_t crc = 0xFFFFFFFFU;
  for (size_t i = 0; i < size; ++i) {
    crc ^= data[i];
    for (unsigned bit = 0; bit < 8; ++bit)
      crc = (crc >> 1) ^ ((crc & 1U) ? 0xEDB88320U : 0U);
  }
  return crc ^ 0xFFFFFFFFU;
}

// Bounded command parser. An overlong line is discarded through LF.
struct LineReader {
  char buffer[80]{};
  size_t used = 0;
  bool overflow = false;
  uint32_t lastByte = 0;

  void reset() { used = 0; overflow = false; }

  bool poll() {
    if ((used || overflow) && uint32_t(millis() - lastByte) > 2000U)
      reset();
    while (obc.available()) {
      int ch = obc.read();
      lastByte = millis();
      if (ch == '\n') {
        if (overflow) { reset(); continue; }
        buffer[used] = '\0';
        used = 0;
        return true;
      }
      if (ch == '\r') continue;
      if (used < sizeof(buffer) - 1 && !overflow)
        buffer[used++] = static_cast<char>(ch);
      else
        overflow = true;
    }
    return false;
  }
} command;

static void reportError(uint32_t id, const char *reason) {
  obc.printf("ERR %lu %s\n", static_cast<unsigned long>(id), reason);
  Serial.printf("ERR %lu %s\n", static_cast<unsigned long>(id), reason);
}

static bool waitFor(const char *expected, uint32_t id) {
  const uint32_t started = millis();
  Serial.printf("[UART] image=%lu waiting='%s' timeout=%lu ms\n",
                static_cast<unsigned long>(id), expected,
                static_cast<unsigned long>(ACK_TIMEOUT_MS));
  while (uint32_t(millis() - started) < ACK_TIMEOUT_MS) {
    if (command.poll()) {
      if (strcmp(command.buffer, expected) == 0) {
        Serial.printf("[UART] image=%lu ack in %lu ms: %s\n",
                      static_cast<unsigned long>(id),
                      static_cast<unsigned long>(millis() - started), command.buffer);
        return true;
      }
      if (strcmp(command.buffer, "ABORT") == 0) {
        reportError(id, "ABORTED");
        return false;
      }
      // Any unexpected command aborts; no duplicated or unpaced chunks.
      Serial.printf("[UART] image=%lu expected='%s' received='%s'\n",
                    static_cast<unsigned long>(id), expected, command.buffer);
      reportError(id, "EXPECTED_ACK");
      return false;
    }
    delay(1);
  }
  command.reset();
  Serial.printf("[UART] image=%lu timeout waiting='%s'\n",
                static_cast<unsigned long>(id), expected);
  reportError(id, "ACK_TIMEOUT");
  return false;
}

static esp_err_t initCamera() {
  pinMode(6, OUTPUT);
  digitalWrite(6, LOW);
  pinMode(15, OUTPUT);
  digitalWrite(15, HIGH);
  delay(50);
  camera_config_t config{};
  config.pin_reset = 6;
  config.pin_pwdn = 15;
  config.pin_xclk = 18;
  config.pin_sccb_sda = 4;
  config.pin_sccb_scl = 5;
  config.pin_d0 = 10;
  config.pin_d1 = 12;
  config.pin_d2 = 13;
  config.pin_d3 = 11;
  config.pin_d4 = 9;
  config.pin_d5 = 19;
  config.pin_d6 = 8;
  config.pin_d7 = 17;
  config.pin_vsync = 7;
  config.pin_href = 16;
  config.pin_pclk = 20;
  config.xclk_freq_hz = 20000000;
  config.ledc_timer = LEDC_TIMER_0;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = psramFound() ? FRAMESIZE_VGA : FRAMESIZE_QVGA;
  config.jpeg_quality = 15;
  config.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  config.fb_count = 1;
  config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  return esp_camera_init(&config);
}

static void sendPhoto() {
  const uint32_t id = ++nextImageId;
  Serial.printf("[CAPTURE] image=%lu request\n", static_cast<unsigned long>(id));
  if (cameraResult != ESP_OK) {
    reportError(id, "CAMERA_INIT");
    return;
  }

  // Discard the previously queued frame. The following frame is acquired
  // after the request, rather than sending the old waiting image.
  camera_fb_t *stale = esp_camera_fb_get();
  if (!stale) { reportError(id, "CAPTURE"); return; }
  esp_camera_fb_return(stale);
  const uint32_t captureStartedUs = micros();
  camera_fb_t *frame = esp_camera_fb_get();
  const uint32_t captureFinishedUs = micros();
  if (!frame) { reportError(id, "CAPTURE"); return; }
  struct FrameGuard {
    camera_fb_t *frame;
    ~FrameGuard() { esp_camera_fb_return(frame); }
  } guard{frame};

  if (frame->format != PIXFORMAT_JPEG || frame->len < 4 ||
      frame->buf[0] != 0xFF || frame->buf[1] != 0xD8) {
    reportError(id, "NOT_JPEG");
    return;
  }
  if (frame->len > MAX_JPEG_SIZE) {
    reportError(id, "TOO_LARGE");
    return;
  }
  const uint32_t imageCrc = crc32(frame->buf, frame->len);
  Serial.printf("[CAPTURE] image=%lu jpeg=%u bytes %ux%u crc=%08lX capture=%lu us\n",
                static_cast<unsigned long>(id), static_cast<unsigned>(frame->len),
                static_cast<unsigned>(frame->width), static_cast<unsigned>(frame->height),
                static_cast<unsigned long>(imageCrc),
                static_cast<unsigned long>(captureFinishedUs - captureStartedUs));
  const uint32_t uartStartedUs = micros();
  obc.printf("PHOTO %lu %u %08lX %u %u\n",
             static_cast<unsigned long>(id), static_cast<unsigned>(frame->len),
             static_cast<unsigned long>(imageCrc),
             static_cast<unsigned>(frame->width), static_cast<unsigned>(frame->height));
  char expected[80];
  snprintf(expected, sizeof(expected), "READY %lu", static_cast<unsigned long>(id));
  if (!waitFor(expected, id)) return;

  uint32_t sequence = 0;
  for (size_t offset = 0; offset < frame->len; offset += CHUNK_SIZE, ++sequence) {
    const size_t length = min(CHUNK_SIZE, frame->len - offset);
    obc.printf("DATA %lu %lu %u %08lX\n",
               static_cast<unsigned long>(id), static_cast<unsigned long>(sequence),
               static_cast<unsigned>(length),
               static_cast<unsigned long>(crc32(frame->buf + offset, length)));
    // Exactly length raw bytes follow. There is NO extra separator after them.
    if (obc.write(frame->buf + offset, length) != length) {
      // Incomplete binary payload: do not append text into the missing bytes.
      Serial.println("Short UART write; receiver must time out and resync");
      command.reset();
      return;
    }
    obc.flush();
    snprintf(expected, sizeof(expected), "ACK %lu %lu",
             static_cast<unsigned long>(id), static_cast<unsigned long>(sequence));
    if (!waitFor(expected, id)) return;
  }
  const uint32_t uartFinishedUs = micros();
  // Optional performance line; compatible STM32 receivers may log it.
  obc.printf("PERF %lu %lu %lu\n", static_cast<unsigned long>(id),
             static_cast<unsigned long>(captureFinishedUs - captureStartedUs),
             static_cast<unsigned long>(uartFinishedUs - uartStartedUs));
  obc.flush();
  obc.printf("END %lu\n", static_cast<unsigned long>(id));
  Serial.printf("[DONE] image=%lu sent=%u bytes blocks=%lu uart=%lu us\n",
                static_cast<unsigned long>(id), static_cast<unsigned>(frame->len),
                static_cast<unsigned long>(sequence),
                static_cast<unsigned long>(uartFinishedUs - uartStartedUs));
}

void setup() {
  Serial.begin(BAUD); // UART0 / programming connector, debug messages only.
  obc.setRxBufferSize(1024);
  obc.begin(BAUD, SERIAL_8N1, 2, 1);
  cameraResult = initCamera();
  Serial.printf("Camera UART firmware: %s (0x%X), PSRAM=%s\n",
                esp_err_to_name(cameraResult), cameraResult,
                psramFound() ? "YES" : "NO");
  // No unsolicited text on the OBC link. STM32 may send PING to query status.
}

void loop() {
  if (command.poll()) {
    if (strcmp(command.buffer, "PING") == 0) {
      Serial.println("[UART] PING");
      obc.printf("PONG %s 0x%X\n", cameraResult == ESP_OK ? "OK" : "CAMERA_ERROR",
                 cameraResult);
    } else if (strcmp(command.buffer, "SNAP") == 0) {
      Serial.println("[UART] SNAP");
      sendPhoto();
    } else if (strcmp(command.buffer, "ABORT") == 0) {
      obc.println("IDLE");
    } else if (command.buffer[0] != '\0') {
      reportError(0, "UNKNOWN_COMMAND");
    }
  }
  delay(1);
}
