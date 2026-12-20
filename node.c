#include <assert.h>
#include <unistd.h>
/* ESP-IDF 5.5.x, original ESP32. Generated secrets.h stays in a private build directory. */
#include <errno.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_event.h"
#include "esp_wifi.h"
#include "esp_now.h"
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "nvs_flash.h"
#include "lwip/sockets.h"
#include "mbedtls/md.h"
#include "wire.h"
#include "secrets.h"

static const char *TAG="LifeRadar";
static const uint8_t broadcast[6]={255,255,255,255,255,255};
static QueueHandle_t samples, connections;
static uint8_t boot[8],cookie[8],ap[6];
static uint32_t seq;
static int64_t previous[4];
static const mbedtls_md_info_t *digest;
typedef struct {
    uint8_t peer,channel,mac[6];
    int8_t rssi,iq[128];
} sample_t;

static void csi(void *unused,wifi_csi_info_t *info) {
    if(!info || !info->buf || info->len<128) return;
    sample_t s={0};
    if(memcmp(info->mac,ap,6)!=0){
        if(!PEERS || memcmp(info->mac,station,5)!=0) return;
        s.peer=info->mac[5];
        if(!s.peer || s.peer>NODE_ID) return;
    }
    int64_t now=esp_timer_get_time();
    if(now-previous[s.peer]<21000) return;
    previous[s.peer]=now;
    s.channel=info->rx_ctrl.channel;
    s.rssi=info->rx_ctrl.rssi;
    memcpy(s.mac,info->mac,6);
    memcpy(s.iq,info->buf,128);
    xQueueSend(samples,&s,0);
}

static void network(void *arg,esp_event_base_t base,int32_t event,void *data) {
    bool up=(base==IP_EVENT);
    if(up || event==WIFI_EVENT_STA_DISCONNECTED) xQueueOverwrite(connections,&up);
    if(!up && (event==WIFI_EVENT_STA_START || event==WIFI_EVENT_STA_DISCONNECTED))
        esp_wifi_connect();
}

static int send_frame(int fd,const sample_t *s) {
    uint8_t p[194]={0};
    size_t n=s?162:34;
    lr_header(p,NODE_ID,s?s->peer:255,s?s->channel:0,s?s->rssi:0,
              s?s->mac:ap,boot,cookie,++seq);
    if(s) memcpy(p+34,s->iq,128);
    if(mbedtls_md_hmac(digest,key,sizeof(key),p,n,p+n)!=0) return -1;
    return send(fd,p,n+32,MSG_DONTWAIT);
}

static void receive_ack(int fd) {
    uint8_t ack[64],tag[32];
    for(int i=0;i<8;i++){
        if(recv(fd,ack,sizeof(ack),MSG_DONTWAIT)!=52) return;
        if(memcmp(ack,"LRA4",4) || memcmp(ack+4,boot,8)) continue;
        if(mbedtls_md_hmac(digest,key,sizeof(key),ack,20,tag)!=0) continue;
        unsigned diff=0;
        for(int j=0;j<32;j++) diff|=tag[j]^ack[20+j];
        if(!diff) memcpy(cookie,ack+12,8);
    }
}

void app_main(void) {
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    samples=xQueueCreate(40,sizeof(sample_t));
    connections=xQueueCreate(1,sizeof(bool));
    digest=mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    assert(samples && connections && digest);
    wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT,ESP_EVENT_ANY_ID,network,NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,network,NULL));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    wifi_config_t config={0};
    memcpy(config.sta.ssid,ssid,sizeof(ssid));
    memcpy(config.sta.password,password,sizeof(password));
    config.sta.threshold.authmode=WIFI_AUTH_WPA2_PSK;
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA,&config));
    ESP_ERROR_CHECK(esp_wifi_set_mac(WIFI_IF_STA,station));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    esp_fill_random(boot,sizeof(boot));
    wifi_csi_config_t cc={.lltf_en=true,.htltf_en=false,.stbc_htltf2_en=false,
        .ltf_merge_en=false,.channel_filter_en=false,.manu_scale=false,.shift=0};
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&cc));
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(csi,NULL));
    if(PEERS){
        ESP_ERROR_CHECK(esp_now_init());
        esp_now_peer_info_t peer={.channel=0,.ifidx=WIFI_IF_STA};
        memcpy(peer.peer_addr,broadcast,6);
        ESP_ERROR_CHECK(esp_now_add_peer(&peer));
        esp_now_rate_config_t rate={.phymode=WIFI_PHY_MODE_HT20,.rate=WIFI_PHY_RATE_MCS0_LGI};
        ESP_ERROR_CHECK(esp_now_set_peer_rate_config(peer.peer_addr,&rate));
    }
    struct sockaddr_in dest={.sin_family=AF_INET,.sin_port=htons(48740)};
    dest.sin_addr.s_addr=inet_addr(SERVER_IP);
    bool up=false;
    while(1){
        if(!up && xQueueReceive(connections,&up,portMAX_DELAY)!=pdTRUE) continue;
        if(!up) continue;
        wifi_ap_record_t current;
        if(esp_wifi_sta_get_ap_info(&current)!=ESP_OK){up=false;continue;}
        memcpy(ap,current.bssid,6);
        int fd=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
        if(fd<0 || connect(fd,(struct sockaddr*)&dest,sizeof(dest))<0){
            if(fd>=0) close(fd);
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        xQueueReset(samples);
        ESP_ERROR_CHECK(esp_wifi_set_csi(true));
        ESP_LOGI(TAG,"Node %d connected on channel %u",NODE_ID+1,current.primary);
        int64_t next=0;
        while(xQueueReceive(connections,&up,0)!=pdTRUE){
            int64_t now=esp_timer_get_time();
            if(now>=next){
                send_frame(fd,NULL);
                if(PEERS && NODE_ID<3){
                    const uint8_t probe[]={0x4c,0x52,NODE_ID};
                    esp_now_send(broadcast,probe,sizeof(probe));
                }
                next=now+38000;
            }
            receive_ack(fd);
            sample_t s;
            if(xQueueReceive(samples,&s,1)==pdTRUE) send_frame(fd,&s);
        }
        ESP_ERROR_CHECK(esp_wifi_set_csi(false));
        close(fd);
    }
}
