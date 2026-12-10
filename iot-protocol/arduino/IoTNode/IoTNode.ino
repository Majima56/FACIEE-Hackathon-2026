#include "IoTLink.h"
#include "Secrets.h"

IoTLink link(Serial1, IOT_SSID, IOT_WIFI_PASSWORD, IOT_IDENTITY, IOT_PSK);
uint8_t pending[384];
uint16_t pendingLen = 0;
uint32_t seenSession=0, lastTelemetry=0;
const char* seenError=nullptr;

// Diagnostic only. No relay or other actuator is operated.
void onCommand(const uint8_t* data, uint16_t size, bool duplicate) {
    (void)duplicate;
    // The test runner sends a JSON nonce with this prefix. Echo it on event.
    const char prefix[]="{\"test\":\"";
    if(size>=sizeof(prefix)-1 && size<=sizeof pending && !memcmp(data,prefix,sizeof(prefix)-1)) {
        memcpy(pending,data,size); pendingLen=size;
    }
    // Add validated, idempotent application commands here.
}
void setup() {
    Serial.begin(115200);
    Serial1.begin(115200);
    link.begin(onCommand);
}
void loop() {
    link.poll();
    if(strcmp(link.lastError(),seenError?seenError:"")!=0) {
        seenError=link.lastError(); Serial.print(F("Link: ")); Serial.println(seenError);
    }
    if(link.sessions()!=seenSession) {
        seenSession=link.sessions(); Serial.println(F("MQTT online"));
        lastTelemetry=millis()-10000UL;
    }
    if(link.idle() && pendingLen) {
        if(link.publish("event",pending,pendingLen)) pendingLen=0;
    } else if(link.idle() && millis()-lastTelemetry>=10000UL) {
        if(link.publish("telemetry","{\"demo\":true}")) lastTelemetry=millis();
    }
    // Read sensors without long blocking delays. Do not write to Serial1 elsewhere.
}
