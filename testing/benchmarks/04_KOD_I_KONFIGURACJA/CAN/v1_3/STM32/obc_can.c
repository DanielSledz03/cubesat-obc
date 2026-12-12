/*
 * SilesiaSat1 - CAN benchmark
 * STM32L452, bxCAN, 1 Mbit/s (ustawione w MX_CAN1_Init).
 *
 * Sterowanie przez CAN ID 0x400:
 *   B0=0xB1; B1=phase; B2..B5=rate_fps (LE); B6=0xA5; B7=0x5A.
 *   rate=0: pauza; rate=0xFFFFFFFF: pelne nasycenie.
 *   phase=0, rate=0: wyjscie z benchmarku (powrot HELLO).
 * Odpowiedz CAN ID 0x401:
 *   B0=0xB1; B1=phase; B2..B5=rate_fps (LE); B6=0xAC; B7=0x4B.
 * Dane CAN ID 0x500:
 *   B0..B3=32-bit sequence (LE), B4..B7=~sequence (LE).
 */
#include "obc_can.h"
#include <stdbool.h>
#include <stdint.h>

#define BENCH_RATE_MAX 0xFFFFFFFFUL
#define BENCH_RATE_LIMIT 10000UL
#define BENCH_COMMAND_TIMEOUT_MS 6000UL
#define BENCH_TOKEN_LIMIT 16000UL  /* maksymalnie 16 zaleglych ramek */

static CAN_HandleTypeDef *canHandle = NULL;
static CAN_TxHeaderTypeDef helloHeader = {0};
static uint8_t helloData[8] = {'H','E','L','L','O','!'};
static uint32_t lastHelloMs = 0;
static uint32_t lastHeartbeatMs = 0;
static uint8_t heartbeatSeq = 0;

static bool benchEnabled = false;
static uint8_t benchPhase = 0;
static uint32_t benchRateFps = 0;
static uint32_t benchSequence = 0;
static uint32_t benchLastMs = 0;
static uint32_t benchLastCommandMs = 0;
static uint32_t benchTokensMilli = 0;
static bool replyPending = false;
static uint8_t replyData[8] = {0};

/* Liczniki mozna odczytac w GDB. 'Queued' nie oznacza potwierdzenia na CAN. */
volatile uint32_t canTxQueuedCount = 0;
volatile uint32_t canTxErrorCount = 0;
volatile uint32_t canTxBusyCount = 0;
volatile uint32_t canAckCount = 0;
volatile uint32_t canHeartbeatQueuedCount = 0;
volatile uint32_t canHeartbeatBusyCount = 0;
volatile uint32_t canStressQueuedCount = 0;
volatile uint32_t canStressErrorCount = 0;
volatile uint32_t canBenchCommandCount = 0;
volatile uint32_t canBenchTimeoutCount = 0;

