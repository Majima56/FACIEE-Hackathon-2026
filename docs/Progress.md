# Progress and handoff

Latest source update: **2026-12-10 RC1 integration draft**, recorded at the end.
See `RC1-integration.md` for current behavior and release gates; earlier entries
are historical and may describe superseded implementations.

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
| Camera | User reports standalone capture/inference worked | Earlier native blockers are historical; shared rpicam-vid/MediaPipe application worker is implemented in source, pending combined target validation |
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

## Sensor / kiosk deployment investigation — 2026-12-10

User supplied a screenshot of the reachable dashboard showing Arduino
`Disconnected`, all sensor values missing and no camera worker. This establishes
page access, not sensor connectivity. Source review confirms `main.py` starts no
sensor producer unless `--serial-port` is provided; creating the Flask app alone
also starts no producers. An explicitly configured reader that cannot open the
device can produce the same disconnected presentation. The actual launch command,
USB attachment, device path and current process state are not yet verified.

Read-only inspection through the documented SSH alias was attempted but failed
with public-key authentication denied. No target files, services, packages,
serial ports or hardware were changed. Requested the current project directory,
Python executable, detected serial ports, launch command and installed kiosk
unit/session script before preparing exact boot deployment changes. Existing
kiosk documentation supplies the intended infrastructure; backend installation
path, boot-start ownership and HTTP readiness at kiosk startup remain missing
live deployment evidence. The basic page's manual refresh is separate from
opening that page automatically at boot.

## Earlier boot proposal — withdrawn after scope clarification (2026-12-10)

User supplied the actual command, `py-ml main.py --host 0.0.0.0 --port 5000`.
Its omission of `--serial-port` confirms that no sensor worker was configured;
it does not establish a hardware fault. Reported serial enumeration shows
`/dev/ttyACM0` and `/dev/ttyS0`; Arduino identity, permissions and actual firmware
readings are still unverified. Confirmed project/interpreter paths and the
installed kiosk unit are recorded in Development.md/Kiosk.md. The pasted current
kiosk script has Matchbox startup but no browser exec line. User also confirmed
the managed interpreter needs `--break-system-packages` for package installs;
the earlier virtual-environment/install examples have been corrected.

Implemented locally: optional standard-library systemd readiness notification;
explicit Werkzeug listener lifecycle with listener-first startup and SIGTERM
cleanup; warning when sensor acquisition is disabled; source-only backend unit,
kiosk ordering drop-in and restored session script. Deployment guide uses the
user-supplied paths and requires actual serial/HTTP verification before enabling
boot acquisition. No new Python dependencies, package installation on target,
firewall/SSH changes, device opens, flashing or physical actuation occurred.

Executed on workstation with isolated CPython 3.12.16:

- `python -W error::ResourceWarning -m unittest discover -s tests -v`: 26 tests
  passed, including readiness addresses, startup ordering, bind failure before
  acquisition, notification failure cleanup and SIGTERM cleanup.
- Separate subprocess integration: real Unix-datagram `READY=1`, immediate HTTP
  API/basic page, actual supplied reader over a pseudo-terminal feeding DHT/gas
  data, no emitted serial commands, clean SIGTERM exit status 0.
- `sh -n deploy/kiosk-session`: passed. `systemd-analyze verify`: passed against
  staged workstation paths and a minimal kiosk fixture with the real drop-in;
  this does not verify installed Pi units or its device permissions.

No SSH access was regained; target deployment was not performed. The proposed
installation/boot steps in this earlier entry are withdrawn; the user later
clarified that the demo is not to be persistently installed. Opening/reconnecting
Arduino may reset the board and invoke firmware startup state. Existing AI
integration and application-authentication limitations remain unchanged.

## Live AI integration — 2026-12-10

User's new screenshot shows fresh temperature/humidity/gas/PIR telemetry and a
last-reported relay value, while AI is empty. This is user-provided evidence of
sensor-to-dashboard updates, not an independent hardware/wiring validation. User
also reports the connected camera and manually run gesture/fall tests worked.
The earlier missing AI was an implementation omission: only the display contract
and demo had been connected, with no live worker started by main.py.

Implemented in source now: `ai/` single headless rpicam-vid MJPEG capture with
bounded latest-frame handoff; shared RGB frame for existing MediaPipe gesture
and pose models; temporal fall rule adapted from the supplied working fall test;
pose-count estimate capped at four; bounded geometric associations rather than
person identity; combined serial/vision lifecycle outside HTTP requests. CLI
`--vision` enables it; without that flag both logs and dashboard identify AI as
disabled. Visible startup/error messages replace unexplained missing results.
Errors in vision leave HTTP and serial running. No package upgrades, camera
preview, video endpoint, CSV logging or relay actions were added.

During implementation the workspace gained the user's `models/` tree. It was
inspected, not created/downloaded/modified by the agent. Defaults now resolve
`models/hands/gesture_recognizer.task` and `models/pose/pose_landmarker_lite.task`
against the project root. Pose task SHA-256 matches the supplied fall-test task.
The standalone scripts and model files remain untouched. Their presence under
the target checkout is still unverified. Shared image rotation defaults to 0;
the fall test uses 90 degrees counterclockwise and the gesture test uses none.
Orientation confirmation was requested; no physical orientation is assumed.

Local verification in isolated Python 3.12.16: 41 tests passed. New coverage
includes actual child-process pipe drainage/cleanup using fake JPEGs, bounded
parser recovery, same-frame model invocation using mocked MediaPipe results,
rapid-drop/dwell/latch and reset rules, unknown status at inadequate cadence or
missing landmarks, pose association through result reordering, frame-time
freshness, model failure feedback, publication to both browser views, and cleanup
of already started workers if another fails to start. Existing serial, HTTP and
boot lifecycle tests passed too. Real model inference and CSI capture were NOT
executed in this workstation environment, which lacks the prepared AI runtime.
No target package installation, service change or remote camera access occurred.

