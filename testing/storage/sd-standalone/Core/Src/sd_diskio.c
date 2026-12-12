#include "main.h"
#include "diskio.h"

#include <string.h>

extern SD_HandleTypeDef hsd1;

/* HAL SD polling functions require an aligned transfer buffer. */
static uint32_t disk_buffer[128];

DSTATUS disk_initialize(BYTE pdrv)
{
  return (pdrv == 0U && hsd1.State == HAL_SD_STATE_READY) ? 0U : STA_NOINIT;
}

DSTATUS disk_status(BYTE pdrv)
{
  return disk_initialize(pdrv);
}

DRESULT disk_read(BYTE pdrv, BYTE *buff, LBA_t sector, UINT count)
{
  UINT i;

  if (pdrv != 0U || buff == NULL || count == 0U || disk_status(0U) != 0U) {
    return RES_NOTRDY;
  }

  for (i = 0U; i < count; ++i) {
    if (HAL_SD_ReadBlocks(&hsd1, (uint8_t *)disk_buffer,
                          (uint32_t)(sector + i), 1U, 2000U) != HAL_OK) {
      return RES_ERROR;
    }
    memcpy(buff + (512U * i), disk_buffer, 512U);
  }
  return RES_OK;
}

#if !FF_FS_READONLY
DRESULT disk_write(BYTE pdrv, const BYTE *buff, LBA_t sector, UINT count)
{
  UINT i;

  if (pdrv != 0U || buff == NULL || count == 0U || disk_status(0U) != 0U) {
    return RES_NOTRDY;
  }

  for (i = 0U; i < count; ++i) {
    uint32_t started;
    memcpy(disk_buffer, buff + (512U * i), 512U);
    if (HAL_SD_WriteBlocks(&hsd1, (uint8_t *)disk_buffer,
                           (uint32_t)(sector + i), 1U, 2000U) != HAL_OK) {
      return RES_ERROR;
    }
    started = HAL_GetTick();
    while (HAL_SD_GetCardState(&hsd1) != HAL_SD_CARD_TRANSFER) {
      if ((HAL_GetTick() - started) > 2000U) {
        return RES_ERROR;
      }
    }
  }
  return RES_OK;
}
#endif

DRESULT disk_ioctl(BYTE pdrv, BYTE cmd, void *buff)
{
  if (pdrv != 0U || disk_status(0U) != 0U) {
    return RES_NOTRDY;
  }

  if (cmd == CTRL_SYNC) {
    uint32_t started = HAL_GetTick();
    while (HAL_SD_GetCardState(&hsd1) != HAL_SD_CARD_TRANSFER) {
      if ((HAL_GetTick() - started) > 2000U) {
        return RES_ERROR;
      }
    }
    return RES_OK;
  }

  if (buff == NULL) {
    return RES_PARERR;
  }
  if (cmd == GET_SECTOR_COUNT) {
    *(LBA_t *)buff = hsd1.SdCard.LogBlockNbr;
    return RES_OK;
  }
  if (cmd == GET_SECTOR_SIZE) {
    *(WORD *)buff = 512U;
    return RES_OK;
  }
  if (cmd == GET_BLOCK_SIZE) {
    *(DWORD *)buff = 1U;
    return RES_OK;
  }
  return RES_PARERR;
}
