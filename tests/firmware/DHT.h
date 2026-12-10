#pragma once
#include "Arduino.h"
const int DHT11 = 11;
class DHT {
public:
  DHT(int, int) {}
  void begin() {}
  float readHumidity() { return 45; }
  float readTemperature() { return 23.5; }
};
