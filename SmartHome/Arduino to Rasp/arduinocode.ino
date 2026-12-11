/*
 * Osoyoo Mega acquisition over the existing ESP-AT / IoTLink transport.
 * Build instructions and application schemas: PROTOCOL.md.
 * Serial1 belongs exclusively to IoTLink; USB Serial is diagnostics only.
 * Pi owns decisions. No relay automation. Pin assignments preserved from source.
 * Outputs (doors, lights) switch only on explicit OUT/PULSE commands, only on the
 * compiled-in OUTPUT_PINS allowlist, and start off at boot. Pi decides when.
 */
#include <SPI.h>
#include <MFRC522.h>
#include <DHT.h>
#include "IoTLink.h"     // supplied SmartHome/IoTNode/IoTLink.h
#include "Secrets.h"     // existing local device provisioning; never commit
#include "Command.h"

#define PIN_GAZ_ANALOG A1
#define PIN_PIR 2
#define PIN_DHT 5
#define PIN_RELEU 4
#define PIN_RFID_SS 48
#define PIN_RFID_RST 49
#define RELEU_ACTIV_LOW true

// Output allowlist: the relay plus free Mega header pins D22-D29 (active-high).
// Check wiring, voltage and the actuator's safe state before connecting a load.
const uint8_t OUTPUT_PINS[] = {PIN_RELEU, 22, 23, 24, 25, 26, 27, 28, 29};
const uint8_t OUTPUT_COUNT = sizeof OUTPUT_PINS / sizeof OUTPUT_PINS[0];
struct OutputState { bool on; uint16_t onMs, offMs, remaining; uint32_t next; };
OutputState outputs[OUTPUT_COUNT] = {};

DHT dht(PIN_DHT, DHT11);
MFRC522 rfid(PIN_RFID_SS, PIN_RFID_RST);
IoTLink link(Serial1, IOT_SSID, IOT_WIFI_PASSWORD, IOT_IDENTITY, IOT_PSK);

bool relayOn = false, motion = false, dhtError = true;
float temperature = 0, humidity = 0;
int gasRaw = 0;
uint32_t tDht = 0, tGas = 0, tRfid = 0, tTelemetry = 0, seenSession = 0;
uint32_t intervalDht = 2000, intervalGas = 1000, intervalTelemetry = 2000;
bool bootPending = true, telemetryDue = true;
bool eventSinceTelemetry = true;
const char* reportedLinkError = nullptr;
uint32_t reportedLinkSession = 0;
uint32_t tLinkHeartbeat = 0;
bool pollWhileReadingCard = false;
HomeCommand pendingCommand;
bool commandPending = false;
char enrollmentId[33] = "";
uint32_t enrollmentUntil = 0;

// Fixed FIFO for transient events; telemetry uses the latest sample separately.
// At most four queued events, one staged command and four remembered IDs.
char events[4][300];
uint8_t eventHead = 0, eventCount = 0;
char completedIds[4][33] = {};
uint8_t completedNext = 0;

void queueEvent(const char* payload) {
  if (eventCount >= 4) return;
  strncpy(events[(eventHead + eventCount) % 4], payload, sizeof events[0] - 1);
  events[(eventHead + eventCount) % 4][sizeof events[0] - 1] = 0;
  ++eventCount;
}

void onCommand(const uint8_t* data, uint16_t size, bool duplicate) {
  (void)duplicate;  // Request IDs, not MQTT DUP, identify application duplicates.
  if (commandPending) return;
  HomeCommand parsed;
  if (parseHomeCommand(data, size, parsed)) {
    pendingCommand = parsed;
    commandPending = true;
  }
}

int8_t outputIndex(uint8_t pin) {
  for (uint8_t i = 0; i < OUTPUT_COUNT; ++i) if (OUTPUT_PINS[i] == pin) return i;
  return -1;
}

void writeOutput(uint8_t i, bool on) {
  const bool activeLow = OUTPUT_PINS[i] == PIN_RELEU && RELEU_ACTIV_LOW;
  digitalWrite(OUTPUT_PINS[i], (on != activeLow) ? HIGH : LOW);
  outputs[i].on = on;
  if (OUTPUT_PINS[i] == PIN_RELEU) relayOn = on;
}

