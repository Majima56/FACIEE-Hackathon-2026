# AGENTS.md — Hackathon 2026

## Mission

Build an IoT smart-home system capable of assisting people with disabilities. Cybersecurity, anti-tampering and data-theft prevention are explicit contest priorities. The target is a Raspberry Pi 4 with 4 GB RAM and a 32 GB SD card, working with an Arduino Mega and its peripherals. Do not treat the earlier robotics/ML preparation as the contest brief.

## Read before working

- `docs/Contest.md`: requirements, hardware and scope. Original source files are in `docs/sources/`.
- `docs/Architecture.md`: current architectural direction, boundaries and open interfaces.
- `docs/Design-decisions.md`: confirmed decisions and proposals that are not yet approved.
- `docs/Development.md`: DietPi, Python, SSHFS, recovery and hardware constraints.
- `docs/Kiosk.md`: verified touchscreen stack, reproduction procedure, performance and local frontend constraints; read before UI or kiosk work.
- `docs/Security.md`: verified baseline, security requirements and remaining risks.
- `docs/Progress.md`: last known state, blockers and next validation steps.
- `docs/README.md`: source provenance and maintenance rules.

Read only the additional documents relevant to the task. Inspect the actual repository, target environment and existing interfaces before changing them. If documentation conflicts with the original contest brief or verified current hardware state, surface the conflict rather than silently resolving it.

## Working constraints

- Follow the user's chosen approach. Do not redesign subsystems, select frameworks, protocols or deployment models without a request or approval. Clearly distinguish proposals from decisions.
- Keep runtime resource use low. Target Pi 4 / 4 GB, not the Pi 5 preparation board. Avoid unnecessary services, duplicate processes and desktop environments. Benchmark expensive operations on actual target hardware.
- Use one shared web application/backend with separate local and remote presentation layers (D03 superseded by D17). Local touchscreen: Dillo 3.0.5, basic server-rendered HTML/CSS and ordinary forms/links; no JavaScript, Flexbox/Grid, WebSockets or live video. Remote UI may use modern browser features. Do not duplicate application logic or assume the local client can run the remote frontend. Keep the existing rootless Dillo/Xorg/Matchbox kiosk and its security controls; no full DE. Remote publication method, backend framework and final URLs remain open.
- Preserve the system Python installation; use the existing uv-managed Python 3.12 environment for application experiments unless the user chooses otherwise. Check native ARM64 dependencies and package compatibility before changing versions.
- Prefer native, maintainable mechanisms before adding scripts or wrappers. Verify commands, paths and flags; provide Fish-compatible commands when giving workstation shell instructions. Document non-trivial scripts: behavior, inputs/outputs, commands, paths, side effects and assumptions.
- Keep changes narrowly scoped. Do not overwrite unrelated work, run broad upgrades, alter firewall/SSH access, install system services, flash devices or operate physical actuators without appropriate explicit authorization. Avoid destructive actions and preserve a recovery route.
- Do not commit credentials, private keys, tokens, VPN/network identifiers, personal data or raw device images. Use placeholders and local configuration for secrets. Do not confuse VPN reachability with user authorization.
- Treat sensor input as untrusted. Do not implement gas, relay, access-control or other safety-sensitive actions as though the prototype were a certified safety system. Test hardware safely; do not assume electrical pinouts, operating voltages or safe actuator states.
- For accessibility, do not assume a specific disability or interaction mode. Keep the UI usable and avoid making critical operations depend on a single sensory or motor capability; specific accessibility requirements need confirmation.

## Implementation and verification

- State assumptions and inspect existing code before introducing new dependencies. Keep application interfaces documented and avoid fabricating device capabilities.
- Run relevant tests where possible. Clearly report what was tested locally, what was tested on the Pi/Arduino, and what remains untested. Do not present an import test or a proposed command as proof of hardware functionality.
- Keep implementation status in `docs/Progress.md`. Update `docs/Design-decisions.md` for material decisions, and affected architecture/development/security documents as needed. Record date, status, evidence and unresolved issues. Preserve original files in `docs/sources/` unless the user supplies a replacement brief.
- Never record proposed changes as completed or infer that a command suggested in a chat has been executed. If hardware access is unavailable, state that explicitly.

## Current acquisition implementation (2026-12-09)

Historical USB guidance; the user-authorized wireless adaptation below supersedes
the transport restriction for this task.

