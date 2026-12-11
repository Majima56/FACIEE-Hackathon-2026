# Architecture

**Current RC1 draft:** [RC1-integration.md](RC1-integration.md) is authoritative
for authentication, history and integration. Historical scaffold sections below
are retained for provenance; public/no-persistence statements are superseded.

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

### Confirmed diagnostic-only traffic and status messages — 2026-12-10

The user's Pi snapshot confirms the currently observed device traffic is only
`{"demo":true}`. The transport is connected, but this contains no sensor data.
The sensor application source has not been confirmed uploaded to the Arduino.
`core.iot.IoTSensors.message` now supplies a static, sanitized rejection/waiting
explanation. `IoTWorker` copies it to cached `StateStore` link metadata;
`link.message` is shared by both views/API and cleared by valid telemetry.
No rejected payload, identifier or credential is copied into these explanations.
This improves diagnosis; it does not deploy firmware or make test messages into
real sensor readings. A build/upload using the existing local provisioning
header remains necessary to switch from connection tests to sensor acquisition.

## Opt-in system management — 2026-12-10

At the user's request, the same Flask app now has a password-protected `/manage`
page using ordinary HTML forms for both browser types. Dashboard/API reads remain
public and read-only; management is disabled without an explicit private config.
`core.management.Management` owns private SQLite card/reference data, a bounded
single pending command, a 60-second enrollment window and device confirmations.
HTTP handlers validate/authorize/queue; only the existing `IoTWorker` calls the
local IoT API. No new process or service is added. No management path flashes
firmware or switches actuators.

After fresh gas telemetry with management enabled, the worker automatically queues
one `INFO` per session/boot. A user can also request a check. `iot-2` supports
atomically applied `PARAMS dht_ms gas_ms telemetry_ms`; matching IDs and echoed
intervals confirm changes and adjust display freshness limits. Broker ACK alone
never commits an observed device change. Timeouts/unknown delivery are not retried.
Runtime intervals reset with the Arduino; the app rediscovers rather than blindly
replaying configuration. Board boots and gateway discontinuities invalidate jobs,
firmware confirmations and active enrollments.

The user selected Administrator and Resident RFID roles only. Enrollment requires
new live scans after explicit arming, with validated UIDs HMACed before storage.
Registry labels/roles can be edited/deleted; UID alone never authenticates the web
administrator or operates physical access. Private SQLite stores card HMAC/label/
role and Pi corrections; no telemetry history, events, command queues or physical
calibration claims are persisted. This is a scoped, user-requested exception to
the older no-persistence scaffold. Raw readings remain unchanged; temperature/
humidity corrections are separate, and gas reference differences remain ADC units.

Authentication for this demo uses a private administrator password hash, browser
HTTP Basic and anti-CSRF form tokens. Unencrypted remote management is refused;
use localhost/SSH forwarding or an eventual actual HTTPS deployment. No proxy
headers are trusted. These implementation choices do not establish the final
product authentication, firmware update or publication architecture. Actual Pi
load, native SQLite availability, firmware build/upload and Dillo authentication/
forms remain target checks. Initialization and recovery are in Interfata/README.md.

## Application cohesion and saved-state reconciliation — 2026-12-10

Following the user's critique of disconnected demos, startup now goes through
`core.runtime.build_runtime`: one state store, one optional manager, one sensor
producer and optional shared vision worker, all owned by the existing listener
lifecycle. `core.paths` centralizes source locations after the user moved Arduino
source directories under `SmartHome/`. No alternate MQTT controller or service
layout was introduced.

A shared presentation shell/navigation joins Overview, System readiness, Device,
Sensors and RFID. Dillo remains basic server-rendered HTML; modern pages use the
same visual shell as the dashboard. Explicit view selection survives forms and
redirects. Readiness is typed transport/control data plus actual sensor freshness,
not text matching or broker connectivity. A new public readiness snapshot contains
no registry identities and does no database/hardware work during rendering.

The user explicitly selected automatic restoration of saved sampling intervals.
Only confirmed user intent is durable; the Arduino's current observed intervals
remain separate. Following a new compatible INFO response, a differing saved
configuration is restored once per connection/boot. Uncertain delivery does not
cause an immediate retry; speculative changes and actuator states never become
saved intent. This supersedes the earlier manual-reapply sampling policy only.
Command state is structured and confirmations are invalidated at session changes.

An authenticated source download prepares canonical Arduino IDE files without
provisioning headers, compiled images or secrets; source hashes are provenance,
not signing. The user still performs an explicit checked build/upload. The working
transport and keys remain outside this lifecycle. The new operator workflow test
uses the actual application factory, HTTP and Unix API against simulated MQTT;
physical deployment and Dillo target verification remain unproven.

## Shared software observations, household policies and resident access — 2026-12-10

