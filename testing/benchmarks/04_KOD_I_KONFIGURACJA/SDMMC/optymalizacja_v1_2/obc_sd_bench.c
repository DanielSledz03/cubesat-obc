/*
 * SilesiaSat1 OBC - 15-minute microSD file benchmark, STM32L452 SDMMC1 + FatFs.
 * Five equal phases: SEQ_WRITE / SEQ_READ+VERIFY / SMALL_FILES / MIXED / VERIFY.
 * Per loop: at most one 4096-byte data op or one small file op.
 * Operates only in 0:/SDBENCH. Does not format the card or access raw user sectors.
 * FatFs is single-threaded and must not be used concurrently elsewhere.
 */
#include "obc_sd_bench.h"
#include "ff.h"
#include <stdio.h>
#include <string.h>
#include <stdint.h>

/* Hot path only: retain Debug build/debug symbols for the rest of the OBC.
 * FatFs, HAL, CAN and clock settings are unchanged. GNU ARM GCC supports
 * per-function optimization, even when the project is built with -O0.
 */
#if defined(__GNUC__)
#define SD_BENCH_FAST __attribute__((optimize("O2")))
#else
#define SD_BENCH_FAST
#endif

#define SD_MAGIC     0xD5U
#define SD_START     1U
#define SD_STOP      2U
#define CHUNK        4096U
#define SMALL_BYTES  512U
#define SMALL_COUNT  128U
#define FILE_LIMIT   (64UL * 1024UL * 1024UL)
#define MIN_FREE     (80ULL * 1024ULL * 1024ULL)
#define SD_DIR       "0:/SDBENCH"
#define SD_LARGE     "0:/SDBENCH/LARGE.BIN"
#define SYNC_EVERY   128U

/* state=0 IDLE; 1 RUN; 2 DONE; 3 ERROR; 4 STOPPED */
static SD_HandleTypeDef *sdHandle;
static CAN_HandleTypeDef *canHandle;
static FATFS fs;
static FIL file;
static uint8_t fileOpen;
static uint8_t mounted;
static uint8_t state;
static uint8_t phase;
static uint16_t runId;
static uint16_t durationSec;
static uint32_t startedMs;
static uint32_t reportMs;
static uint32_t pos;
static uint32_t largeSize;
static uint32_t mixedIndex;
static uint32_t writesSinceSync;
static uint16_t smallIndex;
static uint8_t smallStage;
static uint16_t errorsTotal;
static uint16_t integrityTotal;
static uint8_t lastFresult;
static uint32_t bytesWindow;
static uint16_t opsWindow;
static uint16_t maxLatencyWindow;
static uint8_t sampleSeq;
static uint8_t samplePending;
static uint8_t terminalReportPending;
static uint8_t samplePart;
static uint8_t sampleFlags;
static uint8_t samplePhase;
static uint8_t sampleFresult;
static uint32_t sampleBytes;
static uint16_t sampleOps, sampleLatency, sampleErrors, sampleIntegrity, sampleWindowMs;
static uint8_t ackPending;
static uint8_t ackCmd, ackStatus;
static uint8_t pendingCmd;
static uint16_t pendingDuration, pendingRunId;
static uint32_t buf[CHUNK / sizeof(uint32_t)];

static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static void put32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24);
}
static uint16_t get16(const uint8_t *p) { return (uint16_t)p[0] | ((uint16_t)p[1] << 8); }

