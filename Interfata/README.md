# Smart-home dashboard scaffold

A small Flask application with two views over one RAM cache. `main.py` in the
repository root owns startup and data workers; `Interfata/app.py` only serves
cached state. Importing the application never opens serial, starts a camera or
runs inference. This is a read-only development scaffold with no authentication.

## Run

Use the existing uv-managed Python 3.12 virtual environment on the Pi. Its path
must be substituted below; do not install into system Python or run a second
serial monitor alongside this application. These commands also work in Fish,
from the repository root:

```fish
uv pip install --python /path/to/existing/venv/bin/python -r requirements.txt
/path/to/existing/venv/bin/python main.py --demo
```

Open `http://127.0.0.1:5000/`. Demo mode is visibly labelled on both pages and in
the API; all values are synthetic. It cycles through no people, an open palm,
two people and a possible fall, in eight-second phases. It never opens hardware.

For an empty dashboard with no producers:

```fish
/path/to/existing/venv/bin/python main.py
```

For actual Arduino readings, first confirm the device path and permissions, then:

```fish
/path/to/existing/venv/bin/python main.py --serial-port /dev/ttyACM0
```

This opens the supplied `Arduino to Rasp/smart_home_pi_v2.py` reader at 115200 baud.
Opening/reopening serial may reset the Arduino, including its firmware startup
relay state. There are no relay commands, safety automations or hardware writes
from this application. A disconnected device is retried every three seconds.
Ctrl+C stops the web server and worker, closing the port; serial reads have the
supplied one-second timeout. No service is installed.

`--port` changes the default 5000. `--host` changes the loopback bind; deliberately
select an authorized development interface for device access. Browser selection
provides presentation only, never authorization. Network publication, TLS and
application access policy are still unresolved. The included Flask server is
for development; no production deployment model is selected here. The existing
kiosk service, blank startup URL, firewall and SSH settings are untouched.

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
- Responses are not cached and vary by User-Agent. No write APIs, camera stream,
  external assets, cookies, database or browser storage are used. RFID scan
  presence is shown without copying the UID into the shared/web state.

## Modules and integration

| File | Responsibility |
| --- | --- |
| `../main.py` | CLI configuration, one producer, web-server lifecycle |
| `../core/arduino.py` | Adapter for the unchanged supplied reader; reconnect and shutdown |
| `../core/telemetry.py` | Event schema and range checks for the cache |
| `../core/state.py` | Lock-protected latest-value state and freshness calculation |
| `../core/vision.py` | Typed per-frame result contract, no inference runtime |
| `../core/demo.py` | Explicit opt-in synthetic producer |
| `app.py` | Read-only Flask routes, browser selection and response headers |
| `presentation.py` | Shared display formatting; no acquisition or model imports |
| `templates/`, `static/` | Basic and modern presentations |

`StateStore.on_sensor_event(event)` is the event callback for the serial worker.
It accepts the existing firmware's newline JSON events after the supplied reader
parses them. Unsupported/invalid events do not refresh cache freshness. The
adapter ignores `sensors.data` because it is not strictly validated. Input limits
are sanity checks, not sensor calibration or alarm thresholds. The original
reader may still emit parsing warnings; its internal buffer/parser is unchanged.

A future in-process camera worker should publish results directly to the same
store, independently of HTTP requests:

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
result-ingestion endpoint. All three live AI integrations remain pending. The
existing standalone hand-recognition experiment is left unchanged; no new model,
camera API, vision library or download is required by this scaffold. Use `None`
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
clear temperature/humidity. Vision expires after five seconds without publication.
These are scaffold display timeouts, not safety policies. Vision timestamps
measure publication/receipt, not frame capture: future workers must use a bounded
latest-frame buffer and discard delayed results. A stale possible fall remains
visible but loses its current-attention styling.

## Verification

```fish
/path/to/existing/venv/bin/python -m unittest discover -s tests -v
```

Tests use standard-library unittest, Flask's test client and a Linux
pseudo-terminal for the supplied pyserial reader; they do not operate hardware.
See `../docs/Progress.md` for actual executed checks and remaining target checks.
Flask supports Python 3.12 ([upstream installation requirements](https://flask.palletsprojects.com/en/stable/installation/)).
ARM64 Python 3.12 binary-only dependency resolution was checked locally; it does
not establish that packages are installed or run on the Pi. No compilation or
cross-compilation is needed for this UI scaffold.
