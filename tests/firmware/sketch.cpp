#include <cassert>
#include <iostream>
// Secrets.h is supplied as an empty temporary include by test_firmware.py.
#include "../../Arduino to Rasp/arduinocode.ino"
uint32_t fakeMillis = 0;
int writes = 0, relayLevel = -1, pinModeCalls = 0;
FakeSerial Serial, Serial1;
FakeSPI SPI;

void command(const char* cmd, const char* id) {
  std::string data = std::string("{\"id\":\"") + id + "\",\"cmd\":\"" + cmd + "\"}";
  onCommand((const uint8_t*)data.data(), data.size(), false);
}
bool parses(const std::string& raw) {
  HomeCommand command;
  return parseHomeCommand((const uint8_t*)raw.data(), raw.size(), command);
}
int main() {
  const char* id1 = "11111111111111111111111111111111";
  const char* id2 = "22222222222222222222222222222222";
  assert(parses(" { \"cmd\" : \"PING\", \"id\" : \"11111111111111111111111111111111\" } \n"));
  for (const auto& raw : {
      "{}", "[]", "{\"id\":\"x\",\"cmd\":\"PING\"}",
      "{\"cmd\":\"PING\",\"cmd\":\"PING\"}",
      "{\"cmd\":\"PING\",\"id\":\"11111111111111111111111111111111\",\"x\":1}",
      "{\"cmd\":\"PING\",\"id\":\"11111111111111111111111111111111\"}trailing",
      "{\"cmd\":\"RELAY 1\\n\",\"id\":\"11111111111111111111111111111111\"}",
      "{\"cmd\":null,\"id\":\"11111111111111111111111111111111\"}"}) assert(!parses(raw));
  assert(!parses(std::string(500, 'x')));
  setup();
  assert(writes == 1 && relayLevel == HIGH && pinModeCalls == 1);
  loop(); assert(link.payloads.empty());
  link.online = true; link.session = 1;
  fakeMillis = 2000; loop(); loop();
  assert(link.payloads[0].find("\"type\":\"boot\"") != std::string::npos);
  assert(link.payloads[1].find("\"type\":\"telemetry\"") != std::string::npos);
  command("RELAY 1", id1); loop(); loop();
  assert(relayOn && relayLevel == LOW && writes == 2);
  command("RELAY 0", id2); loop(); loop();
  assert(!relayOn && relayLevel == HIGH && writes == 3);
  command("RELAY 1", id1); loop();
  assert(!relayOn && writes == 3);  // remembered ID never re-executes or replays stale state
  const auto good = std::string("{\"id\":\"") + id1 + "\",\"cmd\":\"RELAY 1\"}";
  const auto bad = good + "suffix";
  onCommand((const uint8_t*)bad.data(), bad.size(), false); loop();
  assert(writes == 3);
  command("READ ALL", "33333333333333333333333333333333"); loop();
  command("PING", "44444444444444444444444444444444"); loop();
  command("INFO", "55555555555555555555555555555555"); loop();
  rfid.card = true; fakeMillis += 100; loop();
  for (int i = 0; i < 10; ++i) loop();
  link.online = false; loop();
  assert(eventCount == 0 && !commandPending);
  link.online = true; ++link.session; loop();
  assert(link.payloads.back().find("\"type\":\"telemetry\"") != std::string::npos);
  dhtError = true;
  char failedSample[300]; fullTelemetry(failedSample, sizeof failedSample, nullptr);
  link.payloads.emplace_back(failedSample);
  for (const auto& payload : link.payloads) std::cout << payload << '\n';
}
