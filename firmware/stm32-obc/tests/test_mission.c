#include <assert.h>
#include <stdio.h>
#include "obc_mission.h"
int main(void){
 OBC_Mission m;
 OBC_Mission_Init(&m,0);
 assert(m.mode==OBC_MODE_BENCH&&OBC_Mission_CanDownlink(&m));
 OBC_Mission_SetMode(&m,OBC_MODE_AUTONOMOUS,0);
 assert(OBC_Mission_CanDownlink(&m));
 assert(m.auto_photo_enabled);
 /* Three complete 90 s orbits: one and only one photo at/after second 45. */
 for(uint32_t orbit=0;orbit<3;orbit++){
  uint32_t base=orbit*90000U;
  if(orbit>0){assert(OBC_Mission_Tick(&m,base)&OBC_ACT_CONTACT_OPEN);assert(OBC_Mission_CanDownlink(&m));}
  assert(OBC_Mission_OrbitNumber(&m,base)==orbit+1U);
  assert(OBC_Mission_OrbitElapsed(&m,base)==0U);
  assert(OBC_Mission_Tick(&m,base+19999U)==0U);
  assert(OBC_Mission_Tick(&m,base+20000U)&OBC_ACT_CONTACT_CLOSE);
  assert(!OBC_Mission_CanDownlink(&m));
  assert((OBC_Mission_Tick(&m,base+44999U)&OBC_ACT_PHOTO_DUE)==0U);
  assert((OBC_Mission_Tick(&m,base+45000U)&OBC_ACT_PHOTO_DUE)!=0U);
  assert((OBC_Mission_Tick(&m,base+45001U)&OBC_ACT_PHOTO_DUE)==0U);
  assert((OBC_Mission_Tick(&m,base+89999U)&OBC_ACT_PHOTO_DUE)==0U);
 }
 m.blackout=true;assert(!OBC_Mission_CanDownlink(&m));
 m.blackout=false;
 m.simulated_battery_mv=3200;
 assert((OBC_Mission_Tick(&m,270001)&OBC_ACT_LOW_BATT)!=0);
 assert(m.mode==OBC_MODE_SAFE);
 printf("PASS: 3 orbits, one photo/orbit at 45 s, blackout, BENCH and SAFE\n");
 return 0;
}
