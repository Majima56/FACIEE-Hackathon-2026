# Design decisions

This is a decision register, not a list of mandatory implementation features. Dates refer to the recovered history or supplied sources. New decisions should be appended or explicitly supersede earlier entries.

| ID | Status | Decision / issue | Basis |
| --- | --- | --- | --- |
| D01 | Required | Accessible IoT smart home with anti-tampering and data-theft prevention | S1 |
| D02 | Required | Target supplied Pi 4 / 4 GB / 32 GB SD and Arduino Mega kit, rather than assuming Pi 5 capacity | S2, H4 |
| D03 | Decided | One web UI for local touchscreen and remote management/user interaction | S3 |
| D04 | Decided | No full desktop environment, LightDM or LXDE session for the dedicated embedded interface | H4, Dec 9 |
| D05 | Open | Web publication versus VPN publication; current VPN is for development access and does not settle product exposure | S3, H2–H4 |
| D06 | Decided / verified baseline | DietPi, ZeroTier primary remote access, key-based SSH and restrictive inbound firewall | H2–H4 |
| D07 | Decided | No offline network fallback; display and keyboard for local recovery | H3 |
| D08 | Decided / verified | Workstation-local editor with on-demand SSHFS instead of Pi-hosted VS Code backend; no boot automount | H2, H4 |
| D09 | Decided / verified environment | uv-managed Python 3.12 separate from system Python | H3, H4 |
| D10 | Decided / historical | Lightweight status monitor with compiled task collection and Python web frontend; show Python script names/arguments, hide system processes by default | H2 |
| D11 | Open | Pi touchscreen graphical renderer/browser and startup method | H4 |
| D12 | Superseded by D15 | Arduino link, firmware and peripheral integration previously open | H4 |
| D13 | Open | Camera access in uv Python 3.12; native dependency blocker | H4 |
| D14 | Open | App framework, data model, assistive functionality, roles and security controls | S1–S3, no decision found |

## Prior proposals, not accepted as implementation

- Pygame/SDL KMSDRM fullscreen test as a graphics capability probe, not a selected web UI renderer.
- Arduino USB serial detection was initially proposed; the supplied implementation now uses USB serial (D15).
- A suggested headless Picamera2 patch making the DRM preview import optional. This was not verified or confirmed as applied.
- Fish functions for on-demand SSHFS mount, unmount and status. Mount/unmount was tested; persistence of the functions is not established.
- Cleanup of preparation artifacts and package caches before imaging. Some cleanup commands were proposed; exact execution is not established.

## Superseded or historical assumptions

The initial contest preparation assumed possible ML/vision or robotics tasks and Pi 4/5 hardware. The current contest brief and Pi 4 inventory supersede that assumption. Keep reusable experiments as optional tools rather than importing their objectives into the final system.

## Record a new decision

Use an ID, date, status, decision, alternatives considered (if relevant), evidence, and impact. Record whether the user accepted it and whether the implementation was verified. Do not use a proposal to silently close an open item.

## 2026-12-09 acquisition implementation

- **D15 — Implemented in source, hardware unverified:** USB serial with newline-delimited JSON telemetry and text commands at 115200 baud. Basis: S4–S5 and user request for a Pi sensor reader. Network transport is not used in this implementation; final deployment validation remains open.
- **D16 — Implemented in source, hardware unverified:** Arduino owns acquisition and relay execution; Pi owns future algorithms. Latest values are kept in RAM by `SensorData`; no persistence or automatic decisions. Basis: S4–S5. The RAM model is an implementation choice, not a final storage decision.
