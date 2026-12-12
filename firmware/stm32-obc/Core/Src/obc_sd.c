#include "obc_sd.h"
#include "obc_config.h"
#include <string.h>
#include <stdio.h>
#if OBC_ENABLE_FATFS
#include "ff.h"
#endif
static SD_HandleTypeDef *card;
static bool ready=false;
volatile uint32_t obc_sd_diag[3]={0};
static uint32_t errors=0;
static uint32_t last_result=0;
static uint16_t photo_pending=0;
#if OBC_ENABLE_FATFS
static FATFS fs;
static FIL logfile,image,photo_tx;
static bool photo_tx_open=false;
static bool logopen=false,imageopen=false;
static char image_temp_path[16],image_final_path[16];
#endif
SD_HandleTypeDef *OBC_SD_HAL(void){return card;}
uint32_t OBC_SD_ErrorCount(void){return errors;}
uint32_t OBC_SD_LastResult(void){return last_result;}
void OBC_SD_Init(SD_HandleTypeDef *hsd){card=hsd;ready=false;}
bool OBC_SD_IsReady(void){return ready;}
static void sd_lines_analog(void){
 GPIO_InitTypeDef gpio={0};
 gpio.Mode=GPIO_MODE_ANALOG;gpio.Pull=GPIO_NOPULL;
 gpio.Pin=GPIO_PIN_8|GPIO_PIN_9|GPIO_PIN_10|GPIO_PIN_11|GPIO_PIN_12;
 HAL_GPIO_Init(GPIOC,&gpio);
 gpio.Pin=GPIO_PIN_2;HAL_GPIO_Init(GPIOD,&gpio);
}
#if OBC_ENABLE_FATFS
static bool photo_name_id(const char *name,uint32_t *id){
 if(!name||!id||strlen(name)!=11U||name[0]!='P'||strcmp(name+7,".JPG")!=0)return false;
 uint32_t value=0;
 for(unsigned i=1;i<=6U;i++){
  if(name[i]<'0'||name[i]>'9')return false;
  value=value*10U+(uint32_t)(name[i]-'0');
 }
 if(value==0U)return false;
 *id=value;return true;
}
static bool delivered_marker(uint32_t photo_id){
 char path[16];FILINFO info;
 snprintf(path,sizeof(path),"0:P%06lu.OK",(unsigned long)photo_id);
 return f_stat(path,&info)==FR_OK;
}
static void recount_pending(void){
 DIR dir;FILINFO info;photo_pending=0;
 if(f_opendir(&dir,"0:")!=FR_OK)return;
 while(f_readdir(&dir,&info)==FR_OK&&info.fname[0]){
  uint32_t id=0;
  if(!(info.fattrib&AM_DIR)&&photo_name_id(info.fname,&id)&&!delivered_marker(id)&&photo_pending<UINT16_MAX)
   photo_pending++;
 }
 (void)f_closedir(&dir);
}
#endif
bool OBC_SD_Start(void){
#if !OBC_ENABLE_FATFS
 return false;  /* No FatFs sources bundled; deliberately safe default. */
#else
 obc_sd_diag[0]=1;
 if(!card)return false;
 if(ready)return true;
 HAL_GPIO_WritePin(SD_PWR_EN_GPIO_Port,SD_PWR_EN_Pin,GPIO_PIN_SET);
 HAL_Delay(30);
 card->Instance=SDMMC1;
 card->Init.ClockEdge=SDMMC_CLOCK_EDGE_RISING;
 card->Init.ClockBypass=SDMMC_CLOCK_BYPASS_DISABLE;
 card->Init.ClockPowerSave=SDMMC_CLOCK_POWER_SAVE_DISABLE;
 card->Init.BusWide=SDMMC_BUS_WIDE_1B;
 /* T01/T02/T03 flight tests used HW flow control.  In polling mode this lets
  * SDMMC stop CK while the RX/TX FIFO is serviced and prevents the first
  * sector transfer performed by f_mount() from stalling. */
 card->Init.HardwareFlowControl=SDMMC_HARDWARE_FLOW_CONTROL_ENABLE;
 card->Init.ClockDiv=46;
 obc_sd_diag[0]=2;
 obc_sd_diag[1]=HAL_SD_Init(card);
 if(obc_sd_diag[1]!=HAL_OK)goto fail;
 obc_sd_diag[0]=3;
 obc_sd_diag[1]=HAL_SD_ConfigWideBusOperation(card,SDMMC_BUS_WIDE_4B);
 if(obc_sd_diag[1]!=HAL_OK)goto fail;
 obc_sd_diag[0]=4;
 obc_sd_diag[1]=f_mount(&fs,"0:",1);
 if(obc_sd_diag[1]!=FR_OK)goto fail;
 obc_sd_diag[0]=5;
 obc_sd_diag[1]=f_open(&logfile,"0:S1LOG.CSV",FA_OPEN_ALWAYS|FA_WRITE);
 if(obc_sd_diag[1]!=FR_OK)goto fail;
 logopen=true;
 obc_sd_diag[0]=6;
 obc_sd_diag[1]=f_lseek(&logfile,f_size(&logfile));
 if(obc_sd_diag[1]!=FR_OK)goto fail;
 obc_sd_diag[0]=7;
 obc_sd_diag[1]=0;
 obc_sd_diag[2]=0;
 ready=true;recount_pending();return true;
fail:
 obc_sd_diag[2]=card->ErrorCode;
 errors++;
 OBC_SD_Stop();return false;
#endif
}
void OBC_SD_Stop(void){
#if OBC_ENABLE_FATFS
 if(imageopen){f_sync(&image);f_close(&image);imageopen=false;}
 if(logopen){f_sync(&logfile);f_close(&logfile);logopen=false;}
 if(photo_tx_open){f_close(&photo_tx);photo_tx_open=false;}
 f_mount(NULL,"0:",0);
 if(card)HAL_SD_DeInit(card);
#endif
 sd_lines_analog();
 HAL_GPIO_WritePin(SD_PWR_EN_GPIO_Port,SD_PWR_EN_Pin,GPIO_PIN_RESET);
 ready=false;
}
bool OBC_SD_WriteLog(const char *line){
#if !OBC_ENABLE_FATFS
 (void)line;return false;
#else
 if(!ready||!logopen||imageopen)return false;
 UINT written=0;UINT len=(UINT)strlen(line);
 if(f_write(&logfile,line,len,&written)!=FR_OK||written!=len||f_sync(&logfile)!=FR_OK){errors++;return false;}
 return true;
#endif
}
bool OBC_SD_ImageBegin(uint32_t *fileid){
#if !OBC_ENABLE_FATFS
 (void)fileid;return false;
#else
 if(!ready||imageopen||!fileid){last_result=(1U<<8)|FR_INVALID_OBJECT;return false;}
 FILINFO fi;
 for(uint32_t n=1;n<999999U;n++){
  /* Write to an 8.3 temporary name. Only a fully verified JPEG becomes JPG. */
  snprintf(image_final_path,sizeof(image_final_path),"0:P%06lu.JPG",(unsigned long)n);
  snprintf(image_temp_path,sizeof(image_temp_path),"0:P%06lu.TMP",(unsigned long)n);
  FRESULT stat_result=f_stat(image_final_path,&fi);last_result=(1U<<8)|(uint32_t)stat_result;
  if(stat_result==FR_NO_FILE){
   if(f_stat(image_temp_path,&fi)==FR_OK)(void)f_unlink(image_temp_path);
   FRESULT open_result=f_open(&image,image_temp_path,FA_CREATE_NEW|FA_WRITE);
   last_result=(2U<<8)|(uint32_t)open_result;
   if(open_result!=FR_OK){errors++;return false;}
   imageopen=true;*fileid=n;last_result=0;return true;
  }
  if(stat_result!=FR_OK){errors++;return false;}
 }
 last_result=(1U<<8)|FR_DENIED;
 return false;
#endif
}
bool OBC_SD_ImageWrite(const uint8_t *bytes,uint16_t count){
#if !OBC_ENABLE_FATFS
 (void)bytes;(void)count;return false;
#else
 if(!ready||!imageopen||(!bytes&&count)){last_result=(3U<<8)|FR_INVALID_OBJECT;return false;}
 UINT written=0;
 FRESULT result=f_write(&image,bytes,count,&written);last_result=(3U<<8)|(uint32_t)result;
 if(result!=FR_OK||written!=count){errors++;return false;}
 last_result=0;
 return true;
#endif
}
bool OBC_SD_ImageEnd(bool keep){
#if !OBC_ENABLE_FATFS
 (void)keep;return false;
#else
 if(!imageopen){last_result=(4U<<8)|FR_INVALID_OBJECT;return false;}
 FRESULT a=f_sync(&image);last_result=(4U<<8)|(uint32_t)a;
 FRESULT b=f_close(&image);imageopen=false;
 if(a!=FR_OK||b!=FR_OK){
  last_result=((a!=FR_OK?4U:5U)<<8)|(uint32_t)(a!=FR_OK?a:b);
  (void)f_unlink(image_temp_path);errors++;return false;
 }
 if(!keep){
  FRESULT removed=f_unlink(image_temp_path);last_result=(6U<<8)|(uint32_t)removed;
  if(removed!=FR_OK&&removed!=FR_NO_FILE){errors++;return false;}
  last_result=0;return true;
 }
 FRESULT renamed=f_rename(image_temp_path,image_final_path);
 last_result=(7U<<8)|(uint32_t)renamed;
 if(renamed!=FR_OK){(void)f_unlink(image_temp_path);errors++;return false;}
 if(photo_pending<UINT16_MAX)photo_pending++;
 last_result=0;return true;
#endif
}

