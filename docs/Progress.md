# Progress and handoff

Snapshot: 2026-12-09. Supplied Arduino/Python source review and user-reported kiosk command output are recorded; no independent live hardware inspection was performed in this documentation update. See Kiosk.md for benchmark evidence.

## Last known status

| Work item | Status | Evidence / remaining work |
| --- | --- | --- |
| Contest scope and inventory | Required / known | Three supplied source files; exact peripheral revisions unknown |
| Pi 4 deployment | Verified | Portable DietPi image booted; Wi-Fi, ZeroTier and SSH worked |
| Backup images | Verified hashes | Four image checksums passed; actual image artifacts not in this bundle |
| SD expansion | Open | Verify partition and filesystem size on target |
| VPN / SSH / firewall | Verified kiosk changes, reported prior inbound baseline | nftables UID restriction; local HTTP and IPv4 external tests passed; Dropbear allowlist, dietpi SSH allowed/kiosk rejected; IPv6 and full inbound re-test pending |
| SSHFS development | Verified | On-demand mount and clean unmount; persistence of convenience aliases unconfirmed |
| Status monitor | Verified listener / HTTP | Native task helper and Python frontend; port 8765 on all IPv4 addresses, kiosk loopback HTTP 200; verify installed revision |
| Python preparation | Verified at earlier point | 16/16 smoke tests before target-specific changes; not an end-to-end Pi 4 application test |
| Python dependencies on Pi 4 | Partially verified | NumPy restored to 1.26.4, known metadata warning; full post-change import test pending |
| Touchscreen / kiosk infrastructure | Verified / accepted | Dillo + Xorg + Matchbox, rootless kiosk account, automatic boot with blank page, touch moves cursor; idle CPU 0.00%, interactive avg 0.79%, sampled peak 1.55%, PSS 99.45 MiB |
| Local and remote frontend | Scaffold implemented / locally tested | Shared Flask state, responsive modern view and Dillo-selected basic view; manual basic refresh, modern polling; target rendering, deployment and auth pending |
| Camera | Blocked | libcamera import later reported working, Picamera2 blocked by missing kms/pykms; capture unverified |
| Arduino | Implemented in source | USB serial JSON firmware supplied; compilation, flashing and physical communication unverified |
| Peripheral integration | Implemented in source / unverified hardware | DHT11, MQ-2, PIR, RC522 and relay code present; wiring, reads, calibration and safe behavior unverified |
| Smart-home application | Source scaffold / locally tested | main.py, original smart_home_pi_v2.py adapter, validated RAM cache and read-only UI/API; live AI workers and hardware validation pending; no persistence |
| Final web deployment | Open | Public web or VPN not selected |
| Assistive features / security design | Open | User scenarios, access policy, data handling and threat model need definition |

## Suggested next validation order

This order preserves the prior hardware work and camera blocker, and reflects completed kiosk infrastructure. The user is moving interface development to an IDE with Codex. It is not a fixed implementation plan.

1. Check actual target state (storage, runtime, current packages, network and firewall). Preserve working remote access.
2. Validate the implemented frontend scaffold on target. Test actual forms, navigation, accessibility and update behavior in Dillo; configure its application URL once selected. The graphical stack is already boot-tested. Do not repeat synthetic benchmarks or modify display power settings unless needed.
3. Detect the Arduino and identify the Wi-Fi shield and kit revision. USB serial is implemented in supplied source. Verify device detection, firmware compilation/flashing and actual JSON exchange; see Architecture.
4. Identify and safely validate peripherals individually. A prior suggested order was PIR, MQ-2, relay, DHT11, RFID, Wi-Fi shield; adjust to electrical safety, hardware availability and chosen use cases. Do not energize an unknown relay load.
5. Resolve Picamera2 native dependencies in the intended environment; verify enumeration and actual frame capture. Do not assume the proposed optional DRM import change is applied.
6. Define assistive demo scenarios, application boundaries and security requirements, then build and test incremental features. Choose publication model before exposing the UI outside development access.

## Evidence to record as work progresses

