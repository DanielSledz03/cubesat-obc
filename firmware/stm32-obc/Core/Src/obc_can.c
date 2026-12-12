#include "obc_can.h"
#include <string.h>
static CAN_HandleTypeDef *c_bus;
static bool c_downlink=true;
static OBC_CanCommandFn command_cb;
static OBC_CanRelayAckFn relay_cb;
static OBC_CanPhotoAckFn photo_ack_cb;
volatile uint32_t obcCanAckCount=0,obcCanTxQueued=0,obcCanRxErrors=0;
HAL_StatusTypeDef OBC_CAN_Init(CAN_HandleTypeDef *hcan) {
 c_bus=hcan;CAN_FilterTypeDef f={0};
 f.FilterBank=0;f.FilterMode=CAN_FILTERMODE_IDMASK;f.FilterScale=CAN_FILTERSCALE_32BIT;
 f.FilterFIFOAssignment=CAN_FILTER_FIFO0;f.FilterActivation=ENABLE;f.SlaveStartFilterBank=14;
 if(HAL_CAN_ConfigFilter(c_bus,&f)!=HAL_OK)return HAL_ERROR;
 return HAL_CAN_Start(c_bus);
}
void OBC_CAN_SetCallbacks(OBC_CanCommandFn c,OBC_CanRelayAckFn r,OBC_CanPhotoAckFn p){command_cb=c;relay_cb=r;photo_ack_cb=p;}
void OBC_CAN_SetDownlink(bool enable){c_downlink=enable;}
bool OBC_CAN_DownlinkEnabled(void){return c_downlink;}
static bool send_internal(uint16_t id,const uint8_t *p,uint8_t n,bool ignore_pass) {
 if(!c_bus||(!ignore_pass&&!c_downlink)||n>8||HAL_CAN_GetTxMailboxesFreeLevel(c_bus)==0)return false;
 CAN_TxHeaderTypeDef h={0};uint32_t box;uint8_t data[8]={0};
 h.StdId=id;h.IDE=CAN_ID_STD;h.RTR=CAN_RTR_DATA;h.DLC=n;h.TransmitGlobalTime=DISABLE;
 if(p&&n)memcpy(data,p,n);
 if(HAL_CAN_AddTxMessage(c_bus,&h,data,&box)==HAL_OK){obcCanTxQueued++;return true;}
 return false;
}
bool OBC_CAN_Send(uint16_t id,const uint8_t *p,uint8_t n){return send_internal(id,p,n,false);}
void OBC_CAN_Response(uint8_t op,uint8_t txid,uint8_t status,uint32_t value){
 uint8_t d[8]={OBC_PROTOCOL_VERSION,op,txid,status,0,0,0,0};
 OBC_PutLE32(d+4,value);OBC_CAN_Send(OBC_ID_RESPONSE,d,8);
}
bool OBC_CAN_RelayPower(uint8_t txid,bool enable){
 uint8_t d[8]={OBC_PROTOCOL_VERSION,1U,txid,enable?1U:0U,0,0,0,0};
 return send_internal(OBC_ID_RELAY_REQ,d,8,true);
}
void OBC_CAN_Poll(void){
 if(!c_bus)return;
 while(HAL_CAN_GetRxFifoFillLevel(c_bus,CAN_RX_FIFO0)>0) {
  CAN_RxHeaderTypeDef h={0};uint8_t d[8]={0};
  if(HAL_CAN_GetRxMessage(c_bus,CAN_RX_FIFO0,&h,d)!=HAL_OK){obcCanRxErrors++;break;}
  if(h.IDE!=CAN_ID_STD||h.RTR!=CAN_RTR_DATA)continue;
  if(h.StdId==OBC_ID_ACK&&h.DLC==3&&memcmp(d,"ACK",3)==0){obcCanAckCount++;continue;}
  if(h.StdId==OBC_ID_COMMAND&&h.DLC==8&&d[0]==OBC_PROTOCOL_VERSION&&command_cb)
   command_cb(d[1],d[2],d[3],OBC_LE32(d+4));
  if(h.StdId==OBC_ID_PHOTO_ACK&&h.DLC>=5&&d[0]==OBC_PROTOCOL_VERSION&&photo_ack_cb)
   photo_ack_cb(d[1],(uint16_t)d[2]|((uint16_t)d[3]<<8),d[4]);
  if(h.StdId==OBC_ID_RELAY_ACK&&h.DLC>=5&&d[0]==OBC_PROTOCOL_VERSION&&relay_cb)
   relay_cb(d[1],d[2],d[3],d[4]);
 }
}
