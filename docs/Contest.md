# Contest brief and hardware

## Objective (S1)

An IoT smart-home setup capable of assisting people with disabilities. Special consideration must be given to cybersecurity, specifically anti-tampering and data-theft prevention.

The brief does not specify disability categories, required recognition features, scoring criteria, particular smart-home scenarios, Internet exposure, or a required application framework. Do not invent these as requirements.

## Supplied hardware (S2)

| Item | Specified information | Integration status |
| --- | --- | --- |
| Raspberry Pi | Pi 4, 4 GB RAM | DietPi portable image booted; see Progress |
| Storage | 32 GB SD card | Verify usable space and partition expansion |
| Display | 7-inch touchscreen for Pi | Dillo kiosk boots and touch moves cursor; application frontend pending (H5) |
| Camera | Raspberry Pi camera 2 | Camera stack integration pending; IMX219 mentioned in history, verify actual module |
| Microcontroller | Arduino Mega with Wi-Fi shield | USB serial firmware and Python reader supplied; hardware validation pending |
| Relay | Included in sensor list | Firmware control implemented; wiring and electrical safe state pending |
| PIR | Included | Firmware acquisition implemented; physical test pending |
| MQ-2 | Gas sensor | Raw ADC acquisition implemented; calibration and physical test pending |
| DHT11 | Temperature and humidity | Firmware acquisition implemented; physical test pending |
| OSOYOO smart-home kit | Includes RFID card reader | RC522 UID reading implemented in firmware; kit version and wiring pending |
| Cables | Connecting cables | Inventory and suitability to verify |

The supplied inventory is not a wiring specification. Exact component revisions, quantities, pin assignments, power requirements and shield protocol must be checked against physical hardware and appropriate documentation before use.

## UI direction (S3)

Use a web UI for system management and user interaction. Publish it over the web or over a VPN; that choice is unresolved. The original source calls for the same interface on the Raspberry Pi display for local access. Later decisions avoid a full desktop environment (H4) and refine the implementation to separate basic local and modern remote presentations backed by one application (H5); Dillo is selected and verified for local rendering. This does not change the contest source or settle remote publication.

## Scope boundaries

Earlier preparation focused on ML/vision (faces, gestures, shapes, colors, object recognition) and DOFBOT-related experiments. The confirmed contest hardware and objective supersede those assumptions. Prepared ML models and camera capabilities may be useful, but neither a robotic arm nor any particular ML feature is a current requirement. Specific assistive features, automations, alerts, authentication roles and demo scenarios remain to be defined.
