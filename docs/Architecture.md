# Architecture

This is a conceptual view of the agreed UI direction and supplied hardware, not a complete deployed service topology. Dashed links denote proposed or unresolved connections. The local graphical stack is deployed (H5). A locally tested application scaffold now implements both presentations and a read-only API in source; see the implementation section below. Application deployment on the Pi remains unverified.

```mermaid
flowchart TD
  Remote[Remote user / administrator] -. Publication method TBD .-> RemoteUI[Modern remote frontend]
  Local[Pi touchscreen] --> Kiosk[Dillo / Xorg / Matchbox]
  Kiosk -. Loopback HTTP / URL TBD .-> LocalUI[Basic server-rendered local frontend]
  RemoteUI -. Shared backend .-> Pi[Pi 4 / DietPi application]
  LocalUI -. Shared backend .-> Pi
  Cam[Pi Camera 2] -. Capture integration pending .-> Pi
  Pi <-->|Local Unix socket API| Gateway[Installed IoT controller service]
  Gateway <-->|Local MQTT| Broker[Mosquitto]
  Broker <-->|Wireless MQTT / TLS-PSK| Arduino[Arduino Mega / ESP-AT / IoTLink]
  Arduino --> Devices[PIR / MQ-2 / DHT11 / RFID / relay]
```

The user reports the wireless transport/service working with matching keys
(2026-12-10); the new sensor sketch/dashboard integration is source-tested only.
Arduino acquires sensor data and executes explicit relay commands; the Pi owns
decision logic. The web application shares state and logic across both views.
The wireless integration below supersedes the historical USB-only implementation.

## System boundaries

| Boundary | Known direction | Still open |
| --- | --- | --- |
| Local interaction | Dillo + rootless Xorg + Matchbox, boot/touch verified; dedicated basic HTML/CSS view | Local URL, layout, forms/auth, refresh mechanism and application integration |
| Remote interaction | Web UI | VPN versus public web, authentication, reachability, TLS |
| Application runtime | Pi 4 / 4 GB; prepared Python environment; Flask scaffold in source | Target deployment, production serving, authentication; no persistence selected |
| Vision | Pi Camera 2 available | Working capture path, frame rate, optional ML use |
| Microcontroller | Arduino Mega + ESP-AT / IoTLink; wireless service user-confirmed working | New sensor application firmware build/upload, wiring and recovery validation pending |
| Peripherals | Hardware listed in Contest.md | Firmware pin assignments and sample rates defined; physical wiring, calibration and safe states pending |

## Suggested separation (not approved implementation)

Keep hardware acquisition/control separate from presentation so UI activity does not block sensor processing. Define clear boundaries for validation, authorization and actuator commands. Avoid duplicate processing for local/remote clients. Consider bounded queues or latest-value state for telemetry if performance testing indicates a need. No specific transport, framework, database or process model is mandated by this suggestion.

## Questions before implementation

- What assistive user scenarios are required for the demonstration, and what can be done without ML?
- Which physical interfaces and peripherals work on the supplied kit? Which device owns each sensor or actuator?
- What is the communication contract between the Pi and Arduino? How are failures and invalid messages handled?
- How will the local frontend support accessible interaction, status refresh and input without JavaScript? The renderer and measured overhead are established in Kiosk.md.
- What information may be collected, persisted, displayed or sent remotely? Who is authorized to access it?
- What should happen when the network, camera, sensor or microcontroller fails?

## Historical USB acquisition interface (2026-12-09; wireless update below)

Evidence: supplied `arduinocode.ino` and `smart_home.py` (S4–S5). USB serial at 115200 baud, 8N1, newline-delimited JSON from Arduino; newline-terminated text commands from Pi. Every firmware event includes `ts` (Arduino uptime in milliseconds, not wall-clock time).

| Event `type` | Payload | Timing | Python state |
| --- | --- | --- | --- |
| boot | none | startup | resets SensorData |
| dht | temp, hum or error:1 | 2 s | temperature, humidity, dht_error |
| gas | raw (ADC 0–1023, not ppm) | 1 s | gas_raw |
| pir | motion:0/1 | startup and change | motion |
| rfid | uid (hex string) | card read | rfid_uid (last scan) |
| relay | on:0/1 | startup and each relay command | relay_on |
| ack | cmd: PING | on PING | returned event |
| error | msg | unknown command | returned event |

