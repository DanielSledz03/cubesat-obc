#include "obc_sensors.h"
#include "obc_config.h"
static ADC_HandleTypeDef *s_adc;
void OBC_Sensors_Init(ADC_HandleTypeDef *adc){s_adc=adc;}
static uint8_t sample(uint32_t channel,uint16_t *value) {
 ADC_ChannelConfTypeDef c={0};uint32_t sum=0;
 *value=0; c.Channel=channel;c.Rank=ADC_REGULAR_RANK_1;
 c.SamplingTime=ADC_SAMPLETIME_247CYCLES_5;c.SingleDiff=ADC_SINGLE_ENDED;
 c.OffsetNumber=ADC_OFFSET_NONE;
 if(HAL_ADC_ConfigChannel(s_adc,&c)!=HAL_OK) return 1;
 for(unsigned i=0;i<8;i++) {
  if(HAL_ADC_Start(s_adc)!=HAL_OK) {HAL_ADC_Stop(s_adc);return 1;}
  if(HAL_ADC_PollForConversion(s_adc,10)!=HAL_OK) {HAL_ADC_Stop(s_adc);return 1;}
  sum+=HAL_ADC_GetValue(s_adc);HAL_ADC_Stop(s_adc);
 }
 *value=(uint16_t)((sum+4U)/8U);
 return (*value==0U||*value>=4095U)?2:0;
}
void OBC_Sensors_Poll(OBC_Temperatures *out) {
 if(s_adc==NULL){out->status_mcu=out->status_sd=1;return;}
 out->status_mcu=sample(ADC_CHANNEL_2,&out->raw_mcu);
 out->status_sd=sample(ADC_CHANNEL_3,&out->raw_sd);
 out->samples++;
}
bool OBC_Sensors_McuTooHot(const OBC_Temperatures *t) {
 return t->status_mcu==0 && t->raw_mcu<OBC_NTC_HIGH_TEMP_ADC;
}
