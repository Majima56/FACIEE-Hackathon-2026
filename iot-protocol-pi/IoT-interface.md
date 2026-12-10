# IoT interface reference

**Project:** Hackathon 2026 · **Audience:** web backend, automation, ML and Arduino developers  
**Scope:** the deployed IoT controller service and its Arduino transport library. This document describes the existing implementation, not a proposed replacement.

Source relocation, 2026-12-10: Arduino transport/diagnostic source now lives at
`SmartHome/IoTNode/` from the repository root; the sensor application is at
`SmartHome/Arduino to Rasp/`. Historical Arduino bootstrap paths below predate
that user reorganization. The installed Unix API and service paths are unchanged.

## 1. Architecture and responsibilities

```text
Web backend / automation / ML (Raspberry Pi)
                 |
          iot_client.py
                 | JSON over Unix domain socket
                 v
       iot-controller.service
       state cache + event history
                 |
          controller.py (libmosquitto)
                 | MQTT over TLS-PSK, localhost:8883
                 v
             Mosquitto
                 | MQTT over TLS-PSK, private IoT Wi-Fi
                 v
          ESP8266 (ESP-AT)
                 | UART / Serial1
                 v
         Arduino MEGA (IoTLink.h)
                 |
          Sensors and actuators
```

Application processes use the local API, not MQTT directly. The service owns the controller MQTT identity, handles subscriptions and reconnection, and retains recent messages in memory. The Arduino transport handles Wi-Fi, TLS, MQTT framing, acknowledgements and connection recovery. Sensor acquisition, command interpretation, actuator safety and user authorization belong to application code.

The current device identity is `esp8266-01`. The installed controller identity is `test-controller`. Other devices can use the same topic convention once they have their own broker PSK and ACL entries; the service does not provision devices.

## 2. Using the interface from Python

The API uses the Python standard library. No pip package, MQTT credential, root privilege or MQTT polling loop is required in the consuming application.

The calling Linux account must belong to `iot-clients` (or be root). Use the existing `iot_client.py` module from `~/Hackathon/2026/iot-protocol-pi/iot-service/`. For a separate backend, copy that credential-free module into its source tree, or include the source directory in its module search path. The installer also places a copy at `/usr/local/lib/iot-controller/iot_client.py` but does not install it as a globally importable Python package.

```python
import iot_client as iot

status = iot.status()
state = iot.snapshot("esp8266-01")
page = iot.events()
result = iot.command("esp8266-01", {"test": "hello"})
```

The last call is a harmless diagnostic command for the **current demo sketch**. Real device applications must define and implement their own command and telemetry schemas.

All four functions are synchronous and return dictionaries. Check `result["ok"]` before using success fields. A successful response from `status`, `snapshot` or `events` does not mean MQTT is connected. Each call opens and closes its own socket.

## 3. Python API reference

### `status() -> dict`

Returns service health and the current MQTT session metadata.

Example response (illustrative values):

```json
{
  "ok": true,
  "connected": true,
  "instance": "9e450643e4d14d45862542ac698fb830",
  "session": 1,
  "last_error": null,
  "last_seq": 42
}
```

| Field | Type | Meaning |
|---|---|---|
| `ok` | bool | The local API request succeeded. |
| `connected` | bool | The gateway has an active broker connection, as last observed. Not a device-online indicator. |
| `instance` | str | Random service-instance ID; changes on daemon restart. |
| `session` | int | Number of successful MQTT connection/subscription cycles in this service instance. Starts at zero. |
| `last_error` | str or null | Latest MQTT connection/operation error; cleared after successful reconnect. |
| `last_seq` | int | Sequence number of the latest accepted incoming record; zero before any records. |

### `snapshot(device=None) -> dict`

Returns the latest cached record for each `(device, kind)` pair, excluding `event` records. With `device=None`, returns all cached devices; with a device ID, returns only that device's records. An unknown device returns an empty `records` list, not an error. This reads memory; it does not request fresh data from hardware.

```python
import json
import iot_client as iot

response = iot.snapshot("esp8266-01")
if not response["ok"]:
    raise RuntimeError(response["error"])

for record in response["records"]:
    if (record["kind"] == "telemetry"
            and not record["truncated"]
            and "payload" in record):
        try:
            print(json.loads(record["payload"]))
        except ValueError:
            print("Non-JSON telemetry")
```

Success response fields: `ok`, `instance`, `connected`, `session`, `last_seq` (same meanings as `status`) and `records` (list of message records; see section 4). No `last_error` field is returned.

