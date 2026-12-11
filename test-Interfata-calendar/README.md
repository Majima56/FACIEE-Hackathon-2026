# Smart-home dashboard scaffold

A manually run demo for inspiration, not the final application or a persistent
service. It uses two Flask views over one RAM cache. `main.py` in the
repository root owns startup and data workers; `Interfata/app.py` only serves
cached state. Importing the application never contacts the IoT service, opens serial, starts a camera or
runs inference. This is a read-only development scaffold; operator authentication
is the first-run setup plus PIN/RFID sign-in described below.

Live AI integration is now available through `--vision`; see [ai/README.md](../ai/README.md)
for the shared camera, model defaults and orientation. Keep
the existing prepared AI packages; the web requirements do not install them.

## Run

Use the existing unified uv-managed Python 3.12 interpreter on the Pi, reported
on 2026-12-10 as `~/.local/bin/python3.12` (interactive alias: `py-ml`). It is not
a project virtual environment. Do not install into `/usr/bin/python3` or run a
second serial monitor alongside this application. From the repository root:

```fish
~/.local/bin/python3.12 main.py --demo
```

If dependencies are missing, preserve the current AI package versions and
preview additions before installing. The user reports that this prepared
interpreter requires `--break-system-packages`; apply that flag only with the
explicit managed-interpreter path, never to the OS Python:

```fish
uv pip list --python ~/.local/bin/python3.12 --format freeze > /tmp/ai-before-ui.txt
uv pip install --python ~/.local/bin/python3.12 --break-system-packages --constraints /tmp/ai-before-ui.txt --dry-run -r requirements.txt
```

If resolution succeeds and the plan is acceptable, repeat the second command
without `--dry-run`, keeping the constraints. No package installation is needed
for the model-path correction or demo runtime cleanup.

Open `http://127.0.0.1:5000/`. Demo mode is visibly labelled on both pages and in
the API; all values are synthetic. It cycles through no people, an open palm,
two people and a possible fall, in eight-second phases. It never opens hardware.

For an empty dashboard with no producers:

```fish
~/.local/bin/python3.12 main.py
```

For wireless Arduino readings through the already installed IoT service:

```fish
~/.local/bin/python3.12 main.py --iot-device esp8266-01
```

Add `--vision` for the shared camera inference. `--iot-device` alone uses the
example/default ID `esp8266-01`; select your existing device ID if different.
`--iot-socket PATH` overrides `/run/iot-controller/control.sock`. The backend
account needs the service's existing `iot-clients` permissions. No keys, MQTT
connection, package installation or service reinstall are needed. The adapter
uses the checkout's credential-free client, falling back to the installed
`/usr/local/lib/iot-controller/iot_client.py` for demo-only copies.

The new sensor firmware and its preparation instructions are in
[Arduino to Rasp/PROTOCOL.md](../Arduino%20to%20Rasp/PROTOCOL.md). The existing
wireless diagnostic sketch only publishes `{"demo":true}`; it cannot provide real
sensor values to the dashboard. The sensor sketch still needs a target
build/upload and validation. Matching device/controller keys are preserved.
Local tests never query the paired hardware.

The worker starts with a full cached snapshot, then polls history with its own
cursor. It resnapshots on daemon restart, broker session changes or history gaps,
and preserves gateway receipt ages. Retained/truncated records, other devices,
old sessions and invalid payloads cannot refresh sensor state. Broker connection
alone does not establish Arduino liveness. Socket failures show disconnected and
retry reads every three seconds; caught-up polling is about twice per second.
The two-second client operation timeout may expire while the gateway is busy.
HTTP requests only read RAM, so slow IPC never runs in the request handler.

Legacy USB is still explicit, for old USB-compatible firmware only:

```fish
~/.local/bin/python3.12 main.py --serial-port /dev/ttyACM0
```

It uses `SerialArduinoSensors` at 115200 baud and may reset the board when opening
or reconnecting. It does not work with the wireless sensor sketch. IoT, USB and
synthetic demo producers are mutually exclusive. Starting without any source
logs that acquisition is disabled. Neither dashboard source sends commands or
runs automations. Ctrl+C/SIGTERM stop producers. The demo remains manually run
at `~/Hackathon/2026/scripts/demo/`; models remain at `~/Hackathon/2026/models/`.

