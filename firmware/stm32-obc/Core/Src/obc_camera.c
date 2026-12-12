/* ESP32-S3 camera UART v1 receiver: PING/PONG, SNAP, PHOTO/DATA/ACK/END.
 * DATA payloads and complete JPEG are protected with CRC-32/ISO-HDLC.
 * Camera power is controlled by the external ESP32 gateway over CAN.
 */
#include "obc_camera.h"
#include "obc_can.h"
#include "obc_protocol.h"
#include "obc_sd.h"
#include <stdio.h>
#include <string.h>

#define RING_SIZE 2048U
#define LINE_SIZE 96U
#define MAX_JPEG_SIZE (256UL * 1024UL)
#define CAMERA_BOOT_MS 2000U
#define RELAY_TIMEOUT_MS 2500U
#define CAMERA_REPLY_TIMEOUT_MS 10000U
#define CAMERA_BLOCK_TIMEOUT_MS 2500U

static UART_HandleTypeDef *camera_uart;
static volatile uint8_t rx_ring[RING_SIZE];
static volatile uint16_t rx_head,rx_tail;
static volatile uint32_t uart_faults,last_uart_error;
static uint8_t rx_byte;
static uint8_t transaction_id;
static uint32_t state_ms,file_id,camera_image_id,image_size,image_received;
static uint32_t image_crc_expected,image_crc,block_crc_expected,block_crc;
static uint32_t expected_sequence,last_error;
static uint16_t block_length,block_received;
static uint8_t line[LINE_SIZE],line_length,image_chunk[512];
static uint8_t last_event;
static bool image_open;
/* 0=boot delay, 1=wait PONG, 2=wait PHOTO/DATA/PERF/END line. */
static uint8_t phase;

volatile OBC_CameraState obcCameraState=CAM_OFF;
volatile uint32_t obcCameraSaved=0,obcCameraFailed=0,obcCameraOverrun=0;
volatile uint32_t obcCameraLastImageId=0;

