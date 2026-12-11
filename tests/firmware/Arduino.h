#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
using byte = uint8_t;
const int A1 = 15, INPUT = 0, OUTPUT = 1, LOW = 0, HIGH = 1;
extern uint32_t fakeMillis;
extern int writes, relayLevel, pinModeCalls;
inline uint32_t millis() { return fakeMillis; }
void yield();
inline void digitalWrite(int, int level) { ++writes; relayLevel = level; }
inline void pinMode(int, int mode) { if (mode == OUTPUT) { ++pinModeCalls; if (!writes) abort(); } }
inline int digitalRead(int) { return 1; }
inline int analogRead(int) { return 187; }
inline char* dtostrf(double value, signed char, unsigned char precision, char* out) {
  sprintf(out, "%.*f", precision, value); return out;
}
#define F(text) text
struct FakeSerial {
  void begin(int) {}
  int availableForWrite() { return 64; }
  void print(const char*) {}
  void println(const char*) {}
  void println(unsigned long) {}
};
extern FakeSerial Serial, Serial1;