`--port` changes the default 5000. `--host` changes the loopback bind; deliberately
select an authorized development interface for device access. Browser selection
provides presentation only, never authorization. Network publication, TLS and
application access policy are still unresolved. The included Flask server is
for development; no production deployment model is selected here. The previous
demo-specific service/drop-in instructions were withdrawn. Existing kiosk,
firewall and SSH settings are unchanged.

## Browser behavior

- `GET /`: case-insensitive Dillo User-Agent detection selects plain server-rendered
  HTML, tables, external basic CSS and a GET refresh form. No JavaScript, live
  video, modern layout or unsupported meta refresh. This is a snapshot with
  manual refresh; physical Dillo rendering/touch validation remains pending.
- Other browsers receive a responsive desktop/mobile dashboard. It starts with
  server-rendered readings, then polls `/api/state` about once per second after
  each completed request. Polling is bounded to one in-flight request, times out
  after four seconds and stops while hidden. Users can pause it or refresh
  manually. Failure changes displayed statuses to unverified/older snapshot.
- `/?view=basic` and `/?view=modern`: explicit preview/accessibility overrides.
  The basic refresh form keeps `view=basic` across refreshes.
- `GET /api/state`: raw normalized snapshot plus the same `presentation` labels
  used by both templates. A page request never performs acquisition/inference.
- **Access control (user-directed, 2026-12-10):** before the first-run setup
  record exists, all routes are open (bootstrap). After setup, every route needs
  an operator session:
  - `GET/POST /setup`: first-run only; once a record exists, GET redirects and
    POST returns 409 (delete the record file on the device to re-run).
    The form collects the operator name, a 4–8 digit PIN, and optionally an
    RFID card (tap the card on the reader first). The record at
    `~/.config/hearth/setup.json` (override `--setup-path`) stores only a
    salted scrypt hash of the PIN and an HMAC-SHA256 fingerprint of the card UID
    under a per-install pepper — never either secret in plaintext. File is 0600,
    written atomically.
  - `GET/POST /login`: styled sign-in page (same design as setup). A correct
    name+PIN creates a `pin`-scoped session cookie (HttpOnly, SameSite=Lax,
    8 h, in-memory server-side store) valid from any address — this is the
    laptop/remote path.
  - `POST /login/card`: RFID sign-in, accepted only from loopback (the Pi
    touchscreen). The most recent card scan (≤15 s old) is fingerprinted and
    compared to the registered one; success creates a `card`-scoped session
    that is rejected from any non-loopback address.
  - `POST /logout`: revokes the session and clears the cookie.
  - Dillo User-Agents without a valid session cookie get a native HTTP Basic
    challenge (name+PIN) instead of the redirect — the fallback while Dillo
    cookies remain disabled (enable via `~/.dillo/dillorc` if wanted).
  - Failed logins (PIN, card or Basic) feed an in-process sliding-window limiter
    (10 failures / 5 min → 429 with `Retry-After`); credential-free challenges
    never run scrypt.
- Responses are not cached and vary by User-Agent. No write APIs, camera stream
  or external assets are used. The session cookie is the only cookie; the setup
  record is the only on-disk artifact. RFID scan presence is shown without
  copying the UID into the shared/web state.

## Modules and integration

| File | Responsibility |
| --- | --- |
| `../main.py` | CLI configuration, one producer, web-server lifecycle |
| `../core/iot.py` | Installed gateway client, bounded history/snapshot recovery, age preservation |
| `../core/arduino.py` | Explicit legacy serial adapter; reconnect and shutdown |
| `../core/server.py` | Bind/listen, producer lifecycle and clean SIGTERM handling |
| `../core/telemetry.py` | Event schema and range checks for the cache |
| `../core/state.py` | Lock-protected latest-value state and freshness calculation |
| `../core/vision.py` | Typed per-frame result contract, no inference runtime |
| `../core/demo.py` | Explicit opt-in synthetic producer |
| `app.py` | Flask routes, auth gate, browser selection and response headers |
| `setup.py` | Operator record: name, salted scrypt PIN hash, pepper, card HMAC |
| `auth.py` | Session store (scoped tokens), failure limiter, credential checks |
| `presentation.py` | Shared display formatting; no acquisition or model imports |
| `templates/`, `static/` | Basic and modern presentations, plus setup and sign-in pages |

