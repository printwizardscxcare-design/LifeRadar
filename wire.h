#pragma once
#include <stdint.h>
#include <string.h>

static inline void lr_header(uint8_t *p,uint8_t id,uint8_t src,uint8_t channel,
                             int8_t rssi,const uint8_t *mac,const uint8_t *boot,
                             const uint8_t *cookie,uint32_t seq) {
    memcpy(p,"LR04",4);
    p[4]=id; p[5]=src; p[6]=channel; p[7]=(uint8_t)rssi;
    memcpy(p+8,mac,6); memcpy(p+14,boot,8); memcpy(p+22,cookie,8);
    p[30]=seq>>24; p[31]=seq>>16; p[32]=seq>>8; p[33]=seq;
}