Preserve the supplied `arduinocode.ino` / `smart_home.py` USB serial contract documented in `docs/Architecture.md`. Arduino acquires data and executes relay commands; future decision logic belongs on the Pi. Use the existing uv environment for pyserial. Treat latest-value RAM state as potentially stale; RFID UID is not authentication. Hardware integration remains unverified. Do not replace the transport, introduce persistence or activate relay automation without user direction.

## Current kiosk handoff (2026-12-09)

Kiosk infrastructure is accepted and boot-tested. `kiosk.service` runs the root-owned `/usr/local/bin/kiosk-session` as the dedicated `kiosk` account via PAM/logind on `tty8`; Xorg display `:0`, Dillo currently opens `about:blank`. Touch input moves the pointer. The account has no sudo, a locked password, and is excluded from Dropbear's `ssh-access` allowlist. nftables rejects its directly routed non-loopback IPv4/IPv6 socket traffic; local HTTP is verified on the existing diagnostic port 8765, not a chosen application port. Do not assume loopback is an authentication boundary.

Measured graphical overhead (four-core normalized): 0.00% sampled idle CPU, 0.79% average and 1.55% peak with input, 99.45 MiB combined process PSS. User accepted this. Use cached sensor/vision state for rendering; do not trigger inference or acquisition per HTTP request. A roughly 1 Hz dashboard refresh was discussed; Dillo lacks native timed refresh, so the mechanism is still open. Defer refresh benchmarking, power/display blanking changes, memory tuning, shutdown exit-code cleanup and port-specific loopback filtering. Do not change the service URL until the actual local frontend endpoint exists and is approved. See `docs/Kiosk.md` for precise scope and evidence.

## Target runtime and boot setup clarification (2026-12-10)

User confirmed project location `/home/dietpi/Hackathon/2026/scripts/demo` and
`py-ml` as the interactive alias for the unified uv-managed interpreter resolved
to `/home/dietpi/.local/share/uv/python/cpython-3.12.16-linux-aarch64-gnu/bin/python3.12`.
Do not assume a project virtual environment. The user reports that installing into
this prepared interpreter requires `--break-system-packages`: always target it
explicitly, preserve existing AI versions with constraints and preview changes;
never apply that flag to OS Python. Shell aliases cannot be used in systemd units.

The reported launch command omitted `--serial-port`, so acquisition was disabled.
The last pasted kiosk script starts Matchbox but omits the Dillo exec line; its
installed service unit matches the documented baseline. Do not treat the demo
path as the final kiosk endpoint or install this demo as a persistent service.
The demo-specific boot proposal was withdrawn after the user clarified scope.

## Live AI source handoff (2026-12-10)

User reports real sensor-to-dashboard updates and successful standalone gesture
and fall tests. `ai/` now integrates those tests into one headless rpicam-vid feed,
MediaPipe gesture/pose inference, a pose-count estimate capped at four, and an
experimental temporal fall rule with bounded geometric associations. Enable with
`--vision`; shared models default to `~/Hackathon/2026/models/`, with
`hands/gesture_recognizer.task` and `pose/pose_landmarker_lite.task` beneath it. The new models tree is user-supplied;
do not overwrite/download/upgrade its assets or prepared AI packages. Both test
scripts remain unchanged. Rotation defaults to 0; the fall test uses 90 degrees
counterclockwise and user confirmation is still pending. Source/mock-runtime
checks pass, but combined native inference, latency and resource use on the Pi
remain unverified. Missing/slow pose data is unknown, not safety. No streaming,
persistence, actuation or kiosk changes were added. See ai/README.md.

## Demo scope and model layout correction (2026-12-10)

The user clarified that `~/Hackathon/2026/scripts/demo/` is a demo for inspiration,
not the final implementation and not a persistent systemd deployment in its
current state. Shared models live at `~/Hackathon/2026/models/`, outside the demo.
Keep them there. Use `--models-dir` or explicit per-model CLI paths when needed;
never infer their location from the demo checkout. The previous `deploy/` assets
and `core/systemd.py` were removed from the working tree; no target units were
installed/changed by the agent. Preserve the existing persistent kiosk service.
Do not promote demo implementation choices to final application decisions.

## Wireless IoT application handoff (2026-12-10)

User supplied `iot-protocol-pi/`, reports its Pi controller system service working
and confirms matching Arduino/Pi keys. Do not interrogate the paired Arduino from
the workstation, read/recreate keys or start another MQTT controller. Use the
installed local Unix-socket API through the credential-free client. Local tests
use simulated devices only. The new sensor application is in
`Arduino to Rasp/arduinocode.ino` plus `Command.h`; it reuses the unchanged
`IoTLink.h` and existing local `Secrets.h`. The supplied diagnostic IoTNode sketch
and service remain unchanged. New sensor firmware still needs target AVR
build/upload, SRAM/wiring and combined sensor/ESP validation.

