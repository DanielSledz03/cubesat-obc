#include "obc_eeprom.h"
#include "obc_config.h"
#include "obc_protocol.h"
#include <string.h>
#define EEPROM_DATA_START 0x0100U
static I2C_HandleTypeDef *e_bus;
static OBC_EepromInfo info;
static uint16_t i2caddr;
static uint16_t crc16(const uint8_t *p,unsigned len){
 uint16_t c=0xFFFFU;
 while(len--){c^=(uint16_t)(*p++)<<8;for(unsigned b=0;b<8;b++)c=(uint16_t)((c&0x8000U)?((c<<1)^0x1021U):(c<<1));}
 return c;
}
static bool read_bytes(uint16_t offset,uint8_t *p,uint16_t len) {
 return HAL_I2C_Mem_Read(e_bus,i2caddr,offset,I2C_MEMADD_SIZE_16BIT,p,len,60)==HAL_OK;
}
static bool valid(const uint8_t *r) {
 return r[0]==0x53U && r[1]==0x31U && r[2]==1U &&
        crc16(r,24)==((uint16_t)r[24]|((uint16_t)r[25]<<8));
}
const OBC_EepromInfo *OBC_EEPROM_Info(void){return &info;}
void OBC_EEPROM_Init(I2C_HandleTypeDef *hi2c){
 memset(&info,0,sizeof(info));e_bus=hi2c;i2caddr=(OBC_EEPROM_I2C_ADDR<<1);
 HAL_GPIO_WritePin(EEPROM_WP_GPIO_Port,EEPROM_WP_Pin,GPIO_PIN_SET);
 /* M24256E supports configurable device addresses; probe 0x50..0x57. */
 bool detected=false;
 for(uint8_t dev=0x50U;dev<=0x57U;dev++){
  uint16_t candidate=(uint16_t)(dev<<1);
  if(HAL_I2C_IsDeviceReady(e_bus,candidate,2,20)==HAL_OK){
   i2caddr=candidate;detected=true;break;
  }
 }
 if(!detected)return;
 info.ready=true;uint32_t high=0;uint16_t last=0;bool have=false;
 /* 32KiB EEPROM, 1016 slots of 32B beginning at 0x0100. */
 for(uint16_t i=0;i<OBC_EEPROM_CAPACITY;i++){
  uint8_t r[OBC_EEPROM_RECORD_SIZE];
  if(!read_bytes((uint16_t)(EEPROM_DATA_START+i*32U),r,sizeof(r))){info.failures++;continue;}
  if(!valid(r))continue;
  info.count++;
  uint32_t seq=OBC_LE32(r+8);
  if(!have||((int32_t)(seq-high)>0)){
   have=true;high=seq;last=i;info.boot_count=OBC_LE32(r+12);
  }
 }
 info.seq=have?high+1U:1U;info.next_slot=have?(uint16_t)((last+1U)%OBC_EEPROM_CAPACITY):0U;
 info.boot_count++;
}
bool OBC_EEPROM_ReadSlot(uint16_t slot,uint8_t out[OBC_EEPROM_RECORD_SIZE]){
 if(!info.ready||slot>=OBC_EEPROM_CAPACITY)return false;
 if(!read_bytes((uint16_t)(EEPROM_DATA_START+slot*32U),out,32)){info.failures++;return false;}
 return valid(out);
}
bool OBC_EEPROM_Append(uint8_t kind,uint32_t ms,const uint8_t payload[8]){
 if(!info.ready)return false;
 uint8_t r[32];memset(r,0xFF,sizeof(r));r[0]=0x53U;r[1]=0x31U;r[2]=1U;r[3]=kind;
 OBC_PutLE32(r+4,ms);OBC_PutLE32(r+8,info.seq);
 OBC_PutLE32(r+12,info.boot_count);
 if(payload)memcpy(r+16,payload,8);else memset(r+16,0,8);
 uint16_t crc=crc16(r,24);r[24]=(uint8_t)crc;r[25]=(uint8_t)(crc>>8);
 uint16_t offset=(uint16_t)(EEPROM_DATA_START+info.next_slot*32U);
 HAL_GPIO_WritePin(EEPROM_WP_GPIO_Port,EEPROM_WP_Pin,GPIO_PIN_RESET);
 HAL_StatusTypeDef s=HAL_I2C_Mem_Write(e_bus,i2caddr,offset,I2C_MEMADD_SIZE_16BIT,r,32,100);
 if(s==HAL_OK)s=HAL_I2C_IsDeviceReady(e_bus,i2caddr,20,10);
 HAL_GPIO_WritePin(EEPROM_WP_GPIO_Port,EEPROM_WP_Pin,GPIO_PIN_SET);
 if(s!=HAL_OK){info.failures++;return false;}
 info.seq++;info.next_slot=(uint16_t)((info.next_slot+1U)%OBC_EEPROM_CAPACITY);
 if(info.count<OBC_EEPROM_CAPACITY)info.count++;
 return true;
}
