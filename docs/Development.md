# Development and target environment

Last recovered state: 2026-12-09. This document contains reported operational details, not a provisioning script. Recheck live state before changing it.

## Target and preparation

- Current target: Raspberry Pi 4 / 4 GB, DietPi, 32 GB SD. Portable preparation image successfully booted on Pi 4; Wi-Fi, ZeroTier and SSH were reported working (H4).
- Preparation used a Pi 5; do not assume performance or device compatibility carries over. Pi 4 kernel installation procedure was reported completed before imaging (H3).
- Dedicated touchscreen, no full DE. Rootless Dillo/Xorg/Matchbox kiosk installed and boot-tested; touch moves the cursor. Display/keyboard are the chosen local recovery method; no offline network fallback is intended. See Kiosk.md for configuration and service management.
- Root partition expansion and available space need checking on the actual device. Do not run broad package upgrades merely to make the environment newer.

## Python environment

| Item | Last reported state |
| --- | --- |
| System Python | 3.13.5, intentionally left separate |
| Application/experiment Python | uv-managed CPython 3.12.16, Linux aarch64 GNU |
| Interpreter location | `/home/dietpi/.local/share/uv/python/cpython-3.12.16-linux-aarch64-gnu` |
| NumPy | 1.26.4 restored after pandas installation upgraded it; verify current resolution |
| Package checks | Known Ultralytics / `opencv-python` metadata incompatibility; not proof of runtime failure |
| Earlier preparation | 16/16 final smoke tests passed before later target-specific changes |
| Later environment | pandas initially failed import; installed afterward; full post-install import suite not evidenced |
| Picamera2 | 0.3.39 installed; 12 additional packages reported, 97 checked; camera capture not verified |

The prepared ML stack uses one unified uv-managed interpreter, not a required project virtual environment. The user confirmed its resolved executable on 2026-12-10: `/home/dietpi/.local/share/uv/python/cpython-3.12.16-linux-aarch64-gnu/bin/python3.12`, exposed as `~/.local/bin/python3.12` and interactive alias `py-ml`. The current full dependency manifest still needs live inspection. Keep the system interpreter separate. Native packages must match ARM64 and Python ABI; do not assume an apt-installed system Python binding is importable from uv Python 3.12.

### Camera blocker

The goal is video capture in Python 3.12. A compiled libcamera wheel was initially missing; later the user reported `libcamera` importing, but Picamera2 then failed importing `kms`/`pykms`. Camera enumeration and capture through the intended interpreter are unresolved. System Python Picamera2 installation and an IMX219 camera were mentioned in historical guidance; confirm the actual live state. A headless-only optional DRM-preview import patch was suggested, but not verified or confirmed applied. Do not use it as an established dependency fix. If a patch is eventually used, document it and test both imports and capture.

## Workstation and SSHFS

The chosen workflow is local VS Code/Code-OSS and local language tooling; the Pi provides SSH/SFTP and executes target workloads. This avoids the memory overhead observed with the Pi-hosted VS Code server. The SSH configuration alias is `DietPi`, user `dietpi`, with key authentication over ZeroTier. A mount of `/home/dietpi/` was tested and cleanly unmounted (H4). The local mount location is user-specific and not required for other contributors.

Illustrative commands (workstation, Fish-compatible; choose an existing empty mount directory):

```fish
ssh DietPi
mkdir -p ~/mnt/dietpi
sshfs DietPi:/home/dietpi/ ~/mnt/dietpi
fusermount3 -u ~/mnt/dietpi
```

The mount path in this example is a documentation placeholder, not a change to the user's existing path. On Linux, ensure SSHFS and the appropriate FUSE unmount utility exist. An encrypted SSH key may require an active agent; platform-specific agent setup is separate. Do not automount at boot. Run Python on the Pi through SSH; a workstation interpreter is not an ARM target validation.

## Status monitor (historical implementation)