/* Stop-and-wait CAN downlink reads a saved JPG in 6-byte chunks. */
bool OBC_SD_PhotoTxOpen(uint32_t photo_id,uint32_t *size){
#if !OBC_ENABLE_FATFS
 (void)photo_id;(void)size;return false;
#else
 if(!ready||photo_tx_open||!size||photo_id==0||photo_id>=1000000U)return false;
 char path[16];snprintf(path,sizeof(path),"0:P%06lu.JPG",(unsigned long)photo_id);
 if(f_open(&photo_tx,path,FA_READ)!=FR_OK)return false;
 photo_tx_open=true;*size=(uint32_t)f_size(&photo_tx);
 if(*size==0){f_close(&photo_tx);photo_tx_open=false;return false;}
 return true;
#endif
}
bool OBC_SD_PhotoTxRead(uint8_t *out,uint16_t max,uint16_t *nread){
#if !OBC_ENABLE_FATFS
 (void)out;(void)max;(void)nread;return false;
#else
 if(!ready||!photo_tx_open||!nread||max>512)return false;
 UINT n=0;if(f_read(&photo_tx,out,max,&n)!=FR_OK){errors++;return false;}
 *nread=(uint16_t)n;return true;
#endif
}
void OBC_SD_PhotoTxClose(void){
#if OBC_ENABLE_FATFS
 if(photo_tx_open){f_close(&photo_tx);photo_tx_open=false;}
#endif
}

