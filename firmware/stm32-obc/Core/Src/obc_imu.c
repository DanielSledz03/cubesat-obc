/* Adapted from the user's working obc_imu.c in User.zip. */
#include "obc_imu.h"
#include <string.h>
#define WHO 0x0FU
#define CTRL1_XL 0x10U
#define CTRL2_G 0x11U
#define CTRL3_C 0x12U
#define CTRL9_XL 0x18U
#define STATUS_REG 0x1EU
#define OUTX_L_G 0x22U
volatile uint8_t obcImuState=0,obcImuAddress=0,obcImuWhoAmI=0;
volatile uint32_t obcImuErrors=0;
static I2C_HandleTypeDef *bus;
static uint16_t addr;
static HAL_StatusTypeDef rd(uint8_t reg,uint8_t *p,uint16_t n) {
 return HAL_I2C_Mem_Read(bus,addr,reg,I2C_MEMADD_SIZE_8BIT,p,n,25);
}
static HAL_StatusTypeDef wr(uint8_t reg,uint8_t v) {
 return HAL_I2C_Mem_Write(bus,addr,reg,I2C_MEMADD_SIZE_8BIT,&v,1,25);
}
HAL_StatusTypeDef OBC_IMU_Init(I2C_HandleTypeDef *hi2c) {
 bus=hi2c;addr=0;obcImuState=0;obcImuWhoAmI=0;obcImuAddress=0;
 if(!bus){obcImuState=4;return HAL_ERROR;}
 const uint8_t addresses[]={0x6A,0x6B};uint8_t found=0;
 for(unsigned i=0;i<2;i++) {
  uint16_t candidate=(uint16_t)(addresses[i]<<1);uint8_t who=0;
  if(HAL_I2C_IsDeviceReady(bus,candidate,2,25)!=HAL_OK) continue;
  found=1;addr=candidate;obcImuAddress=addresses[i];
  if(rd(WHO,&who,1)!=HAL_OK) {addr=0;continue;}
  obcImuWhoAmI=who;
  if(who==0x6BU)break;
  addr=0;
 }
 if(addr==0){obcImuState=found?3:2;return HAL_ERROR;}
 uint8_t c9=0;
 if(rd(CTRL9_XL,&c9,1)!=HAL_OK||wr(CTRL9_XL,c9|0x02U)!=HAL_OK||
    wr(CTRL3_C,0x44U)!=HAL_OK||wr(CTRL1_XL,0x40U)!=HAL_OK||
    wr(CTRL2_G,0x40U)!=HAL_OK){obcImuState=4;return HAL_ERROR;}
 HAL_Delay(20);obcImuState=1;return HAL_OK;
}
static int16_t raw16(const uint8_t *p){return (int16_t)((uint16_t)p[0]|((uint16_t)p[1]<<8));}
bool OBC_IMU_Poll(OBC_ImuSample *s) {
 if(obcImuState!=1||!bus)return false;
 uint8_t st=0,buf[12];
 if(rd(STATUS_REG,&st,1)!=HAL_OK){obcImuErrors++;return false;}
 if((st&0x03U)!=0x03U)return false;
 if(rd(OUTX_L_G,buf,12)!=HAL_OK){obcImuErrors++;return false;}
 s->gx=raw16(buf);s->gy=raw16(buf+2);s->gz=raw16(buf+4);
 s->ax=raw16(buf+6);s->ay=raw16(buf+8);s->az=raw16(buf+10);
 s->sequence++;s->samples++;s->valid=true;
 return true;
}
