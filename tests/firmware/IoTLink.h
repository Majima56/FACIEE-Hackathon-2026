#pragma once
#include "Arduino.h"
#include <string>
#include <vector>
class IoTLink {
public:
  using Handler = void (*)(const uint8_t*, uint16_t, bool);
  Handler handler = nullptr;
  bool online = false;
  bool busy = false;
  uint32_t session = 0;
  unsigned polls = 0;
  std::vector<std::string> payloads;
  IoTLink(FakeSerial&, const char*, const char*, const char*, const char*) {}
  void begin(Handler h) { handler = h; }
  void poll() { ++polls; }
  bool connected() { return online; }
  bool idle() { return online && !busy; }
  bool canReadTimingSensitiveSensor() { return !busy; }
  const char* lastError() { return online ? "none" : "starting"; }
  uint32_t sessions() { return session; }
  uint32_t acknowledged() { return payloads.size(); }
  bool publish(const char*, const char* data) {
    if (!online) return false;
    if (strlen(data) > 384) abort();
    payloads.emplace_back(data); return true;
  }
};
// Fake transport only; never use these placeholders to provision a device.
#define IOT_SSID "test-only"
#define IOT_WIFI_PASSWORD "test-only"
#define IOT_IDENTITY "test-only"
#define IOT_PSK "test-only"
