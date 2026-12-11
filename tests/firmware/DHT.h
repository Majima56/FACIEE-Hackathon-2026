#pragma once
#include "Arduino.h"
const int DHT11 = 11;
class DHT {
public:
  unsigned reads = 0;
  DHT(int, int) {}
  void begin() {}
  float readHumidity() { ++reads; return 45; }
  float readTemperature() { return 23.5; }
};
