# Architecture

This is a conceptual view of the agreed UI direction and supplied hardware, not an implemented service topology. Dashed links denote proposed or unresolved connections.

```mermaid
flowchart TD
  Remote[Remote user / administrator] -. Publication method TBD .-> Web[Shared web interface]
  Local[Pi touchscreen] -. Local renderer TBD .-> Web
  Web -. Application API / framework TBD .-> Pi[Pi 4 / DietPi application]
  Cam[Pi Camera 2] -. Capture integration pending .-> Pi
  Pi -. Transport and protocol TBD .-> Arduino[Arduino Mega + Wi-Fi shield]
  Arduino -. Wiring and allocation TBD .-> Devices[PIR / MQ-2 / DHT11 / RFID / relay]
```

The Arduino-side assignment in the diagram is a working hypothesis, not a confirmed wiring plan. Device ownership must be decided after hardware inspection. The web interface is a single logical UI, not a promise of any particular process layout.

## System boundaries

| Boundary | Known direction | Still open |
| --- | --- | --- |
| Local interaction | Same web UI on Pi touchscreen, no full DE | Renderer, touch behavior, boot/startup integration |
| Remote interaction | Web UI | VPN versus public web, authentication, reachability, TLS |
| Application runtime | Pi 4 / 4 GB; prepared Python environment | Backend framework, API, worker layout, persistence |
| Vision | Pi Camera 2 available | Working capture path, frame rate, optional ML use |
| Microcontroller | Arduino Mega + Wi-Fi shield provided | USB serial versus network, firmware, message format, error handling |
| Peripherals | Hardware listed in Contest.md | Wiring, device ownership, sample rates, calibration, safe states |

## Suggested separation (not approved implementation)

Keep hardware acquisition/control separate from presentation so UI activity does not block sensor processing. Define clear boundaries for validation, authorization and actuator commands. Avoid duplicate processing for local/remote clients. Consider bounded queues or latest-value state for telemetry if performance testing indicates a need. No specific transport, framework, database or process model is mandated by this suggestion.

## Questions before implementation

- What assistive user scenarios are required for the demonstration, and what can be done without ML?
- Which physical interfaces and peripherals work on the supplied kit? Which device owns each sensor or actuator?
- What is the communication contract between the Pi and Arduino? How are failures and invalid messages handled?
- How will the local web interface render without a DE, and what is the memory cost?
- What information may be collected, persisted, displayed or sent remotely? Who is authorized to access it?
- What should happen when the network, camera, sensor or microcontroller fails?
