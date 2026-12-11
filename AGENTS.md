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

## RC1 integration baseline (2026-12-10, pending review)

`docs/RC1-integration.md` is the authoritative current integration contract; older
handoffs document earlier behavior and do not override it. The first release
candidate is not yet validated. Preserve both parent histories and do not tag,
publish or deploy without the outstanding tests and user approval.

- `main.py` / `core/runtime.py` compose one backend and acquisition/vision workers.
  The existing paired IoT gateway is authoritative; legacy serial is explicit.
  Use `core/paths.py`, `SmartHome/Arduino to Rasp/` and `SmartHome/IoTNode/`;
  never resurrect deleted original source trees or include real `Secrets.h`.
- `core/state.py` owns validated cache, source age and history notifications;
  `sensors/`, `policies/`, `actions/`, `core/home.py` separate observations,
  decisions and outcomes. Preserve ID-correlated sampling restore after fresh
  INFO, once per session, no actuator replay. No physical actuator mapping is
  established; gas/fall detections are experimental, not safety guarantees.
- One administrator credential in private ManagementConfig and one SQLite card
  registry; `Interfata/auth.py` bridges browser sessions and native Basic fallback.
  Registered local card plus PIN is required for resident access; no UID-only or
  remote PIN-only login. Card Administrator role does not grant management.
  Real dashboard, System, history and API are protected; only explicit synthetic
  demo is open on localhost. No remote plaintext HTTP or untrusted proxy headers.
  First-run setup is explicit CLI or token-protected localhost bootstrap.
- History is a separate private SQLite database. Record live admitted observations,
  transitions and bounded outcomes; no credentials, UIDs, camera frames or demo
  records. Gateway recovery snapshots are not new history or RFID sign-in scans.
  Preserve sampling timestamps and confirmed state semantics. History is best
  effort, not a tamper-proof security audit.
- Preserve the existing Dillo 3.0.5 kiosk, its restricted account and boot service.
  Do not set its application URL, install a new backend service or publish remotely
  until authorized. Target `py-ml` is the unified managed Python 3.12 interpreter,
  not a project venv or OS Python. Shared models live outside the app at
  `~/Hackathon/2026/models/`; no downloads/upgrades without authorization.
- The user reported working standalone vision and existing paired service. The
  previous AVR build recorded 21,126 B flash and 5,422 B global SRAM; this is not
  evidence of physical validation of the merged system. The integrated HTTP/auth,
  Dillo, Pi performance and actual wiring remain release gates. See Progress.md.

## Work in progress: care alerts, light alerts, door/light outputs (2026-12-11)

Periodic progress log for the current goal (user request). Newest state last;
the authoritative status after completion goes to `docs/Progress.md`.

- Scope decisions: psychotic episodes are not detected as such (no reliable
  observable signal with one camera and one PIR); an optional night restlessness
  indicator (behaviour change, no cause claimed) is offered instead; FAST "slurred speech" abandoned (no
  microphone in the hardware list). MediaPipe models stay float16 `.task`
  (XNNPACK); no int8 conversion. `face_landmarker.task` already exists on the Pi
  under `~/Hackathon/Hearth-Berry/models/face/` (no download needed). Note: the Pi
  app now lives in `~/Hackathon/Hearth-Berry/` with its own `models/`, while
  `main.py` now defaults to `~/Hackathon/Hearth-Berry/models` (user commit 138af70).
- Security rule kept: card-only or motion-triggered door opening is allowed only
  for doors marked interior; exterior doors open only from the card+PIN console or
  a caretaker. Outputs are off by default and need explicit configuration.
- [done, host-simulated + AVR compile] Firmware: `OUT <pin> <0|1>` and
  `PULSE <pin> <on> <off> <count>` on a compiled-in allowlist (relay D4,
  D22–D29, all off at boot); INFO advertises `outputs`. Mega build with dummy
  secrets: 23,594 B flash, 5,606 B globals (2,586 B free). Not uploaded.
- [done, unit tests] Pi side: `actions/outputs.py` (modules, door/light outputs, pins
  learned from INFO per session, no retries), IoT worker routing, dispatcher actuator,
  door triggers (console/caretaker, card and motion interior-only), 1 Hz light alerts.
- [done, unit tests] Care alerts: `ai/behaviour.py` (posture/motion/face/arms),
  `ai/motion.py` (rhythm from every frame, band corrected for 2x energy frequency),
  `policies/care.py`, wired in Inference/VisionWorker/HomeEngine/runtime; optional
  `--face-model`. Pages `/manage/care` and `/manage/outputs`, ro translations,
  notifications. 209 tests OK (4 numpy tests skipped in the UI venv, pass with numpy).
- [done] Docs: PROTOCOL (OUT/PULSE), Security, Design-decisions D50/D51,
  Architecture, Progress, ai/ and Interfata/ READMEs. Goal complete on the
  workstation; nothing tested on the Pi/Arduino; firmware not uploaded.

## Work log: standalone firmware tool and per-OS bundles (2026-12-11)

- [done, Linux run on workstation; Windows/macOS untested] `SmartHome/installer/`,
  per-OS bundles from the System page, credentials only via `store_credentials.py`
  (sudo, one identity, 0600) + password re-entry + History record (D52). The web
  backend still never reads the broker PSK database. 221 tests OK.