Cache entries survive MQTT reconnects within a service instance, but not daemon restarts. A record can be stale even while `connected` is true. Compare its `session` with the response's current session and evaluate `received_at` against the application's expected reporting interval. A retained message received during the current session is not proof of live device activity. No automatic device-online flag or expiration is implemented.

### `events(after=0, instance=None, limit=32) -> dict`

Reads a page of recently received messages, in increasing sequence order. Despite the function name, it includes **all five incoming topic kinds**, not just `event`.

| Argument | Type | Meaning |
|---|---|---|
| `after` | int | Exclusive lower sequence bound; nonnegative. Default 0. |
| `instance` | str or None | Previously observed service instance. Omit only when starting a new cursor. |
| `limit` | int | Maximum records per page, 1–32. Default 32. |

Success response:

```json
{
  "ok": true,
  "instance": "9e450643e4d14d45862542ac698fb830",
  "reset": false,
  "gap": false,
  "last_seq": 42,
  "next_after": 42,
  "records": []
}
```

The example represents a cursor already at sequence 42. `records` contains the next available messages when there are any.

| Field | Meaning |
|---|---|
| `reset` | Supplied instance differs from the current instance, or `after` is greater than the current sequence. The service restarts the read from zero. |
| `gap` | The requested cursor predates the oldest retained record by more than one sequence number. Some history is no longer available. |
| `last_seq` | Latest sequence at the time of this response. |
| `next_after` | Last record returned, or the effective input cursor if no records were returned. Pass this to the next call. |
| `records` | Page of records, oldest first. |

Reading is non-destructive; independent consumers maintain their own cursors. The buffer contains at most 256 records, and `gap` cannot detect messages missed upstream during a broker outage or dropped before they enter the gateway. This is a bounded polling API, not a durable event log or a push subscription.

Example consumer (starts with current state rather than replaying old history):

```python
import time
import iot_client as iot

# Render/refresh application state from this snapshot before reading updates.
initial = iot.snapshot()
if not initial["ok"]:
    raise RuntimeError(initial["error"])
print("Initial state:", initial["records"])
instance = initial["instance"]
cursor = initial["last_seq"]

while True:
    page = iot.events(after=cursor, instance=instance)
    if not page["ok"]:
        raise RuntimeError(page["error"])
    if page["reset"] or page["gap"]:
        # Missing historical events cannot be recovered from a snapshot.
        print("History discontinuity; refresh displayed state")
        print(iot.snapshot())
    for record in page["records"]:
        print(record["device"], record["kind"], record)
    instance = page["instance"]
    cursor = page["next_after"]
    if cursor >= page["last_seq"]:
        time.sleep(0.5)
```

For production consumers, handle transport errors and retry read-only requests with bounded backoff. Do not treat replayed history after a reset as instructions to repeat actuator operations. Persist `(instance, cursor)` if the consumer must resume after its own restart.

### `command(device, data) -> dict`

Publishes a non-retained JSON object on `iot/<device>/command` using MQTT QoS 1. It waits for the broker's PUBACK, not the Arduino's execution response.

| Argument | Requirement |
|---|---|
| `device` | String matching `[A-Za-z0-9_-]{1,48}`. No slashes or MQTT wildcards. |
| `data` | JSON-serializable dictionary. Non-finite numbers are rejected. Compact ASCII-escaped JSON must fit within 384 bytes. |

```python
import iot_client as iot

result = iot.command("esp8266-01", {"test": "hello"})
print(result)
```

Success response:

```json
{
  "ok": true,
  "broker_acknowledged": true,
  "device_execution_confirmed": false
}
```

**Important:** MQTT 3.1.1 PUBACK does not prove that the broker forwarded the command, that a device was connected, or that it acted on it. The gateway does not check whether the device exists or is online. It does not interpret actuator commands or maintain an execution-confirmation registry.

| Failure response | Meaning |
|---|---|
| `{"ok":false,"error":"MQTT unavailable","delivery":"not_sent"}` | Gateway was disconnected; no publish attempted. |
| `{"ok":false,"error":"MQTT send failed; delivery uncertain","delivery":"unknown"}` | A send/poll operation failed; the command may have reached the device. |
| `{"ok":false,"error":"Invalid request, operation or arguments"}` | Request rejected as invalid, e.g. malformed JSON, invalid ID or oversized command. |