Pi commands: `RELAY 1`, `RELAY 0`, `PING`. The relay is configured active-low and commanded off at startup; actual electrical safety is unverified. `ArduinoSensors.read_event()` updates latest-value RAM state and returns an event or None. `process_event(event, sensors)` is the algorithm extension point; currently it prints events only. `set_relay()` sends a command; reported state updates on receipt of a relay event. `received_at` is Pi Unix time of the latest event, not per-sensor freshness. No database, web integration, automatic reconnect or decision algorithm is implemented. Wi-Fi shield is not used by this firmware.

## Local touchscreen presentation (2026-12-09)

The `kiosk.service` starts Dillo as `kiosk` through a rootless PAM/logind session. It displays `about:blank` until an application URL is configured. The local frontend uses plain HTML forms and basic CSS and needs actual touchscreen validation. Dillo 3.0.5 does not provide JavaScript, modern CSS layout, WebSockets or native timed meta refresh. The remote frontend is free to use modern HTML/CSS/JS. Keep state, authorization and actuator logic on the backend, not in either presentation layer. The source scaffold below retains Flask, uses configurable loopback port 5000 and implements manual basic refresh plus modern polling. These are development interfaces, not an installed kiosk endpoint. Automatic Dillo refresh, authentication and deployment remain open. Neither refresh path runs sensor reads or inference on demand. See [Kiosk.md](Kiosk.md) for deployment details and [Security.md](Security.md) for isolation limits.

## Dashboard source scaffold — 2026-12-09

User requested a lightweight interface scaffold based on `Interfata`, using
`Arduino to Rasp/smart_home_pi_v2.py`, plus display slots for hand signals,
possible falls and people counts. The existing Flask dependency is retained.
`main.py` owns one shared `core.state.StateStore` and, optionally, one background
serial or demo producer. `Interfata.app.create_app(state)` starts no producers.
Only the main script owns worker lifecycle; do not start multiple application
processes/readers or enable the Flask reloader with hardware acquisition.

```text
unchanged ArduinoSensors.read_event() -> ArduinoWorker -> validated StateStore
future camera worker -> VisionResult -> StateStore.publish_vision()
                                      |
                       Interfata Flask app (cached snapshots)
                          /                   /api/state
              Dillo basic / modern       modern polling
```

HTTP defaults to `127.0.0.1:5000` for development. `GET /` detects Dillo in the
User-Agent; `view=basic|modern` explicitly overrides presentation. Both views use
one display formatter and cache. Modern browsers poll about once per second,
with one request at a time and pause/hidden-tab handling. Basic Dillo uses a
manual GET refresh form; no timed refresh mechanism is claimed. `/api/state`
returns normalized state and shared display labels. There are no write endpoints.

Serial is opt-in via `--serial-port`; the adapter uses the existing 115200 baud
reader, retries disconnects, and feeds validated events into a bounded RAM cache.
It preserves the firmware protocol and original reader file. Per-reading ages,
DHT errors, disconnects, boot resets and change-only PIR/relay semantics are
visible. UID contents are not copied into dashboard state. No sensor acquisition
or inference is performed inside an HTTP request, and there is no persistence.

AI is a typed publication boundary, not a working detector: `core/vision.py`
defines hand labels/confidences, a possible-fall flag and a people count, with
explicit missing versus negative results. Live results expire after five seconds
without publication. A future worker must process recent frames and publish
promptly; receipt time alone cannot establish capture freshness. No camera
capture, gesture model, fall heuristic or person detector has been integrated.
The optional `--demo` producer exercises all three display slots using labelled
synthetic results. See [the interface guide](../Interfata/README.md) for contracts,
CLI side effects, timeouts and extension points.

Source and local tests do not establish Pi performance, Dillo rendering, hardware
functionality, authentication or deployment readiness. The kiosk startup URL,
services, firewall, camera dependencies and remote publication remain unchanged.

## Shared live vision source implementation — 2026-12-10

Superseding the earlier hooks-only status: `ai/worker.py` now owns a shared
headless `rpicam-vid` feed and both existing MediaPipe tasks. Capture drains into
one latest JPEG with a bounded parser; an inference cycle decodes/converts once,
then runs Gesture Recognizer and Pose Landmarker in VIDEO mode with monotonically
increasing timestamps. No inference runs inside HTTP handlers. `main.py --vision`
starts this worker alongside optional Arduino acquisition, under the same server
lifecycle. Heavy dependencies load only in live mode, and no assets are downloaded.