/* Pattern depends on absolute file byte offset, not on write attempt/order. */
static SD_BENCH_FAST uint8_t pattern(uint32_t offset)
{
    uint32_t x = offset ^ 0xA3B1C2D3UL;
    x ^= x >> 13; x *= 0x85EBCA6BUL; x ^= x >> 16;
    return (uint8_t)x;
}
static SD_BENCH_FAST void fill(uint32_t at, uint32_t count)
{
    uint8_t *p = (uint8_t *)buf;
    for (uint32_t i = 0; i < count; i++) p[i] = pattern(at + i);
}
static SD_BENCH_FAST uint32_t mismatch(uint32_t at, uint32_t count)
{
    const uint8_t *p = (const uint8_t *)buf;
    uint32_t n = 0;
    for (uint32_t i = 0; i < count; i++) if (p[i] != pattern(at + i)) n++;
    return n;
}
static void account(uint32_t started, uint32_t nbytes)
{
    uint32_t elapsed = HAL_GetTick() - started;
    if (elapsed > 65535U) elapsed = 65535U;
    if (elapsed > maxLatencyWindow) maxLatencyWindow = (uint16_t)elapsed;
    bytesWindow += nbytes;
    if (opsWindow < 65535U) opsWindow++;
}
static void add_integrity(uint32_t count)
{
    if (count > (uint32_t)(65535U - integrityTotal)) integrityTotal = 65535U;
    else integrityTotal += (uint16_t)count;
}
static void fail(FRESULT fr)
{
    lastFresult = (uint8_t)fr;
    if (errorsTotal != 65535U) errorsTotal++;
    state = 3U;
    terminalReportPending = 1U;
    if (fileOpen) { (void)f_close(&file); fileOpen = 0U; }
}
static void close_file(void)
{
    if (fileOpen) {
        FRESULT fr = f_close(&file);
        fileOpen = 0U;
        if (fr != FR_OK) fail(fr);
    }
}
static uint8_t open_file(const char *name, BYTE flags)
{
    FRESULT fr = f_open(&file, name, flags);
    if (fr != FR_OK) { fail(fr); return 0U; }
    fileOpen = 1U;
    return 1U;
}
static void small_name(char *dst, size_t size)
{
    (void)snprintf(dst, size, SD_DIR "/S%03u.BIN", (unsigned)smallIndex);
}
static void enter_phase(uint8_t next)
{
    close_file();
    if (state != 1U) return;
    phase = next;
    pos = 0U;
    writesSinceSync = 0U;
    if (phase == 1U) {
        largeSize = 0U;
        (void)open_file(SD_LARGE, FA_WRITE | FA_CREATE_ALWAYS);
    } else if (phase == 2U || phase == 5U) {
        if (largeSize < CHUNK) { fail(FR_INT_ERR); return; }
        (void)open_file(SD_LARGE, FA_READ);
    } else if (phase == 3U) {
        smallIndex = 0U;
        smallStage = 0U;
    } else if (phase == 4U) {
        mixedIndex = 0U;
        (void)open_file(SD_LARGE, FA_READ | FA_WRITE);
    }
}
static void do_write(void)
{
    if (pos + CHUNK > FILE_LIMIT) {
        FRESULT fr = f_lseek(&file, 0);
        if (fr != FR_OK) { fail(fr); return; }
        pos = 0U;
    }
    /* Include data-pattern preparation in whole-operation latency. */
    uint32_t t = HAL_GetTick();
    fill(pos, CHUNK);
    UINT bw = 0U;
    FRESULT fr = f_write(&file, buf, CHUNK, &bw);
    account(t, bw);
    if (fr != FR_OK || bw != CHUNK) { fail(fr == FR_OK ? FR_DISK_ERR : fr); return; }
    pos += CHUNK;
    if (pos > largeSize) largeSize = pos;
    if (++writesSinceSync >= SYNC_EVERY) {
        t = HAL_GetTick();
        fr = f_sync(&file);
        account(t, 0U);
        if (fr != FR_OK) { fail(fr); return; }
        writesSinceSync = 0U;
    }
}
static void do_read(uint8_t verify)
{
    if (pos + CHUNK > largeSize) {
        FRESULT fr = f_lseek(&file, 0U);
        if (fr != FR_OK) { fail(fr); return; }
        pos = 0U;
    }
    UINT br = 0U;
    uint32_t t = HAL_GetTick();
    FRESULT fr = f_read(&file, buf, CHUNK, &br);
    if (fr != FR_OK || br != CHUNK) {
        account(t, br);
        fail(fr == FR_OK ? FR_DISK_ERR : fr);
        return;
    }
    if (verify) add_integrity(mismatch(pos, CHUNK));
    account(t, br); /* Includes data-integrity verification work. */
    pos += CHUNK;
}
static void do_small(void)
{
    char name[32];
    small_name(name, sizeof(name));
    uint32_t t = HAL_GetTick();
    FRESULT fr;
    UINT n = 0U;
    if (smallStage == 0U) {
        fr = f_open(&file, name, FA_CREATE_ALWAYS | FA_WRITE);
        if (fr != FR_OK) { fail(fr); return; }
        fileOpen = 1U;
        fill((uint32_t)smallIndex * SMALL_BYTES, SMALL_BYTES);
        fr = f_write(&file, buf, SMALL_BYTES, &n);
        if (fr != FR_OK || n != SMALL_BYTES) { fail(fr == FR_OK ? FR_DISK_ERR : fr); return; }
        close_file();
        if (state != 1U) return;
        account(t, n);
    } else if (smallStage == 1U) {
        fr = f_open(&file, name, FA_READ);
        if (fr != FR_OK) { fail(fr); return; }
        fileOpen = 1U;
        fr = f_read(&file, buf, SMALL_BYTES, &n);
        if (fr != FR_OK || n != SMALL_BYTES) { fail(fr == FR_OK ? FR_DISK_ERR : fr); return; }
        add_integrity(mismatch((uint32_t)smallIndex * SMALL_BYTES, n));
        close_file();
        if (state != 1U) return;
        account(t, n);
    } else {
        fr = f_unlink(name);
        if (fr != FR_OK) { fail(fr); return; }
        account(t, 0U);
    }
    smallIndex++;
    if (smallIndex == SMALL_COUNT) {
        smallIndex = 0U;
        smallStage = (uint8_t)((smallStage + 1U) % 3U);
    }
}
static void do_mixed(void)
{
    uint32_t nblocks = largeSize / CHUNK;
    if (nblocks == 0U) { fail(FR_INT_ERR); return; }
    uint32_t block = (mixedIndex * 1664525UL + 1013904223UL) % nblocks;
    uint32_t at = block * CHUNK;
    uint32_t t = HAL_GetTick();
    FRESULT fr = f_lseek(&file, at);
    if (fr != FR_OK) { fail(fr); return; }
    UINT n = 0U;
    if ((mixedIndex & 1U) == 0U) {
        fill(at, CHUNK);
        fr = f_write(&file, buf, CHUNK, &n);
        if (fr != FR_OK || n != CHUNK) { fail(fr == FR_OK ? FR_DISK_ERR : fr); return; }
        if (++writesSinceSync >= 32U) {
            fr = f_sync(&file);
            if (fr != FR_OK) { fail(fr); return; }
            writesSinceSync = 0U;
        }
    } else {
        fr = f_read(&file, buf, CHUNK, &n);
        if (fr != FR_OK || n != CHUNK) { fail(fr == FR_OK ? FR_DISK_ERR : fr); return; }
        add_integrity(mismatch(at, n));
    }
    account(t, n);
    mixedIndex++;
}
static HAL_StatusTypeDef tx(uint32_t id, const uint8_t data[8])
{
    CAN_TxHeaderTypeDef h = {0};
    uint32_t mb;
    if (canHandle == NULL || HAL_CAN_GetTxMailboxesFreeLevel(canHandle) == 0U) return HAL_BUSY;
    h.StdId = id;
    h.IDE = CAN_ID_STD;
    h.RTR = CAN_RTR_DATA;
    h.DLC = 8U;
    h.TransmitGlobalTime = DISABLE;
    return HAL_CAN_AddTxMessage(canHandle, &h, (uint8_t *)data, &mb);
}
static void send_ack(void)
{
    if (!ackPending) return;
    uint8_t d[8] = {SD_MAGIC, ackCmd, ackStatus, phase, 0,0,0,0};
    put16(d + 4, runId);
    put16(d + 6, durationSec);
    if (tx(OBC_SD_ID_ACK, d) == HAL_OK) ackPending = 0U;
}
static uint8_t flags(void)
{
    return (uint8_t)((state == 1U ? 1U : 0U) |
                     (state == 2U ? 2U : 0U) |
                     (state == 3U ? 4U : 0U) |
                     (mounted ? 8U : 0U) |
                     (integrityTotal ? 16U : 0U) |
                     (state == 4U ? 32U : 0U));
}
static void snapshot(void)
{
    if (samplePending) return;
    sampleSeq++;
    samplePhase = phase;
    sampleFlags = flags();
    sampleBytes = bytesWindow;
    sampleOps = opsWindow;
    sampleLatency = maxLatencyWindow;
    sampleErrors = errorsTotal;
    sampleIntegrity = integrityTotal;
    sampleFresult = lastFresult;
    uint32_t window = HAL_GetTick() - reportMs;
    if (window == 0U) window = 1U;
    if (window > 65535U) window = 65535U;
    sampleWindowMs = (uint16_t)window;
    reportMs = HAL_GetTick();
    bytesWindow = 0U;
    opsWindow = 0U;
    maxLatencyWindow = 0U;
    samplePending = 1U;
    samplePart = 0U;
}
static void send_sample(void)
{
    if (!samplePending) return;
    uint8_t d[8] = {SD_MAGIC, sampleSeq, 0,0,0,0,0,0};
    uint32_t id;
    if (samplePart == 0U) {
        id = OBC_SD_ID_RATE;
        d[2] = samplePhase; d[3] = sampleFlags;
        put32(d + 4, sampleBytes);
    } else if (samplePart == 1U) {
        id = OBC_SD_ID_TIMES;
        d[2] = sampleFresult; d[3] = 0U;
        put16(d + 4, sampleLatency);
        put16(d + 6, sampleOps);
    } else {
        id = OBC_SD_ID_ERRS;
        put16(d + 2, sampleErrors);
        put16(d + 4, sampleIntegrity);
        put16(d + 6, sampleWindowMs);
    }
    if (tx(id, d) == HAL_OK) {
        if (++samplePart == 3U) samplePending = 0U;
    }
}
static void process_start(uint16_t reqDuration, uint16_t reqId)
{
    if (state == 1U) {
        ackStatus = (reqId == runId) ? 0U : 1U; /* repeated command is idempotent */
        ackCmd = SD_START; ackPending = 1U;
        return;
    }
    runId = reqId;
    durationSec = reqDuration;
    lastFresult = 0U;
    errorsTotal = integrityTotal = 0U;
    bytesWindow = 0U;
    opsWindow = maxLatencyWindow = 0U;
    samplePending = 0U;
    sampleSeq = 0U;
    phase = 0U;
    state = 0U;
    mounted = 0U;
    terminalReportPending = 0U;
    close_file();
    FRESULT fr = f_mount(&fs, "0:", 1U);
    if (fr != FR_OK) { fail(fr); ackStatus = (uint8_t)(0x40U | lastFresult); }
    else {
        mounted = 1U;
        fr = f_mkdir(SD_DIR);
        if (fr != FR_OK && fr != FR_EXIST) { fail(fr); ackStatus = (uint8_t)(0x40U | lastFresult); }
        else {
            DWORD freeClusters = 0U;
            FATFS *volume = NULL;
            fr = f_getfree("0:", &freeClusters, &volume);
            if (fr != FR_OK) { fail(fr); ackStatus = (uint8_t)(0x40U | lastFresult); }
            else if (volume == NULL ||
                     (uint64_t)freeClusters * volume->csize * 512ULL < MIN_FREE) {
                fail(FR_DENIED); ackStatus = (uint8_t)(0x40U | lastFresult);
            } else {
                ackStatus = 0U;
                state = 1U;
                startedMs = HAL_GetTick();
                reportMs = startedMs;
                enter_phase(1U);
                if (state != 1U) ackStatus = (uint8_t)(0x40U | lastFresult);
            }
        }
    }
    ackCmd = SD_START;
    ackPending = 1U;
}
static void process_stop(void)
{
    close_file();
    if (state == 1U) state = 4U;
    ackCmd = SD_STOP;
    ackStatus = 0U;
    ackPending = 1U;
    snapshot();
}

