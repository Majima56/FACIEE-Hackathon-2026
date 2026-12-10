# Arduino ↔ Raspberry Pi through the installed IoT service

Updated 2026-12-10. The user reports that the secure wireless interface is already
installed as `iot-controller.service` and works, with matching provisioned keys.
This patch uses that interface; it does not change provisioning, keys, MQTT,
broker configuration or the running service. The new **sensor sketch** still
needs an Arduino build/upload and target validation. Local tests use simulated
devices, never the paired hardware.

## Files and runtime

| File | Role |
| --- | --- |
| `arduinocode.ino` | Sensor acquisition and explicit relay commands over `IoTLink` |
| `Command.h` | Bounded parser for the application command envelope |
| `arduino_link.py` | Threaded callback/read/command API and manual CLI using the local service |
| `smart_home_pi_v2.py` | Standalone sensor monitor; `ArduinoSensors` uses IoT, `SerialArduinoSensors` is an explicit legacy fallback |
| `../core/iot.py` | Shared credential-free local-service adapter used by both scripts and the dashboard |
| `../iot-protocol-pi/IoT-interface.md` | Existing service/socket/transport specification and recorded hardware evidence |

No new Python package is required for IoT acquisition. The adapter loads only
`iot-protocol-pi/iot-service/iot_client.py`, relative to the checkout; if that
source is absent in a demo-only copy, it uses the installer-provided
`/usr/local/lib/iot-controller/iot_client.py`. Keep `core/` beside these scripts.
It never imports a live controller or reads keys. The backend account needs
existing `iot-clients` socket access; browser clients do not receive that access.

The previous document described `osoyoo_daq.ino`, `osoyoo_smart_home.ino`, USB
commands and application automations absent from the actual supplied files.
Those claims are superseded here. There are no gas automations, access decisions,
notifications, persistence or new boot services in this implementation.

## Firmware preparation

Keep the tested `iot-protocol-pi/arduino/IoTNode/` diagnostic sketch unchanged.
Prepare a separate Arduino IDE sketch named `SmartHome`, containing:

- `SmartHome.ino`: copy of this directory's `arduinocode.ino` (sketch/file names must match).
- `Command.h`: copy from this directory.
- `IoTLink.h`: unchanged copy from `../iot-protocol-pi/arduino/IoTNode/`.
- `Secrets.h`: your **existing local device** provisioning header for the working
  Arduino/shield. Preserve its matching credentials; do not generate replacements
  or commit this file. `Secrets.h` is ignored in the repository.

Use the existing Mega 2560 board/toolchain and Adafruit DHT sensor library,
Adafruit Unified Sensor and MFRC522. No Arduino JSON library is added. An optional
build-only command, when the existing Arduino CLI/core/libraries are available:

```fish
arduino-cli compile --fqbn arduino:avr:mega /path/to/SmartHome
```

This is a proposed target build command, not an executed AVR build. Check the
compiler's flash/SRAM report and actual wiring before uploading. Uploading resets
the board and applies its startup relay-off command. The new firmware does not
use USB commands; `Serial1` at 115200 belongs exclusively to the existing ESP-AT
transport. USB `Serial` is available for diagnostics.

Pin assignments are preserved from the actual source: gas A1, PIR **D2**, DHT11
D5, relay D4 (active-low), RC522 SS D48/RST D49 and hardware SPI D50–D52. The old
handoff said PIR **D24**, conflicting with the sketch. D2 has been preserved;
physical pin/voltage compatibility, including the shield, remains to be confirmed.
These settings are not a verified wiring guide or proof of a safe load state.

## Telemetry contract

The sketch sends a complete, non-retained QoS 1 snapshot on
`iot/<device>/telemetry`, approximately every two seconds while connected:

```json
{"ts":2000,"type":"telemetry","dht":{"temp":23.5,"hum":45},"gas":{"raw":187},"pir":{"motion":1},"relay":{"on":0}}
```

DHT failure replaces its object with `{"error":1}`. `ts` remains Arduino uptime,
not wall time. DHT is sampled every 2000 ms; gas every 1000 ms; PIR is read in the
main loop. Publishing may lag while a previous MQTT operation completes; target
latency/resource use is unmeasured. DHT timing/interrupt effects alongside the
ESP UART also need real hardware validation.

All four readings share one snapshot because the service caches only the latest
payload per device/topic kind. Sending separate DHT/gas events on the same
telemetry topic would lose fields from startup/recovery snapshots. The Python
adapter expands the snapshot into the existing `dht`, `gas`, `pir`, `relay`
events, preserving their fields. It validates the whole snapshot before admitting
any of its readings. Gas is raw ADC 0–1023, not ppm; relay is firmware-reported
output state, not electrical feedback. PIR transitions shorter than the telemetry
period may be missed; this is a latest-state interface, not a motion event log.

`boot` and RFID scans use `iot/<device>/event`. RFID is checked about every 100 ms.
The dashboard retains scan presence only; the standalone monitor/callback cache
may contain UIDs and must be treated accordingly. UID is not authentication.
Transient events have a four-entry RAM FIFO and can be dropped on overflow or
outage. Offline scans are discarded. No event history is durable or complete.
A complete current snapshot is republished after each Arduino MQTT reconnection;
boot is sent before the first snapshot, once per board startup.

## Command contract

Explicit local commands use the service's existing `command` operation. The
application payload is exactly two string fields, in either order:

```json
{"cmd":"PING","id":"0123456789abcdef0123456789abcdef"}
```

`id` is a fresh 32-character lowercase hexadecimal request ID. The bounded
firmware parser rejects duplicate/unknown fields, escaped strings, malformed or
trailing data and envelopes over 128 bytes. Callback processing only stages one
command; execution and publishing occur in the main loop, with a response slot
reserved before executing. The firmware remembers four completed IDs and ignores
repeats without executing again or replaying historical state. This is bounded
RAM duplicate suppression, not durable exactly-once execution, expiry protection
or a defense against every delayed command after eviction/reboot.

| `cmd` | Response on `event`, including the same `id` |
| --- | --- |
| `PING` | `ack`, `cmd: "PING"` |
| `READ DHT`, `READ GAS`, `READ PIR`, `READ RELAY` | Corresponding sensor event from the latest local sample |
| `READ ALL` | Complete `telemetry` object, expanded into four correlated events by Python |
| `INFO` | `info`, firmware `iot-1` and sample/publication intervals |
| `RELAY 0`, `RELAY 1` | Explicit desired state; response `relay` with `on:0/1` |

`READ` returns cached local samples without forcing extra DHT acquisition or
changing its interval. `STREAM`/`INTERVAL` were advertised in the old handoff but
were absent from the supplied firmware. They are not exposed by the patched CLI;
valid envelopes containing unsupported commands receive an `error` event.
Overloaded staging/full queues can cause missing responses. Never blindly retry.

The service's `ok`/PUBACK confirms broker acceptance only, not device execution.
`ArduinoLink.request()` waits for the matching **ID and event type**; unrelated
telemetry cannot satisfy it. It returns `None` (or missing entries for `read_all`)
on timeout, and raises `RuntimeError` for a correlated firmware error. See
`last_command_result` for service delivery status. Socket errors may leave the
outcome unknown. No command is automatically retried or queued offline.
`ArduinoSensors.set_relay()`/`ping()` return the broker result only and update
`.data` only when device events are read; use `ArduinoLink` for correlated waits.

## Use on the Pi

From the repository root with the prepared interpreter (Fish-compatible):

```fish
~/.local/bin/python3.12 'Arduino to Rasp/arduino_link.py' monitor
~/.local/bin/python3.12 'Arduino to Rasp/arduino_link.py' ping
~/.local/bin/python3.12 'Arduino to Rasp/arduino_link.py' read all
~/.local/bin/python3.12 'Arduino to Rasp/smart_home_pi_v2.py'
~/.local/bin/python3.12 main.py --iot-device esp8266-01
```

`esp8266-01` is the documented example/default ID; pass `--device YOUR_DEVICE` to
either standalone script or `--iot-device YOUR_DEVICE` to the demo if yours differs.
Socket overrides are `--socket PATH` for scripts and `--iot-socket PATH` for the demo.
These commands do not change the service or keys. `monitor` and the dashboard
only read. `ping`/`read` send application commands but do not switch the relay.
The `relay 0|1` CLI is an explicit actuator operation; it is never run by tests
against physical hardware or automatically by the dashboard.

Library example (with this directory on the importing program's module path):

```python
from arduino_link import ArduinoLink

link = ArduinoLink('esp8266-01', on_event=lambda event: None)
link.start()
try:
    if link.wait_connected(10):  # broker availability, not proof the board is online
        print(link.read_all())
finally:
    link.stop()
```

Callbacks run on the reader thread. Request/wait methods belong on another
thread; waiting inside the callback would block response processing. Polling is
about twice per second when caught up; service reads use a two-second socket
operation timeout and three-second retry delay. Gateway work can exceed that
client timeout, so availability must be checked on the actual Pi. Ctrl+C stops
background reads; no independent socket connection remains open between calls.

Startup uses a snapshot, then independent `(instance, cursor)` history reads.
Service restart, broker session changes, disconnects or history gaps invalidate
consumer state and resnapshot. Only the selected device, current gateway session,
non-retained, non-truncated UTF-8 application JSON is accepted. Receipt ages are
preserved so cached data cannot look freshly measured. A retained message or
connected broker alone does not establish device liveness. Wall-clock receipt
age is only an approximation; capture times/transit delays are not measured.
The `serial` API key is retained as a compatibility alias for `link`; new UI code
uses `link` and `sensor_source`.

Legacy USB is opt-in via `main.py --serial-port DEVICE` or the standalone monitor's
`--port DEVICE`, requires pyserial and **old USB-compatible firmware**. It does
not work against the new wireless sketch. Opening USB may reset the board.

## Verification limits

The workstation suite exercises the application sketch with fake peripherals,
the strict parser, startup relay latch, malformed commands, duplicate suppression,
JSON size/shape, recovery, sensor freshness, request correlation and both Flask
views. A separate unchanged transport simulation exercises MQTT/ESP framing.
The real Unix-socket test runs the supplied gateway and client with simulated
MQTT. None of these tests queries the paired Arduino or uses its keys.

AVR compilation/SRAM use, new firmware upload, combined sensor/ESP operation,
actual IPC latency, Dillo/touch rendering and Pi load remain unverified. Keep the
working diagnostic firmware/recovery route until the new sketch is validated.
The existing diagnostic service smoke suite expects `{"demo":true}` and its echo;
it is not an application test for this sensor sketch. Do not run identity-takeover
protocol tests alongside the installed controller service.
