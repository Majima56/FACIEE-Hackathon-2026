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

## First-run operator setup — 2026-12-10

Implemented in source at the user's request ("setup interface: name and PIN"):
`Interfata/setup.py` (validated operator name up to 40 characters and a 4–8 digit
PIN; salted scrypt n=2^15/r=8/p=1 hash; atomic record write, 0600 permissions,
default path `~/.config/hearth/setup.json`, `--setup-path` override in `main.py`),
`GET/POST /setup` routes in `Interfata/app.py` for both browser presentations,
`templates/setup.html`/`setup_basic.html` (no JavaScript; Dillo-compatible plain
form) and setup panel styles in `dashboard.css`. Setup is first-run only: once a
record exists, `GET /setup` redirects and `POST /setup` returns 409, so a
reachable listener cannot overwrite the operator account; local file deletion is
the documented reset. The record stores only the hash, never the PIN.

**The dashboard is not gated yet.** This implements credential storage, not
enforcement; sessions, login flow and Dillo cookie limitations remain open
design decisions (see Security.md). Creating the app still starts no producers
and touches no disk beyond reading record existence on `/setup` requests.

Executed on the development workstation with an isolated uv-managed
CPython 3.12.16 in `/tmp` (Flask/Werkzeug from the pinned requirements; no
system Python changes): `tests.test_setup` 11/11 passed, and `tests.test_web`,
`test_state`, `test_paths`, `test_server`, `test_ai` all pass after the change.
Two issues found and fixed during verification: `hashlib.scrypt` needs an
explicit `maxmem` above OpenSSL's 32 MiB default (macOS/OpenSSL 3 raised
"memory limit exceeded"), and a PIN/confirm mismatch was previously only
detected inside the invalid-PIN branch (now validated before saving; a test
caught the 302-instead-of-400 case).

`tests.test_arduino` hangs on macOS at startup (pseudo-terminal based suite;
previous handoffs executed it on Linux) — not run to completion on this
workstation; treat its status as unverified in this environment. Nothing was
executed on the Pi or Arduino; the setup flow is untested in Dillo and on the
touchscreen.