void OBC_SD_Bench_Init(SD_HandleTypeDef *hsd, CAN_HandleTypeDef *hcan)
{
    sdHandle = hsd;
    canHandle = hcan;
    (void)sdHandle; /* SDMMC stays initialized by caller; disk I/O uses global hsd1. */
    state = 0U;
    phase = 0U;
    mounted = 0U;
}

void OBC_SD_Bench_OnCanCommand(const uint8_t d[8])
{
    if (d[0] != SD_MAGIC || d[6] != 0xA5U || d[7] != 0x5AU) return;
    if (d[1] != SD_START && d[1] != SD_STOP) return;
    uint16_t length = get16(d + 2);
    if (d[1] == SD_START && (length < 30U || length > 3600U || (length % 5U) != 0U)) return;
    pendingCmd = d[1];
    pendingDuration = length;
    pendingRunId = get16(d + 4);
}

void OBC_SD_Bench_Process(void)
{
    if (canHandle == NULL) return;
    if (pendingCmd != 0U) {
        uint8_t c = pendingCmd;
        pendingCmd = 0U;
        if (c == SD_START) process_start(pendingDuration, pendingRunId);
        else process_stop();
    }
    send_ack();
    send_sample();
    if (state == 3U && terminalReportPending && !samplePending) {
        terminalReportPending = 0U;
        snapshot();
        send_sample();
    }
    if (state != 1U) return;
    uint32_t now = HAL_GetTick();
    uint32_t elapsed = now - startedMs;
    if (elapsed >= (uint32_t)durationSec * 1000U) {
        close_file();
        if (state == 1U) state = 2U;
        snapshot();
    } else {
        uint8_t newPhase = (uint8_t)(1U + elapsed / ((uint32_t)durationSec * 200U));
        if (newPhase > 5U) newPhase = 5U;
        if (newPhase != phase) enter_phase(newPhase);
        if (state == 1U) {
            if (phase == 1U) do_write();
            else if (phase == 2U) do_read(1U);
            else if (phase == 3U) do_small();
            else if (phase == 4U) do_mixed();
            else if (phase == 5U) do_read(1U);
        }
    }
    now = HAL_GetTick();
    if ((uint32_t)(now - reportMs) >= 1000U) {
        snapshot();
    }
}