The existing sensor worker feeds `core/home.py`; no additional acquisition reader,
thread or process was introduced. `sensors/derived.py` computes observations only:
distinct high ADC samples and motion/recent-card activity correlation. `policies/`
contains independent gas-alert and logical alarm/access state machines that return
`core.contracts.ActionIntent`. `actions/dispatcher.py` records bounded outcomes;
door/cutoff/ventilation execution is blocked without physical mappings. There is
no configured siren executor. (Since 2026-12-11, `core/notifications.py`
delivers webhook/e-mail messages for selected action outcomes; see below.) Observations
contain no card identity or authorization decision, and pure policy modules do
not import transport or execution code. The old `sensors processed` script is
now a thin entrypoint to this same runtime; see its README for superseded behavior.

Nested DHT/gas `sample_ts` preserves acquisition uptime independently of publication
uptime. The adapter adds rollover-safe sample age to gateway receipt age. A
repeated snapshot or cached READ does not advance the gas consecutive-sample
rule. Legacy aggregate payloads without sample timing still display readings,
but that pattern is unknown. Link/board resets invalidate observations, not the
gas latch or armed state. Missing motion is unknown, not evidence of no intrusion.

User selected card plus PIN for resident console/alarm changes. Ordinary fresh
registered scans establish a 60-second sign-in opportunity; correlated enrollment
scans are excluded. `core/residents.py` checks the salted PIN hash and maintains
bounded RAM sessions (15 minutes). `/console/account` permits authenticated
Resident or Administrator cards to arm/disarm the logical alarm, request access
and change their own PIN. Administrator cards additionally may request a
software gas-alert reset subject to fresh-low input. Device/registry management
remains under the separate administrator password. PINs never go to Arduino.

Private SQLite additionally stores PIN hashes, logical alarm mode and gas latch.
Interrupted arming restores as armed, without replaying outputs. Storage failure
is shown and repeated failed writes are suppressed until state changes or an
administrator retries. Requests and 32 action outcomes remain RAM-only. Public
cached software observations omit alarm mode and registry identities; protected
Household/Resident views show policy state and outcomes. Firmware upload, actual
lock/siren mappings and target-native validation are still separate gates.


## RC1 integration boundaries (pending review)

`core/runtime.py` composes `StateStore`, `Management`, `HomeEngine`, workers,
`HistoryStore` and the Flask app. State notifies bounded history observers after
releasing its lock. IoT snapshot recovery carries a replay marker independently
from receipt/sample age; history and RFID authentication do not use replayed
scans. HomeEngine records policy transitions and dispatcher outcomes. The runtime
owns history startup/shutdown; history is separate from application-state SQLite.
No database access is performed by UI-only rendering to acquire measurements.

The shared web access gate resolves one administrator/registered resident identity
from browser sessions or Basic fallback. Management and console apply their
respective narrower permissions. History and readiness are normal shared UI
workspaces; no new acquisition process or camera pipeline. See D40–D43.

## Automations and notifications — 2026-12-11

`sensors/gestures.py` turns vision hand labels into held-gesture observations;
`policies/automation.py` holds the thermostat and motion-lighting state machines
and their validated settings. `core/home.py` computes presence, runs both policies
on the acquisition worker's tick and receives vision results from the camera
thread through `consume_vision` (same lock). Every new action record goes once to
History and, if its kind is listed in `core.notifications.EVENT_IMPORTANCE`, to the
`Notifier` thread. The notifier reads its settings from Management at delivery time,
so HTTP threads and acquisition never wait on the network. It exists only when a
private management configuration is used (never in `--demo`).

## Caretaker live view — 2026-12-11

`VisionWorker` → `Inference.process` (also sets `overlay`: normalised hand and pose
landmarks, boxes and per-person fall flags) → `LiveFeed.publish` only while
`LiveFeed.wanted()` → `/manage/vision/live` (marker JSON with frame id) →
`/manage/vision/frame.jpg?seq=` (that exact frame). The browser (`vision.js`)
loads the frame for the id it received and draws markers in an SVG layer, so
markers always belong to the displayed image; the image rate equals the
inference rate (`--vision-fps`, default 3), not the camera rate. AI observation
cards moved from the overview to this page and double as marker switches.

## Care alerts and door/light outputs — 2026-12-11

- Vision thread: `Inference` adds `ai/behaviour.py` features (posture, motion,
  arms, optional face asymmetry from `face_landmarker.task` about once a second when
  `home.care_needs()['face']`). `VisionWorker` runs `ai/motion.RhythmSampler` on every
  camera frame while the seizure rule is on and passes both to
  `HomeEngine.consume_care()`.
- `policies/care.py` (`CarePolicy`) holds the rules: camera rules on each analysed
  frame, routine rules (bathroom, late wake) on the acquisition tick; presence from
  PIR rising edges, camera people and card scans. Intents are notification kinds.
- `actions/outputs.py` (`OutputController`) maps intents to configured outputs:
  `ActionDispatcher(actuator=HomeEngine._actuate)`; `IoTWorker(outputs=)` attaches its
  module, learns pins from `INFO`, sends at most one queued output command per loop
  after management commands and reports replies. Settings live in the management
  SQLite `settings` table (`care`, `outputs`).
