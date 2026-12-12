/* FatFs <-> STM32L452 SDMMC1 (polling HAL). One physical drive, no mkfs.
 * Buffered fallback for unaligned pointers: HAL SD polling accesses words.
 * The SDMMC peripheral is initialized beforehand by main.c.
 */
#include "diskio.h"
#include "stm32l4xx_hal.h"
#include <stdint.h>
#include <string.h>

extern SD_HandleTypeDef hsd1;
static uint32_t sector_buf[128]; /* 512 B, word aligned */

static int sd_ready(void)
{
    return (hsd1.Instance == SDMMC1 &&
            HAL_SD_GetCardState(&hsd1) == HAL_SD_CARD_TRANSFER);
}

static int wait_sd(uint32_t timeout_ms)
{
    const uint32_t started = HAL_GetTick();
    while (!sd_ready()) {
        if ((uint32_t)(HAL_GetTick() - started) >= timeout_ms) return 0;
    }
    return 1;
}

DSTATUS disk_initialize(BYTE pdrv)
{
    return (pdrv == 0U && sd_ready()) ? 0 : STA_NOINIT;
}

DSTATUS disk_status(BYTE pdrv)
{
    return (pdrv == 0U && sd_ready()) ? 0 : STA_NOINIT;
}

DRESULT disk_read(BYTE pdrv, BYTE *buff, LBA_t sector, UINT count)
{
    if (pdrv || !buff || !count) return RES_PARERR;
    if (!wait_sd(1500)) return RES_NOTRDY;
    if (((uintptr_t)buff & 3U) == 0U) {
        if (HAL_SD_ReadBlocks(&hsd1, buff, (uint32_t)sector, count, 5000U) != HAL_OK)
            return RES_ERROR;
    } else {
        for (UINT i = 0; i < count; i++) {
            if (HAL_SD_ReadBlocks(&hsd1, (uint8_t *)sector_buf,
                                  (uint32_t)sector + i, 1U, 5000U) != HAL_OK)
                return RES_ERROR;
            if (!wait_sd(5000U)) return RES_ERROR;
            memcpy(buff + i * 512U, sector_buf, 512U);
        }
    }
    return wait_sd(5000U) ? RES_OK : RES_ERROR;
}

#if FF_FS_READONLY == 0
DRESULT disk_write(BYTE pdrv, const BYTE *buff, LBA_t sector, UINT count)
{
    if (pdrv || !buff || !count) return RES_PARERR;
    if (!wait_sd(1500)) return RES_NOTRDY;
    if (((uintptr_t)buff & 3U) == 0U) {
        if (HAL_SD_WriteBlocks(&hsd1, (uint8_t *)buff, (uint32_t)sector, count, 5000U) != HAL_OK)
            return RES_ERROR;
    } else {
        for (UINT i = 0; i < count; i++) {
            memcpy(sector_buf, buff + i * 512U, 512U);
            if (HAL_SD_WriteBlocks(&hsd1, (uint8_t *)sector_buf,
                                   (uint32_t)sector + i, 1U, 5000U) != HAL_OK)
                return RES_ERROR;
            if (!wait_sd(5000U)) return RES_ERROR;
        }
    }
    return wait_sd(5000U) ? RES_OK : RES_ERROR;
}
#endif

DRESULT disk_ioctl(BYTE pdrv, BYTE cmd, void *buff)
{
    HAL_SD_CardInfoTypeDef ci;
    if (pdrv) return RES_PARERR;
    if (!wait_sd(1500U)) return RES_NOTRDY;
    if (cmd == CTRL_SYNC) return RES_OK;
    if (!buff) return RES_PARERR;
    if (HAL_SD_GetCardInfo(&hsd1, &ci) != HAL_OK) return RES_ERROR;
    switch (cmd) {
        case GET_SECTOR_COUNT: *(LBA_t *)buff = (LBA_t)ci.LogBlockNbr; return RES_OK;
        case GET_SECTOR_SIZE:  *(WORD *)buff = (WORD)ci.LogBlockSize; return RES_OK;
        case GET_BLOCK_SIZE:   *(DWORD *)buff = 1U; return RES_OK; /* not used: mkfs off */
        default: return RES_PARERR;
    }
}