A lightweight task viewer was developed to replace a more CPU-heavy Python monitor. Recovered implementation names: `/opt/pi-status/tasks.so` (compiled from `tasks.c`), `/opt/pi-status/status.py`, `pi-status.service`, port 8765. Desired behavior: resource usage, exclude system processes by default, show Python experiments by script name and arguments; classify `dropbear` and `sftp-server` as system tasks. A later wildcard-bind option was discussed. Port 8765 was verified listening on all IPv4 interfaces on the deployed target (H5); a request as kiosk to `http://127.0.0.1:8765` returned HTTP 200. Firewall restrictions remain essential. Verify the actual installed revision and service configuration. This diagnostic monitor is not the final smart-home UI.

## Images and reproducibility

Historical final preparation report: 16/16 smoke tests passed; models ~255 MiB, test data ~3.5 MiB, filesystem use ~4.8 GiB. System inventory and checksums were created. The user verified all four image hashes with `sha256sum -c hackathon-2026.sha256` on Dec 9:

| File | Reported approximate size |
| --- | --- |
| `hackathon-2026-full.img` | 31 GB |
| `hackathon-2026-full.img.zst` | 2.8 GB |
| `hackathon-2026-portable.img` | 11 GB (earlier preparation described it as 10 GiB) |
| `hackathon-2026-portable.img.zst` | 3.0 GB |

The portable image preserved UUID/PARTUUID according to the preparation history. Raw images may contain keys, configuration and machine identity; do not publish or commit them. Do not boot clones concurrently on the same network without checking identities and addressing. Actual checksum values, image contents and exact inventory file paths are not supplied in this bundle.

## Useful read-only checks on the Pi

```sh
uname -m
free -h
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS
df -h
ss -tuln
sudo nft list ruleset
sudo zerotier-cli status
systemctl status pi-status.service --no-pager
```

These are suggested checks, not outputs obtained in this documentation task. Some diagnostics can require privileges or packages. Compare results with the intended security baseline; redact identifiers before sharing logs.

## Arduino / Raspberry Pi acquisition (2026-12-09)

Source files: `arduinocode.ino`, `smart_home.py` (repository locations not established). Firmware requires Adafruit DHT sensor library, Adafruit Unified Sensor and MFRC522. Firmware pin assignments: MQ-2 AO A1; PIR D2; DHT11 D5; relay D4 (active-low); RC522 SS D48, RST D49, SPI SCK D52/MOSI D51/MISO D50. These are source settings, not a verified wiring guide; check voltage compatibility and physical kit before connecting.

On the Pi, identify the USB device with `python -m serial.tools.list_ports` after installing pyserial in the existing application environment. Inspect `/dev/serial/by-id/` where available. Default port is `/dev/ttyACM0`; actual device may differ. Check device permissions and group membership before changing access. Do not install pyserial into system Python for this application.

Example commands from the existing project environment (verify the environment first; if a uv project exists, use its dependency workflow):

```sh
uv pip list --python ~/.local/bin/python3.12 --format freeze > /tmp/ai-before-ui.txt
uv pip install --python ~/.local/bin/python3.12 --break-system-packages --constraints /tmp/ai-before-ui.txt --dry-run pyserial
~/.local/bin/python3.12 -m serial.tools.list_ports
```

The install is a preview; keep constraints and remove `--dry-run` only after reviewing the plan if pyserial is missing. The user reports that this prepared managed interpreter requires `--break-system-packages`; do not apply it to the OS interpreter. These commands have not been executed on the Pi by this agent. The standalone reader runs until interrupted, prints events, and exits on serial exceptions. The UI instead starts its reader through `main.py --serial-port DEVICE`. Use one serial reader; avoid competing serial monitors. Opening the port may reset Arduino. The demo is manually run; no demo backend service is to be installed.

## Kiosk development handoff (2026-12-09)

