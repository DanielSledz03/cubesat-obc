/* FatFs disk I/O glue for HAL SDMMC (FatFs R0.15). Included only after setup. */
#include "obc_config.h"
#if OBC_ENABLE_FATFS
#include "diskio.h"
#include "obc_sd.h"
#include <string.h>
static uint32_t blockbuf[128]; /* 512-byte aligned buffer, avoids unaligned HAL access */
DSTATUS disk_initialize(BYTE pdrv){return (pdrv==0&&OBC_SD_HAL()&&OBC_SD_HAL()->State==HAL_SD_STATE_READY)?0:STA_NOINIT;}
DSTATUS disk_status(BYTE pdrv){return disk_initialize(pdrv);}
DRESULT disk_read(BYTE pdrv,BYTE *buff,LBA_t sector,UINT count){
 if(pdrv!=0||!buff||!count||disk_status(0))return RES_NOTRDY;
 for(UINT i=0;i<count;i++){
  if(HAL_SD_ReadBlocks(OBC_SD_HAL(),(uint8_t*)blockbuf,(uint32_t)(sector+i),1,2000)!=HAL_OK)return RES_ERROR;
  memcpy(buff+512U*i,blockbuf,512U);
 }
 return RES_OK;
}
#if !FF_FS_READONLY
DRESULT disk_write(BYTE pdrv,const BYTE *buff,LBA_t sector,UINT count){
 if(pdrv!=0||!buff||!count||disk_status(0))return RES_NOTRDY;
 for(UINT i=0;i<count;i++){
  memcpy(blockbuf,buff+512U*i,512U);
  if(HAL_SD_WriteBlocks(OBC_SD_HAL(),(uint8_t*)blockbuf,(uint32_t)(sector+i),1,2000)!=HAL_OK)return RES_ERROR;
  uint32_t start=HAL_GetTick();
  while(HAL_SD_GetCardState(OBC_SD_HAL())!=HAL_SD_CARD_TRANSFER){
   if(HAL_GetTick()-start>2000U)return RES_ERROR;
  }
 }
 return RES_OK;
}
#endif
DRESULT disk_ioctl(BYTE pdrv,BYTE cmd,void *buff){
 if(pdrv!=0||disk_status(0))return RES_NOTRDY;
 if(cmd==CTRL_SYNC)return RES_OK;
 if(!buff)return RES_PARERR;
 if(cmd==GET_SECTOR_COUNT){*(LBA_t*)buff=OBC_SD_HAL()->SdCard.LogBlockNbr;return RES_OK;}
 if(cmd==GET_SECTOR_SIZE){*(WORD*)buff=512;return RES_OK;}
 if(cmd==GET_BLOCK_SIZE){*(DWORD*)buff=1;return RES_OK;}
 return RES_PARERR;
}
#endif