`StateStore.on_sensor_event(event, age_seconds=0)` accepts validated firmware
events from either worker. The IoT adapter expands complete snapshots into the
existing per-sensor contract and passes their gateway receipt ages. Unsupported
or invalid input does not refresh freshness. RFID contents are not copied into
web state. `/api/state` exposes transport-neutral `link` and `sensor_source`;
`serial` remains a compatibility alias for `link`. `Current` means recent valid
traffic, not authenticated user access or proof of a functioning actuator.

The `ai/worker.py` camera worker publishes directly to the same store, independently
of HTTP requests. Additional producers can use the same contract:

```python
from core.vision import HandSignal, VisionResult

# `state` is the StateStore created by main.py and passed to your worker.
state.publish_vision(VisionResult(
    source="your-worker/model-version",
    hand_signals=(HandSignal("Open palm", 0.94),),
    possible_fall=False,
    people_count=1,
))
```

These are example results, not inference code. There is deliberately no public
result-ingestion endpoint. Live MediaPipe gesture/pose/fall integration is now
implemented in source under `ai/`, pending combined target validation. Both
standalone tests remain unchanged. Live mode uses the existing runtime and model
files, without downloads or dependency upgrades. Use `None`
for unevaluated features, `()` for evaluated/no recognized hands, `False` for an
evaluated/no possible fall, and `0` for an evaluated/empty frame. Publish all
features from one processed frame; omitted features become unavailable, not
carried forward. Confidence values are finite probabilities, not proof of an
accurate prediction. No per-person identity or camera frames are retained.

Freshness uses a monotonic clock. Gas expires after five seconds, temperature and
humidity after eight seconds; acquisition activity expires after eight seconds.
PIR/relay are explicitly *last reported*: wireless snapshots include their latest
states, while legacy serial emits changes. Neither verifies physical relay state. A disconnect marks
retained values disconnected; reconnect/boot clears sensor cache. DHT read errors
clear temperature/humidity. Vision becomes stale five seconds after its frame time.
These are scaffold display timeouts, not safety policies. Vision timestamps
measure publication time for external/demo results and camera-pipe receipt time
for the live worker; inference latency is included, but sensor exposure time is
not known. The live worker uses a bounded latest-frame buffer. A stale possible fall remains
visible but loses its current-attention styling.

## Verification

```fish
~/.local/bin/python3.12 -m unittest discover -s tests -v
```

Tests use unittest, Flask's test client, a temporary Unix socket with the supplied
gateway and simulated MQTT, and a Linux pseudo-terminal for legacy pyserial.
A host C++ sketch simulation uses fake peripherals/transport. Tests never query
the paired Arduino, load its keys, or operate physical hardware.
See `../docs/Progress.md` for actual executed checks and remaining target checks.
Flask supports Python 3.12 ([upstream installation requirements](https://flask.palletsprojects.com/en/stable/installation/)).
ARM64 Python 3.12 binary-only dependency resolution was checked locally; it does
not establish that packages are installed or run on the Pi. No compilation or
cross-compilation is needed for this UI scaffold.


## Calendar and simulated thermostat schedule

The modern dashboard includes a calendar and a software-only thermostat target scheduler. The existing ambient-temperature card remains the actual room measurement from the DHT11 sensor. The scheduler does not control the relay, a heater, or any physical device.

Defaults: comfort target 21 °C; weekday target 18 °C from 08:00 through 14:59; winter uplift +2 °C all day in December, January, and February. These values and winter months are editable in the dashboard. Weekend target remains constant all day. Per-date custom targets can be added or cleared in the calendar. Settings persist in Flask's instance directory as `thermostat-settings.json`.

The `/api/thermostat` endpoint reads and saves schedule settings only. It explicitly reports `mode=simulated` and `controls_heater=false`. The actual room temperature is fetched through the existing read-only `/api/state` endpoint; stale sensor readings are not presented as live. The basic/Dillo view and all pre-existing dashboard sections remain available and unchanged.
