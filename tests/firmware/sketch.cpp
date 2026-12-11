#include <cassert>
#include <iostream>
// Secrets.h is supplied as an empty temporary include by test_firmware.py.
#include HOME_SENSOR_SKETCH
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
  command("READ GAS", "99999999999999999999999999999999"); loop();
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
  uint32_t d, g, t;
  assert(parseIntervals("PARAMS 2000 250 3000", d, g, t) && d == 2000 && g == 250 && t == 3000);
  for (const auto& raw : {"PARAMS 0 100 2000", "PARAMS 2000 99 2000", "PARAMS 2000 100 1999",
      "PARAMS 60001 100 2000", "PARAMS 2000 100 99999999999999", "PARAMS -2000 100 2000",
      "PARAMS 2000 100 2000 trailing", "PARAMS 2000  100 2000", "PARAMS 2000 100", "PARAMS"})
    assert(!parseIntervals(raw, d, g, t));
  command("PARAMS 2000 250 3000", "66666666666666666666666666666666"); loop(); loop();
  assert(intervalDht == 2000 && intervalGas == 250 && intervalTelemetry == 3000 && writes == 3);
  command("PARAMS 1 1 1", "77777777777777777777777777777777"); loop();
  assert(intervalDht == 2000 && intervalGas == 250 && intervalTelemetry == 3000 && writes == 3);
  command("ENROLL", "88888888888888888888888888888888"); loop();
  assert(!strcmp(enrollmentId, "88888888888888888888888888888888"));
  rfid.card = true; fakeMillis += 100; loop();
  assert(!enrollmentId[0]);
  for (int i = 0; i < 10; ++i) loop();
  link.online = false; loop();
  assert(eventCount == 0 && !commandPending && !enrollmentId[0]);
  link.online = true; ++link.session; loop();
  assert(link.payloads.back().find("\"type\":\"telemetry\"") != std::string::npos);

  // Each wire slot arrives after telemetry is due. Both queued INFO and the
  // next periodic measurement must still get a turn.
  link.busy = true;
  command("INFO", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"); loop();
  command("INFO", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"); loop();
  assert(eventCount == 2);
  link.busy = false;
  fakeMillis += intervalTelemetry + 500; loop();
  assert(link.payloads.back().find("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa") != std::string::npos);
  fakeMillis += intervalTelemetry + 500; loop();
  assert(link.payloads.back().find("\"type\":\"telemetry\"") != std::string::npos);
  fakeMillis += intervalTelemetry + 500; loop();
  assert(link.payloads.back().find("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb") != std::string::npos);
  assert(eventCount == 0);

  const unsigned reads = dht.reads, polls = link.polls;
  link.busy = true;
  fakeMillis += intervalDht;
  loop();
  assert(dht.reads == reads);  // Do not mask UART interrupts while AT is busy.
  assert(link.polls == polls + 4);  // Three loop polls and one during RFID wait.
  link.busy = false;
  loop();
  assert(dht.reads == reads + 1);

  dhtError = true;
  char failedSample[300]; fullTelemetry(failedSample, sizeof failedSample, nullptr);
  link.payloads.emplace_back(failedSample);
  for (const auto& payload : link.payloads) std::cout << payload << '\n';
}
