#include "obc_mission.h"
#include "obc_config.h"
#include <limits.h>
void OBC_Mission_Init(OBC_Mission *m,uint32_t now) {
 m->mode=OBC_MODE_BENCH;
 m->blackout=false; m->in_contact=true; m->auto_photo_enabled=false;
 m->epoch_ms=now; m->last_photo_orbit=UINT32_MAX;
 m->orbit_ms=OBC_ORBIT_PERIOD_MS;
 m->contact_window_ms=OBC_CONTACT_WINDOW_MS;
 m->photo_at_ms=OBC_PHOTO_AT_MS;
 m->simulated_battery_mv=3700U;
}
void OBC_Mission_SetMode(OBC_Mission *m,uint8_t mode,uint32_t now) {
 if (mode!=OBC_MODE_BENCH&&mode!=OBC_MODE_AUTONOMOUS&&mode!=OBC_MODE_SAFE) return;
 m->mode=mode; m->epoch_ms=now; m->last_photo_orbit=UINT32_MAX;
 m->auto_photo_enabled=(mode==OBC_MODE_AUTONOMOUS);
 m->in_contact=true; /* the orbit simulation begins at a contact window */
}
bool OBC_Mission_CanDownlink(const OBC_Mission *m) {
 return !m->blackout && m->in_contact;
}
uint32_t OBC_Mission_OrbitNumber(const OBC_Mission *m,uint32_t now) {
 if(m->mode!=OBC_MODE_AUTONOMOUS||m->orbit_ms==0U)return 0U;
 return ((uint32_t)(now-m->epoch_ms)/m->orbit_ms)+1U;
}
uint32_t OBC_Mission_OrbitElapsed(const OBC_Mission *m,uint32_t now) {
 if(m->mode!=OBC_MODE_AUTONOMOUS||m->orbit_ms==0U)return 0U;
 return (uint32_t)(now-m->epoch_ms)%m->orbit_ms;
}
uint8_t OBC_Mission_Tick(OBC_Mission *m,uint32_t now) {
 uint8_t a=OBC_ACT_NONE;
 if(m->mode==OBC_MODE_AUTONOMOUS) {
   uint32_t total=(uint32_t)(now-m->epoch_ms);
   uint32_t orbit=total/m->orbit_ms;
   uint32_t elapsed=total%m->orbit_ms;
   bool contact=elapsed<m->contact_window_ms;
   if(contact!=m->in_contact) { m->in_contact=contact; a|=contact?OBC_ACT_CONTACT_OPEN:OBC_ACT_CONTACT_CLOSE; }
   if(m->auto_photo_enabled&&elapsed>=m->photo_at_ms&&m->last_photo_orbit!=orbit) {
     /* At most one schedule event for the current orbit. A delayed main loop
      * never backfills old orbits and never duplicates the current task. */
     m->last_photo_orbit=orbit;
     a|=OBC_ACT_PHOTO_DUE;
   }
   if(m->simulated_battery_mv<3300U) { m->mode=OBC_MODE_SAFE; m->in_contact=true; a|=OBC_ACT_LOW_BATT; }
 } else {m->in_contact=true;}
 return a;
}