Target follow-up: sync updated code and the existing model assets, stop other
camera tests, run main.py with `--vision`, confirm orientation and all three
observations, then measure combined latency/cadence, CPU/RAM and accuracy on the
Pi 4. Fall status is unknown if sampling cannot evaluate its temporal rule;
people count is an estimate, not guaranteed occupancy. Run the demo manually; it is not to be installed as a boot service. See
ai/README.md for the corrected shared-model paths and manual CLI configuration.

Additional local subprocess check passed after the combined-worker change:
launching with `--vision` in the workstation environment without OpenCV/MediaPipe
reports vision `error` via the actual HTTP API while the pseudo-terminal Arduino
continues feeding DHT/gas readings; native `READY=1`, basic HTML, SIGTERM exit 0
and absence of serial commands were verified. This is failure isolation evidence,
not successful native model inference. No test server or camera child was left
running after that check.

## Scope/path correction — 2026-12-10

User clarified: the page is a demo for inspiration at
`~/Hackathon/2026/scripts/demo/`, not the final implementation and not to be
installed as a persistent systemd unit in its current state. Models already live
at `~/Hackathon/2026/models/`; the earlier instruction to copy them into the demo
and the project-relative defaults were wrong. Corrected defaults use the shared
home-relative directory, with `--models-dir` and per-model CLI overrides. Existing
models and standalone tests were not relocated or modified.

Removed the agent-created `deploy/` service/drop-in/session-script assets and
`core/systemd.py` readiness integration from the working tree. Retained the
manual HTTP listener and producer cleanup. Updated guidance and marked D26
withdrawn; earlier boot-related test results above describe that withdrawn code,
not current deployment instructions. No target unit was installed/removed by the
agent. Existing kiosk infrastructure remains intact. Demo implementation choices
are not recorded as final architectural decisions.

Current local checks after that correction: 41 software tests passed, including
two model-path cases for the supplied Pi layout/working-directory independence
and explicit shared-directory/per-file overrides. Manual listener/worker cleanup
checks passed after removing readiness support. `git diff --check` passed.
No models/packages or target files were changed; combined native Pi inference
remains unverified.

## Wireless IoT application adaptation — 2026-12-10

**User evidence:** `iot-protocol-pi/` is the working secure Arduino/Pi wireless
interface, already installed as a Pi system service. The Arduino and Pi have
matching keys; workstation interrogation of the paired board is not a valid
hardware test. No live Pi/Arduino access or queries were attempted for this patch.
The supplied interface records prior diagnostic transport/service hardware tests;
those results do not validate the new application firmware.

**Implemented in source:**

- Adapted `Arduino to Rasp/arduinocode.ino` to the unchanged `IoTLink` transport,
  reusing existing local provisioning. Full DHT/gas/PIR/relay telemetry supports
  gateway snapshot recovery. Boot/RFID and correlated command replies use events.
  Fixed RAM queues, bounded strict command parser, four recent duplicate IDs,
  startup relay-off latch before output mode and no automatic relay decisions.
- Replaced `arduino_link.py` USB operations with the credential-free local service
  API, preserving callback/latest/read/relay/ping usage with request-ID correlation
  and no command retries. Updated the standalone `ArduinoSensors` to IoT; retained
  `SerialArduinoSensors` and `--port` for explicitly selected old USB firmware.
  Old handoff-only STREAM/INTERVAL claims and absent filenames are corrected.
- Added shared `core/iot.py` with device/session validation, snapshot/history
  recovery, retained/truncated rejection and gateway receipt-age preservation.
  `main.py --iot-device [ID]` selects its read-only worker; legacy USB and synthetic
  modes remain exclusive alternatives. Both basic and modern views display the
  IoT source through `link`/`sensor_source`; `serial` remains a compatibility alias.
  HTTP never waits for acquisition or sends a command.
- Documented separate sensor-sketch preparation and the existing key/header reuse
  in `Arduino to Rasp/PROTOCOL.md`; kept the working diagnostic sketch, transport,
  service, broker and credentials unchanged. PIR remains D2 as in the actual
  source; old documentation's D24 remains a physical wiring question.

**Executed on the development workstation only:**

- Existing `/tmp/faciee-ui-venv/bin/python` (managed CPython 3.12.16):
  `-m unittest discover -s tests -v` — **51 passed**. Includes all prior software
  checks, new cached-age/session/restart/history-gap/schema cases, request-ID
  matching/no retry, standalone state updates only on reports, and the actual
  supplied gateway/client over a temporary Unix socket with **simulated MQTT**,
  feeding the worker, cache and both Flask views. No real device keys are used.
- The first socket test attempt was denied by sandbox permissions, not by the
  application. Rerunning the suite outside that sandbox passed. The socket belongs
  to a temporary test daemon; the installed Pi service is never contacted.
- Host `g++ -std=c++11 -Wall -Wextra -Werror` application-sketch simulation (part
  of the suite): fake peripherals and fake IoTLink; checks command envelope
  rejection, startup output latch, desired relay state and duplicate handling,
  reconnect snapshots, DHT failure, RFID and JSON payloads within 384 bytes.
  This is not an AVR compile or physical actuator test.
- Separate unchanged transport simulation compiled with host g++ and passed:
  connect retry, MQTT framing/QoS 1, fragmented commands, retained rejection,
  keepalive and reconnect. It uses simulated ESP/MQTT, not the paired Arduino.

**Still pending on the target:** AVR/core/library build and SRAM/flash report;
user upload of the separate sensor sketch with existing `Secrets.h`; physical
pin/voltage confirmation, combined sensor/ESP UART timing, paired end-to-end
telemetry and safe explicit command testing; socket latency, Pi CPU/RAM, Dillo
layout/touch and longer recovery/stability checks. No target flashing, installation,
package changes, hardware writes, service restarts, firewall/SSH/kiosk changes,
model modifications, new persistence or automations were performed. The demo
remains inspiration and manually launched, not a persistent deployment.

## Waiting-for-data diagnosis — 2026-12-10

**Confirmed from user-provided Pi cache output:** the local API succeeds, the
broker is connected, and `esp8266-01` has current-session, non-retained,
non-truncated telemetry containing only `{"demo":true}`. The running Arduino
program is producing diagnostic traffic, not sensor measurements. The UI's empty
readings are therefore consistent with the data received, not evidence that the
matching keys or service are broken. No live hardware query was made by the agent.
Uploading the sensor program is a required deployment step; syncing Python/source
files onto the Pi does not change the Arduino's running program. The user had not
recognized the term "sketch"; it means that Arduino program. No sensor firmware
upload or working sensor telemetry has been confirmed.

