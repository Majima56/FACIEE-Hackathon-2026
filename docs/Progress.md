# Progress and handoff

Snapshot: 2026-12-09. No live hardware or repository inspection was performed when generating this document. Do not treat this as a test log.

## Last known status

| Work item | Status | Evidence / remaining work |
| --- | --- | --- |
| Contest scope and inventory | Required / known | Three supplied source files; exact peripheral revisions unknown |
| Pi 4 deployment | Verified | Portable DietPi image booted; Wi-Fi, ZeroTier and SSH worked |
| Backup images | Verified hashes | Four image checksums passed; actual image artifacts not in this bundle |
| SD expansion | Open | Verify partition and filesystem size on target |
| VPN / SSH / firewall | Reported verified baseline | VPN key access and restricted inbound; re-test negative cases and IPv6 |
| SSHFS development | Verified | On-demand mount and clean unmount; persistence of convenience aliases unconfirmed |
| Status monitor | Historical / reported | Native task helper and Python frontend; port 8765 reported listening; verify installed revision |
| Python preparation | Verified at earlier point | 16/16 smoke tests before target-specific changes; not an end-to-end Pi 4 application test |
| Python dependencies on Pi 4 | Partially verified | NumPy restored to 1.26.4, known metadata warning; full post-change import test pending |
| Touchscreen | Partially verified | TTY visible; graphical rendering, touch interaction and embedded browser pending |
| Camera | Blocked | libcamera import later reported working, Picamera2 blocked by missing kms/pykms; capture unverified |
| Arduino | Open | Detection, firmware, transport and message contract unverified |
| Peripheral integration | Open | Wiring, sensor reads, calibration and safe relay behavior unverified |
| Smart-home application | Open / unknown | No application source or implemented feature evidence available in recovered context |
| Final web deployment | Open | Public web or VPN not selected |
| Assistive features / security design | Open | User scenarios, access policy, data handling and threat model need definition |

## Suggested next validation order

This order reflects the user's last selected remaining work (graphics without DE, Arduino connectivity, sensor integration) plus the camera blocker. It is not a fixed implementation plan.

1. Check actual target state (storage, runtime, current packages, network and firewall). Preserve working remote access.
2. Validate a graphical rendering path without a full DE, then validate real touchscreen interaction and a lightweight local web renderer. An SDL/KMSDRM probe was proposed but not selected as the UI solution.
3. Detect the Arduino and identify the Wi-Fi shield and kit revision. USB serial detection was proposed as a first test. Decide transport and document firmware/message contract after inspection.
4. Identify and safely validate peripherals individually. A prior suggested order was PIR, MQ-2, relay, DHT11, RFID, Wi-Fi shield; adjust to electrical safety, hardware availability and chosen use cases. Do not energize an unknown relay load.
5. Resolve Picamera2 native dependencies in the intended environment; verify enumeration and actual frame capture. Do not assume the proposed optional DRM import change is applied.
6. Define assistive demo scenarios, application boundaries and security requirements, then build and test incremental features. Choose publication model before exposing the UI outside development access.

## Evidence to record as work progresses

For each test record date, target board/OS, relevant software version, command or procedure, expected/observed output, result and follow-up. Redact secrets and personal/network identifiers. For hardware tests record the wiring/configuration and safety conditions. For software changes distinguish a local test from a test executed on the actual Pi or Arduino. Keep known failures visible until there is evidence of resolution.