No offline queue or automatic command retry is implemented. A socket timeout or broken response can also leave delivery uncertain. Use idempotent desired-state commands and application-generated IDs; implement acknowledgement by a matching device `event` or `state` message when required. An example future schema is `{"id":"unique-id","relay":true}`; **the current sketch does not implement that schema or operate a relay**.

### Advanced: `request(op, *, socket_path=SOCKET, timeout=45, **fields) -> dict`

Generic API call used by all four wrappers. Supports overriding the Unix socket path or client socket timeout (seconds). Known operations: `status`, `snapshot`, `events`, `command`. The default timeout is applied to socket operations; it is not a guaranteed wall-clock deadline. Invalid local serialization or request sizes raise `ValueError` or `TypeError`; unavailable/closed socket or timeout may raise `OSError` (including `TimeoutError`); incomplete/oversized response raises `RuntimeError`; malformed response JSON raises `ValueError`. Server-declared errors are returned as dictionaries rather than raised automatically.

## 4. Message record format

All incoming records returned by `snapshot` and `events` use the same schema.

```json
{
  "seq": 42,
  "received_at": 1796901849.25,
  "session": 1,
  "device": "esp8266-01",
  "kind": "telemetry",
  "topic": "iot/esp8266-01/telemetry",
  "retained": false,
  "truncated": false,
  "payload": "{\"demo\":true}"
}
```

| Field | Type | Meaning |
|---|---|---|
| `seq` | int | Increasing sequence within the daemon instance, starting at 1. |
| `received_at` | float | Gateway receipt time, Unix epoch seconds (wall clock); not sensor measurement time. |
| `session` | int | Gateway MQTT session when received. |
| `device` | str | Device ID extracted from topic. |
| `kind` | str | Topic suffix from the incoming-topic set below. |
| `topic` | str | Full MQTT topic. |
| `retained` | bool | MQTT retained-delivery flag. |
| `truncated` | bool | Original payload exceeded the gateway's 4096-byte storage limit. |
| `payload` | str | UTF-8 decoded message text, if decoding succeeds. JSON is not parsed automatically. |
| `payload_b64` | str | Base64-encoded stored bytes if UTF-8 decoding fails; replaces `payload`. |

Exactly one of `payload` and `payload_b64` is present. Decode the latter with `base64.b64decode`. Truncated payloads may be incomplete JSON and must not be used as complete application data. The gateway checks topic syntax but does not validate the contents of incoming telemetry, states or events.

## 5. MQTT topic contract

All devices use the namespace `iot/<device-id>/<kind>`.

| Suffix | Direction | Cache | Intended application use |
|---|---|---|---|
| `telemetry` | Device → Pi | Latest + history | Periodic measurements |
| `event` | Device → Pi | History only | Alarms, transitions, command results |
| `state` | Device → Pi | Latest + history | Current actuator/device state |
| `status` | Device → Pi | Latest + history | Device health or availability reports |
| `capabilities` | Device → Pi | Latest + history | Supported features and command descriptions |
| `command` | Pi → device | Not cached | Requested device actions |

The meanings in the last column are conventions for application development, not enforced payload schemas. The current diagnostic sketch publishes `{"demo":true}` approximately every 10 seconds and echoes commands beginning with `{"test":"` on its `event` topic. It does not publish real sensor measurements or automatically report its capabilities, state or availability.

The current Arduino and controller publish at QoS 1, non-retained; the Arduino suppresses retained commands. MQTT clean sessions are used. Duplicate delivery is possible, and messages pending during disconnects are not durably queued. The broker grants devices write access to their own five outgoing topics and read access to their own command topic. The controller reads the five incoming kinds across devices and writes commands. These ACLs are configured externally in Mosquitto, not created by this API.

## 6. Arduino interface

`arduino/IoTNode/IoTLink.h` is a header-only C++ component. The current MEGA uses hardware `Serial1` at 115200 baud for the ESP8266; USB `Serial` can be used for diagnostics. Keep credential and constructor strings alive for the lifetime of the link. Include the locally generated `Secrets.h`; do not commit it.

```cpp
#include "IoTLink.h"
#include "Secrets.h"

IoTLink link(Serial1, IOT_SSID, IOT_WIFI_PASSWORD,
             IOT_IDENTITY, IOT_PSK);

void onCommand(const uint8_t* data, uint16_t length, bool duplicate) {
    // Validate the bounded byte buffer and stage application work here.
    // Do not call link.publish() or block inside this callback.
    (void)data;
    (void)length;
    (void)duplicate;
}

void setup() {
    Serial1.begin(115200);
    link.begin(onCommand);
}

void loop() {
    link.poll();
    static uint32_t last = 0;
    if (link.idle() && millis() - last >= 10000UL) {
        if (link.publish("telemetry", "{\"demo\":true}")) {
            last = millis();
        }
    }
}
```

