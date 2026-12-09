# Architecture

This is a conceptual view of the agreed UI direction and supplied hardware, not a complete implemented service topology. Dashed links denote proposed or unresolved connections. The local graphical stack is deployed (H5); application frontends and API remain unimplemented in the available evidence.

```mermaid
flowchart TD
  Remote[Remote user / administrator] -. Publication method TBD .-> RemoteUI[Modern remote frontend]
  Local[Pi touchscreen] --> Kiosk[Dillo / Xorg / Matchbox]
  Kiosk -. Loopback HTTP / URL TBD .-> LocalUI[Basic server-rendered local frontend]
  RemoteUI -. Shared backend .-> Pi[Pi 4 / DietPi application]
  LocalUI -. Shared backend .-> Pi
  Cam[Pi Camera 2] -. Capture integration pending .-> Pi
  Pi <-->|USB serial / JSON events and text commands| Arduino[Arduino Mega]
  Arduino --> Devices[PIR / MQ-2 / DHT11 / RFID / relay]
```

The solid Arduino links represent the supplied source implementation, not verified physical wiring or deployment. Arduino acquires sensor data and executes relay commands; the Pi owns decision logic. The web application is one logical system with two presentation layers, not a promise of any particular process layout. Local and remote views must use the same application state, validation and control logic. This supersedes the earlier identical-page approach (D17).

## System boundaries

| Boundary | Known direction | Still open |
| --- | --- | --- |
| Local interaction | Dillo + rootless Xorg + Matchbox, boot/touch verified; dedicated basic HTML/CSS view | Local URL, layout, forms/auth, refresh mechanism and application integration |
| Remote interaction | Web UI | VPN versus public web, authentication, reachability, TLS |
| Application runtime | Pi 4 / 4 GB; prepared Python environment | Backend framework, API, worker layout, persistence |
| Vision | Pi Camera 2 available | Working capture path, frame rate, optional ML use |
| Microcontroller | Arduino Mega + Wi-Fi shield provided | USB serial implemented in supplied source; physical connection and recovery testing pending |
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

## Implemented acquisition interface (2026-12-09)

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

The `kiosk.service` starts Dillo as `kiosk` through a rootless PAM/logind session. It displays `about:blank` until an application URL is configured. The local frontend should be server-rendered, use plain HTML forms and basic CSS, and be usable at the actual touchscreen resolution. Dillo 3.0.5 does not provide JavaScript, modern CSS layout, WebSockets or native timed meta refresh. The remote frontend is free to use modern HTML/CSS/JS. Keep state, authorization and actuator logic on the backend, not in either presentation layer. A 1 Hz dashboard update is a discussed candidate, not an implemented requirement; refresh must avoid interrupting forms and must not run sensor reads or inference on demand. The backend framework, routes/ports, authentication and refresh mechanism remain open. See [Kiosk.md](Kiosk.md) for deployment details and [Security.md](Security.md) for isolation limits.