See [Kiosk.md](Kiosk.md) for the installed package versions, reproducible service and session configuration, security changes and benchmark methodology. `kiosk.service` starts at boot with `about:blank`; the existing diagnostic service at port 8765 is not the final application. Develop both presentation layers against shared backend logic, then choose the local endpoint and configure the session script with explicit approval. Test the actual page in Dillo, not only a workstation Chromium browser. Do not add a full desktop, JS runtime, broad privileges, new services or power settings merely to simplify development.

## Dashboard scaffold development — 2026-12-09

`requirements.txt` now declares the existing Flask dependency (`>=3.1,<4`) and
pyserial (`3.5`). Use the existing uv-managed Python 3.12 environment; installation
and run instructions are in [Interfata/README.md](../Interfata/README.md). No
system Python changes or camera/AI dependencies are required. ARM64 Python 3.12
binary-only resolution succeeded locally, including MarkupSafe; this is a package
availability check, not target import/runtime validation. No compiled module is
needed for this scaffold.

The root `main.py` starts the development server and at most one data producer.
Default mode does not open hardware. `--demo` is synthetic; `--serial-port` opens
the specified device and may reset Arduino. Do not run competing serial readers
or multiple web workers/reloaders that create producers. The original acquisition
script remains independently runnable and unchanged. Stop with Ctrl+C. There are
no service files for the current demo. The later boot proposal was withdrawn
after the user clarified that this is inspiration, not final implementation. Unit/integration tests use unittest and a
POSIX pseudo-terminal, with no physical sensors or camera.

## User-confirmed demo layout — 2026-12-10

The page is an illustrative demo at `~/Hackathon/2026/scripts/demo/`; models live
separately at `~/Hackathon/2026/models/`. This demo is not the final implementation
and is not to be installed as a persistent systemd unit in its current state.
The prepared deployment files/readiness integration were withdrawn, without any
agent-performed target installation. The existing kiosk service stays intact.

The CLI defaults to the shared model directory under the current user's home,
independently of the demo location or working directory. `--models-dir` and
individual model flags provide explicit overrides. Keep the existing model tree
in place; do not duplicate it inside the demo. `py-ml` remains the interactive
alias for the confirmed managed Python executable. No packages were changed.

## Combined vision source — 2026-12-10

User reports the manual gesture and fall tests now work on the connected camera;
the old native camera blocker is historical evidence, not proof the current
combined pipeline fails. `main.py --vision` now integrates the existing rpicam-vid,
OpenCV, NumPy and MediaPipe stack without installing/upgrading packages. The new
workspace `models/` assets are user-supplied; the agent inspected the required
model files but did not download or alter them. Default model paths use the confirmed shared `~/Hackathon/2026/models/`
directory, outside the demo; `--models-dir` overrides it. The provided test scripts are unchanged. Shared rotation and real Pi
inference/cadence still need verification. See [ai/README.md](../ai/README.md) for
run/configuration instructions and explicit local-test limits.

## Wireless application source — 2026-12-10

The user reports `iot-controller.service` working with the paired Arduino and
matching keys. Use the existing service and managed interpreter; no new packages,
key rotation/provisioning or service install is part of this source adaptation.
From the demo root:

```fish
~/.local/bin/python3.12 main.py --iot-device esp8266-01
~/.local/bin/python3.12 main.py --iot-device esp8266-01 --vision
```

Use your existing device identity if different; `--iot-device` alone uses the
example above. Both commands are manual demo runs. The backend needs existing
`iot-clients` access to `/run/iot-controller/control.sock`; the browser does not.
The adapter loads the repo's credential-free client or the installed
`/usr/local/lib/iot-controller/iot_client.py`, supporting a demo-only checkout.
No MQTT library/native dependency is added to the application. Do not query the
paired board from the workstation; local tests use fake devices/keys only.

The new sensor sketch is separate from the preserved diagnostic IoTNode sketch.
Preparation, build-only command, schema, script behavior/side effects and explicit
legacy USB fallback are documented in `Arduino to Rasp/PROTOCOL.md`. The new
firmware needs target AVR compilation/SRAM review, user upload, wiring checks and
combined sensor/ESP validation. Neither the installed service nor kiosk is changed.