`main.py --iot-device [ID]` selects read-only IoT acquisition, exclusive with demo
and legacy `--serial-port`. Full snapshots cover all four sensor groups; ID-based
manual commands are never retried automatically. Retained/old-session/truncated
records cannot refresh state, and cached gateway receipt age is preserved. The
dashboard still has no write routes/automation. The previous handoff's PIR D24
conflicts with actual source D2, which was preserved pending physical confirmation.
See `Arduino to Rasp/PROTOCOL.md` and `docs/Progress.md`. No kiosk/service/model or
target system changes are part of this source adaptation.

## Requested management handoff (2026-12-10)

User now explicitly requests setup/checks/reference corrections/sensor parameters
and RFID enrollment/deletion/role management, selecting Administrator and Resident
only. This authorizes scoped private persistence for the registry/corrections;
it does not authorize telemetry history, firmware flashing, relay automation or
OS/service changes. Opt-in `/manage` uses the same Flask app and ordinary forms,
private config/password hash/HMAC secret and owner-only SQLite. UID alone never
authenticates the web administrator. Management requires HTTPS or localhost/SSH
forwarding, HTTP Basic and CSRF. Do not copy real private files into the repo.

The existing IoT worker can enqueue INFO/PARAMS with matching device confirmations;
sensor firmware is now iot-2 in source. It auto-checks after fresh telemetry but
never flashes or replays actuator/configuration commands. Sampling intervals are
Arduino RAM-only; card records/Pi corrections persist. Raw readings stay intact.
No target upload or physical management test has occurred. Older read-only/no-
persistence statements describe dashboard/default mode; this is a user-requested
opt-in extension, not a final deployment redesign. See Interfata/README.md and the
latest docs/Progress.md for initialization, limits and local evidence.

## Integrated application follow-up (2026-12-10)

User criticized the disconnected demos and explicitly chose to restore saved
sampling settings automatically after a fresh compatible firmware check. This
supersedes the previous manual-reapply policy for sampling only. Persist only
ID/value-confirmed user intent; restore at most once per connection/boot after
INFO, never immediately retry uncertain delivery, and never restore relay states
or actuator commands. Desired and observed state remain distinct.

The user concurrently moved Arduino sources under SmartHome/Arduino to Rasp and
the unchanged transport/diagnostic sketch to SmartHome/IoTNode. Respect this layout;
core/paths.py is the source-path authority. Do not recreate the deleted old trees
or touch real Secrets.h. core/runtime.py composes the one application and workers;
base.html shares navigation across Overview/System/Device/Sensors/RFID. Typed
readiness and public RAM metadata do not expose card identities. The authenticated
source-package aid omits all provisioning files and does not compile/flash devices.
Full local HTTP/IPC workflow tests use simulated MQTT/device behavior. Actual AVR
build, paired hardware, Dillo authentication/forms and Pi load remain unverified;
never describe passing software simulations as a completed physical IoT system.

## Household and resident access follow-up (2026-12-10)

User selected card plus a resident PIN. Roles remain Administrator and Resident.
The shared console uses ordinary fresh registered scans, excluding enrollment
scans, plus a hashed 6–12 digit PIN. Device/registry management still requires its
separate administrator password. No PIN or real pairing key is sent to Arduino.

User requested wireless integration of sensors processed and separation of
observations/decisions/actions. Its script now delegates to main.py; sensors/ is
pure derived observations, policies/ returns intents, actions/ records outcomes,
and core/home.py runs on the existing acquisition worker. No separate reader or
automatic relay execution. Nested sample_ts prevents repeated cached snapshots
from fabricating consecutive gas samples. Private policy state persists logical
alarm mode/gas latch without actuator replay. Door/siren hardware mapping is still
unknown; physical access/cutoff/ventilation remains blocked, intrusion outcomes
do not prove a siren sounded, and no outbound notification channel is configured.

Actual workstation AVR compile now passes with existing tools/libraries and
dummy build-only credentials: 21,126 bytes flash, 5,422 bytes global SRAM. This
supersedes the earlier missing-toolchain note; stack/peripheral/paired target
operation and Dillo/Pi resource checks remain unverified. No board interrogation,
upload, service/kiosk/firewall or prepared AI package/model changes were performed.
