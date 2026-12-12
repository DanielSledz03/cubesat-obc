#include "obc_app.h"
#include "obc_config.h"
#include "obc_protocol.h"
#include "obc_can.h"
#include "obc_mission.h"
#include "obc_sensors.h"
#include "obc_imu.h"
#include "obc_sd.h"
#include "obc_eeprom.h"
#include "obc_camera.h"
#include "obc_transfer.h"
#include <stdio.h>
#include <string.h>
static OBC_Mission mission;
static OBC_Temperatures temp;
static OBC_ImuSample imu;
static uint32_t last_ntc,last_imu,last_hb,last_hello,last_status,last_log,last_dump;
static uint8_t hb_seq,ntc_seq;
static bool dump_active;
static uint16_t dump_slot,dump_remaining;
static uint8_t dump_fragment,dump_record[32];
static uint32_t event_counter;
static uint32_t transfer_completed_seen,transfer_errors_seen;
static uint8_t last_photo_status;
static uint16_t last_photo_orbit;
static uint32_t last_photo_detail;
static uint32_t now_ms(void){return HAL_GetTick();}
static void log_event(uint8_t event,uint32_t value){
 uint8_t d[8]={0};char line[100];uint32_t now=now_ms();
 OBC_PutLE32(d,value);d[4]=mission.mode;d[5]=mission.in_contact?1U:0U;
 d[6]=OBC_SD_IsReady()?1U:0U;d[7]=(uint8_t)obcImuState;
 OBC_EEPROM_Append(event,now,d);event_counter++;
 if(OBC_SD_IsReady()){
  snprintf(line,sizeof(line),"E,%lu,%u,%lu,%u,%u\n",
   (unsigned long)now,(unsigned)event,(unsigned long)value,
   (unsigned)mission.mode,(unsigned)mission.in_contact);
  OBC_SD_WriteLog(line);
 }
 uint8_t msg[8]={event,mission.mode,0,0,0,0,0,0};
 OBC_PutLE32(msg+4,value);OBC_CAN_Send(OBC_ID_EVENT,msg,8);
}
static void request_photo(uint32_t now){
 uint32_t orbit=OBC_Mission_OrbitNumber(&mission,now);
 last_photo_orbit=(uint16_t)(orbit>65535U?65535U:orbit);last_photo_status=1U;last_photo_detail=0U;
 log_event(OBC_EVENT_PHOTO_DUE,orbit);
 if(mission.mode==OBC_MODE_SAFE){last_photo_status=5U;last_photo_detail=3U;log_event(OBC_EVENT_PHOTO_ERROR,3);return;}
 if(!OBC_SD_IsReady()){last_photo_status=5U;last_photo_detail=4U;log_event(OBC_EVENT_PHOTO_ERROR,4);return;}
 if(!OBC_CAMERA_Request(now)){last_photo_status=5U;last_photo_detail=5U;log_event(OBC_EVENT_PHOTO_ERROR,5);return;}
 last_photo_status=2U;
}
static void change_mode(uint8_t mode,uint32_t now){
 if(mode==OBC_MODE_SAFE){OBC_CAMERA_Abort();OBC_SD_Stop();}
 if(mode!=OBC_MODE_SAFE&&!OBC_SD_IsReady())OBC_SD_Start();
 OBC_Mission_SetMode(&mission,mode,now);
 OBC_CAN_SetDownlink(OBC_Mission_CanDownlink(&mission));
 log_event(OBC_EVENT_MODE,mode);
}
static void begin_dump(void){
 const OBC_EepromInfo *p=OBC_EEPROM_Info();
 if(!p->ready||!p->count){dump_active=false;return;}
 dump_remaining=p->count;dump_slot=(uint16_t)((p->next_slot+OBC_EEPROM_CAPACITY-p->count)%OBC_EEPROM_CAPACITY);
 dump_fragment=0;dump_active=true;last_dump=0;
}
static void process_dump(uint32_t now){
 if(!dump_active||!OBC_CAN_DownlinkEnabled()||((uint32_t)(now-last_dump)<5U))return;
 if(dump_fragment==0&&!OBC_EEPROM_ReadSlot(dump_slot,dump_record)){
  dump_slot=(uint16_t)((dump_slot+1U)%OBC_EEPROM_CAPACITY);
  if(--dump_remaining==0)dump_active=false;
  return;
 }
 uint8_t d[8]={ (uint8_t)dump_slot,(uint8_t)(dump_slot>>8),dump_fragment,4,0,0,0,0};
 memcpy(d+4,dump_record+dump_fragment*4U,4U);
 if(!OBC_CAN_Send(OBC_ID_LOG_CHUNK,d,8))return;
 last_dump=now;
 if(++dump_fragment>=8){
  dump_fragment=0;dump_slot=(uint16_t)((dump_slot+1U)%OBC_EEPROM_CAPACITY);
  if(--dump_remaining==0)dump_active=false;
 }
}
static void command(uint8_t op,uint8_t id,uint8_t arg,uint32_t value){
 (void)arg;
 uint32_t now=now_ms();uint8_t code=OBC_RESP_OK;uint32_t response=0;
 switch(op){
 case OBC_CMD_GET_STATUS:
  response=(uint32_t)mission.mode|((uint32_t)mission.in_contact<<8)|
   ((uint32_t)OBC_SD_IsReady()<<16)|((uint32_t)OBC_EEPROM_Info()->ready<<17)|
   ((uint32_t)(obcImuState==1)<<18);break;
 case OBC_CMD_SET_MODE:
  if(value<OBC_MODE_BENCH||value>OBC_MODE_SAFE)code=OBC_RESP_BAD_ARG;
  else{change_mode((uint8_t)value,now);response=mission.mode;}break;
 case OBC_CMD_SET_BLACKOUT:
  if(value>1U)code=OBC_RESP_BAD_ARG;
  else {
   /* ACK first: blackout suppresses ordinary downlink */
   OBC_CAN_Response(op,id,OBC_RESP_OK,value);
   mission.blackout=(value==1U);log_event(OBC_EVENT_BLACKOUT,value);
   OBC_CAN_SetDownlink(OBC_Mission_CanDownlink(&mission));return;
  }break;
 case OBC_CMD_TAKE_PHOTO:
  if(mission.mode==OBC_MODE_SAFE)code=OBC_RESP_BUSY;
  else if(!OBC_SD_IsReady())code=OBC_RESP_NO_STORAGE;
  else if(!OBC_CAMERA_Request(now))code=OBC_RESP_NOT_READY;
  else{log_event(OBC_EVENT_PHOTO_DUE,1);response=1;}break;
 case OBC_CMD_DUMP_LOGS:
  if(!OBC_EEPROM_Info()->ready)code=OBC_RESP_NO_STORAGE;
  else{begin_dump();response=dump_remaining;}break;
 case OBC_CMD_SET_BATTERY_MV:
  /* BENCH SIMULATION ONLY. NOT A PHYSICAL VOLTAGE MEASUREMENT. */
  if(value<2500U||value>4500U)code=OBC_RESP_BAD_ARG;
  else{mission.simulated_battery_mv=(uint16_t)value;response=value;}break;
 case OBC_CMD_PING:response=0x53314F42U;break;
 case OBC_CMD_GET_PHOTO:
  if(!OBC_SD_IsReady())code=OBC_RESP_NO_STORAGE;
  else if(!OBC_TRANSFER_QueuePhoto(value))code=OBC_RESP_BUSY;
  else{response=value;}break;
 case OBC_CMD_SET_AUTO_PHOTO:
  if(value>1U)code=OBC_RESP_BAD_ARG;
  else if(mission.mode==OBC_MODE_AUTONOMOUS&&value==0U){code=OBC_RESP_BAD_ARG;response=1U;}
  else if(value==1U&&!OBC_SD_IsReady())code=OBC_RESP_NO_STORAGE;
  else{mission.auto_photo_enabled=value!=0;response=value;}break;
 default:code=OBC_RESP_UNSUPPORTED;break;
 }
 OBC_CAN_Response(op,id,code,response);
}
static void photo_ack(uint8_t kind,uint16_t seq,uint8_t status){OBC_TRANSFER_Ack(kind,seq,status);}
static void relay_ack(uint8_t op,uint8_t id,uint8_t status,uint8_t actual){
 OBC_CAMERA_RelayAck(op,id,status,actual);
}
static void send_ntc(uint16_t can_id,uint16_t raw,uint8_t status,uint8_t seq){
 uint8_t data[4]={(uint8_t)raw,(uint8_t)(raw>>8),status,seq};
 OBC_CAN_Send(can_id,data,4);
}
static void send_imu(uint16_t id,int16_t x,int16_t y,int16_t z,uint8_t seq){
 uint8_t d[8]={0};
 int16_t v[3]={x,y,z};
 for(unsigned i=0;i<3;i++){d[i*2U]=(uint8_t)v[i];d[i*2U+1U]=(uint8_t)((uint16_t)v[i]>>8);}
 d[6]=seq;OBC_CAN_Send(id,d,8);
}
void OBC_APP_Init(ADC_HandleTypeDef *adc,CAN_HandleTypeDef *can,
                  I2C_HandleTypeDef *i2c,SD_HandleTypeDef *sd,
                  UART_HandleTypeDef *camera_uart){
 uint32_t now=now_ms();
 memset(&temp,0,sizeof(temp));memset(&imu,0,sizeof(imu));
 OBC_Mission_Init(&mission,now);
 OBC_Sensors_Init(adc);
 OBC_CAN_Init(can);
 OBC_CAN_SetCallbacks(command,relay_ack,photo_ack);
 OBC_IMU_Init(i2c);
 OBC_EEPROM_Init(i2c);
 OBC_SD_Init(sd);OBC_SD_Start();
 OBC_TRANSFER_Init();
 OBC_CAMERA_Init(camera_uart);
 last_ntc=last_imu=last_hb=last_hello=last_status=last_log=now;
 hb_seq=ntc_seq=0;dump_active=false;event_counter=0;
 transfer_completed_seen=transfer_errors_seen=0;
 last_photo_status=0U;last_photo_orbit=0U;last_photo_detail=0U;
 log_event(OBC_EVENT_BOOT,OBC_EEPROM_Info()->boot_count);
}
void OBC_APP_Process(void){
 uint32_t now=now_ms();
 /* Uplink is always parsed, even during simulated loss of downlink. */
 OBC_CAN_Poll();
 uint8_t action=OBC_Mission_Tick(&mission,now);
 OBC_CAN_SetDownlink(OBC_Mission_CanDownlink(&mission));
 if(action&OBC_ACT_CONTACT_OPEN){log_event(OBC_EVENT_CONTACT_OPEN,now);}
 if(action&OBC_ACT_CONTACT_CLOSE){log_event(OBC_EVENT_CONTACT_CLOSE,now);}
 if(action&OBC_ACT_LOW_BATT){log_event(OBC_EVENT_LOW_BATTERY,mission.simulated_battery_mv);OBC_CAMERA_Abort();OBC_SD_Stop();}
 if(action&OBC_ACT_PHOTO_DUE)request_photo(now);
 OBC_CAMERA_Process(now);
 uint8_t camera_event=OBC_CAMERA_LastEvent();
 if(camera_event==1){last_photo_status=3U;last_photo_detail=obcCameraLastImageId;log_event(OBC_EVENT_PHOTO_SAVED,obcCameraLastImageId); (void)OBC_TRANSFER_QueuePhoto(obcCameraLastImageId);}
 if(camera_event==2){last_photo_status=5U;last_photo_detail=OBC_CAMERA_LastError();log_event(OBC_EVENT_PHOTO_ERROR,last_photo_detail);}
 uint32_t ntc_period=(mission.mode==OBC_MODE_SAFE)?5000U:OBC_NTC_PERIOD_MS;
 if((uint32_t)(now-last_ntc)>=ntc_period){
  last_ntc=now;OBC_Sensors_Poll(&temp);
  send_ntc(OBC_ID_NTC_MCU,temp.raw_mcu,temp.status_mcu,ntc_seq);
  send_ntc(OBC_ID_NTC_SD,temp.raw_sd,temp.status_sd,ntc_seq++);
  if(mission.mode!=OBC_MODE_SAFE&&OBC_Sensors_McuTooHot(&temp)){
   log_event(OBC_EVENT_OVERHEAT,temp.raw_mcu);change_mode(OBC_MODE_SAFE,now);
  }
 }
 if(mission.mode!=OBC_MODE_SAFE&&(uint32_t)(now-last_imu)>=OBC_IMU_PERIOD_MS){
  last_imu=now;
  if(OBC_IMU_Poll(&imu)){
   send_imu(OBC_ID_ACC,imu.ax,imu.ay,imu.az,imu.sequence);
   send_imu(OBC_ID_GYRO,imu.gx,imu.gy,imu.gz,imu.sequence);
  }
 }
 if((uint32_t)(now-last_hb)>=OBC_HEARTBEAT_PERIOD_MS){
  last_hb=now;uint8_t d[8]={OBC_PROTOCOL_VERSION,mission.mode,0,0,0,0,0,hb_seq++};
  OBC_PutLE32(d+2,now/1000U);
  d[6]=(OBC_SD_IsReady()?1U:0U)|(OBC_EEPROM_Info()->ready?2U:0U)|
      ((obcImuState==1)?4U:0U)|(mission.blackout?8U:0U)|
      ((obcCameraState!=CAM_OFF)?16U:0U);
  OBC_CAN_Send(OBC_ID_HEARTBEAT,d,8);
  uint8_t mt[8]={OBC_PROTOCOL_VERSION,0,0,0,0,0,0,0};
  mt[1]=(mission.in_contact?1U:0U)|(mission.auto_photo_enabled?2U:0U)|
        (mission.blackout?4U:0U)|((obcCameraState!=CAM_OFF)?8U:0U);
  OBC_PutLE32(mt+2,OBC_Mission_OrbitNumber(&mission,now));
  mt[6]=(uint8_t)(OBC_Mission_OrbitElapsed(&mission,now)/1000U);
  uint16_t pending=OBC_TRANSFER_Pending();mt[7]=(uint8_t)(pending>255U?255U:pending);
  OBC_CAN_Send(OBC_ID_MISSION_TIME,mt,8);
  uint8_t ps[8]={OBC_PROTOCOL_VERSION,last_photo_status,(uint8_t)last_photo_orbit,
                 (uint8_t)(last_photo_orbit>>8),0,0,0,0};
  OBC_PutLE32(ps+4,last_photo_detail);OBC_CAN_Send(OBC_ID_PHOTO_STATUS,ps,8);
 }
 if((uint32_t)(now-last_hello)>=OBC_HELLO_PERIOD_MS){
  last_hello=now;static const uint8_t hello[6]={'H','E','L','L','O','!'};
  OBC_CAN_Send(OBC_ID_HELLO,hello,6);
 }
 if((uint32_t)(now-last_status)>=OBC_STATUS_PERIOD_MS){
  last_status=now;
  uint8_t d[8]={mission.mode,mission.in_contact?1U:0U,
   (uint8_t)OBC_SD_IsReady(),(uint8_t)OBC_EEPROM_Info()->ready,
   (uint8_t)obcCameraState,(uint8_t)obcImuState,
   (uint8_t)mission.simulated_battery_mv,(uint8_t)(mission.simulated_battery_mv>>8)};
  OBC_CAN_Send(OBC_ID_STATUS,d,8);
  uint8_t imu_status[4]={(uint8_t)obcImuState,(uint8_t)obcImuAddress,
   (uint8_t)obcImuWhoAmI,(uint8_t)obcImuErrors};
  OBC_CAN_Send(OBC_ID_IMU_STATUS,imu_status,4);
 }
 if(OBC_SD_IsReady()&&(uint32_t)(now-last_log)>=OBC_LOG_PERIOD_MS){
  last_log=now;
  char line[148];
  snprintf(line,sizeof(line),"T,%lu,%u,%u,%u,%u,%d,%d,%d,%d,%d,%d,%u,%u\n",
  (unsigned long)now,(unsigned)temp.raw_mcu,(unsigned)temp.raw_sd,
  (unsigned)temp.status_mcu,(unsigned)temp.status_sd,
  (int)imu.ax,(int)imu.ay,(int)imu.az,(int)imu.gx,(int)imu.gy,(int)imu.gz,
  (unsigned)mission.mode,(unsigned)mission.in_contact);
  if(!OBC_SD_WriteLog(line)){log_event(OBC_EVENT_SD_ERROR,OBC_SD_ErrorCount());}
 }
 process_dump(now);
 OBC_TRANSFER_Process(now,OBC_Mission_CanDownlink(&mission));
 uint32_t tx_done=OBC_TRANSFER_Completed(),tx_errors=OBC_TRANSFER_Errors();
 if(tx_done!=transfer_completed_seen){transfer_completed_seen=tx_done;last_photo_status=4U;last_photo_detail=OBC_TRANSFER_LastCompletedPhoto();log_event(OBC_EVENT_PHOTO_TX_DONE,last_photo_detail);}
 if(tx_errors!=transfer_errors_seen){transfer_errors_seen=tx_errors;log_event(OBC_EVENT_PHOTO_TX_ERROR,tx_errors);}
}