For each test record date, target board/OS, relevant software version, command or procedure, expected/observed output, result and follow-up. Redact secrets and personal/network identifiers. For hardware tests record the wiring/configuration and safety conditions. For software changes distinguish a local test from a test executed on the actual Pi or Arduino. Keep known failures visible until there is evidence of resolution.

## Acquisition handoff — 2026-12-09

Reviewed S4–S5. Python syntax checked locally with `py_compile`; this does not verify dependencies or hardware. Next: verify pyserial in the existing uv environment, identify the port, compile/upload firmware after checking wiring, observe boot/relay/PIR and periodic DHT/gas events, test RFID and PING, and test relay only with a safe load. Test invalid messages, sensor failures and disconnection before implementing algorithms. No live Pi or Arduino access was available; no installation, flashing or actuator operation was performed.

## Kiosk handoff — 2026-12-09

Completed: package installation; rootless Xorg session and startup script; dedicated locked/no-sudo kiosk account; persistent enabled service; start/stop/restart checks; user-confirmed blank Dillo page after reboot and touch cursor movement; native nftables UID restriction, local HTTP 200 and external IPv4 rejection; Dropbear group allowlist, new dietpi SSH access and kiosk denial. Performance accepted by user. See [Kiosk.md](Kiosk.md) for exact configuration and results.

Remaining at that kiosk handoff: implement local and remote views, agree on application URL/port and auth model, implement an appropriate dashboard refresh mechanism and configure kiosk to use the actual local endpoint. The later dashboard handoff below records source implementation progress. Verify forms and accessibility on physical display and integration with sensor/vision workers. Deferred: display blanking/power, synthetic repeated-refresh benchmark, further memory optimization, cosmetic stop error and port-specific loopback policy. Actual concurrent workload measurements and explicit IPv6 negative checks are not yet recorded. No application implementation or live device changes were made by that earlier documentation update.

## Dashboard scaffold handoff — 2026-12-09

Implemented in source: root `main.py` orchestration; existing Flask UI refactored
into an app factory with shared cached state; modern responsive dashboard and
User-Agent-selected basic Dillo view; configurable loopback port 5000; opt-in
original `smart_home_pi_v2.py` reader at 115200 baud with reconnect; strict cache
validation, per-reading freshness and disconnect/error states; typed hooks for
hands, possible falls and people counts; explicit synthetic demo. The original
acquisition file and firmware are unchanged. No actuation, persistence, services,
kiosk URL, firewall/SSH changes or camera/model integration were made.

Executed on the development workstation, not Pi/Arduino:

- Isolated uv-managed CPython 3.12.16 environment in `/tmp`; Flask 3.1.3, pyserial
  3.5, Werkzeug 3.1.9, Jinja2 3.1.6, MarkupSafe 3.0.4. No system Python changes.
- `python -m unittest discover -s tests -v`: 21 tests passed. Includes the actual
  supplied pyserial reader over a POSIX pseudo-terminal, malformed/oversized
  input recovery, no emitted serial commands, simulated reconnect/shutdown,
  per-sensor expiry, DHT errors, boot/session resets, missing versus zero/false,
  vision expiry/validation, browser selection, escaping and read-only routes.
- Chromium 158 browser checks against local loopback demo: automatic polling,
  pause/manual refresh, request failure/recovery, no uncaught JS errors, no
  horizontal overflow at 320/390/768/1024/1440 px, Dillo User-Agent selection,
  and basic refresh with JavaScript disabled. Desktop/mobile screenshots inspected.
  This is not a Dillo renderer or touch test. Browser QA tooling was installed
  only in the temporary environment, not added to application dependencies.
- Python 3.12 ARM64 manylinux binary-only dependency resolution succeeded for
  the eight runtime packages. This verifies available wheels, not target imports.

Remaining: verify packages, serial device/wiring and real events on Pi/Arduino;
connect an actual camera worker to `StateStore.publish_vision()` and validate
models/latency/accuracy; verify basic rendering and refresh with physical Dillo
and touch; measure the combined target workload when integration exists. No live
hardware access was available. Authentication, production serving and remote
publication still require decisions. The included development server binds only
to loopback unless explicitly configured otherwise. See
[Interfata/README.md](../Interfata/README.md) for run commands and module contracts.