void writeRelay(bool on) {
  outputs[0].remaining = 0;  // An explicit state cancels a running pulse.
  writeOutput(0, on);
}

// Non-blocking pulse/blink service; every pulse ends with the output off.
void servicePulses(uint32_t now) {
  for (uint8_t i = 0; i < OUTPUT_COUNT; ++i) {
    OutputState& o = outputs[i];
    if (!o.remaining || (int32_t)(now - o.next) < 0) continue;
    if (o.on) {
      writeOutput(i, false);
      if (--o.remaining) o.next = now + o.offMs;
    } else {
      writeOutput(i, true);
      o.next = now + o.onMs;
    }
    if (OUTPUT_PINS[i] == PIN_RELEU) telemetryDue = true;
  }
}

void outputList(char* out, size_t cap) {
  size_t n = 0; out[0] = 0;
  for (uint8_t i = 0; i < OUTPUT_COUNT && n + 4 < cap; ++i)
    n += snprintf(out + n, cap - n, i ? ",%u" : "%u", OUTPUT_PINS[i]);
}

void sampleDht() {
  float h = dht.readHumidity(), t = dht.readTemperature();
  dhtError = isnan(h) || isnan(t) || t < -40 || t > 80 || h < 0 || h > 100;
  if (!dhtError) { temperature = t; humidity = h; }
}

void dhtFields(char* out, size_t cap) {
  if (dhtError) snprintf(out, cap, "\"error\":1");
  else {
    // AVR snprintf does not enable float formatting by default.
    char t[12], h[12];
    dtostrf(temperature, 0, 1, t); dtostrf(humidity, 0, 0, h);
    snprintf(out, cap, "\"temp\":%s,\"hum\":%s", t, h);
  }
}

void fullTelemetry(char* out, size_t cap, const char* id) {
  char fields[48], correlation[48] = "";
  dhtFields(fields, sizeof fields);
  if (id) snprintf(correlation, sizeof correlation, ",\"id\":\"%s\"", id);
  snprintf(out, cap,
    "{\"ts\":%lu,\"type\":\"telemetry\"%s,\"dht\":{%s,\"sample_ts\":%lu},\"gas\":{\"raw\":%d,\"sample_ts\":%lu},"
    "\"pir\":{\"motion\":%d},\"relay\":{\"on\":%d}}",
    (unsigned long)millis(), correlation, fields, (unsigned long)tDht, gasRaw, (unsigned long)tGas, motion ? 1 : 0, relayOn ? 1 : 0);
}