**Source fix:** the adapter now gives a sanitized explanation for diagnostic-only
payloads, no selected-device sensor records, rejected old-session/retained/truncated
records, invalid timestamps, JSON/schema errors and local API failures. The
worker publishes it as cached `link.message`; basic/modern views and the API show
it without exposing device payloads/UIDs or performing HTTP-triggered acquisition.
Valid telemetry clears the explanation. Diagnostic traffic remains excluded from
sensor freshness and cannot fabricate measurements.

**Local verification:** 55 unittest checks passed in the existing workstation
CPython 3.12 environment, including four new diagnostic-message/worker-recovery
cases, the exact `{"demo":true}` payload, both Flask views, redaction, and the
prior simulated Unix-socket/firmware tests. `git diff --check` passed. Tests use
fake peripherals/MQTT and a temporary local socket; they do not contact paired
hardware. New application build/upload and real telemetry remain pending. Existing
keys, IoT service, diagnostic source, kiosk and AI packages/models are unchanged.

## Requested system management — 2026-12-10

**User scope:** the Pi should manage setup/checks/corrections/parameters and RFID
registration/deletion/roles. User selected **Administrator and Resident only**.
The current wireless interface has no firmware-upload facility; source changes
cannot cause the diagnostic Arduino program to acquire sensors. That remains an
explicit separate build/upload using the existing provisioning header, not an
automatic or agent-executed flash.

**Implemented in source:**

- `/manage` in the same Flask app, linked from both views, with ordinary HTML
  forms and no JavaScript. Opt-in `--management-config`; explicit terminal
  `--init-management` prompts for a private administrator password and creates
  a 0600 config in a 0700 directory. No default password or IoT key access.
- Browser HTTP Basic, per-form CSRF, same-origin checks when Origin is supplied,
  ten failed logins/minute throttle, bounded request bodies, remote-HTTP rejection
  (localhost/SSH forwarding or actual HTTPS required). RFID UID never logs a user
  into management; public read-only dashboard behavior remains as before.
- Private standard-library SQLite stores HMACed normalized UID plus label/role
  and Pi reference corrections, without raw UID, sensor history or pending jobs.
  Explicit 60-second new/live scan enrollment, duplicate protection, role/label
  editing and confirmed deletion; expired/disconnected/reset enrollments cancel.
- Temperature/humidity reference offsets keep raw readings intact and display
  separate corrected values; gas raw reference/difference makes no ppm or safety
  claim. Hardware MQ-2 calibration/PIR adjustments are not fabricated as remote
  functions. No correction can operate a relay.
- One bounded background job for `INFO` or validated `PARAMS`, run by the existing
  IoT worker. Automatic INFO follows fresh telemetry per connection/boot. Broker
  acceptance, device confirmation, errors, timeout and uncertain delivery are
  distinct. No command retry/replay; HTTP handlers do not call IoT/flash hardware.
- Sensor sketch reports `iot-2` and accepts atomic DHT/gas/telemetry intervals
  within documented bounds. ID/value-matched responses update observed settings
  and display freshness limits. Runtime intervals reset with the Arduino; the
  app rechecks rather than reapplying old commands. Original diagnostic sketch,
  transport, installed service and matching keys remain unchanged.

**Executed locally only:** 67 unittest checks passed under the existing managed
workstation Python 3.12 environment. New tests cover private config creation/
permissions/no overwrite, authentication/CSRF/origin/transport restrictions/login
throttle, ordinary escaped forms, persistent corrections with raw values intact,
queue/confirmation/timeout/delivery semantics, enrollment cutoff/expiry/reset,
private UID-HMAC registry, role changes/deletion/persistence and lack of RFID login,
and a simulated worker handshake. Host C++ sketch simulation now covers valid/
invalid/overflow interval commands and verifies parameter changes do not switch
relays. Existing simulated Unix-socket, legacy serial, vision and UI checks pass.
`git diff --check` passes. No live Pi/Arduino tests or queries were attempted.

**Target work remaining:** new AVR build/SRAM/flash report and user upload,
actual parameter/scan traffic and resets, native SQLite import/private file setup,
Dillo Basic-auth/forms/touch behavior, password-check cost and combined Pi load.
No real management credential/database was created, installed service restarted,
board flashed, actuator operated or model/package/kiosk/security setting changed.
The demo is still manually launched for inspiration, not a persistent deployment.
See Interfata/README.md for initialization, SSH forwarding, paths, side effects,
retention/recovery and feature limitations.

## Cohesion goal progress and completion audit — 2026-12-10

**Goal-turn classification: progress.** The previous features were not a coherent
operator workflow. This pass changed authoritative runtime/UI/state behavior and
added evidence through the composed application, rather than redefining success
around separate passing unit tests. The broader goal remains active; complete
physical system operation has not been established.

**Implemented and locally verified:**

- One `core.runtime.build_runtime` composition root for the existing Flask server,
  state, manager and workers. A disabled source identifies itself explicitly.
  The user's concurrent source move into SmartHome is respected; core/paths.py
  centralizes the Arduino application, transport and client locations. No duplicate
  legacy source trees were recreated. Standalone adapters/imports and native host
  sketch tests follow the moved files.
- Shared application shell/navigation and basic/modern selection across Overview,
  System, Device, Sensors and RFID. Explicit view choice survives links/forms/
  redirects. Small-screen navigation no longer hides all inactive destinations.
  Raw sensor checks use human-readable labels/statuses and keep Pi corrections
  separate. Controls reflect capabilities/pending state, with backend validation.
- Typed gateway availability, broker connection, diagnostic input and sensor
  freshness support one System/readiness view. Public metadata is RAM-only and
  excludes registry names, UID hashes and job IDs. The modern overview updates
  readiness with readings and marks both unknown if polling fails.