static void diagnostic(uint8_t stage,uint8_t result,uint8_t reason,uint32_t detail){
 uint8_t d[8]={OBC_PROTOCOL_VERSION,stage,result,reason,0,0,0,0};
 OBC_PutLE32(d+4,detail);OBC_CAN_Send(OBC_ID_CAMERA_DIAG,d,8);
}
static bool get_byte(uint8_t *p){
 if(rx_head==rx_tail)return false;
 *p=rx_ring[rx_tail];rx_tail=(uint16_t)((rx_tail+1U)%RING_SIZE);return true;
}
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart){
 if(huart==camera_uart){
  uint16_t next=(uint16_t)((rx_head+1U)%RING_SIZE);
  if(next==rx_tail){obcCameraOverrun++;uart_faults++;last_uart_error=0U;}
  else {rx_ring[rx_head]=rx_byte;rx_head=next;}
  (void)HAL_UART_Receive_IT(camera_uart,&rx_byte,1);
 }
}
void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart){
 if(huart==camera_uart){
  last_uart_error=HAL_UART_GetError(huart);uart_faults++;obcCameraOverrun++;
  (void)HAL_UART_Receive_IT(camera_uart,&rx_byte,1);
 }
}
void OBC_CAMERA_Init(UART_HandleTypeDef *uart){
 camera_uart=uart;rx_head=rx_tail=0;line_length=0;uart_faults=0;last_uart_error=0;
 image_open=false;last_error=0;obcCameraState=CAM_OFF;
 if(camera_uart)(void)HAL_UART_Receive_IT(camera_uart,&rx_byte,1);
}
uint32_t OBC_CAMERA_LastError(void){return last_error;}
static uint32_t crc32_step(uint32_t crc,uint8_t byte){
 crc^=byte;
 for(unsigned i=0;i<8U;i++)crc=(crc>>1)^((crc&1U)?0xEDB88320UL:0U);
 return crc;
}
static bool send_text(const char *text){
 return camera_uart&&HAL_UART_Transmit(camera_uart,(uint8_t*)text,(uint16_t)strlen(text),250U)==HAL_OK;
}
static void fail_detail(uint32_t now,OBC_CameraError reason,uint8_t detail){
 OBC_CameraState failed_state=obcCameraState;
 if(image_open){(void)OBC_SD_ImageEnd(false);image_open=false;}
 if(camera_uart&&failed_state>=CAM_HEADER&&failed_state<=CAM_CRC)(void)send_text("ABORT\n");
 obcCameraFailed++;last_event=2;state_ms=now;line_length=0;
 last_error=((uint32_t)transaction_id<<24)|((uint32_t)failed_state<<16)|
            ((uint32_t)detail<<8)|(uint32_t)reason;
 /* Power-off request has priority over optional diagnostic traffic. */
 (void)OBC_CAN_RelayPower(transaction_id,false);
 diagnostic(CAM_DIAG_ERROR,1U,(uint8_t)reason,last_error);
 obcCameraState=CAM_ERROR;
}
static void fail(uint32_t now,OBC_CameraError reason){fail_detail(now,reason,0U);}
bool OBC_CAMERA_Request(uint32_t now){
 if(!camera_uart||obcCameraState!=CAM_OFF||!OBC_SD_IsReady())return false;
 transaction_id++;last_event=0;last_error=0;rx_head=rx_tail=0;line_length=0;
 uart_faults=0;last_uart_error=0;image_size=0;image_open=false;
 if(!OBC_CAN_RelayPower(transaction_id,true)){
  last_error=((uint32_t)transaction_id<<24)|((uint32_t)CAM_OFF<<16)|(uint32_t)CAM_ERR_RELAY_REQUEST;
  return false;
 }
 state_ms=now;diagnostic(CAM_DIAG_REQUEST,0U,0U,transaction_id);
 diagnostic(CAM_DIAG_RELAY_REQUEST,0U,0U,transaction_id);
 obcCameraState=CAM_WAIT_RELAY;return true;
}
void OBC_CAMERA_RelayAck(uint8_t cmd,uint8_t txid,uint8_t result,uint8_t actual){
 if(cmd!=1U||txid!=transaction_id)return;
 diagnostic(CAM_DIAG_RELAY_ACK,result,0U,((uint32_t)actual<<8)|txid);
 if(obcCameraState==CAM_WAIT_RELAY){
  if(result==0U&&actual==1U){
   obcCameraState=CAM_BOOT;phase=0;state_ms=HAL_GetTick();
   diagnostic(CAM_DIAG_BOOT_WAIT,0U,0U,CAMERA_BOOT_MS);
  }else fail_detail(HAL_GetTick(),CAM_ERR_RELAY_REJECTED,result);
 }else if((obcCameraState==CAM_POWERDOWN||obcCameraState==CAM_ERROR)&&actual==0U){
  if(obcCameraState==CAM_ERROR)
   diagnostic(CAM_DIAG_COMPLETE,1U,(uint8_t)last_error,last_error);
  else diagnostic(CAM_DIAG_COMPLETE,0U,0U,obcCameraLastImageId);
  obcCameraState=CAM_OFF;
 }
}
static void commit(uint32_t now){
 uint32_t actual=image_crc^0xFFFFFFFFUL;
 if(image_received!=image_size){fail(now,CAM_ERR_END);return;}
 if(actual!=image_crc_expected){fail_detail(now,CAM_ERR_IMAGE_CRC,(uint8_t)(actual^image_crc_expected));return;}
 diagnostic(CAM_DIAG_FILE_SYNC,0U,0U,image_size);
 if(!image_open||!OBC_SD_ImageEnd(true)){
  image_open=false;fail_detail(now,CAM_ERR_SD_END,(uint8_t)OBC_SD_LastResult());return;
 }
 image_open=false;obcCameraLastImageId=file_id;obcCameraSaved++;last_event=1;
 (void)OBC_CAN_RelayPower(transaction_id,false);
 diagnostic(CAM_DIAG_POWERDOWN,0U,0U,file_id);
 obcCameraState=CAM_POWERDOWN;state_ms=now;
}
static uint8_t esp_error_detail(const char *text){
 if(strstr(text,"CAMERA_INIT"))return 1U;
 if(strstr(text,"CAPTURE"))return 2U;
 if(strstr(text,"NOT_JPEG"))return 3U;
 if(strstr(text,"TOO_LARGE"))return 4U;
 if(strstr(text,"ACK_TIMEOUT"))return 5U;
 if(strstr(text,"EXPECTED_ACK"))return 6U;
 if(strstr(text,"ABORTED"))return 7U;
 if(strstr(text,"UNKNOWN_COMMAND"))return 8U;
 return 0U;
}
static bool handle_line(uint32_t now){
 unsigned long id=0,size=0,crc=0,sequence=0;unsigned length=0,width=0,height=0;
 line[line_length]='\0';
 if(strncmp((char*)line,"ERR ",4U)==0){fail_detail(now,CAM_ERR_ESP,esp_error_detail((char*)line));return false;}
 if(phase==1U){
  if(strncmp((char*)line,"PONG OK ",8U)!=0){
   fail_detail(now,strncmp((char*)line,"PONG CAMERA_ERROR",17U)==0?CAM_ERR_ESP:CAM_ERR_PROTOCOL,
               strncmp((char*)line,"PONG CAMERA_ERROR",17U)==0?1U:line[0]);return false;
  }
  diagnostic(CAM_DIAG_PONG,0U,0U,now-state_ms);
  if(!send_text("SNAP\n")){fail(now,CAM_ERR_UART_TX);return false;}
  diagnostic(CAM_DIAG_SNAP,0U,0U,0U);
  phase=2U;obcCameraState=CAM_HEADER;state_ms=now;return true;
 }
 if(strncmp((char*)line,"PHOTO ",6U)==0){
  if(sscanf((char*)line,"PHOTO %lu %lu %lx %u %u",&id,&size,&crc,&width,&height)!=5||id==0UL){
   fail(now,CAM_ERR_PROTOCOL);return false;
  }
  if(size<4UL||size>MAX_JPEG_SIZE){fail_detail(now,CAM_ERR_IMAGE_SIZE,(uint8_t)(size>>16));return false;}
  diagnostic(CAM_DIAG_PHOTO_HEADER,0U,0U,(uint32_t)size);
  if(!OBC_SD_ImageBegin(&file_id)){fail_detail(now,CAM_ERR_SD_BEGIN,(uint8_t)OBC_SD_LastResult());return false;}
  image_open=true;camera_image_id=(uint32_t)id;image_size=(uint32_t)size;image_received=0;
  image_crc_expected=(uint32_t)crc;image_crc=0xFFFFFFFFUL;expected_sequence=0;
  diagnostic(CAM_DIAG_FILE_OPEN,0U,0U,file_id);
  char response[40];snprintf(response,sizeof(response),"READY %lu\n",id);
  if(!send_text(response)){fail(now,CAM_ERR_UART_TX);return false;}
  state_ms=now;return true;
 }
 if(strncmp((char*)line,"PERF ",5U)==0){
  unsigned long capture=0,uart=0;
  if(sscanf((char*)line,"PERF %lu %lu %lu",&id,&capture,&uart)!=3||id!=(unsigned long)camera_image_id){
   fail(now,CAM_ERR_PROTOCOL);return false;
  }
  diagnostic(CAM_DIAG_RECEIVE,0U,0U,(uint32_t)uart);return true;
 }
 if(strncmp((char*)line,"DATA ",5U)==0){
  if(image_size==0U||sscanf((char*)line,"DATA %lu %lu %u %lx",&id,&sequence,&length,&crc)!=4){
   fail(now,CAM_ERR_DATA_HEADER);return false;
  }
  if(id!=(unsigned long)camera_image_id||sequence!=(unsigned long)expected_sequence){
   fail_detail(now,CAM_ERR_SEQUENCE,(uint8_t)expected_sequence);return false;
  }
  if(length==0U||length>sizeof(image_chunk)||image_received+(uint32_t)length>image_size){
   fail_detail(now,CAM_ERR_BLOCK_LENGTH,(uint8_t)(length>>8));return false;
  }
  block_length=(uint16_t)length;block_received=0;block_crc_expected=(uint32_t)crc;
  block_crc=0xFFFFFFFFUL;obcCameraState=CAM_IMAGE;state_ms=now;return true;
 }
 if(strncmp((char*)line,"END ",4U)==0){
  if(sscanf((char*)line,"END %lu",&id)!=1||id!=(unsigned long)camera_image_id){fail(now,CAM_ERR_END);return false;}
  commit(now);return obcCameraState==CAM_POWERDOWN;
 }
 fail(now,CAM_ERR_PROTOCOL);return false;
}
void OBC_CAMERA_Process(uint32_t now){
 if(obcCameraState==CAM_OFF)return;
 if(obcCameraState==CAM_POWERDOWN||obcCameraState==CAM_ERROR){
  if((uint32_t)(now-state_ms)>RELAY_TIMEOUT_MS){
   uint32_t detail=((uint32_t)transaction_id<<24)|((uint32_t)obcCameraState<<16)|CAM_ERR_POWERDOWN_TIMEOUT;
   diagnostic(CAM_DIAG_ERROR,1U,CAM_ERR_POWERDOWN_TIMEOUT,detail);
   obcCameraState=CAM_OFF;
  }
  return;
 }
 if(obcCameraState==CAM_WAIT_RELAY){
  if((uint32_t)(now-state_ms)>RELAY_TIMEOUT_MS)fail(now,CAM_ERR_RELAY_TIMEOUT);
  return;
 }
 if(obcCameraState==CAM_BOOT){
  if((uint32_t)(now-state_ms)>=CAMERA_BOOT_MS){
   /* Power-up transitions can generate FE/NE/ORE or boot text. They are not a
    * capture error: discard them only after the full ESP32-S3 boot interval. */
   uint32_t boot_faults=uart_faults;
   rx_tail=rx_head;line_length=0;uart_faults=0;last_uart_error=0;
   if(!send_text("PING\n")){fail(now,CAM_ERR_UART_TX);return;}
   diagnostic(CAM_DIAG_PING,0U,0U,((boot_faults&0xFFFFU)<<16)|((now-state_ms)&0xFFFFU));
   phase=1U;obcCameraState=CAM_HEADER;state_ms=HAL_GetTick();
  }
  return;
 }
 if(uart_faults){
  OBC_CameraError reason=(last_uart_error==0U)?CAM_ERR_UART_OVERRUN:CAM_ERR_UART_RX;
  uint8_t detail=(uint8_t)last_uart_error;uart_faults=0;
  fail_detail(now,reason,detail);return;
 }
 uint32_t timeout=obcCameraState==CAM_IMAGE?CAMERA_BLOCK_TIMEOUT_MS:CAMERA_REPLY_TIMEOUT_MS;
 if((uint32_t)(now-state_ms)>timeout){fail(now,CAM_ERR_REPLY_TIMEOUT);return;}
 uint8_t b;unsigned budget=768U;
 while(budget--&&get_byte(&b)){
  state_ms=now;
  if(obcCameraState==CAM_IMAGE){
   image_chunk[block_received++]=b;block_crc=crc32_step(block_crc,b);image_crc=crc32_step(image_crc,b);
   if(block_received==block_length){
    if((block_crc^0xFFFFFFFFUL)!=block_crc_expected){fail(now,CAM_ERR_BLOCK_CRC);return;}
    if(!OBC_SD_ImageWrite(image_chunk,block_length)){fail_detail(now,CAM_ERR_SD_WRITE,(uint8_t)OBC_SD_LastResult());return;}
    image_received+=block_length;
    char response[48];snprintf(response,sizeof(response),"ACK %lu %lu\n",
                               (unsigned long)camera_image_id,(unsigned long)expected_sequence);
    if(!send_text(response)){fail(now,CAM_ERR_UART_TX);return;}
    expected_sequence++;obcCameraState=CAM_HEADER;line_length=0;state_ms=HAL_GetTick();
    if(expected_sequence==1U||(expected_sequence&31U)==0U)
     diagnostic(CAM_DIAG_RECEIVE,0U,0U,image_received);
   }
  }else{
   if(b=='\r')continue;
   if(b=='\n'){
    if(line_length==0U)continue;
    if(!handle_line(now))return;
    line_length=0;
   }else if(line_length+1U<LINE_SIZE)line[line_length++]=b;
   else {fail(now,CAM_ERR_PROTOCOL);return;}
  }
 }
}
void OBC_CAMERA_Abort(void){if(obcCameraState!=CAM_OFF)fail(HAL_GetTick(),CAM_ERR_ABORTED);}
uint8_t OBC_CAMERA_LastEvent(void){uint8_t event=last_event;last_event=0;return event;}
