# Contest brief and hardware

## Objective (S1)

An IoT smart-home setup capable of assisting people with disabilities. Special consideration must be given to cybersecurity, specifically anti-tampering and data-theft prevention.

The brief does not specify disability categories, required recognition features, scoring criteria, particular smart-home scenarios, Internet exposure, or a required application framework. Do not invent these as requirements.

## Supplied hardware (S2)

| Item | Specified information | Integration status |
| --- | --- | --- |
| Raspberry Pi | Pi 4, 4 GB RAM | DietPi portable image booted; see Progress |
| Storage | 32 GB SD card | Verify usable space and partition expansion |
| Display | 7-inch touchscreen for Pi | TTY display works; graphical UI pending |
| Camera | Raspberry Pi camera 2 | Camera stack integration pending; IMX219 mentioned in history, verify actual module |
| Microcontroller | Arduino Mega with Wi-Fi shield | Detection and communication pending |
| Relay | Included in sensor list | Wiring, electrical requirements and safe state pending |
| PIR | Included | Detection and integration pending |
| MQ-2 | Gas sensor | Calibration and integration pending |
| DHT11 | Temperature and humidity | Integration pending |
| OSOYOO smart-home kit | Includes RFID card reader | Kit version, reader and wiring pending |
| Cables | Connecting cables | Inventory and suitability to verify |

The supplied inventory is not a wiring specification. Exact component revisions, quantities, pin assignments, power requirements and shield protocol must be checked against physical hardware and appropriate documentation before use.

## UI direction (S3)

Use a web UI for system management and user interaction. Publish it over the web or over a VPN; that choice is unresolved. Use the same interface on the Raspberry Pi display for local access. Later history adds the decision to avoid a full desktop environment (H4).

## Scope boundaries

Earlier preparation focused on ML/vision (faces, gestures, shapes, colors, object recognition) and DOFBOT-related experiments. The confirmed contest hardware and objective supersede those assumptions. Prepared ML models and camera capabilities may be useful, but neither a robotic arm nor any particular ML feature is a current requirement. Specific assistive features, automations, alerts, authentication roles and demo scenarios remain to be defined.