void executeCommand() {
  if (!commandPending || eventCount >= 4) return;
  commandPending = false;
  for (uint8_t i = 0; i < 4; ++i) {
    if (!strcmp(completedIds[i], pendingCommand.id)) {
      // Do not republish a historical relay result as if it were current state.
      return;
    }
  }
  const char* cmd = pendingCommand.cmd;
  char out[300], fields[160];
  const char* type = "error";
  uint32_t requestedDht, requestedGas, requestedTelemetry;
  bool parameters = parseIntervals(cmd, requestedDht, requestedGas, requestedTelemetry);
  uint8_t pin = 0; bool level = false; uint16_t onMs = 0, offMs = 0, count = 0;
  const bool setOutput = parseOutput(cmd, pin, level);
  const bool pulse = !setOutput && parsePulse(cmd, pin, onMs, offMs, count);
  const int8_t output = (setOutput || pulse) ? outputIndex(pin) : -1;
  if (parameters) {
    intervalDht = requestedDht; intervalGas = requestedGas; intervalTelemetry = requestedTelemetry;
    telemetryDue = true;
  }
  strcpy(fields, "\"msg\":\"unsupported command\"");
  if ((setOutput || pulse) && output < 0) {
    strcpy(fields, "\"msg\":\"output pin not allowed\"");
  } else if (setOutput || pulse) {
    OutputState& o = outputs[output];
    o.remaining = 0;
    writeOutput(output, pulse ? true : level);
    if (pulse) { o.onMs = onMs; o.offMs = offMs; o.remaining = count; o.next = millis() + onMs; }
    type = "output";
    snprintf(fields, sizeof fields, "\"pin\":%u,\"on\":%d,\"pulse\":%d", pin, o.on ? 1 : 0, pulse ? 1 : 0);
    if (pin == PIN_RELEU) telemetryDue = true;
  } else if (!strcmp(cmd, "RELAY 1") || !strcmp(cmd, "RELAY 0")) {
    writeRelay(cmd[6] == '1');
    type = "relay"; snprintf(fields, sizeof fields, "\"on\":%d", relayOn ? 1 : 0);
    telemetryDue = true;
  } else if (!strcmp(cmd, "PING")) {
    type = "ack"; strcpy(fields, "\"cmd\":\"PING\"");
  } else if (!strcmp(cmd, "ENROLL")) {
    strcpy(enrollmentId, pendingCommand.id);
    enrollmentUntil = millis() + 60000UL;
    type = "ack"; strcpy(fields, "\"cmd\":\"ENROLL\"");
  } else if (!strcmp(cmd, "READ DHT")) {
    type = "dht"; dhtFields(fields, sizeof fields);
    size_t n = strlen(fields);
    snprintf(fields + n, sizeof fields - n, ",\"sample_ts\":%lu", (unsigned long)tDht);
  } else if (!strcmp(cmd, "READ GAS")) {
    type = "gas"; snprintf(fields, sizeof fields, "\"raw\":%d,\"sample_ts\":%lu", gasRaw, (unsigned long)tGas);
  } else if (!strcmp(cmd, "READ PIR")) {
    type = "pir"; snprintf(fields, sizeof fields, "\"motion\":%d", motion ? 1 : 0);
  } else if (!strcmp(cmd, "READ RELAY")) {
    type = "relay"; snprintf(fields, sizeof fields, "\"on\":%d", relayOn ? 1 : 0);
  } else if (!strcmp(cmd, "INFO") || parameters) {
    type = "info";
    char pins[40]; outputList(pins, sizeof pins);
    snprintf(fields, sizeof fields, "\"fw\":\"iot-2\",\"rfid_enrollment\":1,\"outputs\":\"%s\",\"telemetry_ms\":%lu,\"dht_ms\":%lu,\"gas_ms\":%lu",
             pins, (unsigned long)intervalTelemetry, (unsigned long)intervalDht, (unsigned long)intervalGas);
  }
  if (!strcmp(cmd, "READ ALL")) fullTelemetry(out, sizeof out, pendingCommand.id);
  else snprintf(out, sizeof out, "{\"ts\":%lu,\"type\":\"%s\",\"id\":\"%s\",%s}",
                (unsigned long)millis(), type, pendingCommand.id, fields);
  strcpy(completedIds[completedNext], pendingCommand.id);
  completedNext = (completedNext + 1) % 4;
  queueEvent(out);
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(115200);
  pinMode(PIN_PIR, INPUT);
  // Set each output latch (off) before making the pin an output.
  for (uint8_t i = 0; i < OUTPUT_COUNT; ++i) {
    writeOutput(i, false);
    pinMode(OUTPUT_PINS[i], OUTPUT);
  }
  dht.begin(); SPI.begin(); rfid.PCD_Init();
  motion = digitalRead(PIN_PIR) == HIGH;
  gasRaw = analogRead(PIN_GAZ_ANALOG);
  link.begin(onCommand);
}

// AVR calls this weak Arduino hook from MFRC522's wait loops. Keep the ESP UART
// serviced while the reader is waiting, including when there is no card.
void yield() {
  if (!pollWhileReadingCard) return;
  pollWhileReadingCard = false;  // Link polling must never reenter this hook.
  link.poll();
  pollWhileReadingCard = true;
}

