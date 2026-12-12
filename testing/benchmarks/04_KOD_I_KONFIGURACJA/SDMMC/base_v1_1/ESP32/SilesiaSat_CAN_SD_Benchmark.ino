/*
 * SilesiaSat1 - odbiornik pomiarowy / mostek sterujacy CAN <-> USB
 * ESP32-WROOM-32 + SN65HVD230 (KAmod CAN)
 * TWAI TX=GPIO17, RX=GPIO16, bitrate configurable in setup()
 * Przekazniki active-low: kamera GPIO14 OFF, OBC GPIO27 ON.
 *
 * USB SERIAL 115200 (kazda komenda zakonczona \n):
 *   PING
 *   CLEAR
 *   SET,<phase>,<rate_fps>    rate: 0 / 1..10000 / 4294967295(MAX)
 * Odpowiedzi: READY / PONG / CLEARED / ACK,phase,rate / SEND_ERROR
 * Pomiary: SAMPLE,ms,phase,rate,fps,total,missing,bad,order,resets,
 *                   rxmiss,overrun,buserr,rxerr,txerr,hb_age,hb_gap,hb_max_gap,
 *                   hb_count,hello_count,state
 */
#include <Arduino.h>
#include <driver/twai.h>
#include <cstring>
#include <cstdio>
#include <cstdint>

#define RELAY_CAMERA 14
#define RELAY_OBC 27
#define ID_HEARTBEAT 0x100U
#define ID_HELLO 0x123U
#define ID_ACK 0x124U
#define ID_COMMAND 0x400U
#define ID_REPLY 0x401U
#define ID_STRESS 0x500U
#define ID_SD_CMD 0x410U
#define ID_SD_ACK 0x411U
#define ID_SD_RATE 0x412U
#define ID_SD_TIMES 0x413U
#define ID_SD_ERRS 0x414U

static bool canReady = false;
static char serialLine[72];
static size_t serialPos = 0;
static uint16_t sdRunId = 0;
struct SdSample {
    uint8_t seq=0, phase=0, flags=0, fr=0, got=0;
    uint16_t ops=0, maxms=0, errors=0, verify=0, windowms=1000;
    uint32_t bytes=0;
} sdSample;
static uint16_t read16(const uint8_t *p) {
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}
static void write16(uint8_t *p,uint16_t v){p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);}
static uint8_t activePhase = 255U;
static uint32_t activeRate = 0U;

static uint32_t framesInterval = 0;
static uint32_t framesTotal = 0;
static uint32_t missingTotal = 0;
static uint32_t badTotal = 0;
static uint32_t orderTotal = 0;
static uint32_t resetSuspectTotal = 0;
static uint32_t expectedSequence = 0;
static bool expectedReady = false;

static uint32_t hbTotal = 0;
static uint32_t helloTotal = 0;
static bool haveHeartbeat = false;
static uint32_t lastHeartbeatMs = 0;
static uint32_t lastHeartbeatGapMs = 0;
static uint32_t maxHeartbeatGapMs = 0;
static uint32_t lastUptime = 0;
static uint32_t lastReportMs = 0;

static uint32_t read32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void write32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static void clearStats()
{
    framesInterval = framesTotal = missingTotal = badTotal = 0;
    orderTotal = resetSuspectTotal = 0;
    expectedReady = false;
    hbTotal = helloTotal = 0;
    haveHeartbeat = false;
    lastHeartbeatMs = lastHeartbeatGapMs = maxHeartbeatGapMs = lastUptime = 0;
    lastReportMs = millis();
}

static void sendPhaseCommand(uint8_t phase, uint32_t fps)
{
    if (!canReady)
    {
        Serial.println("SEND_ERROR,TWAI_NOT_READY");
        return;
    }
    twai_message_t msg = {};
    msg.identifier = ID_COMMAND;
    msg.data_length_code = 8;
    msg.data[0] = 0xB1U;
    msg.data[1] = phase;
    write32(msg.data + 2, fps);
    msg.data[6] = 0xA5U;
    msg.data[7] = 0x5AU;
    esp_err_t result = twai_transmit(&msg, pdMS_TO_TICKS(20));
    if (result != ESP_OK)
        Serial.printf("SEND_ERROR,%d\n", (int)result);
}