The pose task supplies an estimated count (up to four) and shoulder/hip features
for the supplied temporal fall heuristic. Short geometric associations maintain
bounded per-person histories without identifying anyone. Ambiguity, insufficient
landmarks/cadence and empty frames produce unknown fall state; the heuristic is
not a validated safety algorithm. Native runtime/camera errors are visible on
both views while the web/serial workers remain independent. Cache vision ages
now include inference latency using monotonic camera-pipe receipt timestamps;
they are not hardware capture timestamps. `ai/README.md` documents all assumptions,
flags, environment configuration and verification limits. Combined inference on
the Pi remains unverified even though the user reports standalone tests worked.

## Scope correction — 2026-12-10

The current source is an exploratory demo for inspiration, not the final smart-home
implementation. Its location on the Pi is `~/Hackathon/2026/scripts/demo/`; model
assets are shared from `~/Hackathon/2026/models/`. The demo's module layout, model
selection and processing limits do not establish final subsystem decisions.
Default model resolution now uses the confirmed shared directory, with explicit
CLI overrides. The proposed persistent demo service and readiness integration
were withdrawn. The existing deployed kiosk remains unchanged; final backend
startup/publication and kiosk endpoint remain open.

## Wireless sensor application integration — 2026-12-10

The user supplied `iot-protocol-pi/`, reports its controller system service working
on the Pi, and confirms matching provisioned Arduino/Pi keys. That service remains
the sole MQTT controller. `core/iot.py` imports only its credential-free local
client, from the checkout or the installed `/usr/local/lib/iot-controller/` copy.
No direct device interrogation from the workstation or service replacement occurs.

```text
Mega sensor sketch -> IoTLink / ESP-AT -> existing broker/controller service
                                            |
                                local Unix socket (read-only polling)
                                            |
                                      IoTWorker -> StateStore
                                                    |
                                         existing two Flask views
```

`Arduino to Rasp/arduinocode.ino` is a new application sketch using the unchanged
transport header and the existing local provisioning header. It publishes one
complete `telemetry` snapshot about every two seconds, covering DHT, gas, PIR and
relay; this fits the service's one-record-per-device/topic snapshot cache. RFID
and boot are transient `event` records. The Python adapter expands the aggregate
into the original validated per-sensor events. It does not interpret diagnostic
`{"demo":true}` as a sensor reading. Sensor application schemas/build instructions
are in `Arduino to Rasp/PROTOCOL.md`; the original diagnostic sketch is unchanged.

`main.py --iot-device [ID]` selects one read-only IoT worker, mutually exclusive
with synthetic demo or legacy USB acquisition, independently of vision. It starts
with a device snapshot then consumes bounded history using `(instance, cursor)`.
Disconnect/session changes, daemon restart and history gaps invalidate/resnapshot
state. Only current-session, selected-device, non-retained/non-truncated valid
records are admitted. Gateway wall-clock receipt age is converted to the cache's
monotonic age; cached startup/history records cannot acquire a fresh timestamp.
This does not measure sensor exposure age or network transit delay. No HTTP
request calls the gateway or performs acquisition/inference. `link` and
`sensor_source` describe acquisition in the API; `serial` remains a compatibility
alias for existing readers. Source-specific labels appear in both UI views.

`ArduinoLink` now sends explicit commands through the same local API using
`{"cmd":"...","id":"<32 lowercase hex>"}`. `PING`, `INFO`, cached `READ` requests
and desired-state relay commands receive ID-correlated events. No automatic
command retry or dashboard write route exists. Firmware stages commands outside
the transport callback, reserves response capacity before execution, and suppresses
the last four completed IDs without replaying old state. This is bounded RAM
suppression, not durable delivery, expiry or exactly-once execution. Telemetry,
transient event queues, cursor/state and duplicate IDs remain non-durable.

The user-authorized transport adaptation supersedes the earlier instruction to
preserve USB as the acquisition path. USB remains explicitly selectable with old
firmware. Pin settings are preserved, including PIR D2; the old handoff's D24
claim conflicts and still needs physical confirmation. New application firmware
is not uploaded or hardware-verified. Final deployment/authentication choices,
existing service credentials, kiosk and model assets remain unchanged.