## Management demo configuration — 2026-12-10

Use the existing managed interpreter; no new pip dependencies are introduced.
SQLite3 is standard-library functionality but still needs a target import check
with the prepared interpreter. The UI remains manually run, with no new systemd
units. For private admin initialization and operation from the demo root:

```fish
py-ml main.py --init-management ~/.config/faciee-demo/management.json
py-ml main.py --iot-device esp8266-01 --management-config ~/.config/faciee-demo/management.json
```

The first command prompts for a password and exits after creating private local
configuration; it does not overwrite existing files or start hardware. The second
opens the usual web listener, loads private SQLite configuration/registry and
allows the same background IoT worker to check/configure compatible firmware.
Only the operator's actual target initialization will create these private files;
the agent's tests use temporary workstation fixtures, never real credentials.

Use username `admin` at `/manage`. Plain remote HTTP administration is denied;
use a workstation SSH tunnel to the loopback server or a later HTTPS deployment.
No new TLS/publication/service configuration is chosen. See Interfata/README.md
for exact commands, file paths/modes, persistence/recovery, sensor-calibration
limits, 60-second scan enrollment and device-reset behavior. All sensor/parameter
and Dillo behavior remains to be verified with new firmware on actual hardware.

## Integrated workflow and source layout — 2026-12-10

The user's source reorganization puts Arduino application/adapters under
SmartHome/Arduino to Rasp and transport/diagnostic files under SmartHome/IoTNode.
core/paths.py centralizes those paths; main.py now delegates construction to
core/runtime.py. Runtime construction does not start producers. Existing CLI and
managed interpreter usage remain valid. Complete source checkouts can prepare the
authenticated firmware-source package; demo-only copies without sources return an
explicit unavailable response, without reading/generated pairing secrets.

The application now exposes shared Overview/System/Device/Sensors/RFID workspaces.
Saved sampling intent is restored once after a compatible INFO on reconnect,
following the user's explicit choice. This changes neither installed services nor
relay policy. Use the complete local tests for the actual composed HTTP/IPC flow;
unit/import/browser checks are not target deployment evidence.

## Household runtime development — 2026-12-10

The old sensors processed script delegates to main.py with wireless acquisition
by default. It shares the same flags and lifecycle; see its README for former
CLI aliases and removed standalone behavior. Do not start two application
instances against one private registry. The normal worker evaluates pure
observations and policies and records blocked physical requests; no extra worker
or hardware reader is needed. Resident console setup is enrollment, PIN setup,
then a separate ordinary scan and browser card-ID/PIN sign-in. No PIN reaches
the wireless transport. Back up the private JSON/SQLite pair while stopped;
the DB now also includes PIN hashes and logical alarm/gas-latch state.

Existing local Arduino CLI 1.6.0 and AVR core 1.8.8 compiled the canonical source
package for Mega 2560 with DHT 1.4.7, Adafruit Unified Sensor 1.1.15 and MFRC522
1.4.12. All staging/build/cache/output used /tmp and dummy Secrets.h; installed
tools/libraries were read only. No download, installation, board enumeration or
upload occurred. Final build uses 21,126 bytes flash and 5,422 bytes global RAM,
leaving 2,770 bytes for stack/heap; runtime stack/peripherals remain unmeasured.
Native compile is distinct from the host C++ peripheral simulation and from a
physical deployment. See Progress.md for exact evidence and target gates.


## RC1 verification

Use the existing project interpreter and `python -m unittest discover -s tests -v`
(or `py-ml -m unittest discover -s tests -v` on the Pi) with the declared Flask and
pyserial dependencies. Test fixtures use private temporary directories, fake
MQTT/Unix sockets, host g++ and a pseudo-terminal; they do not flash or interrogate
real hardware. Run tests before physical validation. See RC1-integration.md for
remaining checks. No change to prepared AI packages, OS Python or kiosk is needed.