This is a minimal periodic-publish skeleton, not a replacement for the tested diagnostic sketch: it does not echo commands and will not pass the command-echo integration test.

| Method | Behavior |
|---|---|
| `IoTLink(Stream&, ssid, wifi, identity, psk, broker="192.168.50.1")` | Construct transport; broker port fixed at 8883. PSK is the device's ASCII key, not Mosquitto's hex representation. |
| `begin(handler)` | Start state machine and register command callback. |
| `poll()` | Service UART, MQTT parsing, connection setup, keepalive and reconnect. Call continuously, even offline. |
| `connected()` | MQTT connection and command subscription established. |
| `idle()` | Ready to accept a new publication. |
| `publish(suffix, const char* payload)` | Queue NUL-terminated text payload; returns bool. |
| `publish(suffix, const uint8_t* payload, uint16_t length)` | Queue explicit-length bytes; returns bool. |
| `acknowledged()` | Counter of received publication PUBACKs. |
| `sessions()` | Counter of successful connection/subscription cycles. |
| `lastError()` | Latest diagnostic string. |

`publish` returns true when queued, not when delivered. Only the five outgoing suffixes are accepted, payload limit is 384 bytes, and only one outgoing publication can be in flight. False means not queued. The transport copies the payload into its own transmit buffer. A link failure can discard that pending publication. Republish current state on recovery if appropriate.

The callback signature is `void handler(const uint8_t* data, uint16_t length, bool duplicate)`. The buffer is borrowed for the duration of the callback and is not NUL-terminated. Copy data that must outlive the callback. `duplicate` reflects the MQTT DUP flag; it is not a complete application-level deduplication mechanism. Process commands quickly, stage work for the main loop, and keep physical safety behavior local and independent of the network. Avoid long `delay()` calls, interrupt-disabled regions and blocking sensor routines. Do not use `Serial1` for unrelated traffic.

## 7. Raw local IPC (for non-Python applications)

- Transport: Unix domain stream socket, `/run/iot-controller/control.sock`.
- Encoding: UTF-8 JSON, one newline-terminated object per connection in each direction.
- Request: `op` plus operation-specific fields. The server closes the connection after responding.
- Maximum request: 8192 bytes including newline. The server allows one second to receive a request after accepting the connection.
- Response: one newline-terminated JSON object. The Python client accepts at most 8 MiB including the newline.
- Socket mode: `0660`; parent directory mode: `0750`; service group: `iot-clients`.
- No HTTP, TCP API, streaming or browser interface is provided.

Example requests (each is a separate connection):

```json
{"op":"status"}
{"op":"snapshot","device":"esp8266-01"}
{"op":"events","after":42,"instance":"9e450643e4d14d45862542ac698fb830","limit":16}
{"op":"command","device":"esp8266-01","data":{"test":"hello"}}
```

A client can implement the same request/response contract without importing Python code. A web backend should translate its authenticated HTTP requests into these local API calls rather than expose the socket or broker to browsers.

## 8. Operational limits and security

| Property | Current implementation |
|---|---|
| Gateway event history | Latest 256 received records across all devices and incoming kinds |
| Snapshot cache | At most 256 distinct device/kind pairs; oldest updated pair evicted first |
| Stored incoming payload | Up to 4096 bytes per record, flagged if truncated |
| Arduino outgoing payload / service command | 384 bytes |
| Event page | 1–32 records |
| Persistence | Firmware and service configuration persist; cache, cursors and pending messages do not |
| Pi MQTT recovery | Automatic reconnect/resubscribe, retry backoff 1–16 seconds |
| Arduino MQTT recovery | Automatic retry, backoff 2–16 seconds; PINGREQ after 25 seconds without outgoing traffic while idle |
| MQTT keepalive | 60 seconds |
| Local concurrency | One request processed at a time; each consumer has its own cursor |
| Local API latency | May block during connection, subscription or publication; not suitable for a hard real-time loop |
| TLS | TLS 1.2 PSK on ESP8266, restricted to PSK-AES128-GCM-SHA256 (`0x00A8`); no forward secrecy for this device link |

A service restart creates a new `instance`, clears the cache and resets sequence numbers. Broker reconnects increase `session` but preserve the instance and cached records. There is no durable storage, automatic actuator execution acknowledgement, retained-state generation, per-device online timeout, command-expiry mechanism or offline command replay in the interface.

