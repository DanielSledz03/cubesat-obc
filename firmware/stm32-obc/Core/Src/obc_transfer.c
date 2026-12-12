/* Stop-and-wait reliable photo transport over classical CAN. */
#include "obc_transfer.h"
#include "obc_sd.h"
#include "obc_can.h"
#include "obc_protocol.h"
#include <string.h>
#define WAIT_ACK_MS 750U
#define MAX_RETRIES 8U
#define QUEUE_DEPTH 8U
static uint32_t queue[QUEUE_DEPTH],fileid,filesize,ack_time;
static uint8_t qhead,qtail,qcount,state,retries,last_data[8],last_id;
static uint16_t seq;
static bool active,last_contact,waiting;
static uint32_t completed,errors,retry_after,last_completed_photo;
/* state 0 idle, 1 meta, 2 data, 3 end, 4 persist delivered marker */
void OBC_TRANSFER_Init(void){qhead=qtail=qcount=state=retries=0;seq=0;active=waiting=last_contact=false;completed=errors=last_completed_photo=0;}
bool OBC_TRANSFER_QueuePhoto(uint32_t n){
 if(!n||n>65535U||qcount==QUEUE_DEPTH||!OBC_SD_PhotoExists(n))return false;
 if(active&&fileid==n)return true;
 for(uint8_t i=0,pos=qhead;i<qcount;i++,pos=(uint8_t)((pos+1U)%QUEUE_DEPTH))if(queue[pos]==n)return true;
 queue[qtail]=n;qtail=(uint8_t)((qtail+1U)%QUEUE_DEPTH);qcount++;return true;
}
uint32_t OBC_TRANSFER_Completed(void){return completed;}
uint32_t OBC_TRANSFER_Errors(void){return errors;}
uint16_t OBC_TRANSFER_Pending(void){return OBC_SD_PhotoPendingCount();}
uint32_t OBC_TRANSFER_ActivePhoto(void){return active?fileid:0U;}
uint32_t OBC_TRANSFER_LastCompletedPhoto(void){return last_completed_photo;}
static void stop(bool ok){
 OBC_SD_PhotoTxClose();
 active=false;waiting=false;state=0;
 if(ok){completed++;last_completed_photo=fileid;}else errors++;
}
static bool send(uint16_t can_id,const uint8_t d[8],uint32_t now){
 if(!OBC_CAN_Send(can_id,d,8))return false;
 memcpy(last_data,d,8);last_id=(uint8_t)(can_id-OBC_ID_PHOTO_META); /* 0,1,3 */
 waiting=true;ack_time=now;retries=0;return true;
}
void OBC_TRANSFER_Ack(uint8_t kind,uint16_t ackseq,uint8_t status){
 if(!active||!waiting||status!=0)return;
 if(state==1&&kind==0){
  /* META ACK carries the gateway's next sequence. This resumes after an OBC
   * reset or blackout without sending already accepted JPEG bytes twice. */
  if((uint32_t)ackseq*6U>filesize)return;
  seq=ackseq;waiting=false;state=2;
 }else if((state==2&&kind==1&&ackseq==seq)||(state==3&&kind==3&&ackseq==seq)){
  waiting=false;
  if(state==2){seq++;}
 else state=4;
 }
}
void OBC_TRANSFER_Process(uint32_t now,bool contact){
 if(!contact){last_contact=false;return;}
 if((int32_t)(now-retry_after)<0)return;
 if(!last_contact){
  /* New contact: explicitly repeat metadata, keep the acknowledged data offset. */
  last_contact=true;
  if(active){waiting=false;state=1;}
 }
 if(!active){
  if(qcount){fileid=queue[qhead];qhead=(uint8_t)((qhead+1U)%QUEUE_DEPTH);qcount--;}
  else if(!OBC_SD_PhotoPendingNext(&fileid))return;
  if(!OBC_SD_PhotoTxOpen(fileid,&filesize)){errors++;return;}
  if(filesize>393210U){stop(false);return;}
  seq=0;state=1;active=true;waiting=false;
 }
 if(state==4){
  if(OBC_SD_PhotoMarkDelivered(fileid))stop(true);
  else {errors++;retry_after=now+1000U;}
  return;
 }
 if(waiting){
  if((uint32_t)(now-ack_time)<WAIT_ACK_MS)return;
  if(retries>=MAX_RETRIES){
   /* Cool down; never fabricate successful delivery. */
   last_contact=false;retry_after=now+5000U;return;
  }
  uint16_t can_id=OBC_ID_PHOTO_META;
  if(last_id==1)can_id=OBC_ID_PHOTO_DATA;
  else if(last_id==3)can_id=OBC_ID_PHOTO_END;
  if(OBC_CAN_Send(can_id,last_data,8)){ack_time=now;retries++;}
  return;
 }
 uint8_t d[8]={0};
 if(state==1){
  d[0]=OBC_PROTOCOL_VERSION;d[1]=1;
  d[2]=(uint8_t)fileid;d[3]=(uint8_t)(fileid>>8);
  OBC_PutLE32(d+4,filesize);
  send(OBC_ID_PHOTO_META,d,now);
 }else if(state==2){
  uint32_t offset=(uint32_t)seq*6U;
  if(offset>=filesize){state=3;return;}
  uint16_t n=0;uint8_t payload[6]={0};
  if(!OBC_SD_PhotoTxSeek(offset)||!OBC_SD_PhotoTxRead(payload,6,&n)||!n){stop(false);return;}
  d[0]=(uint8_t)seq;d[1]=(uint8_t)(seq>>8);
  memcpy(d+2,payload,6);
  send(OBC_ID_PHOTO_DATA,d,now); /* no cursor advance until the ACK arrives */
 }else if(state==3){
  d[0]=OBC_PROTOCOL_VERSION;d[1]=1;d[2]=(uint8_t)fileid;d[3]=(uint8_t)(fileid>>8);
  OBC_PutLE32(d+4,filesize);
  send(OBC_ID_PHOTO_END,d,now);
 }
}
