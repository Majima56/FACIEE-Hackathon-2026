# Hackathon 2026 IoT transport

**Current source layout, 2026-12-10:** the user moved the preserved Arduino
diagnostic sketch and transport to `../SmartHome/IoTNode/`. The sensor application
is in `../SmartHome/Arduino to Rasp/`; follow its PROTOCOL.md for a source-only
preparation using the existing local Secrets.h. The paired service already works;
do not rerun historical provisioning/bring-up below for this application update.
Those original bootstrap paths do not reflect the moved source tree. No Pi
service, pairing keys or ESP firmware changes are needed.

A small implementation of the already verified Arduino MEGA / ESP8266 / Raspberry Pi link. ESP-AT 2.3.0.0, hardware Serial1 at 115200, TLS 1.2 PSK with PSK-AES128-GCM-SHA256 (0x00A8), MQTT 3.1.1 clean sessions, QoS 1, non-retained messages. No Pi configuration changes or new credentials. Arduino upload replaces the temporary serial bridge sketch, not the ESP firmware.

## Bring-up (CachyOS + DietPi)

1. Extract the archive on the computer and enter `iot-protocol/`.
2. On Pi, retrieve existing device PSK:
   ```bash
   sudo python3 -c 'print(bytes.fromhex(next(line.split(":")[1].strip() for line in open("/etc/mosquitto/iot/psk") if line.startswith("esp8266-01:"))).decode("ascii"))'
   ```
3. Computer: `python provision.py`, paste Wi-Fi passphrase and device ASCII PSK. The generated `arduino/IoTNode/Secrets.h` is ignored by git. Both input prompts are visible. Do not copy secrets into Git or chat.
4. Close miniterm. Compile and upload with the existing Arduino IDE bundled CLI (fish):
   ```fish
   set cli /opt/arduino-ide/resources/app/lib/backend/resources/arduino-cli
   $cli compile --upload --fqbn arduino:avr:mega:cpu=atmega2560 -p /dev/ttyACM0 arduino/IoTNode
   ```
   No ESP jumper changes required. The demo automatically connects and emits telemetry every 10 seconds. It only echoes diagnostic commands on the `event` topic. It drives no sensors or actuators. USB debug serial prints link status but no credentials.
5. Copy the `pi/` directory to the Pi using the existing SSH/SFTP connection. Example from the computer (existing SSH alias `DietPi`):
   ```fish
   scp -r pi DietPi:~/iot-protocol-pi
   ```
6. On Pi, with no other controller or test-node client active:
   ```bash
   sudo python3 ~/iot-protocol-pi/test_protocol.py
   ```
   Uses installed libmosquitto and mosquitto_pub. The suite validates telemetry, unique command echo, incorrect PSK, wildcard read isolation using `test-node`, ESP write ACL denial and recovery after intentional duplicate-identity takeover. No manual timing or serial input. It exits 0 if all tests passed, otherwise 1. It can take several minutes if the device is unavailable. Use `--skip-takeover` to omit the disruptive last two tests. Do not run while real actuators are active. The negative write probes briefly use the ESP identity and may cause a race with its reconnect; the subsequent echo verifies recovery. The existing ESP-specific ACL is assumed installed.

## Arduino API

`IoTLink.h` is a header-only component; include it in your sketch. Instantiate once with a `Stream` (Serial1), SSID, Wi-Fi passphrase, device identity and ASCII PSK. The optional broker host defaults to 192.168.50.1, port is fixed at 8883. Keep all passed strings alive for the lifetime of the instance.

- `begin(onCommand)` initializes the state machine. `onCommand(const uint8_t* data, uint16_t length, bool duplicate)` is invoked for matching non-retained commands (QoS 0 or 1). Data is borrowed until callback returns. It is not NUL terminated. Copy if needed. Callback must return promptly and must not invoke publish.
- `poll()` services incoming UART data, sends paced commands (one character every 3 ms, without sleep), processes MQTT packets, handles connection establishment, subscription, acknowledgements, PINGREQ/PINGRESP and exponential reconnect backoff. Call continuously, including while offline. Do not block or disable interrupts for long intervals. Active +IPD mode relies on draining the Arduino UART promptly; the stock Mega UART receive buffer is small. Timing-sensitive sensor routines may need scheduling changes.
- `connected()` reports accepted MQTT session with command subscription; `idle()` indicates publication slot available. `publish("telemetry", "{...}")` or `publish(suffix, bytes, length)` queues one non-retained QoS 1 packet (max 384 payload bytes). Allowed suffixes: telemetry, event, state, status, capabilities. `acknowledged()` counts received PUBACKs, not downstream delivery. `sessions()` counts successful sessions. `lastError()` gives the latest link diagnostic.
- Use `millis()` scheduling, not `delay()` in application logic. Keep alarm detection, safety behavior and local control independent of the network. The MQTT callback must parse/validate application commands and make actions idempotent. QoS 1 duplicates are possible. The library intentionally does not replay pending outgoing messages after disconnect; republish current sensor state or queue important events in application code.
- The demo sketch only publishes `{"demo":true}` and echoes JSON beginning with `{"test":"` on the event topic. Replace those behaviors with real sensors and validated command handlers; retain the transport object and poll loop.

## Pi API

`pi/controller.py` is a small Python binding to installed libmosquitto; no pip environment needed. It uses a single MQTT session for sending and receiving, as required by the existing identity-as-client-ID configuration. It exposes a bounded in-memory receive queue and a synchronous `poll()` method. No background threads; call regularly (or run in a dedicated worker). Example:

```python
from controller import Controller

with Controller(psk=controller_psk_hex) as c:
    c.subscribe_devices()
    c.command('esp8266-01', {'test': 'hello'})
    while True:
        c.poll()
        while c.messages:
            topic, payload, retained = c.messages.popleft()
            print(topic, payload)
```

Pass the controller's hexadecimal PSK (NOT the ESP ASCII key) from a protected service credential file. If `psk` is omitted, the binding reads `/etc/mosquitto/iot/psk`; convenient for root-run diagnostics, but do not grant the production web backend access to the full PSK database. `poll()` raises on connection loss; an application supervisor should reconstruct the Controller and resubscribe. `publish()` waits for QoS 1 ACK, not application execution. No automatic Pi-side reconnect or durable queue. Never let browsers or ordinary web clients access PSKs.

## Local verification and limitations

Run `g++ -std=c++11 -Wall -Wextra -Werror -Itests -Iarduino/IoTNode tests/sim.cpp -o /tmp/iot-sim && /tmp/iot-sim` from package root. The simulated ESP tests actual Arduino transport code: Wi-Fi join, retry, packet encoding, inbound fragmented messages, retained command suppression, keepalive and reconnect. Python syntax checked. Actual AVR compile, USB upload, libmosquitto runtime and real hardware suite require your equipment. No fabricated credentials included. Existing PSK and Wi-Fi password were exposed in chat: rotate before deployment; update local `Secrets.h` and broker credentials together. PSK-AES128-GCM-SHA256 lacks forward secrecy. Device PSK extracted from firmware permits that identity to be impersonated. No hardware reset line is assumed, so an unresponsive ESP that cannot answer AT may require physical reset. Read isolation is tested against existing test-node as a reciprocal case, not via a live wildcard subscription on the ESP identity. Tests are not a complete security audit.
