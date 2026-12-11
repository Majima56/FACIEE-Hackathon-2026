#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>

// Exactly two ASCII strings. No allocation, escapes, duplicate or extra keys.
struct HomeCommand { char id[33]; char cmd[32]; };
inline void skipSpace(const uint8_t*& p, const uint8_t* end) {
  while (p < end && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) ++p;
}
inline bool commandString(const uint8_t*& p, const uint8_t* end, char* out, size_t cap) {
  skipSpace(p, end);
  if (p == end || *p++ != '"') return false;
  size_t n = 0;
  while (p < end && *p != '"') {
    if (*p < 32 || *p > 126 || *p == '\\' || n + 1 >= cap) return false;
    out[n++] = *p++;
  }
  if (p == end) return false;
  ++p; out[n] = 0; return true;
}
inline bool parseHomeCommand(const uint8_t* data, uint16_t length, HomeCommand& out) {
  if (!data || length > 128) return false;
  const uint8_t* p = data; const uint8_t* end = data + length;
  HomeCommand parsed = {}; bool id = false, cmd = false;
  skipSpace(p, end);
  if (p == end || *p++ != '{') return false;
  for (uint8_t i = 0; i < 2; ++i) {
    char key[4];
    if (!commandString(p, end, key, sizeof key)) return false;
    skipSpace(p, end);
    if (p == end || *p++ != ':') return false;
    if (!strcmp(key, "id") && !id) {
      if (!commandString(p, end, parsed.id, sizeof parsed.id)) return false;
      id = true;
    } else if (!strcmp(key, "cmd") && !cmd) {
      if (!commandString(p, end, parsed.cmd, sizeof parsed.cmd)) return false;
      cmd = true;
    } else return false;
    skipSpace(p, end);
    if (p == end || *p++ != (i == 0 ? ',' : '}')) return false;
  }
  skipSpace(p, end);
  if (p != end || !id || !cmd || strlen(parsed.id) != 32 || !parsed.cmd[0]) return false;
  for (uint8_t i = 0; i < 32; ++i)
    if (!((parsed.id[i] >= '0' && parsed.id[i] <= '9') ||
          (parsed.id[i] >= 'a' && parsed.id[i] <= 'f'))) return false;
  for (uint8_t i = 0; parsed.cmd[i]; ++i)
    if (!((parsed.cmd[i] >= 'A' && parsed.cmd[i] <= 'Z') ||
          parsed.cmd[i] == ' ' || (parsed.cmd[i] >= '0' && parsed.cmd[i] <= '9'))) return false;
  out = parsed; return true;
}

// PARAMS <dht_ms> <gas_ms> <telemetry_ms>; no signs, trailing data or overflow.
inline bool parseIntervals(const char* cmd, uint32_t& dht, uint32_t& gas, uint32_t& telemetry) {
  if (strncmp(cmd, "PARAMS ", 7)) return false;
  const char* p = cmd + 7;
  uint32_t values[3];
  for (uint8_t i = 0; i < 3; ++i) {
    uint32_t value = 0; uint8_t digits = 0;
    while (*p >= '0' && *p <= '9') {
      if (++digits > 5) return false;
      value = value * 10 + (*p++ - '0');
    }
    if (!digits || value > 60000 || value < (i == 1 ? 100UL : 2000UL)) return false;
    values[i] = value;
    if (i < 2) { if (*p++ != ' ') return false; }
    else if (*p) return false;
  }
  dht = values[0]; gas = values[1]; telemetry = values[2]; return true;
}

// Unsigned decimal field of 1..maxDigits digits; advances p. No signs or overflow.
inline bool commandNumber(const char*& p, uint8_t maxDigits, uint32_t& value) {
  value = 0; uint8_t digits = 0;
  while (*p >= '0' && *p <= '9') {
    if (++digits > maxDigits) return false;
    value = value * 10 + (uint32_t)(*p++ - '0');
  }
  return digits > 0;
}

// OUT <pin> <0|1>. The pin is checked against the firmware's own allowlist by the caller.
inline bool parseOutput(const char* cmd, uint8_t& pin, bool& on) {
  if (strncmp(cmd, "OUT ", 4)) return false;
  const char* p = cmd + 4; uint32_t value, level;
  if (!commandNumber(p, 2, value) || *p++ != ' ' || !commandNumber(p, 1, level) || *p || level > 1) return false;
  pin = (uint8_t)value; on = level == 1; return true;
}

// PULSE <pin> <on_ms> <off_ms> <count>: on 100..10000 ms, off 0 or 100..10000 ms,
// count 1..600; repeated pulses need an off phase. Bounded so an output always returns off.
inline bool parsePulse(const char* cmd, uint8_t& pin, uint16_t& onMs, uint16_t& offMs, uint16_t& count) {
  if (strncmp(cmd, "PULSE ", 6)) return false;
  const char* p = cmd + 6; uint32_t value[4];
  for (uint8_t i = 0; i < 4; ++i) {
    if (!commandNumber(p, i == 0 ? 2 : 5, value[i])) return false;
    if (i < 3) { if (*p++ != ' ') return false; }
    else if (*p) return false;
  }
  if (value[1] < 100 || value[1] > 10000 || value[2] > 10000 || (value[2] && value[2] < 100)
      || value[3] < 1 || value[3] > 600 || (value[3] > 1 && !value[2])) return false;
  pin = (uint8_t)value[0]; onMs = (uint16_t)value[1]; offMs = (uint16_t)value[2]; count = (uint16_t)value[3];
  return true;
}