static void sendSdCommand(uint8_t cmd, uint16_t length, uint16_t run)
{
    if (!canReady) { Serial.println("SEND_ERROR,TWAI_NOT_READY"); return; }
    twai_message_t msg = {};
    msg.identifier=ID_SD_CMD;
    msg.data_length_code=8;
    msg.data[0]=0xD5U;msg.data[1]=cmd;
    write16(msg.data+2,length);write16(msg.data+4,run);
    msg.data[6]=0xA5U;msg.data[7]=0x5AU;
    esp_err_t err=twai_transmit(&msg,pdMS_TO_TICKS(50));
    if (err!=ESP_OK) Serial.printf("SEND_ERROR,SD,%d\n", (int)err);
}

static void parseSerialCommand(char *line)
{
    if (strcmp(line, "PING") == 0)
    {
        Serial.println("PONG");
    }
    else if (strcmp(line, "CLEAR") == 0)
    {
        clearStats();
        Serial.println("CLEARED");
    }
    else if (strncmp(line,"SDSTART,",8)==0)
    {
        unsigned int duration=0, run=0;
        char extra=0;
        if (sscanf(line+8,"%u,%u%c",&duration,&run,&extra)==2 &&
            duration>=30 && duration<=3600 && duration%5==0 && run<=65535) {
            sdRunId=(uint16_t)run;
            sendSdCommand(1U,(uint16_t)duration,sdRunId);
        } else Serial.println("COMMAND_ERROR,SDSTART");
    }
    else if (strcmp(line,"SDSTOP")==0)
    {
        sendSdCommand(2U,0,sdRunId);
    }
    else
    {
        unsigned int p = 0;
        unsigned long rate = 0;
        char extra = 0;
        if (sscanf(line, "SET,%u,%lu%c", &p, &rate, &extra) == 2 &&
            p <= 254U && (rate <= 10000UL || rate == 0xFFFFFFFFUL))
        {
            sendPhaseCommand((uint8_t)p, (uint32_t)rate);
        }
        else
        {
            Serial.println("COMMAND_ERROR");
        }
    }
}

static void readSerialCommands()
{
    while (Serial.available() > 0)
    {
        char c = (char)Serial.read();
        if (c == '\r') continue;
        if (c == '\n')
        {
            serialLine[serialPos] = '\0';
            if (serialPos > 0) parseSerialCommand(serialLine);
            serialPos = 0;
        }
        else if (serialPos + 1 < sizeof(serialLine))
        {
            serialLine[serialPos++] = c;
        }
        else
        {
            serialPos = 0;
            Serial.println("COMMAND_ERROR,LINE_TOO_LONG");
        }
    }
}

static void handleStress(const twai_message_t &msg)
{
    framesInterval++;
    framesTotal++;
    uint32_t seq = read32(msg.data);
    uint32_t inv = read32(msg.data + 4);
    if (inv != ~seq) badTotal++;

    if (!expectedReady)
    {
        expectedSequence = seq + 1U;
        expectedReady = true;
    }
    else if (seq == expectedSequence)
    {
        expectedSequence++;
    }
    else if (seq > expectedSequence)
    {
        missingTotal += seq - expectedSequence;
        expectedSequence = seq + 1U;
    }
    else if (seq <= 8U && expectedSequence > 1024U)
    {
        /* Heurystyka resetu nadajnika; weryfikowac z uptime HEARTBEAT. */
        resetSuspectTotal++;
        Serial.printf("EVENT,SEQ_REWIND,%lu,%lu\n",
                      (unsigned long)expectedSequence, (unsigned long)seq);
        expectedSequence = seq + 1U;
    }
    else
    {
        orderTotal++;
    }
}

