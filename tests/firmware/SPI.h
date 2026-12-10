#pragma once
#include "Arduino.h"
struct FakeSPI { void begin() {} };
extern FakeSPI SPI;
