#ifndef OBC_MISSION_H
#define OBC_MISSION_H
#include <stdint.h>
#include <stdbool.h>
#include "obc_protocol.h"
typedef struct {
 uint8_t mode;
 bool blackout;
 bool in_contact;
 bool auto_photo_enabled;
 uint32_t epoch_ms;
 uint32_t last_photo_orbit;
 uint32_t orbit_ms;
 uint32_t contact_window_ms;
 uint32_t photo_at_ms;
 uint16_t simulated_battery_mv; /* synthetic value; never reported as real EPS */
} OBC_Mission;
enum { OBC_ACT_NONE=0, OBC_ACT_CONTACT_OPEN=1, OBC_ACT_CONTACT_CLOSE=2,
       OBC_ACT_PHOTO_DUE=4, OBC_ACT_LOW_BATT=8 };
void OBC_Mission_Init(OBC_Mission *m,uint32_t now);
void OBC_Mission_SetMode(OBC_Mission *m,uint8_t mode,uint32_t now);
uint8_t OBC_Mission_Tick(OBC_Mission *m,uint32_t now);
bool OBC_Mission_CanDownlink(const OBC_Mission *m);
uint32_t OBC_Mission_OrbitNumber(const OBC_Mission *m,uint32_t now);
uint32_t OBC_Mission_OrbitElapsed(const OBC_Mission *m,uint32_t now);
#endif