static void handleSdFrame(const twai_message_t &msg)
{
    const uint8_t *d=msg.data;
    if (msg.identifier==ID_SD_ACK && d[0]==0xD5U) {
        Serial.printf("SDACK,%u,%u,%u,%u,%u\n",
            (unsigned)d[1],(unsigned)d[2],(unsigned)d[3],
            (unsigned)read16(d+4),(unsigned)read16(d+6));
        return;
    }
    if (msg.identifier<ID_SD_RATE || msg.identifier>ID_SD_ERRS || d[0]!=0xD5U) return;
    if (sdSample.got==0 || sdSample.seq!=d[1]) {
        sdSample=SdSample();
        sdSample.seq=d[1];
    }
    if (msg.identifier==ID_SD_RATE) {
        sdSample.phase=d[2];sdSample.flags=d[3];
        sdSample.bytes=read32(d+4);sdSample.got |= 1;
    } else if (msg.identifier==ID_SD_TIMES) {
        sdSample.fr=d[2];sdSample.maxms=read16(d+4);
        sdSample.ops=read16(d+6);sdSample.got |= 2;
    } else {
        sdSample.errors=read16(d+2);sdSample.verify=read16(d+4);
        sdSample.windowms=read16(d+6);
        sdSample.got |= 4;
    }
    if (sdSample.got==7) {
        int32_t hbAge=haveHeartbeat ? (int32_t)(millis()-lastHeartbeatMs) : -1;
        Serial.printf("SDSTAT,%lu,%u,%u,%u,%lu,%u,%u,%u,%u,%u,%u,%ld\n",
            (unsigned long)millis(),(unsigned)sdSample.seq,(unsigned)sdSample.phase,
            (unsigned)sdSample.flags,(unsigned long)sdSample.bytes,
            (unsigned)sdSample.windowms,(unsigned)sdSample.ops,(unsigned)sdSample.maxms,(unsigned)sdSample.fr,
            (unsigned)sdSample.errors,(unsigned)sdSample.verify,(long)hbAge);
        sdSample.got=0;
    }
}

static void handleMessage(const twai_message_t &msg)
{
    if (msg.extd || msg.rtr) return;
    if ((msg.identifier>=ID_SD_ACK && msg.identifier<=ID_SD_ERRS) &&
        msg.data_length_code==8) {
        handleSdFrame(msg);
        return;
    }

    if (msg.identifier == ID_REPLY && msg.data_length_code == 8 &&
        msg.data[0] == 0xB1U &&
        (msg.data[6] == 0xACU || msg.data[6] == 0xADU) &&
        msg.data[7] == 0x4BU)
    {
        uint8_t newPhase = msg.data[1];
        uint32_t newRate = read32(msg.data + 2);
        bool timedOut = (msg.data[6] == 0xADU);
        if (newPhase != activePhase || newRate != activeRate)
        {
            Serial.printf("EVENT,PHASE_CHANGE,%u,%u,%lu\n",
                          (unsigned)activePhase, (unsigned)newPhase,
                          (unsigned long)newRate);
            activePhase = newPhase;
            activeRate = newRate;
            expectedReady = true;
            expectedSequence = 0;
        }
        if (timedOut)
        {
            Serial.println("EVENT,OBC_COMMAND_TIMEOUT");
        }
        else
        {
            Serial.printf("ACK,%u,%lu\n", (unsigned)newPhase,
                          (unsigned long)newRate);
        }
    }
    else if (msg.identifier == ID_STRESS && msg.data_length_code == 8)
    {
        handleStress(msg);
    }
    else if (msg.identifier == ID_HEARTBEAT && msg.data_length_code == 8)
    {
        uint32_t uptime = read32(msg.data + 2);
        if (haveHeartbeat && uptime < lastUptime)
        {
            Serial.printf("EVENT,UPTIME_REWIND,%lu,%lu\n",
                          (unsigned long)lastUptime, (unsigned long)uptime);
        }
        if (haveHeartbeat)
        {
            lastHeartbeatGapMs = millis() - lastHeartbeatMs;
            if (lastHeartbeatGapMs > maxHeartbeatGapMs)
                maxHeartbeatGapMs = lastHeartbeatGapMs;
        }
        lastUptime = uptime;
        lastHeartbeatMs = millis();
        haveHeartbeat = true;
        hbTotal++;
    }
    else if (msg.identifier == ID_HELLO && msg.data_length_code == 6 &&
             memcmp(msg.data, "HELLO!", 6) == 0)
    {
        helloTotal++;
        twai_message_t ack = {};
        ack.identifier = ID_ACK;
        ack.data_length_code = 3;
        ack.data[0] = 'A'; ack.data[1] = 'C'; ack.data[2] = 'K';
        twai_transmit(&ack, 0);
    }
}