- Structured operation state distinguishes queued/sending/broker accepted/device
  confirmed/not sent/timed out/unknown/interrupted/mismatched/applied-but-unsaved.
  Confirmed-but-unsaved parameter changes report storage failure rather than
  pretending persistence succeeded.
- User explicitly selected automatic sampling restoration. Only device-confirmed
  user intent is saved. After a new compatible INFO, differing desired intervals
  restore once; unknown delivery is not retried in that connection, and later
  manual checks cannot loop restoration. Relay state and actuator jobs are excluded.
- Authenticated canonical Arduino source ZIP: source, local headers, instructions
  and SHA-256 provenance, without provisioning files, keys or compiled images.
  Nothing compiles/flashes in HTTP. Missing sources produce a clear unavailable
  result; the package does not claim a hardware build or signature.

**Evidence:** the full suite passed 74 checks after the source relocation fix,
including a new operator flow using the actual runtime, real local HTTP and the
actual service/client Unix socket with simulated MQTT/device behavior. The flow
moves from diagnostic-only traffic to readings and INFO, changes sampling through
HTTP with matching confirmation, enrolls/edits cards, restarts the composed app/
simulated board, confirms automatic restoration, verifies registry persistence,
and deletes a registration. It verifies no relay/flash command is sent and no raw
UID or registry label enters public state. Unit checks also distinguish readiness,
saved versus unconfirmed intent and view/navigation selection. A subsequent small
readiness refinement is covered by targeted checks recorded in the next update.

Headless Chromium rendered System, Sensors and RFID at desktop size, Sensors at
390px width, and basic cards. Navigation was visible and no horizontal overflow
was found. Browser checks also verified diagnostic-to-receiving readiness updates
and snapshot/unknown state after injected fetch failure. Screenshots are temporary
workstation fixtures under /tmp/faciee-*-desktop.png, /tmp/faciee-sensors-mobile.png
and /tmp/faciee-cards-basic.png. This is Chromium, not a Dillo hardware result.
All preview listeners/threads and test sockets were stopped on completion. No
paired Arduino/Pi query, real private config, flashing, actuation or target
service/security/model/package changes were performed.

**Completion audit against the actual intended system:**

| Requirement / gate | Authoritative evidence | Result |
| --- | --- | --- |
| One runtime and connected operator navigation | core/runtime.py, shared base, operator workflow, browser renders | Verified locally |
| Distinguish transport from sensor readiness | typed IPC conditions, state, readiness tests and live DOM checks | Verified locally |
| Settings survive and reconcile safely | confirmation-only persistence, real HTTP/IPC restart workflow | Verified in simulation; paired board unverified |
| Registry roles/enrollment/edit/delete persist | private SQLite and composed workflow | Verified in simulation; physical reader unverified |
| Source package excludes keys | authenticated ZIP tests and exact three-file allowlist | Verified locally; not a compiled firmware image |
| Sensor firmware builds/fits Mega and runs all peripherals | No AVR/core toolchain or target output available | Not proven |
| Paired sensor-to-service-to-app operation | User previously supplied diagnostic payload only | Not proven for new sensor application |
| Dillo login/forms/touch and combined Pi resources | No new target evidence | Not proven |
| RFID enrollment binds to a physical scan after arming | Current cutoff is gateway receipt time, not sensor capture time | Residual gap: delayed upstream event could predate arming; device-side enrollment correlation needs work |
| Concrete resident-authorized household behavior | Asked user to specify monitoring versus named device controls | Awaiting intent; do not invent actuation or infer UID authentication |

Source and local workflow improvements do not close these physical/behavioral
requirements. Keep the goal active; do not label this a completed deployed system.

## Device-correlated enrollment and actual AVR build — 2026-12-10

The enrollment race noted in the audit above is now closed in source: INFO reports
`rfid_enrollment:1`, ENROLL arms the reader with its request ID, and the next scan
carries `enrollment_id`. Pi registration requires the active ID plus receipt-age/
window checks. Missing, mismatched and previous-window tags cannot enroll. An
unconfirmed arming may still complete only with its matching tagged scan; otherwise
cancel/expiry/reconnect prevents registration. This does not turn UID into strong
identity authentication. The integrated HTTP/IPC workflow now waits for device
arming, then uses a tagged scan. 77 checks passed, including new race/unsupported-
firmware/lost-ACK cases and native host sketch payload checks.

An existing Arduino IDE CLI/toolchain was found outside PATH and used without
installing/upgrading anything. Actual AVR compile passed for
`arduino:avr:mega:cpu=atmega2560`, Arduino AVR core 1.8.8, CLI 1.6.0, DHT sensor
library 1.4.7, Adafruit Unified Sensor 1.1.15 and MFRC522 1.4.12. It used the
canonical source ZIP plus an explicitly dummy build-only Secrets.h in
/tmp/faciee-avr-validation/SmartHome; no paired credential was read or used.
Output: 20,880 bytes flash (of 253,952), 5,374 bytes global RAM (of 8,192), leaving
2,818 bytes for stack/heap. Warnings were unused nothrow parameters in the Arduino
core, not application compile errors. Runtime stack use, peripherals and transport
remain physical-test gates. No board/port enumeration, upload or hardware query
was performed. Build/cache/output paths were under /tmp; user toolchain/libraries
were only read.

The user's latest direction adds a concrete household policy context: possible
door key, intruder alarm arming/disarming and user-level console. User selected
**card plus resident PIN**. Real door wiring/output mapping is still unspecified;
no relay may be assumed to be a lock or gas cutoff. User also requested refactoring
`sensors processed/procesare_senzori_alerte.py` to the wireless backend and separating
software sensors, decisions and action execution. This extends the active work;
the old script's duplicate serial reader, hard-coded UID, boolean-contract mismatch,
implicit toggles, raw-UID logs and unsafe/unconfirmed relay claims are being
replaced by the shared runtime and explicit layer boundaries. Source integration
and tests for this new layer are still in progress at this point in the record.

## Shared household implementation and card-plus-PIN verification — 2026-12-10

Source integration is now implemented. This supersedes the earlier "in progress"
paragraph and the audit's open enrollment-correlation/unspecified-resident-behavior
rows; it does not close physical target-validation rows. The user selected card
plus PIN and Administrator/Resident roles, requested possible door/alarm/user
console scenarios and separation of software sensors from decisions/actions.