void reportLinkStatus() {
  // USB diagnostics only. Check buffer space so printing never stalls Serial1.
  const char* error = link.lastError();
  if ((!reportedLinkError || strcmp(error, reportedLinkError)) && Serial.availableForWrite() >= 48) {
    Serial.print(F("IoT link: "));
    Serial.println(error);
    reportedLinkError = error;
  }
  if (link.sessions() != reportedLinkSession && Serial.availableForWrite() >= 32) {
    reportedLinkSession = link.sessions();
    Serial.print(F("IoT MQTT session: "));
    Serial.println((unsigned long)reportedLinkSession);
  }
  uint32_t now = millis();
  if (now - tLinkHeartbeat >= 10000UL && Serial.availableForWrite() >= 61) {
    char status[60];
    snprintf(status, sizeof status, "IoT up=%lus mqtt=%u session=%lu ack=%lu",
             (unsigned long)(now / 1000), link.connected() ? 1U : 0U,
             (unsigned long)link.sessions(), (unsigned long)link.acknowledged());
    Serial.println(status);
    tLinkHeartbeat = now;
  }
}

void loop() {
  link.poll();
  reportLinkStatus();
  uint32_t now = millis();
  servicePulses(now);  // Runs offline too, so a started pulse always finishes off.
  if (enrollmentId[0] && (int32_t)(now - enrollmentUntil) >= 0) enrollmentId[0] = 0;
  // The DHT library masks interrupts for the timing capture. Avoid starting it
  // while Serial1 is handling an AT transaction or an incomplete input frame.
  if (now - tDht >= intervalDht && link.canReadTimingSensitiveSensor()) {
    tDht = now;
    sampleDht();
  }
  link.poll();
  if (now - tGas >= intervalGas) { tGas = now; gasRaw = analogRead(PIN_GAZ_ANALOG); }
  motion = digitalRead(PIN_PIR) == HIGH;
  if (now - tRfid >= 100UL) {
    tRfid = now;
    pollWhileReadingCard = true;
    if (rfid.PICC_IsNewCardPresent() && rfid.PICC_ReadCardSerial()) {
      if (link.connected() && eventCount < 4 && rfid.uid.size <= 10) {
        char uid[21], out[180], enrollment[60] = "";
        for (byte i = 0; i < rfid.uid.size; ++i)
          snprintf(uid + i * 2, 3, "%02X", rfid.uid.uidByte[i]);
        uid[rfid.uid.size * 2] = 0;
        if (enrollmentId[0]) snprintf(enrollment, sizeof enrollment, ",\"enrollment_id\":\"%s\"", enrollmentId);
        snprintf(out, sizeof out, "{\"ts\":%lu,\"type\":\"rfid\",\"uid\":\"%s\"%s}", (unsigned long)now, uid, enrollment);
        queueEvent(out);
        enrollmentId[0] = 0;  // Only one newly scanned card can consume an arm operation.
      }
      rfid.PICC_HaltA(); rfid.PCD_StopCrypto1();
    }
    pollWhileReadingCard = false;
  }
  link.poll();
  if (!link.connected()) {
    eventCount = 0; eventHead = 0; commandPending = false;
    enrollmentId[0] = 0;
    return;
  }
  if (link.sessions() != seenSession) {
    seenSession = link.sessions();
    telemetryDue = true;
    eventSinceTelemetry = true;  // Send a full snapshot first on a new MQTT session.
  }
  executeCommand();
  if (!link.idle()) return;
  // Send boot before the first full sample so it cannot clear newer UI values.
  if (bootPending) {
    char out[48];
    snprintf(out, sizeof out, "{\"ts\":%lu,\"type\":\"boot\"}", (unsigned long)now);
    if (link.publish("event", out)) bootPending = false;
    return;
  }
  const bool due = telemetryDue || now - tTelemetry >= intervalTelemetry;
  // Alternate while both are waiting, so neither periodic telemetry nor an
  // INFO/ENROLL reply can starve behind slow ESP/MQTT publishes.
  if (eventCount && (!due || !eventSinceTelemetry)) {
    if (link.publish("event", events[eventHead])) {
      eventHead = (eventHead + 1) % 4;
      --eventCount;
      eventSinceTelemetry = true;
    }
  } else if (due) {
    char out[300]; fullTelemetry(out, sizeof out, nullptr);
    if (link.publish("telemetry", out)) {
      tTelemetry = now;
      telemetryDue = false;
      eventSinceTelemetry = false;
    }
  }
}
