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
extern int pinLevels[70], pinWrites[70];
inline uint32_t millis() { return fakeMillis; }
void yield();
// "writes"/relayLevel describe the relay (D4); every pin keeps its own level.
inline void digitalWrite(int pin, int level) {
  pinLevels[pin] = level; ++pinWrites[pin];
  if (pin == 4) { ++writes; relayLevel = level; }
}
// An output must have its latch written (off) before it becomes an output.
inline void pinMode(int pin, int mode) { if (mode == OUTPUT) { ++pinModeCalls; if (!pinWrites[pin]) abort(); } }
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