static void reportSample()
{
    uint32_t now = millis();
    uint32_t dt = now - lastReportMs;
    if (dt < 1000U) return;

    twai_status_info_t status = {};
    if (twai_get_status_info(&status) != ESP_OK) return;
    float fps = (framesInterval * 1000.0f) / dt;
    int32_t hbAgeMs = haveHeartbeat ? (int32_t)(now - lastHeartbeatMs) : -1;

    Serial.printf(
        "SAMPLE,%lu,%u,%lu,%.2f,%lu,%lu,%lu,%lu,%lu,"
        "%lu,%lu,%lu,%lu,%lu,%ld,%lu,%lu,%lu,%lu,%d\n",
        (unsigned long)now,
        (unsigned)activePhase,
        (unsigned long)activeRate,
        fps,
        (unsigned long)framesTotal,
        (unsigned long)missingTotal,
        (unsigned long)badTotal,
        (unsigned long)orderTotal,
        (unsigned long)resetSuspectTotal,
        (unsigned long)status.rx_missed_count,
        (unsigned long)status.rx_overrun_count,
        (unsigned long)status.bus_error_count,
        (unsigned long)status.rx_error_counter,
        (unsigned long)status.tx_error_counter,
        (long)hbAgeMs,
        (unsigned long)lastHeartbeatGapMs,
        (unsigned long)maxHeartbeatGapMs,
        (unsigned long)hbTotal,
        (unsigned long)helloTotal,
        (int)status.state
    );
    framesInterval = 0;
    lastReportMs = now;
}

void setup()
{
    digitalWrite(RELAY_CAMERA, HIGH);  // kamera OFF
    pinMode(RELAY_CAMERA, OUTPUT);
    digitalWrite(RELAY_OBC, LOW);      // OBC ON
    pinMode(RELAY_OBC, OUTPUT);

    Serial.begin(115200);
    twai_general_config_t general = TWAI_GENERAL_CONFIG_DEFAULT(
        GPIO_NUM_17, GPIO_NUM_16, TWAI_MODE_NORMAL);
    general.rx_queue_len = 512;
    general.tx_queue_len = 10;
    twai_timing_config_t timing = TWAI_TIMING_CONFIG_500KBITS();
    twai_filter_config_t filter = TWAI_FILTER_CONFIG_ACCEPT_ALL();

    if (twai_driver_install(&general, &timing, &filter) != ESP_OK ||
        twai_start() != ESP_OK)
    {
        Serial.println("ERROR,TWAI_INIT");
        return;
    }
    canReady = true;
    clearStats();
    Serial.println("READY,BENCH,SD,1");
}

void loop()
{
    readSerialCommands();
    if (!canReady) { delay(1000); return; }

    twai_message_t msg = {};
    unsigned processed = 0;
    while (processed < 192 && twai_receive(&msg, 0) == ESP_OK)
    {
        handleMessage(msg);
        processed++;
    }
    reportSample();
    if (processed == 0) delay(1);
}