- `sensors/derived.py` computes observations only. `policies/` makes logical gas
  and security decisions, returning intents. `actions/dispatcher.py` records or
  blocks outcomes. `core/home.py` orchestrates on the existing sensor worker;
  `sensors processed` delegates to this runtime rather than creating a second
  serial/wireless reader. Its README documents inputs, CLI aliases, old behavior
  removed and experimental thresholds. No hard-coded UID, implicit RFID toggle,
  automatic relay write or outbound webhook delivery remains in that entrypoint.
- Firmware includes DHT/gas acquisition `sample_ts` in full telemetry and cached
  READ replies. Gateway receipt age plus device-sample age determine freshness;
  repeated snapshots cannot fake a three-sample gas streak. Old aggregate
  payloads without timing still display values but cannot establish that pattern.
- Cards page sets a hashed 6–12 digit PIN. A separate ordinary fresh registered
  scan plus PIN authenticates `/console/account`; enrollment scans do not sign
  in. Bounded 15-minute RAM sessions, CSRF, HTTPS/localhost guard and throttling
  apply. Card deletion/PIN changes revoke, role updates apply immediately.
  Resident cards request logical arm/disarm/access and change their PIN;
  Administrator cards may also reset the experimental gas alert with fresh-low
  input. Device/registry administration retains its separate admin password.
- Shared Household/Resident views show logical modes and actual action outcomes.
  Alarm mode/gas latch persist privately without actuator replay; interrupted
  arming restores armed. Missing inputs remain unknown and do not silently clear
  latches. Public state excludes card identities, PINs and alarm mode. Requests
  and 32 action outcomes are RAM-only. Storage failures are visible with explicit
  administrative retry, not a failing write every acquisition tick.
- Physical door/cutoff/ventilation execution remains blocked; an intrusion alert
  is a recorded software result, not a siren/delivery confirmation. The agent
  asked for actual door/siren mapping and activation polarity; no answer or
  permission to operate these outputs has been inferred.

Executed workstation verification: **90 tests passed** with the managed Python
3.12 fixture environment. The actual composed runtime/HTTP/Unix API workflow now
covers diagnostic firmware → readings → INFO/PARAMS confirmation and persistence
→ correlated ENROLL → roles/PIN setup → ordinary scan/console → logical arming,
motion intrusion, blocked door request and gas latch → restart and saved-state/
sampling reconciliation → deletion. Only MQTT/device/peripherals are simulated.
Firmware host checks also verify acquisition timestamps and cached READ replies.
Resident tests include both factors, stale/tagged scans, forged role/CSRF,
Administrator-vs-Resident reset permission, expiry/logout/PIN change/deletion and
no card privilege escalation into management. Existing AI/serial/readiness tests
remain green. No paired hardware was interrogated.

Desktop/mobile/basic Chromium previews pass using an ephemeral localhost fixture;
Household and PIN-authenticated Resident views share navigation/styling. Resident
mobile layout has no horizontal overflow; action outcomes use readable flow
instead of cramped table columns. Basic pages contain no JavaScript and use
basic.css. This does not prove Dillo prompts/forms/touch on the Pi.

Final actual AVR compile passed for Mega 2560 after the sample-timestamp changes:
**21,126 bytes flash / 253,952; 5,422 bytes globals / 8,192; 2,770 bytes available
for stack/heap**. Existing CLI/core/libraries are the versions recorded above.
Source came from the canonical credential-free ZIP; dummy build-only Secrets.h
and all output/cache/staging were under `/tmp/faciee-avr-final-xr9ymros`. Only
Arduino core unused-nothrow-parameter warnings appeared. No packages downloaded,
real credential read, board/port enumeration, upload or physical actuation.
This supersedes the audit's missing-AVR-toolchain row; it does not prove runtime
stack margin, shield timing, sensors or paired communication.

Outstanding target work: explicitly checked sensor-sketch installation using the
existing keys, real peripheral/transport operation (including PIR D2 vs old D24
handoff), Dillo authentication/forms, Pi latency/resources and any real lock/siren/
notification integration. Services, firewall, kiosk URL, AI packages/models and
the working pairing remain unchanged. The source system is integrated; a
completed deployed physical IoT system is not claimed.


## Preserved main-branch handoffs (historical)

The following evidence describes the original main parent, not the integrated tree.
The operator-only setup/card-login policy and history ingestion have been superseded
by the reconciliation proposal D40–D43. Historical test counts are not current.

## Operator auth: PIN remote + RFID card local — 2026-12-10 (workstation)

