#pragma once
#include <stdint.h>
#include <stddef.h>
extern uint32_t fakeMillis;
inline uint32_t millis(){return fakeMillis;}
class Stream { public: virtual int available()=0; virtual int read()=0; virtual size_t write(uint8_t)=0; virtual ~Stream(){}; };