Local API access is a privileged capability: any member of `iot-clients` can send commands to all devices authorized by the controller's ACL. There is no per-user or per-device authorization within the socket API. The web backend must enforce user permissions, payload validation and rate limits. Keep the socket local; do not make a public forwarding endpoint that bypasses these checks.

The service runs as `iot-controller`, uses `LoadCredential` for its PSK, and has filesystem and IP restrictions in the installed unit. It communicates with Mosquitto on localhost. Device-specific credentials and broker ACLs provide the wireless trust boundary. Extracting a device PSK from firmware permits impersonation of that identity. Rotate development secrets that have been exposed before final deployment. Never commit `Secrets.h` or PSK files. The integration tests are functional checks, not a complete security audit.

## 9. Administration and testing

Installed layout:

| Path | Purpose |
|---|---|
| `~/Hackathon/2026/iot-protocol-pi/pi/` | Controller binding and protocol test source |
| `~/Hackathon/2026/iot-protocol-pi/iot-service/` | Service source, client, installer, service tests |
| `~/Hackathon/2026/iot-protocol-pi/arduino/IoTNode/` | Arduino transport and demo sketch |
| `/usr/local/lib/iot-controller/` | Installed root-owned Python service files |
| `/etc/iot-controller/psk` | Protected copy of controller's broker credential |
| `/etc/systemd/system/iot-controller.service` | Service unit |
| `/run/iot-controller/control.sock` | Runtime local API socket |

The service is already installed. No reinstall is required to use the API. For a future source update or controller credential rotation, deploy the current source with the layout-aware installer:

```bash
cd ~/Hackathon/2026/iot-protocol-pi/iot-service
sudo sh install-service.sh dietpi
```

The installer copies the service and controller files into the system directory, refreshes the protected credential, grants the specified account group access, enables the unit and restarts it. Source edits alone do not update the running service. Newly authorized users must re-login or run `newgrp iot-clients` before using the socket.

Read-only diagnostics:

```bash
cd ~/Hackathon/2026/iot-protocol-pi/iot-service
python3 iot_client.py status
python3 iot_client.py snapshot esp8266-01
python3 iot_client.py events --after 0 --limit 16
systemctl status iot-controller --no-pager
sudo journalctl -u iot-controller -n 40 --no-pager
```

Diagnostic command (only with the current demo or a compatible diagnostic handler):

```bash
python3 iot_client.py command esp8266-01 '{"test":"hello"}'
```

CLI prints the response dictionary as JSON; exit status is 0 for `ok: true`, 1 for a failed API/transport operation. Manage the daemon with `sudo systemctl restart iot-controller` or `sudo systemctl disable --now iot-controller` as needed.

### Automated tests

The service smoke test uses the local API and requires the diagnostic sketch. It checks broker connection, cached demo telemetry and a uniquely correlated command echo. It does not intentionally disconnect the controller.

```bash
cd ~/Hackathon/2026/iot-protocol-pi/iot-service
python3 test_service.py
```

**Recorded result:** 3/3 tests passed on the actual Pi and Arduino. The earlier underlying protocol suite also passed 6/6 tests (telemetry, command echo, incorrect PSK rejection, read isolation for `test-node`, ESP write ACL denial and reconnect after identity takeover). Full service cold-boot recovery and long-duration stability are not established by those outputs alone.

Do not run the old protocol suite alongside the service: both use the same controller MQTT identity. If a real protocol failure requires rerunning it, stop the service, run the suite, and restart the service even if the suite fails:

```bash
sudo systemctl stop iot-controller
sudo python3 ~/Hackathon/2026/iot-protocol-pi/pi/test_protocol.py
sudo systemctl start iot-controller
```

The original suite deliberately takes over the Arduino's identity. Neither integration suite should be used with an actuator application that interprets the diagnostic payloads as physical actions. Once the demo sketch is replaced, adapt the application-specific tests to the real telemetry and command schemas.

## 10. Implementation references

This reference was checked against the generated, hardware-tested source files: `iot-service/iot_client.py`, `iot-service/iot_service.py`, `iot-service/iot-controller.service`, `iot-service/test_service.py`, the layout-aware `iot-service/install-service.sh`, `pi/controller.py`, and `arduino/IoTNode/{IoTLink.h,IoTNode.ino}`. The implementation is unchanged by this document. Examples of future application schemas are marked explicitly; no unimplemented sensor fields or command handlers are part of the current contract.