uint16_t OBC_SD_PhotoPendingCount(void){return photo_pending;}
bool OBC_SD_PhotoIsPending(uint32_t photo_id){
#if !OBC_ENABLE_FATFS
 (void)photo_id;return false;
#else
 if(!ready||photo_id==0U||photo_id>=1000000U||delivered_marker(photo_id))return false;
 char path[16];FILINFO info;snprintf(path,sizeof(path),"0:P%06lu.JPG",(unsigned long)photo_id);
 return f_stat(path,&info)==FR_OK;
#endif
}
bool OBC_SD_PhotoExists(uint32_t photo_id){
#if !OBC_ENABLE_FATFS
 (void)photo_id;return false;
#else
 if(!ready||photo_id==0U||photo_id>=1000000U)return false;
 char path[16];FILINFO info;snprintf(path,sizeof(path),"0:P%06lu.JPG",(unsigned long)photo_id);
 return f_stat(path,&info)==FR_OK;
#endif
}
bool OBC_SD_PhotoPendingNext(uint32_t *photo_id){
#if !OBC_ENABLE_FATFS
 (void)photo_id;return false;
#else
 if(!ready||!photo_id||photo_pending==0U)return false;
 DIR dir;FILINFO info;uint32_t best=0;
 if(f_opendir(&dir,"0:")!=FR_OK)return false;
 while(f_readdir(&dir,&info)==FR_OK&&info.fname[0]){
  uint32_t id=0;
  if(!(info.fattrib&AM_DIR)&&photo_name_id(info.fname,&id)&&!delivered_marker(id)&&(!best||id<best))best=id;
 }
 (void)f_closedir(&dir);
 if(!best){photo_pending=0;return false;}
 *photo_id=best;return true;
#endif
}
bool OBC_SD_PhotoMarkDelivered(uint32_t photo_id){
#if !OBC_ENABLE_FATFS
 (void)photo_id;return false;
#else
 if(!ready||photo_id==0U||photo_id>=1000000U)return false;
 if(delivered_marker(photo_id))return true;
 char path[16];FIL marker;snprintf(path,sizeof(path),"0:P%06lu.OK",(unsigned long)photo_id);
 FRESULT result=f_open(&marker,path,FA_CREATE_ALWAYS|FA_WRITE);
 if(result!=FR_OK){errors++;return false;}
 UINT written=0;uint8_t record[4];
 record[0]=(uint8_t)photo_id;record[1]=(uint8_t)(photo_id>>8);
 record[2]=(uint8_t)(photo_id>>16);record[3]=(uint8_t)(photo_id>>24);
 result=f_write(&marker,record,sizeof(record),&written);
 if(result==FR_OK&&written==sizeof(record))result=f_sync(&marker);
 FRESULT closed=f_close(&marker);
 if(result!=FR_OK||closed!=FR_OK||written!=sizeof(record)){(void)f_unlink(path);errors++;return false;}
 if(photo_pending>0U)photo_pending--;
 return true;
#endif
}

bool OBC_SD_PhotoTxSeek(uint32_t offset){
#if !OBC_ENABLE_FATFS
 (void)offset;return false;
#else
 if(!photo_tx_open)return false;
 return f_lseek(&photo_tx,(FSIZE_t)offset)==FR_OK;
#endif
}