Implemented on top of the current IoT-protocol tree (the earlier setup/auth draft
was superseded by the user's new commits and is re-implemented here): `Interfata/setup.py`,
`Interfata/auth.py`, gate + `/setup` + `/login` + `/login/card` + `/logout` in
`Interfata/app.py`, card fingerprint in `core/state.py` (HMAC under the setup pepper,
receipt-time freshness 15 s, UID never in snapshot/logs), sign-in and setup pages in
the existing dashboard style, `--setup-path` in `main.py`, 15 new tests in
`tests/test_auth.py`.

Executed on the workstation with the isolated CPython 3.12.16: 63/63 tests pass
(test_auth, test_web, test_state, test_paths, test_server, test_ai, test_iot).
`tests/test_firmware` fails only because it compiles the AVR sketch with host g++
on macOS — environmental, unrelated. `tests/test_arduino` still not runnable on
macOS (PTY suite). Not executed on the Pi; Dillo cookie acceptance and the physical
card flow remain unverified on target.

## Event history handoff — 2026-12-10

Implemented in source and locally tested (86/86 unit tests; demo-mode loopback
smoke test of `/`, `/?view=basic`, `/history`, `/api/history`): bounded SQLite
event history so restarts no longer erase observations. State observers feed
`core/history.py`; the dashboard gained an authenticated history page and JSON
endpoint. No target-system validation has been performed; the default database
path is `~/.local/state/hearth/history.db`. Demo mode intentionally records
nothing. Remaining: run on the Pi with `--iot-device`, confirm write behavior
on the SD card, and decide retention beyond the 10000-row cap.


## RC1 integration draft — 2026-12-10

Source reconciliation used actual bundle parents `bcabae6` and `f40f9c7`. All ten
textual conflicts were resolved using v0.5a runtime/state/UI structure plus main's
history, browser sessions and setup experience. Main's generated bytecode was
excluded. Old source paths remain deleted. A single shared auth interface replaces
main's independent operator JSON and card-only login; runtime history includes
policy transitions and action outcomes. See RC1-integration.md for decisions.

Dependency-free tests: 11 state, 8 household, 19 history, 1 host C++ firmware
simulation passed (39 total). Full HTTP/auth/serial/IPC regression could not run:
Flask, Werkzeug, pyserial and blinker are absent and package acquisition failed.
Python bytecode compilation and Jinja template parse were checked. No target access,
AVR rebuild, physical flash, deployment, kiosk changes or network changes occurred.
The merge is an integration draft, not an approved or validated release candidate.

## Pi LAN access and Arduino telemetry outage — 2026-12-11

The user's Pi log and screenshot verify LAN sign-in and Romanian screens on
`~/Hackathon/v0.5b`. The user reports that all sensors worked earlier that day
over the wireless interface, with RFID tested for card presence only. During the
reported outage, the read-only `--iot-diagnose` output showed the broker still
connected and the same valid measurement packet aging from 531.9 to 537.9
seconds over six seconds. The app's history on the Pi recorded a service
connection at startup and no live sensor events in that run. This demonstrates
a gap upstream of the dashboard. It does not identify a power, Wi-Fi, ESP
transport or firmware cause. SSH public-key authentication was refused. The
agent did not query the board or read its keys.

The app now reports last gateway measurement-packet age, separately from
measurement sample age. A cache probe needs only access to the existing Unix
socket and emits no command, sensor value or RFID identifier. Recovery snapshots
can seed raw display values. They cannot trigger an automatic device check,
household policy, or fresh card sign-in. If live measurement packets stop while
the broker stays connected, the acquisition worker invalidates device
capabilities, cancels pending enrollment and marks interrupted requests
unconfirmed. Fresh telemetry triggers another read-only INFO. A sampling
restore already attempted in the same session is not replayed. The composed
HTTP/IPC test exercises silence and resumption without a broker restart.

The firmware scheduling test reproduces a separate queue problem. When every
MQTT slot opens after telemetry is due, periodic telemetry could always be sent
first, leaving queued INFO or ENROLL replies waiting. The sensor sketch now
alternates between due telemetry and queued events. It reports redacted transport
error transitions and MQTT session numbers on USB at 115200 baud. The host
sensor and transport simulations passed. The Mega 2560 build passed with existing
tools and dummy credentials, using 21,584 bytes flash and 5,432 bytes globals,
leaving 2,760 bytes for stack/heap. The updated sketch was not flashed. This
fix does not establish a cause for the observed loss of measurement packets.
Physical recovery, reader enrollment and actual re-confirmation remain open.

## RC1 checkout and launch verification — 2026-12-11

The nested workstation checkout is `integration/rc1` at base `0aacf8b`.
The Pi home mount did not contain the renamed checkout path supplied in chat.
A verified workspace snapshot, source ID `d2ea393b51`, was staged and extracted
into its own `~/Hackathon/hearth-rc1-0aacf8b-d2ea393b51` directory on the Pi.
All 76 runtime files matched the manifest hashes. No older application files,
private configuration or system service were changed by this installation.

HTTP at the Pi's existing port 5000 returned the sign-in page. Its public
dashboard script's SHA-256 matched the mounted `v0.5b` copy and differed from
the newly installed RC1 script. The agent did not stop that listener or start
RC1. Browser verification of live Overview/System/Device and the 131-test
suite apply to RC1 source in a workstation fixture. Actual authenticated RC1
startup, live telemetry, INFO confirmation and RFID enrollment still need
verification on the Pi and paired board.

## RC1 enrollment workflow — 2026-12-11

The modern RFID page now updates reader arming, scan outcome, and enrollment
availability from the same cached endpoint as Overview and Device. The
caretaker-only response includes a link target for the enrolled registry record
only after its SQLite transaction commits. The link opens that record for
PIN/role setup. Polling does not navigate away or reset draft form fields. Basic
browsers retain manual refresh, and residents cannot read this enrollment status
from the API. A simulated storage failure verifies that the page never links to
a card that failed to save.

Workstation checks passed: 132 tests, including the composed IoT flow, and a
Chromium run using simulated reader arming and scan, draft preservation, and
navigation to the saved card's PIN form. The last read of the Pi's public asset
still matched `v0.5b`. Native enrollment and sustained telemetry on the actual
RC1 runtime remain unverified.

## Arduino availability in History — 2026-12-11

The Pi browser listener still served the older dashboard asset. A read-only
check of history metadata found one live PIR and one live relay event recorded
at the same time. That is evidence of a wireless measurement delivery to the
older running app. An absence of recorded DHT/gas samples does not by itself
establish an outage, since legacy aggregate values without sample timestamps
are deliberately omitted from periodic history.

RC1 now records Arduino packet arrival, silence and resumption independently of
broker connection events. The Connection filter displays those transitions
without storing an extra copy of sensor values. The composed HTTP/Unix-socket
test verifies receiving, stale and receiving events within one broker session.
All 132 workstation tests passed. The updated source release ID is
`e41a506534`, staged under the existing Pi launch alias. Native validation
still needs the running listener to switch to that source and a physical
enrollment test.

## Paired RC1 telemetry and firmware confirmation — 2026-12-11

The user restarted the Arduino and observed fresh configured-device packets
with Hearth stopped, including at the later check. After launching the staged
RC1 build, the Pi history recorded a live Arduino measurement-packet transition
at 01:45:15 local time and subsequent PIR reports. The user's Device screenshot
shows a packet age of 1.7 seconds, firmware `iot-2`, and the application's
correlated Arduino confirmation of firmware and sampling intervals. This
verifies the authenticated RC1 dashboard and a real round trip with the paired
Arduino. The earlier broker timeout has no confirmed root cause. Physical RFID
enrollment and longer-term link stability remain unverified.

## Automations, emergency gesture and caretaker notifications — 2026-12-11

User-requested additions, implemented in source on `integration/rc1`:

- Thermostat (`policies/automation.py`): when someone is home, below the heating
  threshold (default 20 °C) heating is requested; above the cooling threshold
  (default 26 °C) ventilation/opening a window is requested; 0.5 °C hysteresis.
  When nobody is home, heating (and ventilation) stop. Unknown presence never
  starts a mode; two minutes without a current temperature stops an active mode.
  Presence (`core/home.py`): an armed/arming/triggered logical alarm means away;
  otherwise PIR motion, a registered card scan or people counted by the camera
  within the occupancy window (default 30 min) mean home; a full window of fresh
  PIR input without presence means empty. Option: only the armed alarm means away
  (for residents who may stay still).
- Motion lighting (restores the old PIR lights automation in the new layering):
  motion while disarmed switches logical lights on; no motion for 5 min, a hand
  gesture or a console button switches them off. After a manual/gesture off,
  motion cannot switch them on until the PIR reports no motion once. The old
  script's automatic door toggle on motion was not restored.
- Gestures (`sensors/gestures.py`): emergency default is the signal for help
  (open palm, then a fist held over two processed frames within 4 s; 60 s
  cooldown); lights-off default is Thumb Down held over two frames. Both are
  configurable; a held gesture fires once. Possible-fall onset is also an alarm.
- Emergency without the camera: “I need help now” in the resident console and
  “Send emergency alert” on Household; acknowledgement on both. A console
  emergency is dispatched immediately, not queued behind other requests.
- Notifications (`core/notifications.py`): JSON webhook and e-mail (SMTP with
  STARTTLS/TLS; plaintext only for a localhost/private relay). High importance:
  emergency, intrusion, gas, possible fall, acknowledgement (two retries). Low
  importance: thermostat and lights changes (max one per kind per minute,
  opt-out per channel; e-mail defaults to alarms only). One background thread,
  bounded queue of 32; delivery outcomes appear on the page and in History.
- UI: new caretaker pages Automations and Notifications; Household shows the
  start-up policy parameters (previously CLI-only) and emergency/lights controls;
  Overview and the basic view show emergency, logical alarm, presence,
  thermostat and lights cards. Romanian catalog extended.

All thermostat, window, fan and lamp commands are **logical states** recorded
as action outcomes; no physical output mapping was added or operated.

Verification (workstation only, managed Python 3.12 test environment):
`python -m unittest discover -s tests` — 162 tests passed (29 new). The actual
`main.py` process was started locally with a temporary private management
configuration; a loopback HTTP receiver received the test and emergency webhooks
(the page showed only scheme and host, not the token), and a minimal local SMTP
listener received the Romanian alarm e-mail with `Importance: High`. `--demo`
served the new cards on `/api/state` and the basic view.

Not verified: the Pi, Dillo rendering of the new forms, real camera recognition
of the gestures (only synthetic `VisionResult`s were tested), a real external
webhook service or SMTP provider, Pi CPU cost, and whether false gesture
detections are acceptable in daily use. Gesture and fall alerts are experimental
and are not a certified alarm or emergency-call service.

## Hearth-Berry name and warm interface theme — 2026-12-11

User request: rename the system to Hearth-Berry, use a warmer, softer colour theme
with decorative motifs suggesting safety, and improve the page shown on the Pi
touchscreen. Implemented in source (see D47 and Interfata/README): renamed
user-visible text and catalog entries; new modern theme with SVG emblem and
background motif; overview welcome banner with three factual assurances; Dillo
theme with brand bar, glyph ribbon, larger touch targets, coloured status cells,
language links in the brand bar and household states placed before sensors.

Verification (workstation only): all 162 tests passed; `--demo` screenshots in
headless Chromium at 800×480 (basic view), 1366 px and 412 px (modern view) were
inspected. Not verified: actual rendering and touch use in Dillo 3.0.5 on the Pi.

Follow-up (form fields, modern view only): labels sit above fields; text inputs
and selects share one rounded 50 px style with a focus ring, numeric fields are
narrower, the sign-in panel uses full-width fields and button, and form sections
on Notifications, Automations and the resident console now use the shared form
style. The `<br>` after labels is hidden only in `dashboard.css`; Dillo markup and
`basic.css` are unchanged. 162 tests passed; screenshots of sign-in, Notifications
and Automations were inspected in headless Chromium. The theme has no dark
variant; browsers with forced dark mode recolour it.

## Theme choice and sign-out button — 2026-12-11

User feedback: the sign-out button did not match the page, the light page was too
bright for people used to dark interfaces, and the Dark Reader extension made some
elements unreadable. Implemented (D48, Interfata/README): top bar with theme menu,
language and a styled sign-out button; all modern colours moved to CSS variables;
themes Raspberry Hearth, Linen Desk (`theme-linen.css`) and Evening Embers
(`theme-ember.css`, `motif-ember.svg`), default Automatic; `color-scheme` and
`darkreader-lock` meta tags; household cards use solid backgrounds instead of
gradients.

Verification (workstation only): 167 tests passed (5 new in `tests/test_themes.py`);
Playwright with system Chromium signed in through the real form and screenshots of
every theme (overview, Notifications, theme menu, 412 px phone width, Automatic
with a dark device preference) were inspected. Not verified: behaviour with the
Dark Reader extension itself (the opt-out tag is its documented mechanism), and
Firefox/Safari rendering. The Dillo kiosk is unchanged.

## Caretaker warning on the resident console link — 2026-12-11

User report: the "Resident console" link signs the caretaker out. Observed with
Playwright: opening `/console` does not revoke the caretaker session, but that page
renders the signed-out navigation (no sign-out button), and a resident sign-in
through the browser form replaces the caretaker session in that browser. Implemented
(modern view only, and only while signed in as caretaker): the link has an amber
dashed accent, a ⇄ mark and the fine print "Separate resident account: a card and
PIN sign-in here signs you out as caretaker." (Romanian in the catalog). On widths up to
950 px the fine print is visually hidden but remains readable to screen readers. The
sidebar now scrolls on short windows. The Dillo basic view and the authentication
behaviour are unchanged. Verification: 168 tests passed (one new test in
`tests/test_auth.py`); sidebar screenshots in all three themes and at 412 px width
were inspected.

## Caretaker video page with detection markers — 2026-12-11

User request: a caretaker video page, the AI observations moved there, and the
text cards turned into individual switches for markers on the image. Implemented
(D49): `ai/feed.py` (in-memory slot, demand-gated), overlay geometry in
`ai/inference.py`, per-person fall flags in `ai/falls.py` (unknown until the
rule has enough history), `VisionWorker(feed=)`, routes `/manage/vision`,
`/manage/vision/live`, `/manage/vision/frame.jpg`, template `vision.html`,
`static/vision.js`, nav entry "Video and AI" (caretaker only). The overview (both
views) no longer lists AI observations; the Dillo view of the new page is a text
table without image.

Verification (workstation only): 177 tests passed (new `tests/test_vision_web.py`,
updated web/AI tests). The real application served a synthetic JPEG scene and
synthetic markers through `LiveFeed`; Playwright signed in and screenshots in two
themes, with switches off and paused, were inspected. Not verified: real camera,
MediaPipe landmarks on the Pi, marker alignment with `--camera-rotation`, CPU and
bandwidth while viewing, Firefox/Safari.

## Pi staging of the 2026-12-11 workspace — 2026-12-11

The user reported no visible change after restarting. Cause: every application
copy on the Pi (`hearth-rc1-current` → `hearth-rc1-0aacf8b-e41a506534`, `v0.5b`
and older) predates today's work, which existed only in the workstation checkout.
A new copy `~/Hackathon/hearth-rc1-0aacf8b-4e404973fd` was staged over SSHFS:
the previous release's 76 files plus 7 new runtime files (83), each verified by
SHA-256 against `RC1_BUILD.json` after copying. An import and HTTP smoke test of
that directory passed with the workstation interpreter (temporary bytecode caches
removed). The `hearth-rc1-current` link, the older copies, private configuration
and the running process were not changed; switching requires stopping the server
first. Not yet run with `py-ml` on the Pi.

## Care alerts, light alerts and door/light outputs — 2026-12-11

User request: caretaker alerts selectable in the interface (falls, routine
deviations, loss of consciousness, psychosis, seizures, FAST stroke signs), light
alerts for residents with hearing impairments, and automatic doors with module and
pin selection, extended to lights. Decisions D50/D51.

Implemented (workstation): firmware `OUT`/`PULSE` with a pin allowlist and `INFO`
`outputs`; `actions/outputs.py`; IoT worker routing; dispatcher actuator; door
triggers; 1 Hz light alerts; `ai/behaviour.py`, `ai/motion.py`, `policies/care.py`;
`--face-model` (default `<models-dir>/face/face_landmarker.task`, skipped if
missing); pages `/manage/care` and `/manage/outputs` (Dillo-compatible forms);
notification titles; Romanian translations; console/security/automation texts now
depend on whether outputs are configured. Psychotic episodes are not detected as
such; an optional night restlessness indicator is offered instead. The FAST speech
check was abandoned (no microphone). See D50.

Verification: 209 tests passed with the UI venv (new `tests/test_care.py`,
`tests/test_care_web.py`; `tests/test_motion.py` skipped there for lack of numpy and
passed with system Python 3 + numpy); `tests.test_firmware` host simulation passed;
AVR compile with dummy `Secrets.h`: 23,594 B flash, 5,606 B globals. The synthetic
rhythm test showed frame-difference energy peaks at twice the movement frequency;
the band and the reported frequency were corrected.

Not verified: firmware upload and any pin behaviour on the Mega; relay/door/lamp
wiring and safe states; MediaPipe face landmarker and CPU load on the Pi; thresholds
of every care rule with real people; Dillo rendering of the two new pages. The Pi
copy lives in `~/Hackathon/Hearth-Berry/` with its models in `models/` there;
`main.py` defaults to that directory since the user's commit 138af70. To use outputs, upload the new
firmware, run a device check (INFO), then add the module's outputs on the page.

## Standalone firmware tool and per-OS bundles — 2026-12-11

User request: a standalone compile/upload utility with credentials for Windows,
Linux and macOS, download options per OS on the System page, beginner-to-intermediate
instructions. The user chose "credentials included, with protections" (D52).

Implemented: `SmartHome/installer/` (scripts, launchers, messages, instructions,
`store_credentials.py`), `core/firmware.firmware_bundle()` and credential helpers,
`Management.firmware_credentials*`, route `/manage/firmware/source` (GET `?os=` without
credentials, POST with password for credentials), System page section, History kind
`security`, Romanian strings. The stale `tests/test_paths.py` expectation was updated
to the user's new default models directory (commit 138af70).

Verification: 221 tests passed (new `tests/test_firmware_bundle.py`). The Linux
bundle ran natively on the workstation: arduino-cli 1.6.0 downloaded and its SHA-256
matched, `arduino:avr` 1.8.8 and the libraries installed into the bundle (449 MB),
compile OK with fake keys; without a board the "no serial port" message appeared;
the port menu, default suggestion, confirmation and upload arguments were checked
with a stub arduino-cli. Not verified: a real upload, the Windows script (no
PowerShell here), macOS (Gatekeeper, bash 3.2), `store_credentials.py` as root on
the Pi, and the downloads in a real browser.

## IoT worker robustness after a reported reading stop — 2026-12-11

User report: after updating the Arduino with the bundle, sensors worked, then
stopped; the Wi-Fi environment is very noisy. Not diagnosed yet (no logs seen).
Static review found no pin conflict in the firmware (PIR D2, DHT D5, RFID 48/49,
outputs 4 and 22–29; an older handoff mentioned PIR on D24, to be checked on the
wiring). Found and fixed on the Pi side: `IoTWorker` caught only five exception
types, so any other error (for example a non-object JSON reply passed to
`delivery()`) ended acquisition until the app was restarted. Now non-dict replies
count as uncertain delivery, and any unexpected error is logged as type + file:line
(no payload) and the session restarts. Test added; 222 tests passed. Not deployed.