static uint32_t ReadLe32(const uint8_t *p)
{
    return ((uint32_t)p[0]) | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void WriteLe32(uint8_t *p, uint32_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
    p[2] = (uint8_t)(value >> 16);
    p[3] = (uint8_t)(value >> 24);
}

static HAL_StatusTypeDef SendFrame(uint32_t id, const uint8_t *data, uint32_t dlc)
{
    CAN_TxHeaderTypeDef header = {0};
    uint32_t mailbox = 0;
    header.StdId = id;
    header.IDE = CAN_ID_STD;
    header.RTR = CAN_RTR_DATA;
    header.DLC = dlc;
    header.TransmitGlobalTime = DISABLE;
    return HAL_CAN_AddTxMessage(canHandle, &header, (uint8_t *)data, &mailbox);
}

HAL_StatusTypeDef OBC_CAN_Init(CAN_HandleTypeDef *hcan)
{
    if (hcan == NULL) return HAL_ERROR;
    canHandle = hcan;

    CAN_FilterTypeDef filter = {0};
    filter.FilterBank = 0;
    filter.FilterMode = CAN_FILTERMODE_IDMASK;
    filter.FilterScale = CAN_FILTERSCALE_32BIT;
    filter.FilterIdHigh = 0;
    filter.FilterIdLow = 0;
    filter.FilterMaskIdHigh = 0;
    filter.FilterMaskIdLow = 0;
    filter.FilterFIFOAssignment = CAN_FILTER_FIFO0;
    filter.FilterActivation = ENABLE;
    filter.SlaveStartFilterBank = 14;
    if (HAL_CAN_ConfigFilter(canHandle, &filter) != HAL_OK) return HAL_ERROR;

    helloHeader.StdId = OBC_CAN_ID_HELLO;
    helloHeader.IDE = CAN_ID_STD;
    helloHeader.RTR = CAN_RTR_DATA;
    helloHeader.DLC = 6;
    helloHeader.TransmitGlobalTime = DISABLE;

    if (HAL_CAN_Start(canHandle) != HAL_OK) return HAL_ERROR;
    lastHelloMs = HAL_GetTick();
    lastHeartbeatMs = lastHelloMs;
    benchLastMs = lastHelloMs;
    return HAL_OK;
}

static void HandleBenchCommand(const uint8_t *data)
{
    if (data[0] != 0xB1U || data[6] != 0xA5U || data[7] != 0x5AU)
        return;

    uint8_t phase = data[1];
    uint32_t rate = ReadLe32(data + 2);
    if (rate != BENCH_RATE_MAX && rate > BENCH_RATE_LIMIT)
        return;

    bool newEnabled = (phase != 0U || rate != 0U);
    bool changed = (phase != benchPhase) || (rate != benchRateFps) ||
                   (newEnabled != benchEnabled);

    /* Ponowiony rozkaz tej samej fazy nie zeruje sekwencji. */
    if (changed)
    {
        benchEnabled = newEnabled;
        benchPhase = phase;
        benchRateFps = rate;
        benchSequence = 0;
        benchTokensMilli = 0;
        benchLastMs = HAL_GetTick();
        lastHelloMs = benchLastMs;
    }
    benchLastCommandMs = HAL_GetTick();
    canBenchCommandCount++;

    replyData[0] = 0xB1U;
    replyData[1] = phase;
    WriteLe32(replyData + 2, rate);
    replyData[6] = 0xACU;
    replyData[7] = 0x4BU;
    replyPending = true;
}

static void ReceiveMessages(void)
{
    while (HAL_CAN_GetRxFifoFillLevel(canHandle, CAN_RX_FIFO0) > 0U)
    {
        CAN_RxHeaderTypeDef rxHeader = {0};
        uint8_t rxData[8] = {0};
        if (HAL_CAN_GetRxMessage(canHandle, CAN_RX_FIFO0, &rxHeader, rxData) != HAL_OK)
            break;
        if (rxHeader.IDE != CAN_ID_STD || rxHeader.RTR != CAN_RTR_DATA)
            continue;

        if (rxHeader.StdId == OBC_CAN_ID_BENCH_COMMAND && rxHeader.DLC == 8U)
        {
            HandleBenchCommand(rxData);
        }
        else if (rxHeader.StdId == OBC_CAN_ID_ACK && rxHeader.DLC == 3U &&
                 rxData[0] == 'A' && rxData[1] == 'C' && rxData[2] == 'K')
        {
            canAckCount++;
        }
    }
}

static void SendReply(void)
{
    if (!replyPending || HAL_CAN_GetTxMailboxesFreeLevel(canHandle) == 0U)
        return;
    if (SendFrame(OBC_CAN_ID_BENCH_REPLY, replyData, 8U) == HAL_OK)
        replyPending = false;
}

static void SendHeartbeat(uint32_t now)
{
    if ((uint32_t)(now - lastHeartbeatMs) < OBC_CAN_HEARTBEAT_MS)
        return;
    lastHeartbeatMs = now;
    if (HAL_CAN_GetTxMailboxesFreeLevel(canHandle) == 0U)
    {
        canHeartbeatBusyCount++;
        return;
    }
    uint32_t uptime = now / 1000U;
    uint8_t data[8] = {0};
    data[0] = OBC_CAN_PROTOCOL_VERSION;
    data[1] = 0; /* tryb OBC - placeholder */
    WriteLe32(data + 2, uptime);
    data[6] = 0;
    data[7] = heartbeatSeq;
    if (SendFrame(OBC_CAN_ID_HEARTBEAT, data, 8U) == HAL_OK)
    {
        heartbeatSeq++;
        canHeartbeatQueuedCount++;
    }
}

static void SendHello(uint32_t now)
{
    /* W czasie benchmarku HELLO jest wylaczony: mierzymy tylko stress + heartbeat. */
    if (benchEnabled || (uint32_t)(now - lastHelloMs) < 3000U)
        return;
    lastHelloMs = now;
    if (HAL_CAN_GetTxMailboxesFreeLevel(canHandle) == 0U)
    {
        canTxBusyCount++;
        return;
    }
    uint32_t mailbox = 0;
    if (HAL_CAN_AddTxMessage(canHandle, &helloHeader, helloData, &mailbox) == HAL_OK)
        canTxQueuedCount++;
    else
        canTxErrorCount++;
}

static void SendStress(uint32_t now)
{
    if (!benchEnabled || benchRateFps == 0U)
        return;

    if (benchRateFps != BENCH_RATE_MAX)
    {
        uint32_t elapsed = (uint32_t)(now - benchLastMs);
        if (elapsed > 100U) elapsed = 100U;
        benchLastMs = now;
        uint64_t newTokens = (uint64_t)benchTokensMilli +
                             (uint64_t)elapsed * benchRateFps;
        if (newTokens > BENCH_TOKEN_LIMIT) newTokens = BENCH_TOKEN_LIMIT;
        benchTokensMilli = (uint32_t)newTokens;
    }

    /* Zachowujemy co najmniej jedna wolna skrzynke dla HEARTBEAT i REPLY. */
    while (HAL_CAN_GetTxMailboxesFreeLevel(canHandle) > 1U)
    {
        if (benchRateFps != BENCH_RATE_MAX && benchTokensMilli < 1000U)
            break;

        uint8_t data[8];
        WriteLe32(data, benchSequence);
        WriteLe32(data + 4, ~benchSequence);
        if (SendFrame(OBC_CAN_ID_BENCH_DATA, data, 8U) != HAL_OK)
        {
            canStressErrorCount++;
            break;
        }
        benchSequence++;
        canStressQueuedCount++;
        if (benchRateFps != BENCH_RATE_MAX)
            benchTokensMilli -= 1000U;
    }
}

void OBC_CAN_Process(void)
{
    if (canHandle == NULL) return;

    /* Odbieranie komend moze odswiezyc benchLastCommandMs.
       Dlatego teraz pobieramy czas DOPIERO po ReceiveMessages().
       Inaczej now moze byc o 1 ms starsze od benchLastCommandMs,
       a odejmowanie uint32_t wygeneruje falszywy timeout. */
    ReceiveMessages();
    uint32_t now = HAL_GetTick();

    /* Awaryjne wygaszenie obciazenia, gdy Mac/ESP przestaje sterowac. */
    if (benchEnabled &&
        (uint32_t)(now - benchLastCommandMs) >= BENCH_COMMAND_TIMEOUT_MS)
    {
        benchEnabled = false;
        benchPhase = 0;
        benchRateFps = 0;
        benchTokensMilli = 0;
        canBenchTimeoutCount++;
        replyData[0] = 0xB1U;
        replyData[1] = 0;
        WriteLe32(replyData + 2, 0);
        replyData[6] = 0xADU; /* STOP z automatycznego timeoutu */
        replyData[7] = 0x4BU;
        replyPending = true;
    }
    SendReply();        /* najpierw sterowanie */
    SendHeartbeat(now); /* nastepnie komunikat krytyczny okresowy */
    SendHello(now);     /* tylko poza benchmarkiem */
    SendStress(now);    /* na koncu ruch testowy */
}
