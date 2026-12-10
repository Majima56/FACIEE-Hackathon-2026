# Smart-home dashboard scaffold

A manually run demo for inspiration, not the final application or a persistent
service. It uses two Flask views over one RAM cache. `main.py` in the
repository root owns startup and data workers; `Interfata/app.py` only serves
cached state. Importing the application never opens serial, starts a camera or
runs inference. This is a read-only development scaffold with no authentication.

Live AI integration is now available through `--vision`; see [ai/README.md](../ai/README.md)
for the shared camera, model defaults, orientation and boot configuration. Keep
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

For actual Arduino readings, first confirm the device path and permissions, then:

```fish
~/.local/bin/python3.12 main.py --serial-port /dev/ttyACM0
```

This opens the supplied `Arduino to Rasp/smart_home_pi_v2.py` reader at 115200 baud.
Opening/reopening serial may reset the Arduino, including its firmware startup
relay state. There are no relay commands, safety automations or hardware writes
from this application. A disconnected device is retried every three seconds.
Ctrl+C stops the web server and worker, closing the port; serial reads have the
supplied one-second timeout. Starting without `--serial-port` or `--demo` logs a
warning that sensor acquisition is disabled. The demo has no systemd installation
or boot configuration. On the Pi it lives at `~/Hackathon/2026/scripts/demo/`;
models remain separately at `~/Hackathon/2026/models/`.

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
- `GET /setup` and `POST /setup`: first-run operator setup (name + 4–8 digit PIN),
  before any account exists. Available in both browser presentations; no JavaScript.
  On success the record is written atomically with owner-only permissions (0600)
  to `~/.config/hearth/setup.json` (override with `--setup-path`). Only a salted
  scrypt hash (n=2^15, r=8, p=1) is stored; the PIN itself never touches disk.
  Once a record exists, `GET /setup` redirects to `/` and `POST /setup` returns
  409 — a reachable listener cannot overwrite the operator account; deleting the
  record file on the device is the deliberate reset route.
- **Setup does not gate access yet.** Storing credentials is the first step;
  enforcing them (sessions, login, Dillo cookie constraints) is an open
  design decision. Any caller who can reach the listener can still read the
  dashboard, with or without a completed setup.
- Responses are not cached and vary by User-Agent. No write APIs, camera stream,
  external assets, cookies, database or browser storage are used by the dashboard;
  the setup record file is the only new on-disk artifact. RFID scan
  presence is shown without copying the UID into the shared/web state.

## Modules and integration

| File | Responsibility |
| --- | --- |
| `../main.py` | CLI configuration, one producer, web-server lifecycle |
| `../core/arduino.py` | Adapter for the unchanged supplied reader; reconnect and shutdown |
| `../core/server.py` | Bind/listen, producer lifecycle and clean SIGTERM handling |
| `../core/telemetry.py` | Event schema and range checks for the cache |
| `../core/state.py` | Lock-protected latest-value state and freshness calculation |
| `../core/vision.py` | Typed per-frame result contract, no inference runtime |
| `../core/demo.py` | Explicit opt-in synthetic producer |
| `app.py` | Read-only Flask routes, browser selection, response headers and first-run setup |
| `presentation.py` | Shared display formatting; no acquisition or model imports |
| `setup.py` | Operator name/PIN record: validation, salted scrypt hash, atomic owner-only file |
| `templates/`, `static/` | Basic and modern presentations, plus first-run setup pages |

`StateStore.on_sensor_event(event)` is the event callback for the serial worker.
It accepts the existing firmware's newline JSON events after the supplied reader
parses them. Unsupported/invalid events do not refresh cache freshness. The
adapter ignores `sensors.data` because it is not strictly validated. Input limits
are sanity checks, not sensor calibration or alarm thresholds. The original
reader may still emit parsing warnings; its internal buffer/parser is unchanged.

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
humidity after eight seconds; serial activity expires after eight seconds.
PIR/relay are explicitly *last reported*, because firmware only emits changes;
continued gas/DHT traffic cannot verify their physical state. A disconnect marks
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

Tests use standard-library unittest, Flask's test client and a Linux
pseudo-terminal for the supplied pyserial reader; they do not operate hardware.
See `../docs/Progress.md` for actual executed checks and remaining target checks.
Flask supports Python 3.12 ([upstream installation requirements](https://flask.palletsprojects.com/en/stable/installation/)).
ARM64 Python 3.12 binary-only dependency resolution was checked locally; it does
not establish that packages are installed or run on the Pi. No compilation or
cross-compilation is needed for this UI scaffold.
