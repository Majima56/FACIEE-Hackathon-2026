# Architecture

This is a conceptual view of the agreed UI direction and supplied hardware, not an implemented service topology. Dashed links denote proposed or unresolved connections.

```mermaid
flowchart TD
  Remote[Remote user / administrator] -. Publication method TBD .-> Web[Shared web interface]
  Local[Pi touchscreen] -. Local renderer TBD .-> Web
  Web -. Application API / framework TBD .-> Pi[Pi 4 / DietPi application]
  Cam[Pi Camera 2] -. Capture integration pending .-> Pi
  Pi <-->|USB serial / JSON events and text commands| Arduino[Arduino Mega]
  Arduino --> Devices[PIR / MQ-2 / DHT11 / RFID / relay]
```

The solid Arduino links represent the supplied source implementation, not verified physical wiring or deployment. Arduino acquires sensor data and executes relay commands; the Pi owns decision logic. The web interface is a single logical UI, not a promise of any particular process layout.

## System boundaries

| Boundary | Known direction | Still open |
| --- | --- | --- |
| Local interaction | Same web UI on Pi touchscreen, no full DE | Renderer, touch behavior, boot/startup integration |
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
- How will the local web interface render without a DE, and what is the memory cost?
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
